import { digest, stable, identifier, HttpError } from '../platform/profile.js';
import { callModelWithUsage, object, string, array } from '../resume-api.js';
import { routeConsultation, loadConsultationSkills, consultationStudentContext, consultationInstructions } from './consultation-skills.mjs';

const schema = object({ answer: string, kind: string, citations: array(object({ source_id: string, quote: string })) });
const progressEvent = (step, label, detail = '') => ({ step, label, detail, at: new Date().toISOString() });
export function createMentorChat({ store, authorize, briefsFor, careers, model = callModelWithUsage }) {
  const active = new Map(), key = id => 'mentor-chat:' + id;
  const reserve = id => active.set(id, (active.get(id) || 0) + 1);
  const release = id => { const count = (active.get(id) || 0) - 1; if (count > 0) active.set(id, count); else active.delete(id); };
  async function update(id, change) {
    for (let i = 0; i < 10; i++) {
      const previous = await store.get(key(id)), next = structuredClone(previous);
      change(next);
      if (await store.cas(key(id), previous, next)) return next;
    }
    throw new HttpError(409, '对话保存冲突，请重新读取。');
  }
  async function snapshot(id) {
    let record = await store.get(key(id));
    if (!record) return { messages: [], total_tokens: 0, billing_enabled: false };
    if (record.messages.some(m => m.status === 'running' && !active.has(id + ':' + m.request_id))) {
      record = await update(id, next => { for (const message of next.messages) if (message.status === 'running' && !active.has(id + ':' + message.request_id)) {
        message.status = 'failed'; message.error = '上次回答已中断，未自动重试；供应商是否计费需以账单为准。';
        (message.progress ||= []).push(progressEvent('failed', '回答已中断', message.error));
      } });
    }
    return { messages: record.messages.map(({ fingerprint, ...m }) => m), total_tokens: record.messages.reduce((n, m) => n + (m.usage?.token_usage?.total_tokens || 0), 0), billing_enabled: false };
  }
  async function answer(id, requestId, context, references, skills, careerRequest) {
    let usage;
    try {
      if (careerRequest) {
        await update(id, next => { next.messages.find(m => m.request_id === requestId).progress.push(progressEvent('jobs', '正在读取企业招聘资料', '核对相关岗位职责、要求及公开薪资情况。')); });
        const jobs = await careers.get(id, careerRequest.token, careerRequest.candidateId, careerRequest.directionId);
        context.career_context = jobs;
        const extraSources = jobs.jobs.map(job => ({ id: 'job:' + job.id, title: job.company + ' · ' + job.title, url: job.url, checked_at: job.checked_at }));
        for (const job of jobs.jobs) for (const quote of job.requirements.split(/\r?\n/).map(line => line.trim()).filter(Boolean)) references.push({ source_id: 'job:' + job.id, quote });
        await update(id, next => { const message = next.messages.find(m => m.request_id === requestId); message.extra_sources = extraSources; message.source_ids.push(...extraSources.map(s => s.id)); message.progress.push(progressEvent('jobs_ready', '招聘资料已整理', `${jobs.jobs.length} 份岗位详情；未公开薪资保留未知。${jobs.warnings.join('')}`)); });
      }
      await update(id, next => { next.messages.find(m => m.request_id === requestId).progress.push(progressEvent('generating', '正在组织回答', '结合已确认画像、报告资料与本次咨询主题。')); });
      const output = await model(consultationInstructions(skills), [{ type: 'input_text', text: JSON.stringify(context) }], schema);
      usage = output.model_usage;
      await update(id, next => { next.messages.find(m => m.request_id === requestId).progress.push(progressEvent('checking', '正在核对回答引用', '检查引用是否来自本次报告，以及摘录是否一致。')); });
      const reply = output.result;
      if (typeof reply.answer !== 'string' || !reply.answer.trim() || reply.answer.length > 5000 || !['mentor_facts', 'career_facts', 'general_guidance'].includes(reply.kind) || !Array.isArray(reply.citations)
        || (reply.kind === 'mentor_facts' && !reply.citations.length)
        || (reply.kind === 'career_facts' && !reply.citations.some(ref => ref.source_id?.startsWith('job:')))
        || reply.citations.some(ref => !references.some(r => r.source_id === ref.source_id && (r.quote === ref.quote || (r.source_id.startsWith('job:') && typeof ref.quote === 'string' && ref.quote.trim().length >= 12 && r.quote.includes(ref.quote)))))) throw Error('回答引用未通过核对，本次暂不展示；可换一个更具体的问题。');
      await update(id, next => { const message = next.messages.find(m => m.request_id === requestId); message.progress.push(progressEvent('complete', '回答已就绪', '引用来源与摘录已核对；仍需结合实际情况判断。')); Object.assign(message, { status: 'complete', answer: reply.answer, kind: reply.kind, citations: reply.citations, usage, completed_at: new Date().toISOString() }); });
    } catch (error) {
      await update(id, next => { const message = next.messages.find(m => m.request_id === requestId); message.progress.push(progressEvent('failed', '本次未能完成', error.message)); Object.assign(message, { status: 'failed', error: error.message, ...(usage ? { usage } : {}) }); });
    } finally { release(id + ':' + requestId); }
  }
  return {
    async get(id, token) { await authorize(id, token); return snapshot(id); },
    async start(id, token, body) {
      const run = await authorize(id, token);
      if (run.status !== 'complete') throw new HttpError(409, '报告完成后即可咨询。');
      if (Object.keys(body).some(k => !['id', 'request_id', 'candidate_id', 'text', 'consultation_goal', 'direction_id'].includes(k))) throw new HttpError(400, '对话请求包含不支持字段。');
      identifier(body.request_id);
      if (typeof body.text !== 'string' || !body.text.trim() || body.text.length > 2000) throw new HttpError(400, '请输入 1–2000 字的问题。');
      if (typeof body.candidate_id !== 'string' || (body.candidate_id && !run.report.candidates.some(c => c.id === body.candidate_id))) throw new HttpError(400, '请选择本报告中的导师。');
      const goal = body.consultation_goal ?? 'auto';
      routeConsultation(body.text, goal);
      const fingerprint = digest(stable({ candidate_id: body.candidate_id, text: body.text.trim(), consultation_goal: goal, ...(body.direction_id !== undefined ? { direction_id: body.direction_id } : {}) }));
      await store.create(key(id), { messages: [] });
      await snapshot(id);
      const briefs = await briefsFor(run.report);
      if (body.direction_id !== undefined && (typeof body.direction_id !== 'string' || goal !== 'career' || !careers || !briefs[body.candidate_id]?.directions.some(d => d.id === body.direction_id))) throw new HttpError(400, '招聘咨询需要选择本报告的导师、方向和就业主题。');
      const candidates = run.report.candidates.filter(c => !body.candidate_id || c.id === body.candidate_id).map(c => ({ id: c.id, name: c.name, school: c.school, brief: briefs[c.id], claims: c.claims }));
      const references = candidates.flatMap(c => [
        ...(c.brief?.directions || []).map(d => d.evidence), ...(c.brief?.facts || []).map(f => f.evidence), ...(c.brief?.strengths || []).map(s => s.evidence),
        ...c.claims.flatMap(claim => claim.mentor_evidence)
      ]);
      for (let i = 0; i < 10; i++) {
        const previous = await store.get(key(id)), duplicate = previous.messages.find(m => m.request_id === body.request_id);
        if (duplicate) {
          const legacyMatch = goal === 'auto' && duplicate.consultation_goal === undefined && duplicate.fingerprint === digest(stable({ candidate_id: body.candidate_id, text: body.text.trim() }));
          if (duplicate.fingerprint !== fingerprint && !legacyMatch) throw new HttpError(409, '此请求编号已用于其他问题。');
          return { request_id: body.request_id, duplicate: true };
        }
        if (previous.messages.some(m => m.status === 'running')) throw new HttpError(409, '请等当前回答完成后再提问。');
        const previousSkills = previous.messages.filter(m => m.status === 'complete' && m.candidate_id === body.candidate_id).at(-1)?.skills?.map(s => s.id) || [];
        const routing = routeConsultation(body.text, goal, previousSkills);
        const skills = await loadConsultationSkills(routing);
        const next = structuredClone(previous);
        const sourceIds = [...new Set(references.filter(Boolean).map(ref => ref.source_id))];
        const progress = [
          progressEvent('profile', '已载入确认画像', `研究目标：${run.report.profile.target}`),
          progressEvent('sources', '已整理报告资料', `${candidates.length} 位导师 · ${sourceIds.length} 份来源资料。${body.direction_id ? '导师介绍复用报告证据，招聘资料将在回答前读取。' : '本次复用报告证据，未发起新的联网检索。'}`),
          progressEvent('guidance', '已确定咨询主题', skills.map(s => s.label).join('、') || '结合当前问题提供建议')
        ];
        next.messages.push({ request_id: body.request_id, fingerprint, candidate_id: body.candidate_id, consultation_goal: goal, skill_routing: routing.reason, skills: skills.map(({ instructions, ...meta }) => meta), text: body.text.trim(), status: 'running', progress, source_ids: sourceIds, created_at: new Date().toISOString(), profile_hash: run.report.profile_hash, report_version: run.report.version });
        reserve(id + ':' + body.request_id);
        if (!await store.cas(key(id), previous, next)) { release(id + ':' + body.request_id); continue; }
        const context = { target: run.report.profile.target, student_context: consultationStudentContext(run.report.profile), personal_feedback: (run.candidate_feedback || []).filter(f => !body.candidate_id || f.candidate_id === body.candidate_id).map(({ candidate_id, rating, reasons, comment }) => ({ candidate_id, rating, reasons, comment })), candidates, references, history: previous.messages.filter(m => m.status === 'complete').slice(-6).map(m => ({ candidate_id: m.candidate_id, question: m.text, answer: m.answer })), question: body.text.trim() };
        void answer(id, body.request_id, context, references, skills, body.direction_id ? { token, candidateId: body.candidate_id, directionId: body.direction_id } : null).catch(() => { release(id + ':' + body.request_id); console.error('咨询回答存储失败。'); });
        return { request_id: body.request_id, duplicate: false };
      }
      throw new HttpError(409, '对话正忙，请稍后重试。');
    }
  };
}
