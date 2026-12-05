import { Link } from 'react-router';
import { Skeleton } from '../../shared/Skeleton';
import { Card } from '../../shared/Card';
import { useQuery } from '@tanstack/react-query';
import { request, ApiError } from '../../shared/http';
import type { components } from '../information-messages/api.generated';

type Latest = components['schemas']['Latest'];
type Summary = components['schemas']['Summary'];
export default function LatestMessages({ owner, channel }: { owner: string; channel: 'official' | 'wechat' }) {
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
    <h2 id="latest-title">{wechat ? (hasDiandian ? '公众号与点点动态' : '公众号动态') : '最新消息'}</h2>
    {feed.isPending ? <div role="status"><p>正在读取消息…</p><Skeleton height="var(--space-16)" /><Skeleton height="var(--space-16)" /></div>
      : feed.isError ? <p role="alert">消息读取失败。<button className="text-link" onClick={() => void feed.refetch()}>重试</button></p>
      : !data?.items.length ? <div className="digest-empty"><p>{wechat ? '还没有收录的公众号文章。' : '今天还没有收到新消息。'}</p><Link to={wechat ? '/research/messages?digest=messages&tools=wechat' : '/research/messages?digest=official&tools=notices'}>管理关注</Link></div>
      : <><Card className="digest-overview">{summary.isPending ? <div role="status"><p>正在总结…</p><Skeleton /><Skeleton /></div>
        : summary.isError ? <p>总结暂时不可用。<button className="text-link" onClick={retry}>重试</button></p>
        : <p>{summary.data.text}</p>}</Card>
        {Array.from(groups, ([source, items]) => <div key={source}>{wechat && <h3>{source}</h3>}<ul>{items.map(item => <li key={JSON.stringify([item.url,item.source,item.title])}>
          {item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a> : <span>{item.title}</span>}
          <small>{wechat ? item.received.slice(0, 10) + (item.platform === 'diandian' ? ' 推送' : ' 收录') : item.source}</small><time dateTime={item.received}>{!wechat && item.received.slice(0, 10)}</time>
        </li>)}</ul></div>)}
      </>}
  </section>;
}
