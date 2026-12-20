import test from 'node:test';
import assert from 'node:assert/strict';
import { appendFile, mkdtemp, open, readFile, rm, stat, writeFile } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
const directory = await mkdtemp(path.join(os.tmpdir(), 'mentor-model-test-'));
process.env.LOCAL_DEV = 'true';
process.env.DATA_FILE = path.join(directory, 'usage.jsonl');
const { callModel, object, string } = await import('../server/resume-api.js');
const { FileStore } = await import('../server/platform/store.js');
const schema = object({ answer: string });
const originalFetch = globalThis.fetch;
function response(value) { return Response.json({ choices: [{ finish_reason: 'stop', message: { content: JSON.stringify(value) } }], usage: {total_tokens: 5} }); }
try {
    await test('repairs one malformed output while retaining strict schema', async () => {
        let calls = 0;
        globalThis.fetch = async () => response(++calls === 1 ? {answer: 'x', extra: true} : {answer: 'valid'});
        assert.deepEqual(await callModel('JSON', [{type:'input_text',text:'synthetic'}], schema, {key:'synthetic-key'}), {answer:'valid'});
        assert.equal(calls, 2);
    });
    await test('stops after one unsuccessful schema repair', async () => {
        let calls = 0;
        globalThis.fetch = async () => { calls++; return response({answer:null}); };
        await assert.rejects(callModel('JSON', [{type:'input_text',text:'synthetic'}], schema, {key:'synthetic-key'}), /expected string/);
        assert.equal(calls, 2);
    });
    await test('does not retry an authentication failure', async () => {
        let calls = 0;
        globalThis.fetch = async () => { calls++; return Response.json({error:{code:'invalid_api_key'}}, {status:401}); };
        await assert.rejects(callModel('JSON', [{type:'input_text',text:'synthetic'}], schema, {key:'synthetic-key'}), /API Key/);
        assert.equal(calls, 1);
    });
} finally { globalThis.fetch = originalFetch; await rm(directory, {recursive:true,force:true}); }
const storeDirectory = await mkdtemp(path.join(os.tmpdir(), 'mentor-store-test-'));
const journal = path.join(storeDirectory, 'runs.jsonl');
const lines = async file => (await readFile(file, 'utf8')).split('\n').filter(Boolean);
try {
    await test('compacts an existing snapshot journal on load and keeps the newest snapshot', async () => {
        const snapshots = [];
        for (let i = 0; i < 30; i++) snapshots.push(JSON.stringify({ values: { ['workflow-demo:' + i]: { value: { step: i, note: 'x'.repeat(4096) } } }, indexes: {} }));
        await writeFile(journal, '\n' + snapshots.join('\n') + '\n');
        const before = (await stat(journal)).size;
        const store = new FileStore(journal);
        assert.deepEqual(await store.get('workflow-demo:29'), { step: 29, note: 'x'.repeat(4096) });
        const after = (await stat(journal)).size;
        assert.ok(after * 10 < before, `journal should be compacted: ${before} -> ${after}`);
        assert.equal((await lines(journal)).length, 1);
        assert.deepEqual(await new FileStore(journal).get('workflow-demo:29'), { step: 29, note: 'x'.repeat(4096) });
    });
    await test('recovers the newest complete snapshot across read chunks after a torn append', async () => {
        await rm(journal, { force: true });
        const large = 'y'.repeat(300_000);
        const store = new FileStore(journal);
        await store.set('old', { keep: true });
        await store.set('large', { text: large });
        await appendFile(journal, '{"values":{"torn":');
        const restored = new FileStore(journal);
        assert.deepEqual(await restored.get('old'), { keep: true });
        assert.deepEqual(await restored.get('large'), { text: large });
    });
    await test('bounds journal growth while preserving committed writes', async () => {
        await rm(journal, { force: true });
        const store = new FileStore(journal, { compactBytes: 2048 });
        for (let i = 0; i < 40; i++) await store.set('counter:' + i, { i });
        const size = (await stat(journal)).size;
        assert.ok(size <= 2048, `journal should stay bounded, got ${size}`);
        assert.equal((await lines(journal)).length, 1);
        const reloaded = new FileStore(journal, { compactBytes: 2048 });
        assert.deepEqual(await reloaded.get('counter:39'), { i: 39 });
        assert.deepEqual(await reloaded.get('counter:0'), { i: 0 });
    });
    await test('loads a legacy single-document journal and rejects corrupt journals', async () => {
        await writeFile(journal, JSON.stringify({ values: { legacy: { value: 'kept' } }, indexes: {} }, null, 2));
        assert.equal(await new FileStore(journal).get('legacy'), 'kept');
        await writeFile(journal, '{"values":{"k":{"value":\n{"values":{},"indexes":{}}\n}},"indexes":{}}\n');
        const nested = new FileStore(journal);
        assert.deepEqual(await nested.get('k'), { values: {}, indexes: {} });
        assert.deepEqual(await new FileStore(journal).get('k'), { values: {}, indexes: {} });
        await writeFile(journal, 'not-json\n{"values":\n');
        await assert.rejects(new FileStore(journal).get('legacy'), /本机数据日志损坏/);
    });
    await test('loads a large pretty-printed legacy document', async () => {
        const large = 'x'.repeat(5 * 1024 * 1024);
        await writeFile(journal, JSON.stringify({ values: { legacy: { value: large } }, indexes: {} }, null, 2));
        assert.equal((await new FileStore(journal).get('legacy')).length, large.length);
    });
    await test('keeps a legacy document whose first line spans read chunks', async () => {
        const B = 256 * 1024;
        const text = '{"values":{"k":{"value":'.padEnd(B, ' ')
            + '\n' + '{"values":{},"indexes":{}}'.padEnd(B - 2, ' ') + '\n'
            + '}},"indexes":{}}';
        await writeFile(journal, text);
        assert.deepEqual(await new FileStore(journal).get('k'), { values: {}, indexes: {} });
        assert.deepEqual(await new FileStore(journal).get('k'), { values: {}, indexes: {} });
    });
    await test('refuses oversized legacy documents without rewriting them', async () => {
        const text = JSON.stringify({ values: { legacy: { value: 'kept' } }, indexes: {} }, null, 2);
        await writeFile(journal, text);
        await assert.rejects(new FileStore(journal, { documentBytes: 16 }).get('legacy'), /超过可解析上限/);
        assert.equal(await readFile(journal, 'utf8'), text);
        assert.equal(await new FileStore(journal, { documentBytes: text.length }).get('legacy'), 'kept');
    });
    await test('stops loading when a document read fails without rewriting the file', async () => {
        const text = '{\n"values": {\n"k": {"value":\n{"values":{},"indexes":{}}\n},\n"large": {"value":"'
            + 'x'.repeat(300 * 1024) + '"}\n},\n"indexes": {}\n}\n';
        await writeFile(journal, text);
        const size = (await stat(journal)).size;
        const openFailing = async (file, flags) => {
            const handle = await open(file, flags);
            return {
                close: () => handle.close(),
                read: (buffer, offset, length, position) => {
                    if (position === 0 && length === size) return Promise.reject(Object.assign(Error('EMFILE: too many open files'), { code: 'EMFILE' }));
                    return handle.read(buffer, offset, length, position);
                },
            };
        };
        await assert.rejects(new FileStore(journal, { openFile: openFailing }).get('k'), /EMFILE/);
        assert.equal(await readFile(journal, 'utf8'), text);
    });
    await test('loads a journal through short reads without losing newer snapshots', async () => {
        await rm(journal, { force: true });
        const initial = new FileStore(journal);
        await initial.set('old', { n: 1 });
        await initial.set('latest', { n: 2 });
        const openShort = async (file, flags) => {
            const handle = await open(file, flags);
            return {
                stat: () => handle.stat(),
                close: () => handle.close(),
                read: (buffer, offset, length, position) => handle.read(buffer, offset, Math.min(length, 3), position),
            };
        };
        const store = new FileStore(journal, { openFile: openShort });
        assert.deepEqual(await store.get('latest'), { n: 2 });
        assert.deepEqual(await store.get('old'), { n: 1 });
    });
    await test('reloads a snapshot larger than 64 MiB', async () => {
        await rm(journal, { force: true });
        const large = 'x'.repeat(64 * 1024 * 1024 + 1024);
        const store = new FileStore(journal);
        await store.set('large', { text: large });
        const reloaded = new FileStore(journal);
        assert.equal((await reloaded.get('large')).text.length, large.length);
    });
    await test('persists create, cas, indexes and expiry across reload', async () => {
        await rm(journal, { force: true });
        const store = new FileStore(journal);
        assert.equal(await store.create('ttl', { v: 1 }, 40), true);
        assert.equal(await store.create('key', { v: 1 }), true);
        assert.equal(await store.create('key', { v: 2 }), false);
        assert.equal(await store.cas('key', { v: 1 }, { v: 2 }), true);
        await store.add('runs', 'a', 5); await store.add('runs', 'b', 9);
        const reloaded = new FileStore(journal);
        assert.deepEqual(await reloaded.get('key'), { v: 2 });
        assert.deepEqual(await reloaded.list('runs', 10, true), ['b', 'a']);
        await new Promise(resolve => setTimeout(resolve, 60));
        assert.equal(await reloaded.get('ttl'), null);
        assert.deepEqual(await reloaded.get('key'), { v: 2 });
    });
} finally { await rm(storeDirectory, {recursive:true,force:true}); }
