import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { request, ApiError, errorMessage } from '../../shared/http';
import type { components } from '../information-messages/api.generated';

type Latest = components['schemas']['Latest'];
type Summary = components['schemas']['Summary'];

export default function LatestMessages({ owner, channel }: { owner: string; channel: 'official' | 'wechat' }) {
  const cache = useQueryClient();
  const collect = useMutation({
    mutationFn: (id: number) => request<{added: boolean}>(`/information-search/wechat-articles/${id}/inbox`, {method: 'POST', expectedUser: owner}),
    onSuccess: async () => {
      await Promise.all([
        cache.invalidateQueries({queryKey: ['latest-messages', owner, 'wechat']}),
        cache.invalidateQueries({queryKey: ['information-messages', 'wechat-inbox']}),
      ]);
    },
  });
  const feed = useQuery({
    queryKey: ['latest-messages', owner, channel],
    queryFn: () => request<Latest>('/information-messages/latest?channel=' + channel),
    refetchInterval: 60000,
  });
  const data = feed.data;
  const summary = useQuery({
    queryKey: ['latest-summary', owner, channel, data?.day, data?.version],
    queryFn: () => request<Summary>('/information-messages/latest/summary?version=' + data!.version + '&channel=' + channel, { method: 'POST' }),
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
    {feed.isPending ? <p role="status">正在读取消息…</p>
      : feed.isError ? <p role="alert">消息读取失败。<button className="text-link" onClick={() => void feed.refetch()}>重试</button></p>
      : !data?.items.length ? <p>{wechat ? '还没有收录的公众号文章。' : '今天还没有收到新消息。'}</p>
      : <><div className="digest-overview">{summary.isPending ? <p role="status">正在总结…</p>
        : summary.isError ? <p>总结暂时不可用。<button className="text-link" onClick={retry}>重试</button></p>
        : <p>{summary.data.text}</p>}</div>
        {Array.from(groups, ([source, items]) => <div key={source}>{wechat && <h3>{source}</h3>}<ul>{items.map(item => <li key={JSON.stringify([item.url,item.source,item.title])}>
          {item.url ? <a href={item.url} target="_blank" rel="noopener noreferrer">{item.title}</a> : <span>{item.title}</span>}
          <small>{wechat ? item.received.slice(0, 10) + (item.platform === 'diandian' ? ' 推送' : ' 收录') : item.source}</small>
          {wechat && item.article_id != null && (item.in_inbox ? <small>已在收件箱</small>
            : <button type="button" className="text-link" disabled={collect.isPending}
                onClick={() => collect.mutate(item.article_id!)}>收进收件箱</button>)}
        </li>)}</ul></div>)}
        {collect.isError && <p role="alert">{errorMessage(collect.error)}</p>}
      </>}
  </section>;
}
