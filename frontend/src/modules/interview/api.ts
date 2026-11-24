import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';
export type Session = components['schemas']['Session'];
export type Summary = components['schemas']['SessionSummary'];
export type Round = components['schemas']['Round'];
export type Input = components['schemas']['Start'];
export type Action = components['schemas']['Action'];
export type Track = NonNullable<Input['track']>;
export const tracks: Record<Track, string> = { comprehensive: '综合面试', research: '科研专项', foundations: '专业基础', english: '英文面试' };
export const states: Record<Session['status'], string> = { queued: '等待陪练', generating: '正在准备反馈与问题', ready: '等你回答', paused: '已暂停', error: '本步未完成', completed: '复盘已保存', cancelled: '已停止' };
export const active = (item?: Session) => item?.status === 'queued' || item?.status === 'generating';
export const capabilities = () => request<components['schemas']['Capabilities']>('/interview/capabilities');
export const sessions = (offset = 0) => request<Summary[]>(`/interview/sessions?offset=${offset}&limit=50`);
export const session = (id: string) => request<Session>(`/interview/sessions/${encodeURIComponent(id)}`);
export const start = (body: Input) => request<Session>('/interview/sessions', { method: 'POST', body: JSON.stringify(body) });
export const answer = (id: string, body: components['schemas']['Answer']) => request<Session>(`/interview/sessions/${encodeURIComponent(id)}/answers`, { method: 'POST', body: JSON.stringify(body) });
export const action = (id: string, name: 'pause' | 'resume' | 'retry' | 'cancel' | 'finish', body: Action) => request<Session>(`/interview/sessions/${encodeURIComponent(id)}/${name}`, { method: 'POST', body: JSON.stringify(body) });
export function message(error: unknown) {
  const code = error instanceof ApiError ? error.code : typeof error === 'string' ? error : '';
  const messages: Record<string, string> = { REANSWER_NOT_READY: '完成本轮练习并收到反馈后可重答。', APPLICATION_NOT_FOUND:'未找到这份申请。', APPLICATION_CONTEXT_CHANGED:'申请已更新或归档，请返回申请列表重新选择。', INTERVIEW_RESUME_LENGTH:'请选用正文非空且不超过 24000 字的一版学术简历。', REANSWER_ALREADY_SAVED:'这题已经保存过第二次回答，请刷新查看对照。', VIDEO_FOLLOWUP_TIMEOUT: '追问响应较慢，可以重试或用固定题继续。', PROFILE_NOT_FOUND: '请先完善个人画像。', DOCUMENT_NOT_FOUND: '所选材料已删除或不属于当前账号，请重新选择。', MODEL_NOT_CONFIGURED: '陪练模型尚未配置，请联系管理员。', MODEL_UNAVAILABLE: '模型暂时未能完成这一步。已提交回答仍保存，可稍后重试。', MODEL_QUOTA: '模型额度或频率受限，请联系管理员检查。', MODEL_INVALID_RESULT: '模型输出没有通过检查，回答已保留，请重试这一步。', FEEDBACK_QUOTE_INVALID: '反馈引用与原回答不符，本次反馈未发布。可以重试这一步。', REPORT_REFERENCE_INVALID: '复盘引用了未回答题目，本次复盘未发布，可以重试。', INTERVIEW_INTERRUPTED: '后台重启中断了本步，问答保留，可手动重试。', QUEUE_UNAVAILABLE: '问答已保存，但后台暂时无法开始，可稍后重试。', INTERVIEW_LIMIT_REACHED: '正在处理的练习已达上限，请等待现有步骤完成。', INTERVIEW_REVISION_CONFLICT: '这份练习已在其他页面更新。当前输入仍保留，请先复制，再读取最新进度。', INTERVIEW_QUESTION_CHANGED: '题目已更新。当前输入仍保留，请先复制，再读取最新进度。', INTERVIEW_NOT_READY: '已有步骤正在进行，请读取最新进度后继续。', INTERVIEW_NO_ANSWERS: '先完成至少一次回答，再生成复盘。', INTERVIEW_NOT_RETRYABLE: '本步已达到3次尝试上限。问答仍保留，可从记录重新开始一轮练习。', INTERVIEW_MATERIAL_TOO_LARGE: '所选材料超过24000字，请先精简材料或不选材料。', INTERVIEW_CONTEXT_TOO_LARGE: '个人资料与材料内容过多，请精简后重新开始。', INTERVIEW_NOT_FOUND: '没有找到这份练习，请从历史记录重新选择。' };
  return messages[code] || (error instanceof ApiError && error.status === 401 ? '登录已过期，请重新登录。' : '暂时无法完成请求。问答和当前输入仍保留，请稍后再试。');
}

