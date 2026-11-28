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
const reasons: Record<string, string> = {
  OFFICIAL_ACCESS_RESTRICTED: '微信限制了原文访问，已暂停检查。',
  FOLLOW_NO_VERIFIED_ARTICLES: '尚未发现可核验的文章，系统将再次检查。',
  VERIFICATION_REQUIRED: '平台要求验证原文或访问权限。',
  LOGIN_REQUIRED: '小红书采集账号需要登录。',
  UPSTREAM_RATE_LIMITED: '平台限制访问频率。',
  MODEL_QUOTA_OR_AUTH: '检索服务额度不足或认证失败。',
  MODEL_NOT_CONFIGURED: '检索服务尚未配置。',
  WECHAT_SEARCH_CONFIGURATION: '公众号检索配置暂不可用。',
  FOLLOW_TARGET_INVALID: '关注对象不在当前支持名单。',
  XHS_COLLECTION_DISABLED: '小红书采集未启用。',
  FOLLOW_OWNER_INACTIVE: '账号已停用、未验证或不存在，关注已暂停。',
  FOLLOW_ACCOUNT_STATUS_UNAVAILABLE: '暂时无法核对账号状态，本周期未发布关注结果。',
  FOLLOW_SOURCE_BUSY: '来源正在处理其他任务，本次检查已顺延。',
  ZHIHU_NOT_CONFIGURED: '知乎搜索尚未配置，关注已暂停。',
  ZHIHU_AUTH_REQUIRED: '知乎搜索凭据需要更新，关注已暂停。',
  ZHIHU_FREE_QUOTA_UNAVAILABLE: '本次知乎免费额度不可用，将在下一周期重试。',
  FOLLOW_TEMPORARILY_UNAVAILABLE: '上次检查暂时失败，将在下一个周期重试。',
};

function showDate(seconds: number) {
  return formatDate(new Date(seconds * 1000).toISOString());
}

export default function FollowPanel({ discovery, candidates, initialOpen=false, embedded=false, wechatOnly=false }: { discovery: string; candidates: Candidate[]; initialOpen?: boolean; embedded?: boolean; wechatOnly?: boolean }) {
  const [opened, setOpened] = useState(initialOpen);
  const [account, setAccount] = useState('');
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
    onSuccess: changed,
  });
  const error = discover.error || add.error || toggle.error || remove.error;
  const follows = data.data?.follows.filter(follow => !wechatOnly || follow.platform === 'wechat') ?? [];
  const content = <>
    <p>公众号可先做首次核验。持续更新需单独启用，获准来源每 24 小时检查一次。<Link to="/notices">查看院校官网订阅</Link></p>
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
      </div> : <p><Link to="/mentor-library">从导师发现报告选择已确认院系的导师</Link></p>)}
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
        <p>{follow.platform === 'wechat' ? '微信公众号' : follow.platform === 'zhihu' ? '知乎索引线索' : '小红书公开证据'} · {follow.recurring_enabled ? '持续更新已启用' : followStatus(follow).label}</p>
        {follow.updates_available && follow.due && <p>最早下次检查 {showDate(follow.due)}</p>}
        {follow.last_checked && <p>上次检查 {showDate(follow.last_checked)}</p>}
        {follow.error && <p>{reasons[follow.error] ?? '来源暂时不可用。'}</p>}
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
