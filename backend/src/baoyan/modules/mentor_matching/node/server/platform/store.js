import { mkdir, appendFile, open, rename, stat, unlink, writeFile } from 'node:fs/promises';
import path from 'node:path';

const COMPACT_BYTES = 16 * 1024 * 1024;
const READ_CHUNK_BYTES = 256 * 1024;
const MAX_DOCUMENT_BYTES = 510 * 1024 * 1024;
const CORRUPT_ERROR = '本机数据日志损坏，请保留原文件并恢复备份。';
const READ_ERROR = '本机数据日志读取不完整，请保留原文件并恢复备份。';
const TOO_LARGE_ERROR = '本机数据日志超过可解析上限，请保留原文件并恢复备份。';

function parseSnapshot(text) {
  try {
    const data = JSON.parse(text);
    return data && typeof data === 'object' && data.values && typeof data.values === 'object' && data.indexes && typeof data.indexes === 'object' ? data : null;
  } catch { return null; }
}

async function readFully(handle, buffer, offset, length, position) {
  let done = 0;
  while (done < length) {
    const { bytesRead } = await handle.read(buffer, offset + done, length - done, position + done);
    if (!bytesRead) throw Error(READ_ERROR);
    done += bytesRead;
  }
}

async function readRange(handle, start, end) {
  const buffer = Buffer.allocUnsafe(end - start);
  if (buffer.length) await readFully(handle, buffer, 0, buffer.length, start);
  return buffer;
}

async function previousLine(handle, end) {
  let cursor = end;
  const byte = Buffer.allocUnsafe(1);
  await readFully(handle, byte, 0, 1, cursor - 1);
  if (byte[0] === 0x0a) cursor -= 1;
  const lineEnd = cursor;
  let position = cursor;
  const chunk = Buffer.allocUnsafe(READ_CHUNK_BYTES);
  while (position > 0) {
    const length = Math.min(READ_CHUNK_BYTES, position);
    position -= length;
    await readFully(handle, chunk, 0, length, position);
    const newline = chunk.subarray(0, length).lastIndexOf(0x0a);
    if (newline !== -1) {
      const start = position + newline + 1;
      return { start, bytes: await readRange(handle, start, lineEnd) };
    }
  }
  return { start: 0, bytes: await readRange(handle, 0, lineEnd) };
}

// A journal written by appendFile starts with a complete snapshot line. A
// pretty-printed legacy document does not, and must be parsed as a whole so an
// indented inner object is never mistaken for a top-level snapshot.
async function firstSnapshotLine(handle, size) {
  let position = 0;
  let lineStart = 0;
  const chunk = Buffer.allocUnsafe(READ_CHUNK_BYTES);
  while (position < size) {
    const length = Math.min(READ_CHUNK_BYTES, size - position);
    await readFully(handle, chunk, 0, length, position);
    const view = chunk.subarray(0, length);
    let index = 0;
    while (true) {
      const newline = view.indexOf(0x0a, index);
      if (newline === -1) break;
      const end = position + newline;
      if (end > lineStart) {
        const bytes = await readRange(handle, lineStart, end);
        let text;
        try { text = bytes.toString('utf8'); } catch { throw Error(CORRUPT_ERROR); }
        return { snapshot: parseSnapshot(text), complete: position + length === size && newline === length - 1 };
      }
      lineStart = end + 1;
      index = newline + 1;
    }
    position += length;
  }
  if (size > lineStart) {
    const bytes = await readRange(handle, lineStart, size);
    let text;
    try { text = bytes.toString('utf8'); } catch { throw Error(CORRUPT_ERROR); }
    return { snapshot: parseSnapshot(text), complete: true };
  }
  return { snapshot: null, complete: false };
}

async function readDocument(handle, size, limit) {
  if (size > limit) throw Error(TOO_LARGE_ERROR);
  const bytes = await readRange(handle, 0, size);
  let text;
  try { text = bytes.toString('utf8'); } catch { throw Error(READ_ERROR); }
  return parseSnapshot(text);
}

