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
export function message(error: unknown) {
  if (error instanceof ApiError) {
    const text: Record<string, string> = {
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
  return '暂时无法完成操作。已保存的记录仍保留，可以重试。';
}
