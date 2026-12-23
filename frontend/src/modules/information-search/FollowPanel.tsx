import { followStatus } from './followStatus';
import { useState } from 'react';
import { useAuth } from '../accounts/AuthProvider';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { errorMessage, request } from '../../shared/http';
import { immediateWrite, offlineWrite } from './immediateWrite';
import type { components } from './api.generated';

type FollowInput = components['schemas']['FollowInput'];
type FollowList = components['schemas']['FollowList'];
type Candidate = { name: string; school: string; department: string; index: number };
const path = '/information-search/follows';

export const sourceFollowsKey = ['information-follows', 'management'];

export async function fetchSourceFollows(signal: AbortSignal, expectedUser?: string) {
  const data = await request<FollowList>(path, { signal, expectedUser });
  if (!Array.isArray(data?.follows) || data.follows.some(row =>
    !row || typeof row.id !== 'string' || !Array.isArray(row.evidence))) {
    throw new Error('关注列表读取失败。');
  }
  return data;
}

export default function FollowPanel({ discovery, candidates, initialOpen = false, embedded = false }: {
  discovery: string; candidates: Candidate[]; initialOpen?: boolean; embedded?: boolean;
}) {
  const owner = useAuth().user?.id;
  const [opened, setOpened] = useState(initialOpen);
  const [zhihuQuery, setZhihuQuery] = useState('');
  const [candidate, setCandidate] = useState('');
  const cache = useQueryClient();
  const data = useQuery({
    queryKey: sourceFollowsKey,
    queryFn: ({ signal }) => fetchSourceFollows(signal, owner),
    enabled: opened || embedded,
    refetchInterval: 60000,
  });
  const changed = () => cache.invalidateQueries({ queryKey: ['information-follows'] });
  const add = useMutation({
    ...immediateWrite,
    mutationFn: (body: FollowInput) => request(path, { method: 'POST', expectedUser: owner, body: JSON.stringify(body) }),
    onSuccess: changed,
  });
  const toggle = useMutation({
    ...immediateWrite,
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => request(`${path}/${id}`, {
      method: 'PATCH', expectedUser: owner, body: JSON.stringify({ enabled }),
    }),
    onSuccess: changed,
  });
  const remove = useMutation({
    ...immediateWrite,
    mutationFn: (id: string) => request(`${path}/${id}`, { method: 'DELETE', expectedUser: owner }),
    onSuccess: changed,
  });
  const follows = data.data?.follows.filter(follow => follow.platform !== 'wechat') ?? [];
  const error = add.error || toggle.error || remove.error;
  const content = <>
    {!embedded && <p><Link to="/notices">查看院校官网订阅</Link></p>}
    {data.isPending && <p role="status">正在读取关注列表…</p>}
    {data.isError && <p role="alert">{errorMessage(data.error)}{' '}
      <button type="button" disabled={data.isFetching} onClick={() => void data.refetch()}>
        {data.isFetching ? '正在读取关注列表…' : '重试读取关注列表'}
      </button>
    </p>}
    {!embedded && candidates.length > 0 ? <div className="information-filters">
      <label>小红书导师证据
        <select value={candidate} onChange={e => setCandidate(e.target.value)}>
          <option value="">选择报告中的导师</option>
          {candidates.map(item => <option key={item.index} value={item.index}>{item.school} · {item.department} · {item.name}</option>)}
        </select>
      </label>
      <button type="button" className="button button--secondary" disabled={candidate === '' || add.isPending}
        onClick={() => add.mutate({ platform: 'xiaohongshu', discovery_id: discovery, candidate_index: Number(candidate) })}>
        添加导师关注
      </button>
    </div> : !embedded && <p><Link to="/mentor-library">查阅导师库</Link></p>}
    {!embedded && <div className="information-filters">
      <label>知乎关注关键词
        <input value={zhihuQuery} maxLength={96} placeholder="例如：天津大学 夏令营 面经"
          onChange={event => setZhihuQuery(event.target.value)} />
      </label>
      <button type="button" className="button button--secondary" disabled={zhihuQuery.trim().length < 2 || add.isPending}
        onClick={() => add.mutate({ platform: 'zhihu', query: zhihuQuery.trim() })}>添加知乎关注</button>
    </div>}
    {!embedded && <p>可输最多六个以空格隔开的词。相关知乎线索会进入<Link to="/research/messages">消息与记录</Link>，可打开原链接核对。</p>}
    {add.isSuccess && <p role="status">关注已保存，可在列表启用。</p>}
    {error && <p role="alert">{error === offlineWrite ? offlineWrite.message : errorMessage(error)}</p>}
    <h3>已关注对象{data.isSuccess ? `（${follows.length}）` : ''}</h3>
    {data.isSuccess && follows.length === 0 && <p>还没有关注的对象。</p>}
    {follows.map(follow => <article className="wechat-result" key={follow.id}>
      <h3>{follow.label}</h3>
      <p>{follow.platform === 'zhihu' ? '知乎索引线索' : '小红书公开证据'} · {follow.recurring_enabled ? '持续更新已启用' : followStatus(follow).label}</p>
      {follow.error && <p role="status">本次查新：{follow.error}</p>}
      <div className="information-actions">
        {follow.updates_available && <button type="button" className="button button--secondary" disabled={toggle.isPending || remove.isPending}
          onClick={() => toggle.mutate({ id: follow.id, enabled: !follow.enabled })}>{followStatus(follow).action || '切换'}</button>}
        <button type="button" className="button button--secondary" disabled={remove.isPending || toggle.isPending}
          onClick={() => { if (window.confirm('移除此关注和已发现的历史链接？')) remove.mutate(follow.id); }}>移除</button>
      </div>
      {follow.evidence.length > 0 && <ul>{follow.evidence.map(item => <li key={item.url}>
        <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
        <p>{item.excerpt}</p>
      </li>)}</ul>}
    </article>)}
  </>;
  return embedded ? content : <details open={opened} className="information-summary" onToggle={event => setOpened(event.currentTarget.open)}>
    <summary>定时关注与近期来源</summary>{content}
  </details>;
}
