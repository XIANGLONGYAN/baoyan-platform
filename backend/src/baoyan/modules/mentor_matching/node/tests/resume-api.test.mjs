import test from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
const directory = await mkdtemp(path.join(os.tmpdir(), 'mentor-model-test-'));
process.env.LOCAL_DEV = 'true';
process.env.DATA_FILE = path.join(directory, 'usage.jsonl');
const { callModel, object, string } = await import('../server/resume-api.js');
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