// Journal lines are full snapshots. Read backwards from the newest line so a
// large journal never has to fit in one JavaScript string.
async function readLatestSnapshot(handle, size) {
  let end = size;
  while (end > 0) {
    const line = await previousLine(handle, end);
    if (line.bytes.length) {
      let text;
      try { text = line.bytes.toString('utf8'); } catch { throw Error(CORRUPT_ERROR); }
      const parsed = parseSnapshot(text);
      if (parsed) return parsed;
    }
    if (line.start === 0) break;
    end = line.start - 1;
  }
  return null;
}

// All state changes use compare-and-set; production Functions must use shared storage.
export class FileStore {
  constructor(file = null, { compactBytes = COMPACT_BYTES, documentBytes = MAX_DOCUMENT_BYTES, openFile = open } = {}) {
    this.file = file; this.data = { values: {}, indexes: {} }; this.tail = Promise.resolve(); this.loaded = false;
    this.fileBytes = 0; this.compactBytes = compactBytes; this.documentBytes = documentBytes; this.openFile = openFile;
  }
  async load() {
    if (!this.file) { this.loaded = true; return; }
    let info;
    try { info = await stat(this.file); }
    catch (error) { if (error.code !== 'ENOENT') throw error; }
    if (!info) { this.loaded = true; return; }
    const handle = await this.openFile(this.file, 'r');
    let data;
    try {
      const first = await firstSnapshotLine(handle, info.size);
      if (first.snapshot) {
        data = first.complete ? first.snapshot : (await readLatestSnapshot(handle, info.size)) || first.snapshot;
      } else {
        data = await readDocument(handle, info.size, this.documentBytes);
        if (!data) throw Error(CORRUPT_ERROR);
      }
    } finally { await handle.close(); }
    if (!data) throw Error(CORRUPT_ERROR);
    this.data = data;
    this.fileBytes = info.size;
    this.loaded = true;
    // Each committed write appends a full snapshot; collapse the journal to the
    // newest snapshot on load so restarts never inherit unbounded growth.
    try { await this.compact(); } catch { /* keep serving the loaded snapshot; writes retry compaction */ }
  }
  async compact() {
    if (!this.file) return;
    const temp = `${this.file}.${process.pid}.tmp`;
    const text = JSON.stringify(this.data) + '\n';
    await writeFile(temp, text, { mode: 0o600 });
    try { await rename(temp, this.file); }
    catch (error) { await unlink(temp).catch(() => {}); throw error; }
    this.fileBytes = Buffer.byteLength(text);
  }
  async transaction(fn,write=true) {
    const operation = this.tail.then(async () => {
      if (!this.loaded) await this.load();
      const result = fn(this.data);
      if (this.file && write) {
        await mkdir(path.dirname(this.file), { recursive: true });
        // Append avoids Windows file-replacement locks. FileStore is single-process demo storage.
        const line = '\n' + JSON.stringify(this.data) + '\n';
        await appendFile(this.file, line, { mode: 0o600 });
        this.fileBytes += Buffer.byteLength(line);
        if (this.fileBytes > this.compactBytes) {
          try { await this.compact(); } catch { /* the append is durable; retry on the next write */ }
        }
      }
      return structuredClone(result);
    });
    this.tail = operation.catch(() => {});
    return operation;
  }
  get(key) { return this.transaction(d => { const v = d.values[key]; return v && (!v.expires || v.expires > Date.now()) ? v.value : null; },false); }
  set(key, value) { return this.transaction(d => { d.values[key] = { value:structuredClone(value) }; return true; }); }
  create(key, value, ttl = 0) { return this.transaction(d => { const old = d.values[key]; if (old && (!old.expires || old.expires > Date.now())) return false; d.values[key] = { value:structuredClone(value), expires: ttl ? Date.now() + ttl : 0 }; return true; }); }
  cas(key, expected, value) { return this.transaction(d => { if (JSON.stringify(d.values[key]?.value ?? null) !== JSON.stringify(expected)) return false; d.values[key] = { value:structuredClone(value) }; return true; }); }
  release(key, expected) { return this.transaction(d=>{if(JSON.stringify(d.values[key]?.value)!==JSON.stringify(expected))return false;delete d.values[key];return true;}); }
  add(index, id, score = Date.now()) { return this.transaction(d => { (d.indexes[index] ??= {})[id] = score; return true; }); }
  remove(index, id) { return this.transaction(d => { delete (d.indexes[index] ?? {})[id]; return true; }); }
  list(index, limit = 100, reverse = false) { return this.transaction(d => Object.entries(d.indexes[index] || {}).sort((a,b) => reverse ? b[1]-a[1] : a[1]-b[1]).slice(0,limit).map(([id]) => id),false); }
  consume(key, limit, ttl = 172800000) { return this.transaction(d => { let v = d.values[key]; if (!v || v.expires < Date.now()) v = { value: 0, expires: Date.now()+ttl }; if (v.value >= limit) return false; v.value++; d.values[key] = v; return true; }); }
}

