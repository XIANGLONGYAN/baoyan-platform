import PublisherTopics from './PublisherTopics';
import WechatFollowSchedule from './WechatFollowSchedule';
import { followStatus } from './followStatus';
import { LinkBookmark } from '../information-library/Organization';
import { useState } from 'react';
import { QRCodeSVG } from 'qrcode.react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link } from 'react-router';
import { ApiError, errorMessage, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import type { components } from './api.generated';

type FollowInput = components['schemas']['FollowInput'];
type FollowList = components['schemas']['FollowList'];
type AccountMatch = components['schemas']['WechatAccountMatch'];
type Candidate = { name: string; school: string; department: string; index: number };
const path = '/information-search/follows';
export const sourceFollowsKey = ['information-follows', 'management'];
function accountError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'VERIFICATION_REQUIRED') return '微信限制读取部分公开原文。可在微信打开核对，或粘贴另一篇公开原文链接。';
    if (error.code === 'FOLLOW_TARGET_INVALID' || error.code === 'FOLLOW_ARTICLE_UNAVAILABLE') return '这篇原文的发布账号暂未核实，可以换一篇公开原文。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '公众号名称搜索暂未启用，可以粘贴公开原文链接。';
    if (error.code === 'FOLLOW_LIMIT_REACHED') return '已达到关注数量上限，请先移除不再关注的账号。';
  }
  return errorMessage(error);
}

function showDate(seconds: number) {
  return formatDate(new Date(seconds * 1000).toISOString());
}

