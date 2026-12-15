import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';
export type Job = components['schemas']['DiscoveryJob'];
export type Candidate = components['schemas']['CandidateRead'];
export type Input = components['schemas']['DiscoveryRequest'];
export type Source = components['schemas']['Source'];
export const capabilities = () => request<components['schemas']['DiscoveryCapabilities']>('/mentor-discovery/capabilities');
export const jobs = () => request<Job[]>('/mentor-discovery/jobs');
export const job = (id: string) => request<Job>(`/mentor-discovery/jobs/${encodeURIComponent(id)}`);
export const create = (body: Input) => request<Job>('/mentor-discovery/jobs', { method: 'POST', body: JSON.stringify(body) });
export const action = (id: string, action: 'cancel' | 'resume', maxPages?: number) => request<Job>(
  `/mentor-discovery/jobs/${encodeURIComponent(id)}/${action}`,
  { method: 'POST', ...(action === 'resume' && maxPages !== undefined ? { body: JSON.stringify({ max_pages: maxPages }) } : {}) },
);
export const source = (id: string, ref: string) => request<components['schemas']['SourceSnapshot']>(`/mentor-discovery/jobs/${encodeURIComponent(id)}/sources/${encodeURIComponent(ref)}`);
export const active = (item?: Job) => item?.status === 'queued' || item?.status === 'running';
export const status: Record<Job['status'], string> = { queued: '排队中', running: '正在查找', succeeded: '已完成', partial: '本轮查找完成', failed: '未完成', interrupted: '已中断', cancelled: '已取消' };
export const stages: Record<string, string> = { queued: '等待后台开始', planning: '制定检索关键词', searching: '搜索高校与科研院所官网', reading: '阅读官网正文', researching: '整理已读信息', matching: '对照画像与研究依据', auditing: '复核教师身份与官网依据', complete: '结果已保存', stopped: '任务已停止', interrupted: '任务已中断', failed: '任务未完成', cancelled: '任务已取消' };
export function message(error: unknown): string {
  if (error instanceof ApiError && error.code === 'DISCOVERY_PROFILE_MISMATCH') return '本次研究方向与画像跨学科且缺少交集，按画像筛选可能找不到导师。已切换为不使用画像，尚未联网。请再次点击开始查找。';
  if (error instanceof ApiError && error.code === 'DISCOVERY_SCOPE_UNAVAILABLE') return '研究方向核对暂时不可用，未开始检索。请重试或切换为不使用画像。';
  const code = error instanceof ApiError ? error.code : typeof error === 'string' ? error : '';
  const errors: Record<string, string> = { MODEL_NOT_CONFIGURED: '联网搜索尚未配置，请联系管理员。', MODEL_QUOTA_OR_AUTH: '模型或搜索额度不足、认证失败或请求过于频繁，请联系管理员检查。', MODEL_UNAVAILABLE: '模型暂时无法响应，可稍后继续这次查找。', MODEL_RATE_LIMITED: '模型或搜索服务暂时限流，请稍后继续。', MODEL_AUTH_FAILED: '模型或搜索服务认证失败，请联系管理员。', MODEL_INSUFFICIENT_BALANCE: '模型或搜索服务余额不足，请联系管理员。', MODEL_REQUEST_REJECTED: '模型拒绝了本次请求，请联系管理员。', WEB_UNAVAILABLE: '官网搜索或读取服务暂时不可用，可稍后继续。', WEB_INVALID_RESPONSE: '官网搜索或读取服务返回异常，可稍后继续。', MODEL_INVALID_RESULT: '模型报告未通过格式检查。已读网页保留，可继续这次查找；提高网页读取上限不能修复格式。', MODEL_SCHEMA_INVALID: '模型报告的字段仍不符合要求，自动修正未成功。已读网页和完成批次已保留，可继续这次查找，无需提高网页读取上限。', MODEL_INVALID_JSON: '模型未返回完整可解析的报告，自动修正未成功。可继续这次查找，无需重新读取网页。', MODEL_OUTPUT_TRUNCATED: '模型报告输出被截断，自动修正未成功。已读网页保留，可继续这次查找；无需提高网页读取上限。', DISCOVERY_INTERRUPTED: '后台重启使任务中断。已读来源仍保留，可手动继续。', DISCOVERY_TIME_LIMIT: '本次查找已达时间上限，已读来源保留，可手动继续。', DISCOVERY_DIRECTORY_REFRESH: '原名单混入了网站栏目。点击继续，重新读取官网教师名单。', DISCOVERY_AUDIT_REQUIRED: '此记录需要按新的证据标准复核。点击继续开始审核。', DISCOVERY_AUDIT_INVALID: '审核结果未通过校验。可以继续本次查找，重新审核已保存的证据。', DISCOVERY_LIMIT_REACHED: '正在处理的任务已达上限，请等已有任务完成后再试。', DISCOVERY_NOT_RESUMABLE: '这份任务无法继续，请查看现有结果或新建一次查找。', DISCOVERY_PAGE_LIMIT_INCREASE_REQUIRED: '请手动提高基础网页读取上限后再继续。', MODEL_BUDGET_REACHED: '本次模型调用已达上限，已读来源仍保留。', QUEUE_UNAVAILABLE: '任务已保存，但后台队列暂不可用，稍后可继续。', PROFILE_NOT_FOUND: '请先确认一版研究画像，再开始查找。', REQUEST_CONFLICT: '请求编号已用于其他条件，请重新发起。', DISCOVERY_NOT_FOUND: '没有找到这份任务，请从历史记录选择。' };
  return errors[code] || (error instanceof ApiError && error.status === 401 ? '登录已过期，请重新登录。' : '暂时无法完成请求。可刷新记录，已保存的结果不会丢失。');
}
