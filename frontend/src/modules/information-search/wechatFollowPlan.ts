import type { components } from './api.generated';

type Follow = components['schemas']['Follow'];
type Account = components['schemas']['FollowedAccount'];
export type BatchResult = {
  name: string;
  match?: components['schemas']['WechatAccountMatch'];
  message?: string;
  verificationUrl?: string;
  retryByName?: boolean;
  savedId?: string;
  excluded?: boolean;
};

const requestPrefix = /^(?:请)?(?:帮我|给我|我要|我想)?(?:批量|同时|一起)?(?:关注|订阅|添加)(?:一下)?[ \u3000]*(?:以下|这些)?(?:微信公众号|公众号)?[：: \u3000]*/u;

export function isNameList(text: string) {
  const value = text.trim();
  return !/^https?:\/\//iu.test(value) && (requestPrefix.test(value) || /[、，,；;\r\n]/u.test(value));
}

export function batchNames(text: string) {
  const value = text.trim().normalize('NFC');
  if (!value) return [];
  const request = requestPrefix.test(value);
  const body = request ? value.replace(requestPrefix, '').replace(/[。！!]$/u, '') : value;
  // Keep 和 inside names such as 协和医学院. Only split explicit separators.
  const pieces = body.split(/[、，,；;\r\n]+/u).map(line => line.trim()).filter(Boolean);
  if (!pieces.length) return [''];
  return pieces.map(name => name.replace(/^(?:微信)?公众号[ \u3000]*[:：][ \u3000]*/u, '')
    .replace(/^(?:“([^”]+)”|「([^」]+)」|《([^》]+)》)$/u, '$1$2$3').trim());
}

export function invalidName(name: string) {
  return name.length < 2 || name.length > 96 || /[\p{Cc}\p{Cf}\p{Zl}\p{Zp}:：@\\/]|www\.|微信聊天记录/iu.test(name);
}

export function accountStatus(follow?: Follow) {
  if (!follow) return '关注记录待刷新';
  if (follow.verification) return follow.verification.rechecking ? '已关注，正在查新' : '已关注，暂未读到原文';
  if (follow.recurring_enabled) return '已关注，持续更新中';
  if (!follow.enabled && (follow.last_checked != null || follow.error)) return '已关注，已暂停更新';
  return '已关注，未启用持续更新';
}

export function planFollows(rows: BatchResult[], follows: Follow[], accounts: Account[]) {
  const byId = new Map(follows.map(item => [item.id, item]));
  const byTarget = new Map(accounts.map(item => [item.target, item.id]));
  const ready: BatchResult[] = [];
  const selectable = new Set<BatchResult>();
  const labels = rows.map(row => {
    const saved = row.savedId && byId.get(row.savedId);
    if (saved) return accountStatus(saved);
    if (!row.match) return row.message;
    // Identical display names are not proof of an existing subscription.
    const target = 'biz:' + row.match.publisher_id;
    const id = byTarget.get(target);
    const existing = id ? byId.get(id) : undefined;
    if (existing?.platform === 'wechat') return accountStatus(existing);
    if (row.verificationUrl) return row.message;
    selectable.add(row);
    if (row.excluded) return '本次跳过';
    ready.push(row);
    return row.message ?? '可关注';
  });
  return { ready, labels, selectable, count: ready.length };
}

export async function submitFollows(
  rows: BatchResult[], follows: Follow[], accounts: Account[],
  post: (match: NonNullable<BatchResult['match']>) => Promise<{ id: string }>,
  failure: (error: unknown) => Pick<BatchResult, 'message' | 'verificationUrl'>,
  publicOriginal: (url: string) => string | undefined = url => url,
) {
  const ready = new Set(planFollows(rows, follows, accounts).ready);
  const result = rows.slice();
  for (const [index, row] of rows.entries()) {
    if (!ready.has(row) || !row.match) continue;
    try {
      const { id } = await post(row.match);
      result[index] = { name: row.name, match: row.match, savedId: id };
    } catch (error) {
      const details = failure(error);
      result[index] = { ...row, message: details.message,
        verificationUrl: details.verificationUrl === publicOriginal(row.match.url) ? details.verificationUrl : undefined };
    }
  }
  return result;
}
