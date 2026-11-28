import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';

export type Job = components['schemas']['RecommendationRead'];
export type Candidate = components['schemas']['Candidate'];
export const status = () => request<components['schemas']['LibraryStatus']>('/mentor-library/status');
export const search = (params: URLSearchParams) => request<components['schemas']['SearchResult']>(`/mentor-library/mentors?${params}`);
export const detail = (id: string, version = '') => request<components['schemas']['MentorDetail']>(`/mentor-library/mentors/${encodeURIComponent(id)}?${new URLSearchParams(version ? { dataset_version: version } : {})}`);
export const reviews = (id: string, version: string, page = 1) => request<components['schemas']['ReviewPage']>(`/mentor-library/mentors/${encodeURIComponent(id)}/reviews?${new URLSearchParams({ dataset_version: version, page: String(page), page_size: '20' })}`);
export const history = (page = 1) => request<Job[]>(`/mentor-library/recommendations?${new URLSearchParams({ page: String(page), page_size: '20' })}`);
export const job = (id: string) => request<Job>(`/mentor-library/recommendations/${encodeURIComponent(id)}`);
export const create = (body: components['schemas']['RecommendationStart']) => request<Job>('/mentor-library/recommendations', { method: 'POST', body: JSON.stringify(body) });
export const action = (id: string, name: 'cancel' | 'resume') => request<Job>(`/mentor-library/recommendations/${encodeURIComponent(id)}/${name}`, { method: 'POST' });
export const compare = (id: string, mentor_ids: string[]) => request<components['schemas']['Comparison']>(`/mentor-library/recommendations/${encodeURIComponent(id)}/compare`, { method: 'POST', body: JSON.stringify({ mentor_ids }) });
export const active = (job?: Job) => job?.status === 'queued' || job?.status === 'running';
export function message(error: unknown): string {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = {
      LIBRARY_NOT_READY: '导师知识库尚未装载，请联系管理员。', DATASET_VERSION_UNAVAILABLE: '这份数据版本暂不可用，请返回列表重新选择。',
      MENTOR_NOT_FOUND: '没有找到这位导师，请检查姓名或返回列表。', PROFILE_NOT_FOUND: '请先确认并保存研究画像。',
      RECOMMENDATION_NOT_FOUND: '没有找到本账号的这份推荐。', REQUEST_CONFLICT: '请求编号已用于其他条件，请重新发起。',
      QUEUE_UNAVAILABLE: '推荐已保存，解释任务暂未派发，可以稍后继续。', INVALID_COMPARISON: '请选择本次推荐中的不同导师，最多三位。',
    };
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 429) return '活动任务已达上限，请等待现有任务完成。';
    return messages[error.code] || '暂时无法读取导师资料，请稍后重试。';
  }
  return '暂时无法连接服务，请稍后重试。';
}
