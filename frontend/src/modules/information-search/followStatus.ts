import type { components } from './api.generated';

export function followCadence(seconds: number) {
  if (seconds % 86400 === 0) return seconds === 86400 ? '每日检查' : `每${seconds / 86400}天检查`;
  if (seconds % 3600 === 0) return `每${seconds / 3600}小时检查`;
  return `每${Math.ceil(seconds / 60)}分钟检查`;
}

export const wechatRateLimitMessage = '微信暂时限制文章读取，已延后重试';

export function followNextCheck(due: number | null) {
  return due === null ? '' : `下次检查：${new Date(due * 1000).toLocaleString('zh-CN')}`;
}

export function followStatus(follow: components['schemas']['Follow']) {
  if (follow.baseline_ready && !follow.recurring_enabled) return { label: '首次核验已完成', action: '' };
  if (follow.enabled && follow.error === 'WERSS_RATE_LIMITED') return { label: '已启用 · 已延后重试', action: '暂停' };
  if (follow.enabled) return { label: follow.platform === 'wechat' ? `已启用 · ${follow.recurring_enabled ? '每日12:00开始依次检查' : followCadence(follow.check_interval_seconds)}` : '已启用', action: '暂停' };
  if (follow.platform === 'zhihu') return { label: follow.error ? '已暂停' : '未启用', action: '启用' };
  if (follow.last_checked !== null || follow.error) return { label: '已暂停', action: '恢复' };
  return { label: '未启用', action: '启用' };
}
