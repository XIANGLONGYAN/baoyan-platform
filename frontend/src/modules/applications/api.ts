import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';
export type Data = components['schemas']['ProjectData'];
export type Project = components['schemas']['ProjectRead'];
export type Item = components['schemas']['ChecklistItem'];
export type Contact = components['schemas']['Contact'];
export type Offer = components['schemas']['Offer'];
export type Reminder = components['schemas']['Reminder'];
export type Version = components['schemas']['Version'];
export const readiness = (id: string, revision: number) => request<components['schemas']['ReadinessReport']>(`/applications/projects/${id}/readiness?revision=${revision}`);
export type CalendarMark = components['schemas']['CalendarMark'];
export type MarkWrite = Omit<components['schemas']['MarkCreate'], 'request_id'>;
export const calendarMonth = (year: number, month: number) => request<components['schemas']['CalendarMonth']>(`/applications/calendar?year=${year}&month=${month}`);
export const createMark = (body: components['schemas']['MarkCreate']) => request<CalendarMark>('/applications/calendar/marks', { method: 'POST', body: JSON.stringify(body) });
export const editMark = (id: string, body: components['schemas']['MarkEdit']) => request<CalendarMark>(`/applications/calendar/marks/${id}`, { method: 'PATCH', body: JSON.stringify(body) });
export const deleteMark = (id: string, revision: number) => request<void>(`/applications/calendar/marks/${id}?expected_revision=${revision}`, { method: 'DELETE' });
export const stages: Record<NonNullable<Data['stage']>, string> = { planning: '准备了解', preparing: '准备材料', submitted: '已提交', interview: '面试安排', waitlist: '候补', offer: '获得Offer', rejected: '未录取', withdrawn: '已放弃' };
export const decisions = { pending: '待决定', accepted: '已记录接受', declined: '已记录放弃' };
export const contactKinds = { draft: '准备联系', sent: '已联系', reply: '收到回复', note: '补充记录' };
export const reminderKinds = { application: '申请截止', interview: '面试时间', offer: 'Offer确认', follow_up: '联系跟进' };
export const projects = (scope: string, query: string, offset: number, order = 'recent', limit = 30, signal?: AbortSignal) =>
  request<components['schemas']['ProjectPage']>(`/applications/projects?${new URLSearchParams({ scope, query, offset: String(offset), limit: String(limit), order })}`, { signal });
export const project = (id: string) => request<Project>(`/applications/projects/${id}`);
export const create = (payload: components['schemas']['Create']) => request<Project>('/applications/projects', { method: 'POST', body: JSON.stringify(payload) });
export const edit = (id: string, payload: components['schemas']['Edit']) => request<Project>(`/applications/projects/${id}`, { method: 'PATCH', body: JSON.stringify(payload) });
export const versions = (id: string, before?: number) => request<Version[]>(`/applications/projects/${id}/versions${before ? `?before=${before}` : ''}`);
export const version = (id: string, revision: number) => request<Project>(`/applications/projects/${id}/versions/${revision}`);
export const reminders = (days: number, dismissed: boolean) => request<components['schemas']['ReminderPage']>(`/applications/reminders?horizon_days=${days}&include_dismissed=${dismissed}`);
export const dismiss = (id: string, restore: boolean) => request<void>(`/applications/reminders/${id}/${restore ? 'restore' : 'dismiss'}`, { method: 'POST' });
export const compare = (ids: string[]) => { const query = new URLSearchParams(); ids.forEach(id => query.append('ids', id)); return request<components['schemas']['Compare']>(`/applications/compare?${query}`); };
export const offerBlank = (): Offer => ({ degree: '', mentor: '', location: '', funding: '', conditions: '', notes: '', confirm_by: null, decision: 'pending' });
export const blank = (): Data => ({ school: '', department: '', program: '', cycle: '预推免', stage: 'planning', profile_revision: null, deadline: null, interview_at: null, follow_up_at: null, source_url: null, notes: '', material_requirements: '', checklist: ['个人简历', '成绩单', '外语证明'].map(title => ({ id: crypto.randomUUID(), title, done: false, material_id: null, material_revision: null })), contacts: [], offer: null, archived: false });
const format = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'numeric', day: 'numeric', hour: '2-digit', minute: '2-digit', timeZone: 'Asia/Shanghai' });
export const date = (value?: string | null) => value && !Number.isNaN(new Date(value).getTime()) ? format.format(new Date(value)) : '未填写';
export function localDate(value?: string | null) {
  if (!value || Number.isNaN(new Date(value).getTime())) return '';
  const parts = new Intl.DateTimeFormat('en-CA', { year: 'numeric', month: '2-digit', day: '2-digit', hour: '2-digit', minute: '2-digit', hourCycle: 'h23', timeZone: 'Asia/Shanghai' }).formatToParts(new Date(value));
  const fields = Object.fromEntries(parts.map(part => [part.type, part.value]));
  return `${fields.year}-${fields.month}-${fields.day}T${fields.hour}:${fields.minute}`;
}
export function message(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'PROGRESS_REVISION_CONFLICT') return '记录已在其他页面更新。当前输入保留，请先复制备份，再取消编辑并重新读取后核对保存。';
    if (error.code === 'PROGRESS_REQUEST_CONFLICT') return '这次保存的请求与先前内容不一致，请核对后重试。';
    if (error.code === 'PROGRESS_LIMIT_REACHED') return '已达到本类记录上限，当前输入保留。';
    if (error.code === 'CONTACT_REFERENCE_INVALID') return '关联联系条目已变化，请选择当前项目中的记录或解除关联后重试。';
    const messages: Record<string, string> = { APPLICATION_REVISION_CONFLICT: '项目已在其他页面更新。当前编辑仍保留，请先备份，再读取最新版本。', APPLICATION_REQUEST_CONFLICT: '请求编号已用于其他内容，请重新发起保存。', APPLICATION_LIMIT_REACHED: '已达到1000份项目记录上限，请联系管理员。', DOCUMENT_NOT_FOUND: '关联材料不存在或不属于当前账号，请解除该关联或重新选择。', PROFILE_NOT_FOUND: '关联的个人画像不存在。', OFFER_REQUIRED: '请先为每个对比项目填写Offer记录。', COMPARE_DISTINCT_PROJECTS_REQUIRED: '请选择2至6个不同的Offer进行对比。' };
    if (messages[error.code]) return messages[error.code];
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 404) return '记录不存在或不属于当前账号，请刷新列表。';
    if (error.status === 422) return '请检查必填内容、链接与日期格式。未知时间可留空。';
    if (error.status === 413) return '内容超过单次保存上限，请精简长记录后重试。';
  }
  return '暂时无法连接工作台。当前编辑仍保留，连接恢复后可继续保存。';
}

