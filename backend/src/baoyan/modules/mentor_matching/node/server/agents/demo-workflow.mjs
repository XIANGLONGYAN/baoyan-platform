import { readFile } from 'node:fs/promises';
import { randomUUID, randomBytes, createHmac } from 'node:crypto';
import { Annotation, StateGraph, START, END, MemorySaver, interrupt, Command } from '@langchain/langgraph';
import { EvidenceLibrary } from '../research/evidence-library.mjs';
import { FileStore } from '../platform/store.js';
import { digest, stable, HttpError, identifier } from '../platform/profile.js';
import { readOfficialPage } from '../platform/search.js';
import { assessWithModel, reviewWithModel } from './demo-model.mjs';
import { verifyProfileReferences } from './recommendation-contract.mjs';
import { importedTerms } from './profile-handoff.mjs';
import { buildMentorBrief } from './mentor-brief.mjs';
import { createMentorChat } from './mentor-chat.mjs';
import { createCareerService } from './career-opportunities.mjs';
import { supplementResearch } from './research-resources.mjs';

export const goals = {
  learning: { label: '开放环境下的机器学习', terms: ['开放环境机器学习', '机器学习', 'artificial intelligence'], question: '模型如何适应变化的环境？' },
  optimization: { label: '黑盒优化与自动算法配置', terms: ['黑盒优化', 'Bayesian optimization', '机器学习'], question: '如何在有限尝试中找到更好的配置？' },
  biomedical: { label: '生物医学与药物递送', terms: ['药物递送', '生物医学'], question: '如何设计更有效的药物递送系统？' },
  unsure: { label: '还不确定，先帮我澄清', terms: [], question: '先确认未来目标，再查导师。' }
};
export const steps = [
  ['profile', '确认研究目标'], ['plan', '拆解检索计划'], ['retrieve', '召回研究证据'],
  ['identity', '核对导师身份'], ['assess', '分析契合与准备'], ['validate', '检查两端引用'], ['report', '形成比较报告']
];

export async function createDemoLibrary() {
  const fixture = JSON.parse(await readFile(new URL('../../research-seeds/demo-evidence.json', import.meta.url), 'utf8'));
  const library = new EvidenceLibrary(new FileStore());
  for (const source of fixture.sources) await library.saveSource(source);
  for (const mentor of fixture.mentors) await library.saveMentor(mentor);
  return { library, fixture };
}

export function checkDemoCandidate(candidate, profile, sources) {
  const has = ref => sources.some(s => candidate.sources.some(own => own.id === s.id) && s.id === ref.source_id && s.text.includes(ref.quote));
  const identity = Object.values(candidate.identity_evidence).every(has);
  const claims = candidate.claims.map(claim => ({ ...claim, validation: {
    excerpt_presence: claim.mentor_evidence.length > 0 && claim.mentor_evidence.every(ref => ref.quote.length >= 6 && has(ref))
      && claim.student_evidence.length > 0 && claim.student_evidence.every(ref => profile.source
        ? verifyProfileReferences([ref], profile.confirmed_profile, claim.dimension === '能力准备' ? 'preparation' : 'goal_match').length === 1
        : ref.path === (claim.dimension === '能力准备' ? 'experience' : 'target') && typeof profile[ref.path] === 'string' && profile[ref.path].includes(ref.quote) && ref.quote.length > 0)
      ? 'passed' : 'insufficient', semantic_support: 'not_checked'
  } }));
  return { ...candidate, claims, identity_valid: identity };
}

