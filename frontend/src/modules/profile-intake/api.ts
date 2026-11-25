import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';

export type StudentProfile = components['schemas']['StudentProfile'];
export type ProfileRecord = components['schemas']['ProfileRead'];
export type ProfileStatus = components['schemas']['ProfileStatus'];
export type Issue = components['schemas']['Issue'];
export const getIntake = (signal?: AbortSignal, expectedUser?: string) => request<ProfileStatus>('/profile-intake', { signal, expectedUser });
/** Shared by the header, the questionnaire and the profile page so one fetch serves all three. */
export const profileStatusQuery = { queryKey: ['profile-intake'] as const, queryFn: ({ signal }: { signal: AbortSignal }) => getIntake(signal) };
export const recordVisit = () => request<void>('/profile-intake/original/visit', { method: 'POST' });
export const getRevision = (revision: number) => request<ProfileRecord>(`/profile-intake/revisions/${revision}`);
export const validateProfile = (student_profile: StudentProfile) => request<components['schemas']['ValidationRead']>('/profile-intake/validate', { method: 'POST', body: JSON.stringify(student_profile) });
export const saveDraft = (body: components['schemas']['DraftWrite']) => request<components['schemas']['DraftRead']>('/profile-intake/draft', { method: 'POST', body: JSON.stringify(body) });
export const confirmProfile = (body: components['schemas']['ProfileWrite'], expectedUser?: string) => request<ProfileRecord>('/profile-intake/confirm', { method: 'POST', body: JSON.stringify(body), expectedUser });

export function intakeError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 409) return '其他页面已更新这份资料。请先下载当前答案，再刷新读取最新内容，避免覆盖他人的更新。';
    if (error.code === 'PROFILE_INCOMPLETE') return '还有必填信息待确认，请返回检查。';
    if (error.status === 422) return '请检查填写格式：排名与总人数、成绩与计分制需要成对填写；数值须在有效范围内。';
    if (error.status === 413) return '资料超过单次保存上限，请减少长文本或结构化经历后重试。';
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 403) return '请从工作台正常地址打开后重试。';
  }
  return '暂时无法保存或读取资料。当前答案仍在页面中，可以下载备份后重试。';
}
