import http from 'node:http';
import path from 'node:path';
import { mkdir } from 'node:fs/promises';
import { createHash, timingSafeEqual } from 'node:crypto';
import { SqliteSaver } from '@langchain/langgraph-checkpoint-sqlite';
import { createDemoService, goals, steps } from './server/agents/demo-workflow.mjs';
import { FileStore } from './server/platform/store.js';
import { acquireProfile } from './server/agents/data-acquisition.mjs';
import { adaptAcquisition, previewHandoff } from './server/agents/profile-handoff.mjs';

const directory = path.resolve(process.env.MENTOR_DATA_DIR || '.local/mentor');
if (!process.env.ACCOUNT_SECRET) throw Error('Mentor runtime requires ACCOUNT_SECRET.');
process.env.LOCAL_DEV = 'true';
process.env.DATA_FILE = path.join(directory, 'usage.jsonl');
await mkdir(directory, { recursive: true, mode: 0o700 });
const secret = createHash('sha256').update(process.env.ACCOUNT_SECRET + ':mentor').digest('hex');
const api = await createDemoService({store: new FileStore(path.join(directory, 'runs.jsonl')),
  checkpointer: SqliteSaver.fromConnString(path.join(directory, 'checkpoints.sqlite3')), durable: true});

function handoff(body) {
  const result = acquireProfile(body.profile, {submission_id: body.submission_id, profile_revision: body.profile_revision, at: body.profile_created_at});
  return adaptAcquisition(result);
}
const server = http.createServer(async (request, response) => {
  const send = (status, body) => {response.writeHead(status, {'Content-Type':'application/json; charset=utf-8','Cache-Control':'no-store'});response.end(JSON.stringify(body));};
  try {
    if (request.url === '/health') return send(200, {status:'ok'});
    const supplied = String(request.headers['x-mentor-internal'] || '');
    if (supplied.length !== secret.length || !timingSafeEqual(Buffer.from(supplied), Buffer.from(secret))) return send(403,{error:'Internal authentication required.'});
    if (request.method !== 'POST') return send(405,{error:'Method not allowed.'});
    let size=0;const chunks=[];
    for await (const chunk of request) {size+=chunk.length;if(size>650000)return send(413,{error:'Request too large.'});chunks.push(chunk);}
    const body=JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}');
    const action=request.url.slice(1);
    if(action==='config')return send(200,{goals,steps,live_available:!!process.env.DEEPSEEK_API_KEY && process.env.AI_ENABLED!=='false',profile_import:true,brand:'研路ai',public_domain:'yanluai.cn'});
    if(action==='profile')return send(200,previewHandoff(handoff(body)));
    if(action==='start')return send(200,await api.startImported(handoff(body),{request_id:body.request_id,mode:body.mode || 'live',refresh:body.refresh!==false,confirmed:true},body.owner_token));
    if(action==='run')return send(200,await api.get(body.id,body.token));
    if(action==='chat-history')return send(200,await api.chatHistory(body.id,body.token));
    if(action==='careers')return send(200,await api.careerOpportunities(body.id,body.token,body.candidate_id,body.direction_id));
    if(action==='chat')return send(200,await api.chat(body.id,body.token,body.payload));
    if(action==='retry')return send(200,await api.retry(body.id,body.token));
    if(action==='resume')return send(200,await api.resume(body.id,body.token,body.payload.goal));
    if(action==='feedback')return send(200,await api.feedback(body.id,body.token,body.payload.text));
    if(action==='candidate-feedback')return send(200,await api.candidateFeedback(body.id,body.token,body.payload));
    return send(404,{error:'Unknown action.'});
  } catch(error) { return send(Number.isInteger(error.status)?error.status:503,{error:error.message || 'Mentor runtime unavailable.'}); }
});
server.listen(18787,'127.0.0.1',()=>console.log('Mentor internal runtime listening on 127.0.0.1:18787'));
