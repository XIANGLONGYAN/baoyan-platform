import { mkdir } from 'node:fs/promises';
import path from 'node:path';
import { SqliteSaver } from '@langchain/langgraph-checkpoint-sqlite';
import { createDemoService, goals, steps } from '../agents/demo-workflow.mjs';
import { FileStore, getStore } from '../platform/store.js';
import { readInput } from '../resume-api.js';
import { authorizedRecord } from '../platform/service.js';
import { acquireProfile } from '../agents/data-acquisition.mjs';
import { adaptAcquisition, previewHandoff } from '../agents/profile-handoff.mjs';
import { HttpError, digest, stable } from '../platform/profile.js';

export function createWorkflowRoute({ storeFactory = getStore, workflowService } = {}) {
  let service = workflowService ? Promise.resolve(workflowService) : null;
  async function getService() {
    if (!service) service = (async () => {
      const checkpointFile = process.env.WORKFLOW_CHECKPOINT_FILE || '.local/recommendation-checkpoints.sqlite';
      await mkdir(path.dirname(checkpointFile), { recursive: true });
      return createDemoService({ store: new FileStore(process.env.WORKFLOW_DEMO_FILE || '.local/workflow-demo.jsonl'), checkpointer: SqliteSaver.fromConnString(checkpointFile), durable: true });
    })().catch(error => { service = null; throw error; });
    return service;
  }
  async function handoff(id, revision, token, write) {
    if (!Number.isInteger(revision) || revision < 1) throw new HttpError(400, '请指定正整数画像版本。');
    const record = await authorizedRecord(storeFactory(), id, token, write);
    const entry = record.entries.find(e => e.revision === revision);
    if (!entry) throw new HttpError(404, '画像版本不存在。');
    if (!entry.consent?.profile_confirmed || !entry.consent?.data_processing) throw new HttpError(409, '此画像缺少确认或处理授权。');
    const result = acquireProfile(entry.profile, { submission_id: record.id, profile_revision: entry.revision, at: entry.created_at });
    // Revalidation may normalize legacy metadata; provenance must hash the exact saved snapshot.
    result.data.profile = structuredClone(entry.profile);
    result.integrity.profile_hash = digest(stable(entry.profile));
    return adaptAcquisition(result);
  }
  return async function route(request) {
    const respond = (data, status = 200) => Response.json(data, { status, headers: { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff' } });
    try {
      const url = new URL(request.url), action = url.pathname.split('/').at(-1);
      const token = request.headers.get('authorization')?.replace(/^Bearer /, '');
      if (request.method === 'GET' && action === 'config') return respond({ goals, steps, live_available: !!process.env.DEEPSEEK_API_KEY && process.env.DEMO_MODE !== 'true' && process.env.AI_ENABLED !== 'false', profile_import: true, brand: '研路ai', public_domain: 'yanluai.cn' });
      if (request.method === 'GET' && action === 'profile') return respond(previewHandoff(await handoff(url.searchParams.get('submission_id'), Number(url.searchParams.get('profile_revision')), token, false)));
      const api = await getService();
      if (request.method === 'GET' && action === 'run') return respond(await api.get(url.searchParams.get('id'), token));
      if (request.method === 'GET' && action === 'chat') return respond(await api.chatHistory(url.searchParams.get('id'), token));
      if (request.method === 'GET' && action === 'careers') return respond(await api.careerOpportunities(url.searchParams.get('id'), token, url.searchParams.get('candidate_id'), url.searchParams.get('direction_id')));
      if (request.method !== 'POST') return respond({ error: '接口不存在。' }, 404);
      const body = await readInput(request, 12000);
      if (!body || typeof body !== 'object' || Array.isArray(body)) throw new HttpError(400, '请求必须为 JSON 对象。');
      if (action === 'start-from-profile') {
        if (Object.keys(body).some(k => !['submission_id', 'profile_revision', 'request_id', 'mode', 'refresh', 'confirmed'].includes(k))) throw new HttpError(400, '导入接口不接受客户端改写的画像字段。');
        const profile = await handoff(body.submission_id, body.profile_revision, token, true);
        return respond(await api.startImported(profile, body, token));
      }
      if (action === 'start') return respond(await api.start(body));
      if (action === 'resume') return respond(await api.resume(body.id, token, body.goal));
      if (action === 'retry') return respond(await api.retry(body.id, token));
      if (action === 'feedback') return respond(await api.feedback(body.id, token, body.text));
      if (action === 'candidate-feedback') return respond(await api.candidateFeedback(body.id, token, body));
      if (action === 'chat') return respond(await api.chat(body.id, token, body));
      return respond({ error: '接口不存在。' }, 404);
    } catch (error) { return respond({ error: error.message }, error instanceof HttpError ? error.status : 400); }
  };
}
export const workflowDemoRoute = createWorkflowRoute();
