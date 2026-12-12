import { Skeleton } from '../../shared/Skeleton';
import { ArrowUpRight, Inbox, NotebookText } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { request, ApiError } from '../../shared/http';
import type { components } from '../information-messages/api.generated';

type Latest = components['schemas']['Latest'];
type Summary = components['schemas']['Summary'];
export default function LatestMessages({ owner, channel, onManage }: { owner: string; channel: 'official' | 'wechat'; onManage: () => void }) {
  const feed = useQuery({
    queryKey: ['latest-messages', owner, channel],
    queryFn: ({signal}) => request<Latest>('/information-messages/latest?channel=' + channel, {signal, expectedUser: owner}),
    refetchInterval: 60000,
  });
  const data = feed.data;
  const summary = useQuery({
    queryKey: ['latest-summary', owner, channel, data?.day, data?.version],
    queryFn: ({signal}) => request<Summary>('/information-messages/latest/summary?version=' + data!.version + '&channel=' + channel, { method: 'POST', signal, expectedUser: owner }),
    enabled: !!data?.items.length,
    staleTime: Infinity,
    retry: false,
  });
  const retry = () => {
    if (summary.error instanceof ApiError && summary.error.status === 409) void feed.refetch();
    else void summary.refetch();
  };
  const wechat = channel === 'wechat';
  const hasDiandian = data?.items.some(item => item.platform === 'diandian');
  const groups = new Map<string, Latest['items']>();
  for (const item of data?.items ?? []) {
    const key = wechat ? item.source : '';
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(item);
  }
  return <section className="digest-latest" aria-labelledby="latest-title">
    <div className="digest-edition">
      <h2 id="latest-title">{wechat ? (hasDiandian ? '公众号与点点动态' : '公众号动态') : '最新消息'}</h2>
      {!!data?.items.length && <small>{data.items.length} 条动态</small>}
    </div>
    {feed.isPending ? <div role="status"><p>正在读取消息…</p><Skeleton height="var(--space-16)" /><Skeleton height="var(--space-16)" /></div>
      : feed.isError ? <p role="alert">消息读取失败。<button className="text-link" onClick={() => void feed.refetch()}>重试</button></p>
      : !data?.items.length ? <div className="digest-empty">
          <Inbox size={32} strokeWidth={1.4} aria-hidden="true" />
          <p>{wechat ? '还没有收录的公众号文章。' : '今天还没有收到新消息。'}</p>
          <button type="button" className="text-link" onClick={onManage}>管理关注</button>
        </div>
      : <div className="digest-reading">
          <div className="digest-headlines">{Array.from(groups, ([source, items]) => <div key={source}>
            {wechat && <h3>{source}</h3>}
            <ul>{items.map(item => <li key={JSON.stringify([item.url,item.source,item.title])}>
              {item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}<ArrowUpRight size={15} aria-hidden="true" /></a> : <span>{item.title}</span>}
              <div className="digest-byline">
                {!wechat && <span>{item.source}</span>}
                <time dateTime={item.received}>{item.received.slice(0, 10)}</time>
                {wechat && <span>{item.platform === 'diandian' ? '推送' : '收录'}</span>}
              </div>
            </li>)}</ul>
          </div>)}</div>
          <aside className="digest-overview" aria-label="本期摘要">
            <h3><NotebookText size={17} aria-hidden="true" />本期摘要</h3>
            {summary.isPending ? <div role="status"><p>正在总结…</p><Skeleton /><Skeleton /></div>
              : summary.isError ? <p>总结暂时不可用。<button className="text-link" onClick={retry}>重试</button></p>
              : <p>{summary.data.text}</p>}
          </aside>
        </div>}
  </section>;
}
