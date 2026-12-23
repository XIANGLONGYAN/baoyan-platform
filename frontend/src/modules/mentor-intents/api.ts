import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';
export type Intent = components['schemas']['Intent'];
export type Preferences = components['schemas']['Preferences'];
export type Create = components['schemas']['Create'];
export type Edit = components['schemas']['Edit'];
export type Related = components['schemas']['Related'];
export type Source = components['schemas']['Source'];
export type SourceSnapshot = components['schemas']['SourceSnapshot'];
const base = '/mentor-intents';
export const reorder = (ids: string[], revisions: Record<string, number>, request_id: string) => request<Intent[]>(`${base}/reorder`, { method: 'POST', body: JSON.stringify({ ids, revisions, request_id }) });
export const list = (params: URLSearchParams) => request<components['schemas']['IntentPage']>(`${base}?${params}`);
export const coverage = () => request<components['schemas']['Coverage']>(`${base}/coverage`);
export const get = (id: string) => request<Intent>(`${base}/${id}`);
export const create = (body: Create) => request<Intent>(base, { method: 'POST', body: JSON.stringify(body) });
export const edit = (id: string, body: Edit) => request<Intent>(`${base}/${id}`, { method: 'PATCH', body: JSON.stringify(body) });
export async function homepageDraft(id: string, body: components['schemas']['HomepageRead']) {
  const draft = await request<components['schemas']['HomepageDraft']>(`${base}/${id}/homepage-draft`, {
    method: 'POST', body: JSON.stringify(body), signal: AbortSignal.timeout(80000),
  });
  if (!draft?.info || typeof draft.source?.text !== 'string' ||
      ['name', 'school', 'department', 'email', 'phone', 'title', 'research'].some(key => {
        const value = draft.info[key as keyof typeof draft.info];
        return value != null && typeof value !== 'string';
      })) throw new SyntaxError('Invalid homepage draft');
  return draft;
}

