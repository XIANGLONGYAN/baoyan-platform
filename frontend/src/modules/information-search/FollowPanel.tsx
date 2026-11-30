import { followStatus } from './followStatus';
import { LinkBookmark } from '../information-library/Organization';
import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { errorMessage, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import type { components } from './api.generated';

type FollowInput = components['schemas']['FollowInput'];
type FollowList = components['schemas']['FollowList'];
type Candidate = { name: string; school: string; department: string; index: number };
const path = '/information-search/follows';
export const sourceFollowsKey = ['information-follows', 'management'];
function showDate(seconds: number) {
  return formatDate(new Date(seconds * 1000).toISOString());
}

export default function FollowPanel({ discovery, candidates, initialOpen=false, embedded=false, wechatOnly=false }: { discovery: string; candidates: Candidate[]; initialOpen?: boolean; embedded?: boolean; wechatOnly?: boolean }) {
  const [opened, setOpened] = useState(initialOpen);
  const [account, setAccount] = useState('');
  const [candidate, setCandidate] = useState('');
  const [zhihuQuery, setZhihuQuery] = useState('');
  const cache = useQueryClient();
  const data = useQuery({ queryKey: sourceFollowsKey, queryFn: () => request<FollowList>(path), enabled: opened || embedded, refetchInterval: 60000 });
  const changed = () => cache.invalidateQueries({ queryKey: ['information-follows'] });
  const add = useMutation({
    mutationFn: (body: FollowInput) => request(path, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: changed,
  });
  const toggle = useMutation({
    mutationFn: ({ id, enabled }: { id: string; enabled: boolean }) => request(`${path}/${id}`, {
      method: 'PATCH', body: JSON.stringify({ enabled }),
    }),
    onSuccess: changed,
  });
  const remove = useMutation({
    mutationFn: (id: string) => request(`${path}/${id}`, { method: 'DELETE' }),
    onSuccess: changed,
  });
  const error = add.error || toggle.error || remove.error;
  const follows = data.data?.follows.filter(follow => !wechatOnly || follow.platform === 'wechat') ?? [];
  const content = <>
    <p><Link to="/notices">查看院校官网订阅</Link></p>
    {data.isPending && <p role="status">正在读取关注列表…</p>}
    {data.isError && <p role="alert">{errorMessage(data.error)}</p>}
    {data.data && <>
      <div className="information-filters">
        <label>高校或院系公众号
          <select value={account} onChange={e => setAccount(e.target.value)}>
            <option value="">选择账号</option>
            {data.data.accounts.map(item => <option value={item.id} key={item.id}>{item.label}</option>)}
          </select>
        </label>
        <button type="button" className="button button--secondary" disabled={!account || add.isPending}
          onClick={() => add.mutate({ platform: 'wechat', account })}>添加公众号关注</button>
      </div>
      {!wechatOnly && (candidates.length > 0 ? <div className="information-filters">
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
      </div> : <p><Link to="/mentor-library">查阅导师库</Link></p>)}
      {!wechatOnly && <>
        <div className="information-filters">
          <label>知乎关注关键词
            <input value={zhihuQuery} maxLength={96} placeholder="例如：天津大学 夏令营 面经"
              onChange={event => setZhihuQuery(event.target.value)} />
          </label>
          <button type="button" className="button button--secondary" disabled={zhihuQuery.trim().length < 2 || add.isPending}
            onClick={() => add.mutate({ platform: 'zhihu', query: zhihuQuery.trim() })}>添加知乎关注</button>
        </div>
        <p>可输最多六个以空格隔开的词。相关知乎线索会进入<Link to="/research/messages">关注与消息</Link>，可打开原链接核对。</p>
      </>}
      {error && <p role="alert">{errorMessage(error)}</p>}
      {add.isSuccess && <p role="status">关注已保存，可在列表启用。</p>}
      {follows.length === 0 && <p>{wechatOnly ? '还没有关注的公众号。' : '还没有关注的对象。'}</p>}
      {follows.map(follow => <article className="wechat-result" key={follow.id}>
        <h3>{follow.label}</h3>
        <p>{follow.platform === 'wechat' ? '微信公众号' : follow.platform === 'zhihu' ? '知乎索引线索' : '小红书公开证据'} · {followStatus(follow).label}</p>
        <div className="information-actions">
          {follow.updates_available && <button type="button" className="button button--secondary" disabled={toggle.isPending || remove.isPending}
            onClick={() => toggle.mutate({ id: follow.id, enabled: !follow.enabled })}>{followStatus(follow).action}</button>}
          <button type="button" className="button button--secondary" disabled={remove.isPending || toggle.isPending}
            onClick={() => { if (window.confirm('移除此关注和已发现的历史链接？')) remove.mutate(follow.id); }}>移除</button>
        </div>
        {follow.evidence.length > 0 && <ul>{follow.evidence.map(item => <li key={item.url}>
          <a href={item.url} target="_blank" rel="noreferrer">{item.title}</a>
          <LinkBookmark url={item.url} title={item.title} excerpt={item.excerpt ?? undefined}/>
          <p>{item.excerpt}</p><small>{follow.platform === 'zhihu' && '索引摘要 · '}发现于 {showDate(item.found)}</small>
        </li>)}</ul>}
      </article>)}
    </>}
  </>;
  return embedded ? content : <details open={opened} className="information-summary" onToggle={event => setOpened(event.currentTarget.open)}>
    <summary>{wechatOnly ? '公众号关注与近期文章' : '定时关注与近期来源'}</summary>{content}
  </details>;
}