function assessHit(hit, profile) {
  const mentor = hit.mentor, isQian = mentor.name === '钱超', optimizing = profile.goal === 'optimization';
  const direct = optimizing ? isQian : !isQian;
  const evidence = mentor.research.map(({ source_id, quote }) => ({ source_id, quote }));
  const target = profile.source ? profile.target_evidence.slice(0, 3) : [{ path: 'target', quote: profile.target }];
  const theme = isQian ? '黑盒优化、演化学习与算法配置' : '机器学习、开放环境学习与逻辑推理';
  const candidate = {
    id: mentor.id, name: mentor.name, school: mentor.school, url: mentor.profile_url, version: mentor.version,
    theme, fit: direct ? '目标有直接对应' : '宽泛相关，需进一步确认', fit_type: direct ? 'direct' : 'adjacent',
    identity_evidence: mentor.identity_evidence, identity_review: mentor.identity_review,
    claims: [
      { dimension: '研究问题', level: direct ? '目标有直接对应' : '仅有宽泛关联',
        text: direct
          ? (isQian ? '官网列出黑盒优化及动态算法配置，与本次确认的研究目标有直接主题对应。' : '官网列出开放环境机器学习，与本次确认的研究目标有直接主题对应。')
          : (isQian ? '官网包含人工智能与演化学习，但现有摘录未明确列出开放环境学习，需要进一步核对具体课题。' : '官网包含机器学习，但现有摘录未明确列出黑盒优化或算法配置，只能保留为拓展线索。'),
        mentor_evidence: evidence, student_evidence: target },
      { dimension: '研究方法', level: '需要进一步了解',
        text: isQian ? '可进一步阅读贝叶斯优化、离线优化与算法配置方向，再判断是否符合自己想学习的方法。' : '可进一步阅读机器学习与逻辑推理结合的工作，再判断是否符合自己想学习的方法。',
        mentor_evidence: [evidence[1]], student_evidence: target },
      { dimension: '能力准备', level: profile.experience ? '具体掌握程度待核对' : '学生经历信息不足',
        text: profile.experience
          ? '已保留你的经历自报。当前样例规则不从自由文本推断能力水平，需要结合具体贡献、实验过程与结果进一步核对。'
          : '你尚未提供具体经历，不能据此判断能力不足。补充做过的任务与个人贡献后再分析迁移路径。',
        mentor_evidence: [evidence[0]], student_evidence: profile.source ? profile.preparation_evidence.filter(r => r.path.startsWith('student_profile.experience.')).slice(0, 3) : profile.experience ? [{ path: 'experience', quote: profile.experience }] : [] }
    ],
    next_steps: isQian
      ? ['选择一篇黑盒优化方向论文，梳理优化对象、评价指标和实验预算。', '若希望动手了解，可比较随机搜索与一种贝叶斯优化方法；这是准备建议，并非导师要求。']
      : ['选择一篇开放环境学习方向论文，梳理训练与测试环境的变化。', '若希望动手了解，可记录模型面对分布变化时的表现；这是准备建议，并非导师要求。'],
    unknowns: ['当前课题与样例快照之间的变化尚未复核。', '研究方法的实际掌握程度尚未核对。'],
    sources: hit.sources.map(({ text, ...source }) => source)
  };
  if (profile.source) {
    candidate.fit = '已召回，契合待分析'; candidate.fit_type = 'adjacent';
    for (const claim of candidate.claims) { claim.level = '待分析'; claim.text = '已关联问卷确认字段和导师官网原文。规则模式仅验证数据衔接，不对导入画像形成个性化契合判断。'; }
  }
  return candidate;
}

const State = Annotation.Root({
  profile: Annotation(), terms: Annotation(), hits: Annotation(), candidates: Annotation(),
  supplement_count: Annotation(), report: Annotation(), model_usage: Annotation(), refresh: Annotation()
});

