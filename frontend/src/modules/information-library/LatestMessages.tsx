import { Skeleton } from '../../shared/Skeleton';
import { ArrowUpRight, Inbox, NotebookText } from 'lucide-react';
import { useEffect, useRef } from 'react';
import { Link } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { request, ApiError } from '../../shared/http';
import type { components } from '../information-messages/api.generated';
import type { FollowState } from '../notices/api';

type Latest = components['schemas']['Latest'];
type Summary = components['schemas']['Summary'];
function noticeStatus(state?: FollowState) {
  if (!state?.targets?.length) return '';
  if (state.running) return '正在检查院校公告…';
  if (!state.enabled || !state.periodic) return '院校定时检查未开启';
  if (state.last_error === 'FOLLOW_OFFICIAL_ONLY_UNAVAILABLE') return '请重新选择官网栏目';
  const failed = state.targets.filter(target => target.last_error);
  if (failed.length) return failed.map(target => target.school + target.department).join('、') + '部分页面未读完';
  if (state.last_error) return '上次检查未完成';
  if (!state.last_attempt_at) return '等待首次检查';
  const checkedAt = (value: string) => new Date(value).toLocaleString('zh-CN', {
    timeZone:'Asia/Shanghai', month:'numeric', day:'numeric', hour:'2-digit', minute:'2-digit',
  });
  return '上次检查 ' + checkedAt(state.last_attempt_at) +
    (state.next_check_at ? ' · 下次检查 ' + checkedAt(state.next_check_at) : '');
}

export default function LatestMessages({ owner, channel, following, onManage, onRefresh, onNoticeSettings, waitingForSettings }: {
  owner: string; channel: 'official' | 'wechat'; following?: FollowState; onRefresh?: () => void;
  onManage: () => void;
  onNoticeSettings?: () => void;
  waitingForSettings?: boolean;
}) {
  const feed = useQuery({
    queryKey: ['latest-messages', owner, channel],
    retry: false, queryFn: async ({signal}) => {
      const data = await request<Latest>('/information-messages/latest?channel=' + channel, {signal, expectedUser: owner});
      if (!Array.isArray(data?.items) || (data.items.length && typeof data.version !== 'string')
          || data.items.some(item => typeof item?.title !== 'string' || typeof item.source !== 'string'
            || (channel === 'wechat' && typeof item.received !== 'string'))) throw new Error('消息读取失败。');
      return data;
    },
    refetchInterval: 60000,
  });
  const data = feed.data;
  const refetch = feed.refetch;
  const previous = useRef(following);
  useEffect(() => {
    const before = previous.current;
    previous.current = following;
    // The status poll can finish almost a minute before the next feed poll.
    if (following && before && !following.running &&
        (before.running || before.last_attempt_at !== following.last_attempt_at)) void refetch();
  }, [following, refetch]);
  const titlesOnly = channel === 'official' && !!following?.official_only;
  const summary = useQuery({
    queryKey: ['latest-summary', owner, channel, data?.day, data?.version, titlesOnly],
    queryFn: ({signal}) => request<Summary>('/information-messages/latest/summary?version=' + data!.version + '&channel=' + channel, { method: 'POST', signal, expectedUser: owner }),
    enabled: !!data?.items.length && !titlesOnly && !waitingForSettings,
    staleTime: Infinity,
    retry: false,
  });
  const recovered = useRef<string | null>(null);
  const changed = summary.error instanceof ApiError && summary.error.code === 'DIGEST_CHANGED';
  useEffect(() => {
    if (summary.isSuccess || !data?.items.length) recovered.current = null;
    // A delivery during summarization invalidates the version. Refresh once;
    // leave the manual retry available if the next version also changes.
    else if (changed && recovered.current !== channel) {
      recovered.current = channel;
      void refetch();
    }
  }, [summary.isSuccess, data?.items.length, changed, channel, refetch]);
  const retry = () => {
    if (summary.error instanceof ApiError && summary.error.status === 409) void feed.refetch();
    else void summary.refetch();
  };
  const wechat = channel === 'wechat';
  const hasKeywordPush = data?.items.some(item => ['diandian','xiaohongshu','zhihu','web'].includes(item.platform));
  const groups = new Map<string, Latest['items']>();
  for (const item of data?.items ?? []) {
    const key = wechat ? item.source : '';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(item);
  }
  return <section className="digest-latest" aria-labelledby="latest-title">
    <div className="digest-edition">
      <h2 id="latest-title">{wechat ? (hasKeywordPush ? '最新动态' : '公众号动态') : '最新消息'}</h2>
      {!!data?.items.length && <small>{data.items.length} 条动态</small>}
      <button type="button" className="text-link" disabled={feed.isFetching}
        onClick={() => { onRefresh?.(); void feed.refetch(); }}>{feed.isFetching ? '刷新中…' : '刷新消息'}</button>
    </div>
    {following && !wechat && <div className="digest-notice-status">
      {titlesOnly && <small>只收官网更新</small>}
      {noticeStatus(following) && <small role="status">{noticeStatus(following)}</small>}
      {onNoticeSettings && !following.running && <button type="button" className="text-link" onClick={onNoticeSettings}>
        {!following.targets?.length ? '添加院校关注' : following.enabled && following.periodic ? '调整检查时间' : '设置定时检查'}
      </button>}
    </div>}
    {feed.isError && <p role="alert">{data ? '刷新失败，已保留上次消息。' : '消息读取失败，请刷新消息。'}</p>}
    {feed.isPending ? <div role="status"><p>正在读取消息…</p><Skeleton height="var(--space-16)" /><Skeleton height="var(--space-16)" /></div>
      : !data ? null
      : !data.items.length ? <div className="digest-empty">
          <Inbox size={32} strokeWidth={1.4} aria-hidden="true" />
          <p>{wechat ? '还没有收到公众号或关键词推送。' : '今天暂无入箱公告。'}</p>
          <div className="information-actions">
            <button type="button" className="text-link" onClick={onManage}>管理关注</button>
            <Link to={wechat ? '/research/messages?digest=messages&tools=wechat' : '/research/messages?digest=official&tools=notices'}>
              {wechat ? '查看消息记录' : '查找院校公告'}
            </Link>
          </div>
        </div>
      : <div className="digest-reading">
          <div className="digest-headlines">{Array.from(groups, ([source, items]) => <div key={source}>
            {wechat && <h3>{source}</h3>}
            <ul>{items.map(item => <li key={JSON.stringify([item.url,item.source,item.title])}>
              {item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}<ArrowUpRight size={15} aria-hidden="true" /></a> : <span>{item.title}</span>}
              <div className="digest-byline">
                {!wechat && <span>{item.source}</span>}
                {item.received && <time dateTime={item.received}>{item.received.slice(0, 10)}</time>}
                {wechat && <span>{item.platform === 'wechat' ? '收录' : '推送'}</span>}
              </div>
            </li>)}</ul>
          </div>)}</div>
          {!titlesOnly && !waitingForSettings && (summary.isPending || summary.isError || !!summary.data?.text) &&
            <aside className="digest-overview" aria-label="本期摘要">
              <h3><NotebookText size={17} aria-hidden="true" />本期摘要</h3>
              {summary.isPending || (changed && feed.isFetching)
                ? <div role="status"><p>正在总结…</p><Skeleton /><Skeleton /></div>
                : summary.isError ? <p>总结暂时不可用。<button className="text-link" onClick={retry}>重试</button></p>
                : <p>{summary.data.text}</p>}
            </aside>}
        </div>}
  </section>;
}
