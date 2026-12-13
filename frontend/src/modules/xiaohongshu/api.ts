import { useQuery } from '@tanstack/react-query';
import { request } from '../../shared/http';
import type { components } from './api.generated';

export type Task = components['schemas']['TaskRecord'];
export type TaskRequest = components['schemas']['ResearchRequest'];
export type Source = components['schemas']['SourceRecord'];
export type Capabilities = components['schemas']['WorkspaceCapabilities'];
export type LoginDemoQr = components['schemas']['LoginDemoQr'];

export const keys = {
  tasks: ['xhs', 'tasks'] as const,
  task: (id: string) => ['xhs', 'task', id] as const,
  capabilities: ['xhs', 'capabilities'] as const,
};

export const isActive = (task: Task | undefined) => task?.status === 'queued' || task?.status === 'running';
export const taskTitle = (task: Task) => task.request.question || task.request.keywords?.join('、') || '资料调研';

export const statusLabels: Record<Task['status'], string> = {
  queued: '等待开始', running: '进行中', succeeded: '已完成', partial: '部分完成',
  failed: '未完成', cancelled: '已停止', interrupted: '已中断',
};

export function useCapabilities() {
  return useQuery({ queryKey: keys.capabilities, queryFn: ({ signal }) => request<Capabilities>('/xhs/capabilities', { signal }),
    staleTime: 15_000, retry: false });
}

export function useTasks(limit = 20) {
  return useQuery({ queryKey: [...keys.tasks, limit], queryFn: ({ signal }) => request<Task[]>(`/xhs/tasks?limit=${limit}`, { signal }),
    refetchInterval: query => query.state.data?.some(isActive) ? 3000 : false, staleTime: 3000, retry: false });
}

export function useTask(id?: string) {
  return useQuery({ queryKey: keys.task(id || ''), enabled: Boolean(id),
    queryFn: ({ signal }) => request<Task>(`/xhs/tasks/${encodeURIComponent(id!)}`, { signal }),
    refetchInterval: query => isActive(query.state.data) ? 1500 : false, retry: false });
}

export const createTask = (body: TaskRequest, idempotencyKey: string) => request<Task>('/xhs/tasks', {
  method: 'POST', headers: { 'Idempotency-Key': idempotencyKey }, body: JSON.stringify(body),
});
export const cancelTask = (id: string) => request<Task>(`/xhs/tasks/${encodeURIComponent(id)}/cancel`, { method: 'POST' });
export const retryTaskAfterLogin = (id: string) => request<Task>(`/xhs/tasks/${encodeURIComponent(id)}/retry-login`, { method: 'POST' });
// HTTP Date and expires_at use the same server clock. Once received,
// keep elapsed time independent of PC clock skew and clock corrections.
export function qrDeadline(expiresAt?: number | null, serverDate?: number) {
  if (!expiresAt || !Number.isFinite(expiresAt)) return 0;
  return performance.now() + Math.min(expiresAt * 1000 - (serverDate ?? Date.now()), 240_000);
}

export async function getLoginDemoQr(id: string, replaceQr?: string) {
  let serverDate: number | undefined;
  const qr = await request<LoginDemoQr>(`/xhs/tasks/${encodeURIComponent(id)}/demo-login-qr${replaceQr ? `?replace_qr=${encodeURIComponent(replaceQr)}` : ''}`, { method: 'POST', onServerDate: value => { serverDate = value; } });
  return {...qr, deadline: qrDeadline(qr.expires_at, serverDate)};
}