export function createDemoGraph({ library, onStep = async () => {}, checkpointer = new MemorySaver(), model, readPage = readOfficialPage }) {
  const trace = (id, summary, detail = {}) => onStep(id, summary, detail);
  const graph = new StateGraph(State)
    .addNode('confirm_profile', async state => {
      let profile = state.profile;
      if (!profile.confirmed) throw Error('请先确认本次画像。');
      if (profile.goal === 'unsure') {
        const goal = interrupt({ question: '哪一个研究问题更接近你下一阶段的兴趣？', options: Object.entries(goals).filter(([id]) => id !== 'unsure').map(([id, g]) => ({ id, label: g.label })) });
        if (!goals[goal] || goal === 'unsure') throw Error('请选择一个明确的研究方向。');
        profile = { ...profile, goal, target: goals[goal].label, revision: profile.revision + 1 };
      }
      await trace('profile', '已确认目标；经历仅作为本人自报。', { target: profile.target, experience: profile.experience || '尚未填写', profile_revision: profile.revision });
      return { profile, supplement_count: 0, model_usage: [] };
    })
    .addNode('plan', async ({ profile }) => {
      const terms = profile.source ? importedTerms(profile) : goals[profile.goal].terms;
      await trace('plan', '生成研究主题检索词，保留直接方向与拓展线索。', { terms, scope: '南京大学两位导师的冻结官网快照；不代表完整学校覆盖' });
      return { terms };
    })
    .addNode('retrieve', async ({ terms, profile }) => {
      const refresh = [];
      if (profile.mode === 'live' && profile.refresh) {
        await trace('refresh', '正在直接读取两位样本导师的官网；不会进行全网搜索。');
        const seeds = JSON.parse(await readFile(new URL('../../research-seeds/official-profiles.json', import.meta.url), 'utf8'));
        for (const item of seeds.mentors) {
          try {
            const page = await readPage(item.profile_url);
            const source = await library.saveSource(page);
            await library.saveMentor({ ...item,
              identity_evidence: { name: { source_id: source.id, quote: item.identity_name_quote }, school: { source_id: source.id, quote: item.identity_school_quote } },
              identity_review: { method: 'assistant_source_review', notes: item.identity_notes + ' 本次刷新仅核对既有身份与研究原文仍存在，未重新进行人工身份审核。', reviewed_at: '2026-10-22T04:45:07.000Z' },
              research: item.research.map(ref => ({ ...ref, source_id: source.id })) });
            refresh.push({ name: item.name, status: 'refreshed', observed_at: page.checked_at, snapshot_created_at: source.checked_at });
          } catch (error) { refresh.push({ name: item.name, status: 'retained_snapshot', reason: error.message }); }
        }
      }
      const hits = await library.recall(terms);
      for (const hit of hits) {
        const updated = refresh.find(r => r.name === hit.mentor.name && r.status === 'refreshed');
        if (updated) hit.sources = hit.sources.map(s => ({ ...s, observed_at: updated.observed_at }));
      }
      await trace('retrieve', `关键词及整理索引词召回 ${hits.length} 位候选。`, { candidates: hits.map(h => ({ name: h.mentor.name, matched_terms: h.matched_terms })), method: 'keyword_and_curated_terms', live_search: false, refresh });
      return { hits, refresh };
    })
    .addNode('supplement', async state => {
      await trace('supplement', '样本库未覆盖该方向，已检查可用快照目录；未进行联网补查。', { available_mentors: 2, supplement_count: state.supplement_count + 1, limit: 1, reason: 'Demo 不调用搜索 API，不生成缺少依据的导师名单。' });
      return { supplement_count: state.supplement_count + 1 };
    })
    .addNode('identity', async ({ hits }) => {
      const verified = [];
      for (const hit of hits) {
        const m = hit.mentor;
        await library.checkReference(m.identity_evidence.name, { url: m.profile_url, contains: m.source_name });
        await library.checkReference(m.identity_evidence.school, { url: m.profile_url, contains: m.source_school });
        verified.push(hit);
      }
      await trace('identity', `${verified.length} 位候选的官网身份引用可定位。`, { names: verified.map(h => h.mentor.name), method: '沿用既有助手官网复核记录＋程序引用检查；并非自动跨库消歧或当前任职复核' });
      return { hits: verified };
    })
    .addNode('assess', async ({ hits, profile }) => {
      let candidates = hits.map(h => assessHit(h, profile)), model_usage = [];
      if (profile.mode === 'live' && hits.length) {
        await trace('model_start', '正在调用 DeepSeek，分析确认目标、经历和导师研究原文。');
        const output = await assessWithModel(hits, profile, model);
        candidates = candidates.map(base => {
          const generated = output.result.candidates.find(c => c.id === base.id);
          return { ...base, ...generated, fit: generated.fit_type === 'direct' ? '目标有直接对应' : '宽泛相关，需进一步确认' };
        });
        model_usage.push(output.model_usage);
      }
      await trace('assess', profile.mode === 'live' ? (hits.length ? '已完成真实模型分析，接下来检查引用与结论。' : '没有研究证据，不调用模型生成候选。') : '样例规则分别连接目标、研究原文和经历自报。', { method: profile.mode === 'live' ? 'deepseek_live' : 'curated_demo_rules.v1', model_requests: model_usage.length, model_usage });
      return { candidates, model_usage };
    })
    .addNode('validate', async ({ candidates, hits, profile, model_usage }) => {
      const sources = hits.flatMap(h => h.sources);
      const checked = candidates.map(c => checkDemoCandidate(c, profile, sources)).filter(c => c.identity_valid);
      const claims = checked.flatMap(c => c.claims);
      for (const claim of claims) if (claim.validation.excerpt_presence !== 'passed') {
        claim.level = '证据不足，待补充';
        claim.text = '缺少可定位的学生经历或导师研究原文，此项暂不形成匹配结论。';
      }
      if (profile.mode === 'live' && checked.length) {
        await trace('review_start', '正在调用模型复核结论与两端依据；不将模型复核视为独立人工验收。');
        const review = await reviewWithModel(checked, model);
        model_usage = [...model_usage, review.model_usage];
        for (const candidate of checked) {
          for (const claim of candidate.claims) {
            const result = review.result.reviews.find(r => r.candidate_id === candidate.id && r.dimension === claim.dimension);
            claim.validation.semantic_support = 'model_' + result.status;
            claim.validation.review_reason = result.reason;
            if (result.status === 'partial' && claim.validation.excerpt_presence === 'passed') {
              claim.level = '部分依据，仍需核实'; claim.text = '现有依据只能支持部分判断：' + result.reason;
            } else if (result.status !== 'supported' || claim.validation.excerpt_presence !== 'passed') {
              claim.level = '证据不足，待核实'; claim.text = '本项解释未通过完整证据检查，暂不形成肯定结论。';
            }
          }
          candidate.next_steps = candidate.next_steps.filter((_, index) => !review.result.unsafe_next_steps.some(r => r.candidate_id === candidate.id && r.index === index));
          if (candidate.claims.find(c => c.dimension === '研究问题').validation.semantic_support !== 'model_supported') { candidate.fit = '契合关系待核实'; candidate.fit_type = 'adjacent'; }
        }
      }
      await trace('validate', `${claims.filter(c => c.validation.excerpt_presence === 'passed').length}/${claims.length} 项两端引用可定位。${profile.mode === 'live' && claims.length ? '已进行模型语义复核，非人工验收。' : '结论含义仍待复核。'}`, { total_claims: claims.length, supported_excerpts: claims.filter(c => c.validation.excerpt_presence === 'passed').length, semantic_support: profile.mode === 'live' && claims.length ? 'model_reviewed' : 'not_checked', model_usage });
      return { candidates: checked, model_usage };
    })
    .addNode('build_report', async state => {
      const report = {
        version: 'mentor-workflow-demo.v1', mode: state.profile.mode === 'live' ? 'live_model_with_sample_library' : 'frozen_evidence_and_demo_rules', profile: state.profile,
        profile_hash: state.profile.source?.profile_hash || digest(JSON.stringify(state.profile)), source: state.profile.source || null, created_at: new Date().toISOString(),
        candidates: state.candidates.map(c => ({ ...c, brief: buildMentorBrief(c, state.hits.flatMap(h => h.sources)) })), supplement_count: state.supplement_count,
        coverage: '仅包含南京大学周志华、钱超两位导师。各来源采集时间可在引用中查看。',
        limitations: ['未接入全网搜索和 OpenAlex。', '引用可定位和模型复核不代表独立学科验收。', '首版仅讨论研究契合与能力准备；招生由学生自行联系了解。'],
        refresh: state.refresh,
        retained_preferences: state.profile.constraints || null,
        preference_status: '仅研究契合与能力准备；地区及其他非研究偏好保留，尚未据此核验导师或过滤候选',
        usage: { model_requests: state.model_usage.length, search_requests: 0, api_cost: state.model_usage.length ? null : 0, calls: state.model_usage, total_tokens: state.model_usage.reduce((sum, item) => sum + (item?.token_usage?.total_tokens || 0), 0) },
        summary: state.candidates.length ? `依据确认画像，整理 ${state.candidates.length} 位候选的研究证据与准备建议。` : '当前样本库未覆盖这个方向，暂不生成导师名单。'
      };
      await trace('report', '已生成可回溯的报告，保留覆盖范围和未知项。', { candidate_count: report.candidates.length, profile_hash: report.profile_hash });
      return { report };
    })
    .addEdge(START, 'confirm_profile').addEdge('confirm_profile', 'plan').addEdge('plan', 'retrieve')
    .addConditionalEdges('retrieve', state => state.hits.length ? 'identity' : 'supplement')
    .addEdge('supplement', 'identity').addEdge('identity', 'assess').addEdge('assess', 'validate').addEdge('validate', 'build_report').addEdge('build_report', END);
  return graph.compile({ checkpointer });
}