export function homepageMessage(error: unknown) {
  if (error instanceof SyntaxError) return '官网补全返回的资料格式异常。可打开导师主页核对空白栏目。';
  if (error instanceof DOMException && error.name === 'TimeoutError') return '读取主页超时。请检查主页能否打开，或手动填写空白栏目。';
  if (!(error instanceof ApiError)) return '官网补全连接中断，请检查网络。手填内容仍在表单中。';
  if (error.status === 422) return '请检查主页链接和自定义信息名称，名称最多 100 字。';
  if (error.status === 403) return '当前账号无法读取这条收藏，请核对登录账号。';
  if (error.code === 'SESSION_CHANGED') return '登录账号已切换，请重新打开对应的收藏。';
  return message(error, `官网补全服务未返回资料（HTTP ${error.status}）。手填内容仍在表单中，可继续编辑。`);
}
export const related = (id: string) => request<Related>(`${base}/${id}/related`);
export const versions = (id: string) => request<Intent[]>(`${base}/${id}/versions`);
export const source = (id: string, ref: string) => request<SourceSnapshot>(`${base}/${id}/sources/${encodeURIComponent(ref)}`);
export const compare = (ids: string[]) => request<Intent[]>(`${base}/compare?${new URLSearchParams(ids.map(id => ['ids', id]))}`);
export const prepare = (id: string, requestId: string) => request<components['schemas']['Job']>(`${base}/${id}/preparations`, { method: 'POST', body: JSON.stringify({ request_id: requestId }) });
export async function download(ids: string[], format: 'csv' | 'json') {
  const blob = await request<Blob>(`${base}/export`, { method: 'POST', body: JSON.stringify({ ids, format }), responseType: 'blob' });
  const url = URL.createObjectURL(blob);
  const link = document.createElement('a'); link.href = url; link.download = `意向导师.${format}`; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export function message(error: unknown, fallback = '暂时无法完成操作。已保存的记录仍保留，可以重试。') {
  if (error instanceof ApiError) {
    const text: Record<string, string> = {
      NETWORK_ALREADY_RUNNING: '这位导师的合作网络正在核查，请等待当前任务完成。',
      NETWORK_LIMIT_REACHED: '合作网络核查任务较多，请稍后再试。',
      NETWORK_HISTORY_LIMIT: '合作网络历史已达到本账号上限。',
      NETWORK_METADATA_AUTH: '学术索引暂时无法访问，已保留完成的核查步骤。',
      NETWORK_METADATA_LIMIT: '学术索引暂时限流，请稍后继续。',
      NETWORK_METADATA_UNAVAILABLE: '学术索引暂时不可用，已保留完成的核查步骤。',
      NETWORK_RETRY_LIMIT: '本次核查已达到重试上限，可完善资料后新建核查。',
      NETWORK_METADATA_BUDGET: '本次核查已达到读取预算，已读记录仍然保留。',
      NETWORK_TIMEOUT: '本轮核查已暂停，可继续已保存的进度。',
      NETWORK_QUEUE_UNAVAILABLE: '后台任务暂时无法入队，请稍后继续。',
      NETWORK_QUEUE_TIMEOUT: '排队超过 2 分钟，尚无后台进程接手。任务已暂停，可继续核查。',
      NETWORK_INTERRUPTED: '后台服务已重启，可从已保存的进度继续核查。',
      NETWORK_REVIEW_INVALID: '未能核实学术作者身份。请核对导师主页后重新核查。',
      NETWORK_FAILED: '合作网络核查未完成，可稍后继续。',
      NETWORK_NOT_RESUMABLE: '当前任务无法继续，请刷新记录。',
      NETWORK_REQUEST_CONFLICT: '请求编号已用于其他核查，请刷新后重试。',
      INTENT_HOMEPAGE_REQUIRED: '请填写高校或科研院所的导师个人主页链接。',
      INTENT_HOMEPAGE_IDENTITY: '此页面未找到该导师的姓名和院校信息，请检查主页链接。',
      MODEL_INVALID_RESULT: '已读取主页，未提取到可核对的栏目。可按主页内容手动填写。',
      MODEL_INSUFFICIENT_BALANCE: '官网读取服务额度已用完，请联系管理员补充额度。',
      MODEL_QUOTA_OR_AUTH: '官网读取服务受限，请联系管理员检查服务权限和额度。',
      MODEL_AUTH_FAILED: '官网读取服务授权已失效，请联系管理员。',
      MODEL_RATE_LIMITED: '官网读取请求过于频繁，请稍后再读取。',
      WEB_UNAVAILABLE: '官网读取服务连接中断。可打开导师主页手动填写。',
      WEB_INVALID_RESPONSE: '读取服务未返回网页正文。请核对个人主页链接。',
      MODEL_UNAVAILABLE: '模型暂时繁忙，请稍后重试。',
      MODEL_NOT_CONFIGURED: '官网补全服务尚未配置，请联系管理员。',
      WEB_PAGE_UNAVAILABLE: '主页暂时无法读取，请检查链接或稍后重试。',
      INTENT_REVISION_CONFLICT: '这条意向已在其他页面修改。请先保留尚未保存的文字，再重新读取。',
      INTENT_REQUEST_CONFLICT: '请求编号已用于其他内容，请重新读取后保存。',
      INTENT_LIMIT_REACHED: '意向记录已达1000条上限。',
      INTENT_TARGET_UNAVAILABLE: '请等导师查找结束，再加入意向。',
      INTENT_NO_EVIDENCE: '候选缺少可保存的官网身份依据，请重新核对来源。',
      INTENT_RESEARCH_REQUIRED: '手工目标还需先查找官网依据，再从有据候选继续准备。',
      INTENT_ARCHIVED: '请先恢复这条意向，再开始新的联系准备。',
    };
    if (text[error.code]) return text[error.code];
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 404) return '没有找到这条记录，请返回名单重新选择。';
    if (error.status === 422) return '请检查填写内容：标签最多12个且不重复，单个不超过30字；主页使用高校或科研院所公开链接。';
  }
  return fallback;
}

export type NetworkJob = components['schemas']['NetworkJob'];
export type Collaborator = components['schemas']['Collaborator'];
export const networks = (id: string) => request<NetworkJob[]>(`${base}/${id}/collaboration-network`);
export const createNetwork = (id: string, body: components['schemas']['NetworkStart']) => request<NetworkJob>(`${base}/${id}/collaboration-network`, { method: 'POST', body: JSON.stringify(body) });
export const networkAction = (id: string, job: string, action: 'resume' | 'cancel') => request<NetworkJob>(`${base}/${id}/collaboration-network/${job}/${action}`, { method: 'POST' });
export const networkConfirm = (id: string, job: string, body: components['schemas']['NetworkConfirm']) => request<NetworkJob>(`${base}/${id}/collaboration-network/${job}/confirm`, { method: 'POST', body: JSON.stringify(body) });
export const networkSource = (id: string, job: string, source: string) => request<SourceSnapshot>(`${base}/${id}/collaboration-network/${job}/sources/${source}`);