export type BankQuestion = components['schemas']['BankQuestion'];
export type QuestionWrite = Required<Omit<BankQuestion, 'id' | 'revision' | 'created_at' | 'updated_at' | 'origin'>>;
export const sourceKinds: Record<BankQuestion['source_kind'], string> = { official: '官方公开题', recollection: '个人回忆题', personal: '本人自编题', ai: 'AI生成题' };
export const bankQuestions = (query = '', scope = 'active', offset = 0) => request<components['schemas']['QuestionPage']>(`/interview/questions?${new URLSearchParams({ query, scope, offset: String(offset) })}`);
export const bankQuestion = (id: string) => request<BankQuestion>(`/interview/questions/${encodeURIComponent(id)}`);
export const bankVersions = (id: string) => request<BankQuestion[]>(`/interview/questions/${encodeURIComponent(id)}/versions`);
export const createQuestion = (body: components['schemas']['QuestionCreate']) => request<BankQuestion>('/interview/questions', { method: 'POST', body: JSON.stringify(body) });
export const editQuestion = (id: string, body: components['schemas']['QuestionEdit']) => request<BankQuestion>(`/interview/questions/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) });
export const importQuestion = (body: components['schemas']['ImportQuestion']) => request<BankQuestion>('/interview/questions/from-session', { method: 'POST', body: JSON.stringify(body) });
export function bankMessage(error: unknown) {
  const code = error instanceof ApiError ? error.code : '';
  return ({ BANK_NOT_FOUND: '没有找到题目或原练习，请重新选择。', BANK_REVISION_CONFLICT: '题目已在另一页面更新。请先复制当前输入，再读取最新版本。', BANK_REQUEST_CONFLICT: '保存请求的内容发生变化，请刷新后重试。', BANK_LIMIT_REACHED: '个人题库已达2000题上限。', BANK_QUESTION_ARCHIVED: '题目已归档，请先到题库恢复再开始练习。', INTERVIEW_REVIEW_STEP_NOT_FOUND: '原复盘项不存在，请重新选择。' } as Record<string, string>)[code]
    || (error instanceof ApiError && error.status === 422 ? '请检查题目、年份、来源链接与字数限制。' : message(error));
}
export type PreparedInput = components['schemas']['PreparedStart'];
export const startPrepared = (body: PreparedInput) => request<Session>('/interview/prepared-sessions', { method: 'POST', body: JSON.stringify(body) });
export const practiceLinks = (id: string) => request<Summary[]>(`/interview/sessions/${encodeURIComponent(id)}/practice-links`);

export const bankVersion = (id: string, revision: number) => request<BankQuestion>(`/interview/questions/${encodeURIComponent(id)}/versions/${revision}`);

export const videoFollowUp = (body: components['schemas']['FollowUpRequest'], signal: AbortSignal) =>
  request<components['schemas']['VideoReceipt']>('/interview/video/follow-up', {
    method: 'POST', body: JSON.stringify(body), signal,
  });

export const videoReceipt = (id:string, signal:AbortSignal) =>
  request<components['schemas']['VideoReceipt']>('/interview/video/follow-up/'+encodeURIComponent(id), {signal});

export type GuidedInput = components['schemas']['GuidedStart'];
export const startGuided = (body: GuidedInput) => request<Session>('/interview/guided-sessions', {method:'POST',body:JSON.stringify(body)});
export const saveReanswer = (id:string, number:number, text:string) => request<Session>(
  `/interview/sessions/${id}/rounds/${number}/reanswer`, {method:'POST',body:JSON.stringify({text})});