export async function createDemoService({ store = new FileStore(), library: suppliedLibrary, checkpointer = new MemorySaver(), durable = false, model, chatModel, careerSearch, readPage } = {}) {
  const active = new Map();
  const key = id => 'workflow-demo:' + id;
  async function authorize(id, token) {
    identifier(id);
    const run = await store.get(key(id));
    if (!run || !token || digest(token) !== run.token_hash) throw new HttpError(404, '记录不存在或凭证无效。');
    return run;
  }
  let fallbackSources;
  async function briefsFor(report) {
    if (report.candidates.some(c => !c.brief)) fallbackSources ||= JSON.parse(await readFile(new URL('../../research-seeds/demo-evidence.json', import.meta.url), 'utf8')).sources;
    return Object.fromEntries(report.candidates.map(c => [c.id, supplementResearch(c, c.brief || buildMentorBrief(c, fallbackSources || []))]));
  }
  const careers = createCareerService({ authorize, briefsFor, search: careerSearch });
  const chat = createMentorChat({ store, authorize, briefsFor, careers, model: chatModel });
  async function prepare(run) {
    const library = suppliedLibrary || (await createDemoLibrary()).library;
    const graph = createDemoGraph({ library, checkpointer, model, readPage, onStep: async (step, summary, detail) => {
      run.trace.push({ step, summary, detail, at: new Date().toISOString() });
      await store.set(key(run.id), run);
    } });
    const runtime = { graph, started: Date.now(), elapsed_before: run.elapsed_ms || 0, run };
    active.set(run.id, runtime);
    return runtime;
  }
  async function runGraph(runtime, input) {
    const run = runtime.run;
    try {
      const result = await runtime.graph.invoke(input, { configurable: { thread_id: run.id }, recursionLimit: 20, durability: 'sync' });
      if (result.__interrupt__?.length) { run.status = 'awaiting_input'; run.question = result.__interrupt__[0].value; }
      else {
        run.status = 'complete'; run.report = result.report; run.question = null;
        run.report.usage.successful_model_requests = run.report.usage.model_requests;
        run.report.usage.model_requests = run.trace.filter(t => ['model_start', 'review_start'].includes(t.step)).length;
      }
      delete run.error;
    } catch (error) { run.status = 'failed'; run.error = error.message; }
    run.elapsed_ms = runtime.elapsed_before + Date.now() - runtime.started;
    await store.set(key(run.id), run);
    active.delete(run.id);
  }
  const dispatch = (runtime, input) => { void runGraph(runtime, input).catch(() => { active.delete(runtime.run.id); console.error('推荐任务状态保存失败，请检查本地存储。'); }); };
  async function continueRun(run, input) {
    active.set(run.id, { run });
    try { const runtime = await prepare(run); dispatch(runtime, input); }
    catch (error) { run.status = 'failed'; run.error = error.message; await store.set(key(run.id), run); active.delete(run.id); throw error; }
  }
  function mode(body) {
    if (body.confirmed !== true) throw new HttpError(400, '请确认研究目标与经历。');
    if (!['rules', 'live'].includes(body.mode || 'rules')) throw new HttpError(400, '请选择有效的分析模式。');
    if (body.mode === 'live' && (!process.env.DEEPSEEK_API_KEY || process.env.DEMO_MODE === 'true' || process.env.AI_ENABLED === 'false')) throw new HttpError(409, '真实模型未启用，请选择样例规则模式。');
    return { mode: body.mode || 'rules', refresh: body.refresh === true };
  }
  async function startRun(profile, { id = randomUUID(), token = randomBytes(24).toString('hex'), fingerprint = null } = {}) {
    const run = { id, token_hash: digest(token), fingerprint, status: 'running', source: profile.source || null, created_at: new Date().toISOString(), trace: [], feedback: [] };
    if (!await store.create(key(id), run)) {
      const previous = await authorize(id, token);
      if (previous.fingerprint !== fingerprint) throw new HttpError(409, '此请求编号已用于其他参数，请重新发起。');
      return { id, token, duplicate: true };
    }
    await continueRun(run, { profile });
    return { id, token, duplicate: false };
  }
  return {
    chat: (id, token, body) => chat.start(id, token, body),
    chatHistory: (id, token) => chat.get(id, token),
    careerOpportunities: (id, token, candidateId, directionId) => careers.get(id, token, candidateId, directionId),
    async start(body) {
      const options = mode(body);
      if (!Object.hasOwn(goals, body.goal)) throw new HttpError(400, '请选择演示支持的研究目标。');
      if (typeof body.experience !== 'string' || body.experience.length > 2000) throw new HttpError(400, '经历请控制在 2000 字以内。');
      return startRun({ goal: body.goal, target: goals[body.goal].label, experience: body.experience.trim(), confirmed: true, revision: 1, ...options });
    },
    async startImported(handoff, body, ownerToken) {
      const options = mode(body);
      if (handoff.clarification_reasons.length) throw new HttpError(409, handoff.clarification_reasons.join('\n'));
      const requestId = identifier(body.request_id);
      const scope = stable({ submission_id: handoff.source.submission_id, revision: handoff.source.profile_revision, requestId });
      const hash = createHmac('sha256', ownerToken).update(scope).digest('hex');
      const id = `${hash.slice(0, 8)}-${hash.slice(8, 12)}-${hash.slice(12, 16)}-${hash.slice(16, 20)}-${hash.slice(20, 32)}`;
      const token = createHmac('sha256', ownerToken).update('recommendation:' + id).digest('hex');
      return startRun({ ...handoff, ...options }, { id, token, fingerprint: digest(stable({ source: handoff.source, ...options })) });
    },
    async get(id, token) {
      const { token_hash, fingerprint, ...run } = await authorize(id, token);
      const checkpoint = !active.has(id) && ['running', 'awaiting_input', 'failed'].includes(run.status) ? await checkpointer.getTuple({ configurable: { thread_id: id } }) : null;
      if (run.status === 'running' && !active.has(id)) { run.status = 'interrupted'; run.error = '上次执行已中断。可从已保存的步骤继续，未完成的外部调用可能重新执行。'; }
      if (run.status === 'awaiting_input' && !checkpoint && !active.has(id)) { run.status = 'interrupted'; run.error = '找不到此任务的检查点，请重新运行。'; }
      run.can_resume = run.status === 'awaiting_input' && !!(checkpoint || active.has(id));
      run.can_retry = ['failed', 'interrupted'].includes(run.status) && !!checkpoint;
      run.checkpoint_storage = durable ? 'sqlite' : 'memory';
      if (run.report) run.mentor_briefs = await briefsFor(run.report);
      return run;
    },
    async resume(id, token, goal) {
      const run = await authorize(id, token);
      if (run.status !== 'awaiting_input' || active.has(id)) throw new HttpError(409, '当前流程不能继续。');
      if (!Object.hasOwn(goals, goal) || goal === 'unsure') throw new HttpError(400, '请选择明确的研究目标。');
      if (!await checkpointer.getTuple({ configurable: { thread_id: id } })) throw new HttpError(409, '检查点不存在，请重新运行。');
      const next = { ...run, status: 'running' };
      if (!await store.cas(key(id), run, next)) throw new HttpError(409, '该流程已被其他请求继续。');
      await continueRun(next, new Command({ resume: goal }));
      return { id };
    },
    async retry(id, token) {
      const run = await authorize(id, token);
      if (active.has(id) || !['failed', 'running'].includes(run.status)) throw new HttpError(409, '当前任务不可重试。');
      if (!await checkpointer.getTuple({ configurable: { thread_id: id } })) throw new HttpError(409, '缺少检查点，请重新发起推荐。');
      const next = { ...run, status: 'running' }; delete next.error;
      if (!await store.cas(key(id), run, next)) throw new HttpError(409, '任务已被其他请求继续。');
      await continueRun(next, null);
      return { id };
    },
    async candidateFeedback(id, token, body) {
      const allowed = ['id', 'candidate_id', 'request_id', 'revision', 'rating', 'reasons', 'comment'];
      if (Object.keys(body).some(k => !allowed.includes(k))) throw new HttpError(400, '反馈包含不支持的字段。');
      identifier(body.request_id);
      const tags = ['研究方向', '研究方法', '能力准备', '信息不足', '推荐理由'];
      if (!Number.isInteger(body.rating) || body.rating < 1 || body.rating > 5 || !Number.isInteger(body.revision) || body.revision < 0
        || !Array.isArray(body.reasons) || body.reasons.length > tags.length || new Set(body.reasons).size !== body.reasons.length || body.reasons.some(x => !tags.includes(x))
        || typeof body.comment !== 'string' || body.comment.length > 2000) throw new HttpError(400, '请选择 1–5 分，原因和说明请使用有效格式。');
      const fingerprint = digest(stable(body));
      for (let i = 0; i < 5; i++) {
        const run = await authorize(id, token);
        if (run.status !== 'complete') throw new HttpError(409, '报告完成后再保存反馈。');
        const position = run.report.candidates.findIndex(c => c.id === body.candidate_id);
        if (position < 0) throw new HttpError(400, '导师不属于本次推荐。');
        const history = run.candidate_feedback_history || [];
        const duplicate = history.find(f => f.request_id === body.request_id);
        if (duplicate) {
          if (duplicate.fingerprint !== fingerprint) throw new HttpError(409, '该反馈请求已用于其他内容。');
          return { saved: true, duplicate: true, feedback: duplicate };
        }
        const previous = (run.candidate_feedback || []).find(f => f.candidate_id === body.candidate_id);
        if ((previous?.revision || 0) !== body.revision) throw new HttpError(409, '反馈已在其他页面更新，请刷新后重试。');
        const candidate = run.report.candidates[position];
        const feedback = { schema: 'mentor-feedback.v1', request_id: body.request_id, fingerprint,
          candidate_id: candidate.id, candidate_snapshot_hash: digest(stable(candidate)), displayed_position: position + 1,
          rating: body.rating, reasons: [...body.reasons], comment: body.comment.trim(), revision: body.revision + 1,
          at: new Date().toISOString(), run_id: id, report_version: run.report.version,
          source: run.report.source, profile_hash: run.report.profile_hash, use_scope: 'personal_service', training_consent: false };
        const next = structuredClone(run);
        next.candidate_feedback = [...(next.candidate_feedback || []).filter(f => f.candidate_id !== candidate.id), feedback];
        next.candidate_feedback_history = [...history, feedback];
        if (await store.cas(key(id), run, next)) return { saved: true, feedback };
      }
      throw new HttpError(409, '反馈保存冲突，请重试。');
    },
    async feedback(id, token, text) {
      if (typeof text !== 'string' || !text.trim() || text.length > 2000) throw new HttpError(400, '请填写 1–2000 字反馈。');
      for (let i = 0; i < 5; i++) {
        const run = await authorize(id, token);
        if (run.status !== 'complete') throw new HttpError(409, '报告完成后再保存反馈。');
        const next = structuredClone(run);
        next.feedback.push({ text: text.trim(), at: new Date().toISOString(), report_version: run.report.version, profile_hash: run.report.profile_hash });
        if (await store.cas(key(id), run, next)) return { saved: true };
      }
      throw new HttpError(409, '反馈保存冲突，请重试。');
    }
  };
}

