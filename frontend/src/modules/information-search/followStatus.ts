import type { components } from './api.generated';

export function followStatus(follow: components['schemas']['Follow']) {
  if (follow.enabled) return { label: '已启用', action: '暂停' };
  if (follow.last_checked !== null || follow.error) return { label: '已暂停', action: '恢复' };
  return { label: '未启用', action: '启用' };
}
