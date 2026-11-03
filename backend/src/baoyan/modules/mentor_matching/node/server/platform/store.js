import { readFile, mkdir, appendFile } from 'node:fs/promises';
import path from 'node:path';

// All state changes use compare-and-set; production Functions must use shared storage.
export class FileStore {
  constructor(file = null) { this.file = file; this.data = { values: {}, indexes: {} }; this.tail = Promise.resolve(); this.loaded = false; }
  async transaction(fn,write=true) {
    const operation = this.tail.then(async () => {
      if (!this.loaded) {
        if (this.file) { try {
          const text=await readFile(this.file,'utf8');
          try {this.data=JSON.parse(text);}catch{
            // Each journal line is a committed snapshot; an interrupted final append is ignored.
            let restored=false;for(const line of text.trim().split('\n').reverse()){try{const d=JSON.parse(line);if(d.values&&d.indexes){this.data=d;restored=true;break;}}catch{}}
            if(!restored)throw Error('本机数据日志损坏，请保留原文件并恢复备份。');
          }
        } catch (e) { if (e.code !== 'ENOENT') throw e; } }
        this.loaded = true;
      }
      const result = fn(this.data);
      if (this.file && write) {
        await mkdir(path.dirname(this.file), { recursive: true });
        // Append avoids Windows file-replacement locks. FileStore is single-process demo storage.
        await appendFile(this.file, '\n'+JSON.stringify(this.data)+'\n', { mode: 0o600 });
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