export type PreferenceData = components['schemas']['PreferenceData'];
export type Preference = components['schemas']['PreferenceRead'];
export type ProgressTask = components['schemas']['TaskRead'];
export type TaskData = components['schemas']['TaskData'];
export type ProgressEvent = components['schemas']['ProgressEventRead'];
export type EventData = components['schemas']['ProgressEventData'];
export const priorities = { high: '优先', normal: '常规', low: '稍后' };
export const taskStates = { open: '待办', done: '已完成', cancelled: '已取消' };
export const eventCategories = {
  contact: { sent: '本人已联系', reply: '收到回复', positive: '积极回复', rejected: '拒绝或无名额', auto_reply: '自动回复', bounced: '退信', materials_requested: '要求补充材料', interview: '获得考核机会', unknown: '待判断' },
  result: { submitted: '提交记录', camp_admitted: '入营', camp_excellent: '优秀营员', interview_completed: '完成考核', waitlist: '候补', offer: '收到Offer', rejected: '未录取', withdrawn: '放弃', other: '其他结果' },
};
export const preferences = (id: string) => request<Preference>(`/applications/projects/${id}/preferences`);
export const savePreferences = (id: string, body: components['schemas']['PreferenceWrite']) => request<Preference>(`/applications/projects/${id}/preferences`, { method: 'PUT', body: JSON.stringify(body) });
export const progressTasks = (projectId: string | undefined, state: string, offset: number, archived = false, limit = 50, signal?: AbortSignal) => {
  const query = new URLSearchParams({ state, offset: String(offset), limit: String(limit), include_archived: String(archived) });
  if (projectId) query.set('project_id', projectId);
  return request<components['schemas']['TaskPage']>(`/applications/tasks?${query}`, { signal });
};
export const progressTask = (id: string) => request<ProgressTask>(`/applications/tasks/${id}`);
export const saveTask = (data: TaskData, requestId: string, old?: ProgressTask | null) => old
  ? request<ProgressTask>(`/applications/tasks/${old.id}`, { method: 'PATCH', body: JSON.stringify({ data, request_id: requestId, expected_revision: old.revision }) })
  : request<ProgressTask>('/applications/tasks', { method: 'POST', body: JSON.stringify({ data, request_id: requestId }) });
export const progressEvents = (id: string, offset: number) => request<components['schemas']['ProgressEventPage']>(`/applications/projects/${id}/events?offset=${offset}&limit=50`);
export const saveEvent = (id: string, data: EventData, requestId: string, old?: ProgressEvent | null) => old
  ? request<ProgressEvent>(`/applications/events/${old.id}`, { method: 'PATCH', body: JSON.stringify({ data, request_id: requestId, expected_revision: old.revision }) })
  : request<ProgressEvent>(`/applications/projects/${id}/events`, { method: 'POST', body: JSON.stringify({ data, request_id: requestId }) });
export const progressHistory = (kind: 'tasks' | 'events', id: string, before?: number) => request<(ProgressTask | ProgressEvent)[]>(`/applications/${kind}/${id}/versions${before ? `?before=${before}` : ''}`);
export const exportPersonal = () => request<Blob>('/applications/export', { responseType: 'blob' });
export async function allProjects() {
  const items: Project[] = [];
  let page;
  do { page = await projects('all', '', items.length); items.push(...page.items); }
  while (page.items.length && items.length < page.total);
  return items;
}