export default function FollowPanel({ discovery, candidates, initialOpen=false, embedded=false, wechatOnly=false }: { discovery: string; candidates: Candidate[]; initialOpen?: boolean; embedded?: boolean; wechatOnly?: boolean }) {
  const [opened, setOpened] = useState(initialOpen);
  const [account, setAccount] = useState('');
  const [lookupMode, setLookupMode] = useState<'account' | 'article'>('account');
  const [savedAccount, setSavedAccount] = useState('');
  const [topic, setTopic] = useState('');
  const [candidate, setCandidate] = useState('');
  const [zhihuQuery, setZhihuQuery] = useState('');
  const cache = useQueryClient();
  const data = useQuery({ queryKey: sourceFollowsKey, queryFn: () => request<FollowList>(path), enabled: opened || embedded, refetchInterval: 60000 });
  const changed = () => cache.invalidateQueries({ queryKey: ['information-follows'] });
  const add = useMutation({
    mutationFn: (body: FollowInput) => request(path, { method: 'POST', body: JSON.stringify(body) }),
    onSuccess: changed,
  });
  const lookup = useMutation({
    mutationFn: async (query: string) => {
      const mode = lookupMode;
      const items = await request<AccountMatch[]>('/information-search/wechat-account-lookup', {
        method: 'POST', body: JSON.stringify({ query, mode }),
      });
      return {query, mode, items};
    },
  });
  const addAccount = useMutation({
    mutationFn: (match: AccountMatch) => request('/information-search/wechat-article-follows', {
      method: 'POST', body: JSON.stringify({
        url: match.url, enable_on_create: true, recurring_on_create: true, expected_publisher_id: match.publisher_id,
      }),
    }),
    onSuccess: (_, match) => { setSavedAccount(match.url); return changed(); },
  });
  const discover = useMutation({
    mutationFn: (value: string) => request('/information-search/wechat-discoveries', {
      method: 'POST', body: JSON.stringify({topic: value}),
    }),
    onSuccess: () => { setTopic(''); return changed(); },
  });
  const toggle = useMutation({
    mutationFn: ({ id, enabled, recurring }: { id: string; enabled: boolean; recurring?: boolean }) => request(`${path}/${id}`, {
      method: 'PATCH', body: JSON.stringify({ enabled, recurring }),
    }),
    onSuccess: changed,
  });
  const remove = useMutation({
    mutationFn: (id: string) => request(`${path}/${id}`, { method: 'DELETE' }),
    onSuccess: () => { setSavedAccount(''); addAccount.reset(); return changed(); },
  });
  const error = discover.error || add.error || toggle.error || remove.error;
  const follows = data.data?.follows.filter(follow => !wechatOnly || follow.platform === 'wechat') ?? [];
  const matches = lookup.data?.query === account.trim() && lookup.data.mode === lookupMode ? lookup.data.items : undefined;
  const content = <>
    <p><Link to="/notices">查看院校官网订阅</Link></p>
    {data.isPending && <p role="status">正在读取关注列表…</p>}
    {data.isError && <p role="alert">{errorMessage(data.error)}</p>}
    {data.data && <>
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (account.trim().length >= 2 && !lookup.isPending) lookup.mutate(account.trim());
      }}>
        <label>查找方式<select value={lookupMode} onChange={event => { setLookupMode(event.target.value as 'account' | 'article'); lookup.reset(); addAccount.reset(); setSavedAccount(''); }}>
          <option value="account">公众号名称</option><option value="article">文章标题</option>
        </select></label>
        <label>公众号名称、文章标题或原文链接
          <input value={account} maxLength={2000} placeholder={lookupMode === 'article' ? '输入文章标题，也可粘贴微信原文链接' : '输入公众号名称，也可粘贴微信原文链接'}
            onChange={event => { setAccount(event.target.value); lookup.reset(); addAccount.reset(); setSavedAccount(''); }} />
        </label>
        <button type="submit" className="button button--secondary" disabled={account.trim().length < 2 || lookup.isPending}>
          {lookup.isPending ? '正在搜索公众号…' : '搜索公众号'}
        </button>
      </form>
      {lookup.isError && <p role="alert">{accountError(lookup.error)}</p>}
      {lookup.isSuccess && matches && !matches.length && <p role="status">暂未找到可核实的账号。可试试公众号完整名称，或粘贴公开原文链接。</p>}
      {matches?.map(match => <article className="wechat-result" key={match.url}>
        <h3>{match.label}</h3>
        <p>{match.official_evidence_url
          ? <a target="_blank" rel="noreferrer" href={match.official_evidence_url}>查看院校官方认证来源</a>
          : '微信发布者已核验'}</p>
        <p><a target="_blank" rel="noreferrer" href={match.url}>{match.title}</a></p>
        <p>如需在微信关注，请用微信打开原文，点击文章顶部的公众号名称，再点击关注。</p>
        <details><summary>用微信扫码打开原文</summary>
          <QRCodeSVG value={match.url} size={128} title="微信原文二维码" />
        </details>
        {!match.official_evidence_url && match.discovery_url && <p><a target="_blank" rel="noreferrer" href={match.discovery_url}>查看公开引用页面</a></p>}
        <button type="button" className="button button--secondary" disabled={addAccount.isPending || savedAccount === match.url}
          onClick={() => addAccount.mutate(match)}>{savedAccount === match.url ? '已保存到工作台' : '关注该公众号'}</button>
      </article>)}
      {addAccount.isError && <p role="alert">{accountError(addAccount.error)}</p>}
      {addAccount.isSuccess && <p role="status">已保存到工作台，可在关注列表调整推送。</p>}
      <form className="information-filters" onSubmit={event => {
        event.preventDefault();
        if (topic.trim()) discover.mutate(topic.trim());
      }}>
        <label>公开文章关注主题<input value={topic} maxLength={60} onChange={event=>setTopic(event.target.value)} /></label>
        <button className="button button--secondary" disabled={!topic.trim() || discover.isPending}>添加主题关注</button>
      </form>
      {discover.isSuccess && <p role="status">主题已保存，可在列表启用。</p>}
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
        {follow.recurring_available && <><PublisherTopics id={follow.id} topics={follow.publisher_topics ?? []}/><WechatFollowSchedule follow={follow}/></>}
        <p>{follow.platform === 'wechat' ? '微信公众号' : follow.platform === 'zhihu' ? '知乎索引线索' : '小红书公开证据'} · {follow.recurring_enabled ? '持续更新已启用' : followStatus(follow).label}</p>
        <div className="information-actions">
          {follow.updates_available && <button type="button" className="button button--secondary" disabled={toggle.isPending || remove.isPending}
            onClick={() => toggle.mutate({ id: follow.id, enabled: !follow.enabled })}>{follow.recurring_enabled ? '暂停持续更新' : followStatus(follow).action}</button>}
          {follow.recurring_available && !follow.recurring_enabled && <button type="button" className="button button--secondary"
            disabled={toggle.isPending || remove.isPending} onClick={() => toggle.mutate({ id: follow.id, enabled: true, recurring: true })}>
            启用持续更新
          </button>}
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