export class RedisStore {
  constructor(url, token) { this.url = new URL(url); if (this.url.protocol !== 'https:') throw Error('Redis REST 必须使用 HTTPS。'); this.token = token; }
  async command(...args) {
    const r = await fetch(this.url, { method: 'POST', headers: { Authorization: `Bearer ${this.token}`, 'Content-Type': 'application/json' }, body: JSON.stringify(args), signal: AbortSignal.timeout(10000) });
    if (!r.ok) throw Error('共享存储暂不可用。');
    const data = await r.json(); if (data.error) throw Error('共享存储操作失败。'); return data.result;
  }
  async get(k) { const v = await this.command('GET', k); return v === null ? null : JSON.parse(v); }
  async set(k,v) { await this.command('SET',k,JSON.stringify(v)); return true; }
  async create(k,v,ttl=0) { const args=['SET',k,JSON.stringify(v),'NX']; if(ttl)args.push('PX',ttl); return (await this.command(...args)) === 'OK'; }
  async cas(k,expected,v) { return !!await this.command('EVAL', "local v=redis.call('GET',KEYS[1]); if v == ARGV[1] or (not v and ARGV[1]=='null') then redis.call('SET',KEYS[1],ARGV[2]); return 1 end; return 0",1,k,JSON.stringify(expected),JSON.stringify(v)); }
  async release(k,expected) { return !!await this.command('EVAL',"if redis.call('GET',KEYS[1])==ARGV[1] then return redis.call('DEL',KEYS[1]) end; return 0",1,k,JSON.stringify(expected)); }
  async add(index,id,score=Date.now()) { await this.command('ZADD',index,score,id); }
  async remove(index,id) { await this.command('ZREM',index,id); }
  list(index,limit=100,reverse=false) { return this.command(reverse?'ZREVRANGE':'ZRANGE',index,0,limit-1); }
  async consume(key,limit,ttl=172800000) { return !!await this.command('EVAL',"local n=tonumber(redis.call('GET',KEYS[1]) or '0'); if n>=tonumber(ARGV[1]) then return 0 end; redis.call('INCR',KEYS[1]); if n==0 then redis.call('PEXPIRE',KEYS[1],ARGV[2]) end; return 1",1,key,limit,ttl); }
}

let sharedStore;
export function getStore() {
  if (sharedStore) return sharedStore;
  const e = process.env;
  if (e.UPSTASH_REDIS_REST_URL && e.UPSTASH_REDIS_REST_TOKEN) return sharedStore = new RedisStore(e.UPSTASH_REDIS_REST_URL,e.UPSTASH_REDIS_REST_TOKEN);
  if (e.LOCAL_DEV === 'true' && !e.NETLIFY) return sharedStore = new FileStore(path.resolve(e.DATA_FILE || '.local/data.jsonl'));
  throw Error('请配置共享存储后启用提交；本机预览请运行 npm run demo 或 npm run start。');
}
export function storageReady() { return !!((process.env.UPSTASH_REDIS_REST_URL && process.env.UPSTASH_REDIS_REST_TOKEN) || (process.env.LOCAL_DEV === 'true' && !process.env.NETLIFY)); }
