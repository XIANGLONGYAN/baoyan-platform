import type { components } from './api.generated';

export function followStatus(follow: components['schemas']['Follow']) {
  if (follow.baseline_ready) return { label: '首次核验已完成', action: '' };
  if (follow.enabled) return { label: '已启用', action: '暂停' };
  if (follow.platform === 'zhihu') return { label: follow.error ? '已暂停' : '未启用', action: '启用' };
  if (follow.last_checked !== null || follow.error) return { label: '已暂停', action: '恢复' };
  return { label: '未启用', action: '启用' };
}
