import type { components } from './api.generated';

type Follow = components['schemas']['Follow'];
type Account = components['schemas']['FollowedAccount'];
export type BatchResult = {
  name: string;
  match?: components['schemas']['WechatAccountMatch'];
  message?: string;
  verificationUrl?: string;
  savedId?: string;
};

// Store.add counts every listed follow across platforms, including paused rows.
export const followLimit = 5;
export const fullMessage = '关注名额已满。移除一项后可继续，暂停不释放名额。';

export function accountStatus(follow?: Follow) {
  if (!follow) return '关注记录待刷新';
  if (follow.verification) return follow.verification.rechecking ? '已关注，正在查新' : '已关注，待验证';
  if (follow.recurring_enabled) return '已关注，持续更新中';
  if (!follow.enabled && (follow.last_checked != null || follow.error)) return '已关注，已暂停更新';
  return '已关注，未启用持续更新';
}

export function planFollows(rows: BatchResult[], follows: Follow[], accounts: Account[]) {
  const free = Math.max(0, followLimit - follows.length);
  const ready: BatchResult[] = [];
  let waiting = 0;
  const labels = rows.map(row => {
    const saved = row.savedId && follows.find(item => item.id === row.savedId);
    if (saved) return accountStatus(saved);
    if (!row.match) return row.message;
    // Identical display names are not proof of an existing subscription.
    const target = 'biz:' + row.match.publisher_id;
    const id = accounts.find(account => account.target === target)?.id;
    const existing = follows.find(follow => follow.platform === 'wechat' && follow.id === id);
    if (existing) return accountStatus(existing);
    if (row.verificationUrl) return row.message;
    ready.push(row);
    if (ready.length > free) {
      waiting++;
      return '待空出名额';
    }
    return row.message ?? '可关注';
  });
  return { ready, waiting, labels, count: ready.length - waiting };
}

export async function submitFollows(
  rows: BatchResult[], follows: Follow[], accounts: Account[],
  post: (match: NonNullable<BatchResult['match']>) => Promise<{ id: string }>,
  failure: (error: unknown) => Pick<BatchResult, 'message' | 'verificationUrl'> & { full?: boolean },
  publicOriginal: (url: string) => string | undefined = url => url,
) {
  const { ready, count } = planFollows(rows, follows, accounts);
  const ids = new Set(follows.map(item => item.id));
  const result = rows.slice();
  let remaining = count;
  for (const row of ready) {
    if (!remaining || !row.match) break;
    const index = rows.indexOf(row);
    try {
      const { id } = await post(row.match);
      // An institutional alias can only be resolved by the server.
      if (!ids.has(id)) remaining--;
      ids.add(id);
      result[index] = { name: row.name, match: row.match, savedId: id };
    } catch (error) {
      const { full, ...details } = failure(error);
      result[index] = { ...row, message: details.message,
        verificationUrl: details.verificationUrl === publicOriginal(row.match.url) ? details.verificationUrl : undefined };
      if (full) break;
      if (!details.verificationUrl) remaining--;
    }
  }
  return result;
}
