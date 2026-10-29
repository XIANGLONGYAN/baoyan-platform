import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';

export type User = components['schemas']['UserRead'];
export type Profile = components['schemas']['ProfileRead'];
export type ProfileUpdate = components['schemas']['ProfileUpdate'];
export type AuthConfig = components['schemas']['AuthConfig'];

export const currentUser = (signal?: AbortSignal) => request<User>('/auth/me', { signal });
export const authConfig = (signal?: AbortSignal) => request<AuthConfig>('/auth/config', { signal });
export const login = (email: string, password: string) => request<void>('/auth/login', {
  method: 'POST', body: new URLSearchParams({ username: email.trim(), password }),
});
export const logout = () => request<void>('/auth/logout', { method: 'POST' });
export const register = (body: components['schemas']['UserCreate']) =>
  request<User>('/auth/register', { method: 'POST', body: JSON.stringify(body) });
export const sendVerification = (email: string) => request<void>('/auth/request-verify-token', { method: 'POST', body: JSON.stringify({ email: email.trim() }) });
export const verifyEmail = (token: string) => request<User>('/auth/verify', { method: 'POST', body: JSON.stringify({ token }) });
export const forgotPassword = (email: string) => request<void>('/auth/forgot-password', { method: 'POST', body: JSON.stringify({ email: email.trim() }) });
export const resetPassword = (token: string, password: string) => request<void>('/auth/reset-password', { method: 'POST', body: JSON.stringify({ token, password }) });
export const getProfile = (signal?: AbortSignal) => request<Profile>('/account/profile', { signal });
export const saveProfile = (body: ProfileUpdate) => request<Profile>('/account/profile', { method: 'PATCH', body: JSON.stringify(body) });

const messages: Record<string, string> = {
  REGISTRATION_CLOSED: '当前为团队内测，请联系管理员开通账号。',
  REGISTER_USER_ALREADY_EXISTS: '这个邮箱已经注册，可以直接登录或找回密码。',
  REGISTER_INVALID_PASSWORD: '密码需要 10 至 128 个字符，请修改后重试。',
  LOGIN_BAD_CREDENTIALS: '邮箱或密码不正确，请检查后重试。',
  LOGIN_USER_NOT_VERIFIED: '请先验证邮箱，再登录工作台。你可以在下方重新发送验证邮件。',
  INVITE_CODE_INVALID: '邀请码不正确，请向邀请你的人确认后重试。',
  VERIFY_USER_BAD_TOKEN: '验证链接无效或已过期，请重新发送验证邮件。',
  VERIFY_USER_ALREADY_VERIFIED: '这个邮箱已经验证，可以直接登录。',
  RESET_PASSWORD_BAD_TOKEN: '重置链接无效或已过期，请重新申请找回密码。',
  RESET_PASSWORD_INVALID_PASSWORD: '密码需要 10 至 128 个字符，请修改后重试。',
};
export function accountError(error: unknown): string {
  if (error instanceof ApiError) {
    if (messages[error.code]) return messages[error.code];
    if (error.status === 429) return '操作较频繁，请稍等片刻再试。';
    if (error.status === 422) return '填写的内容不符合要求，请检查邮箱、密码及各项长度。';
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 403) return '当前请求未被允许，请从工作台的正常网址重新打开。';
  }
  return '暂时无法完成操作。请检查网络连接，然后重试。';
}
