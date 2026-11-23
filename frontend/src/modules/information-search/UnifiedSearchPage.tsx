import { LinkBookmark, MessageBookmark } from '../information-library/Organization';
import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { ApiError, errorMessage, request } from '../../shared/http';
import { job as getReport } from '../mentor-discovery/api';
import type { components } from './api.generated';
import FollowPanel from './FollowPanel';
import '../information-library/library.css';

type Result = components['schemas']['SearchResponse'];
type Query = components['schemas']['InformationQuery'];
type Source = components['schemas']['Source'];
const platform = { official: '学校 / 学院官网', wechat: '微信公众号', qq: '我的 QQ 群通知', xiaohongshu: '小红书', zhihu: '知乎' };
const publisherGroup = { university: '高校 / 学院官方', selected: '精选保研号', unverified: '发布账号待核' };
const readStatus = { readable: '已读材料', verification_required: '原文需验证', unavailable: '原文暂不可读', excerpt_only: '索引摘要 · 原文未读取' };
const dateFormat = new Intl.DateTimeFormat('zh-CN', { year: 'numeric', month: 'numeric', day: 'numeric', timeZone: 'Asia/Shanghai' });

function sourceDate(value: number | null | undefined) {
  const date = new Date((value ?? 0) * 1000);
  return value && Number.isFinite(date.getTime()) ? dateFormat.format(date) : '';
}

function SourceCard({ source }: { source: Source }) {
  const created = sourceDate(source.created_at);
  const edited = sourceDate(source.edited_at);
  return <div className="wechat-result">
    <p>{[platform[source.platform], source.retrieval_method === 'browser' ? '浏览器读取' : source.retrieval_method === 'official_reader' ? '官网直读' : '',
      source.bucket && publisherGroup[source.bucket], source.publisher, readStatus[source.read_status]].filter(Boolean).join(' · ')}</p>
    <h4><a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></h4>
    {(created || edited) && <p>{[created && `创建时间 ${created}`, edited && `发布或更新时间 ${edited}`].filter(Boolean).join(' · ')}</p>}
    {source.platform==='qq' && /^\/research\/messages\?alert=(\d+)#source-message$/.test(source.url) && <MessageBookmark id={new URL(source.url,location.origin).searchParams.get('alert')!}/>}
    {source.platform!=='qq' && <LinkBookmark url={source.url} title={source.title} excerpt={source.excerpt ?? undefined}/>}
    {source.excerpt && <p>{source.excerpt}</p>}
  </div>;
}

export default function UnifiedSearchPage() {
  const [params] = useSearchParams();
  return <SearchForm key={params.toString()} params={params} />;
}

function SearchForm({ params }: { params: URLSearchParams }) {
  const scoped = params.has('discovery') || params.has('candidate');
  const discovery = params.get('discovery') || '';
  const indices = params.getAll('candidate');
  const selected = indices.map(Number);
  const validScope = !scoped || (discovery && params.getAll('discovery').length === 1 &&
    selected.length > 0 && selected.length <= 3 && new Set(selected).size === selected.length &&
    indices.every(value => /^(0|[1-9]\d*)$/.test(value) && Number.isSafeInteger(Number(value))));
  const [query, setQuery] = useState(scoped ? '查找近期招生信息和学生亲历评价' : '');
  const [source, setSource] = useState<keyof typeof platform | ''>('');
  const report = useQuery({ queryKey: ['unified-search-scope', discovery], queryFn: () => getReport(discovery),
    enabled: Boolean(scoped && validScope), retry: false });
  const candidates = selected.map(index => report.data?.result?.candidates?.[index]);
  const ready = !scoped || (validScope && ['succeeded', 'partial'].includes(report.data?.status ?? '') && candidates.every(Boolean));
  const followCandidates = ready ? candidates.flatMap((item, i) => item?.department ? [{ ...item, index: selected[i] }] : []) : [];
  const search = useMutation({
    mutationFn: (body: Query) => request<Result>('/information-search/search', {
      method: 'POST', body: JSON.stringify(body),
    }),
  });
  const unattributed = [...new Map(search.data?.blocks.flatMap(block =>
    (block.unattributed_sources ?? []).map(hit => [hit.url, hit] as const)) ?? []).values()];
  return <section className="information-page">
    <header className="information-header"><div>
      <h1>跨来源检索</h1><p>查找学校和学院官网、公众号文章、小红书经验和你已收到的 QQ 群通知。需要知乎线索时，可指定知乎。</p>
    </div></header>
    {scoped && <section className="information-summary" aria-label="导师检索范围">
      <h2>本次检索的导师</h2>
      {ready ? <ul>{candidates.map((c, i) => c && <li key={selected[i]}>{c.name} · {c.school} · {c.department}</li>)}</ul>
        : scoped && validScope && report.isPending ? <p role="status">正在核对推荐名单…</p>
        : <p role="alert">无法核对这份推荐名单，请回到导师报告重新选择。</p>}
      <Link to="/mentor-discovery">返回导师发现</Link>
    </section>}
    <form className="information-filters" onSubmit={event => {
      event.preventDefault();
      if (!ready || !query.trim() || search.isPending) return;
      search.mutate({ query: query.trim(), ...(source ? { sources: [source] } : {}),
        ...(scoped ? { discovery_id: discovery, candidate_indices: selected } : {}) });
    }}>
      <label>想了解什么？
        <textarea rows={3} value={query} maxLength={1000} onChange={e => setQuery(e.target.value)}
          placeholder={source === 'official' ? '输入学校、学院和问题，或粘贴官网文章链接' : source === 'zhihu' ? '例如：天津大学软件学院夏令营面经' : '例如：天津大学软件学院今年的夏令营有哪些通知和面试经验？'} />
      </label>
      <label>检索来源
        <select value={source} onChange={e => setSource(e.target.value as keyof typeof platform | '')}>
          <option value="">按问题选择来源</option>
          {(Object.keys(platform) as (keyof typeof platform)[]).map(key => <option key={key} value={key}>{platform[key]}</option>)}
        </select>
      </label>
      <button className="button button--primary" disabled={!ready || !query.trim() || search.isPending}>开始跨来源检索</button>
    </form>
    {search.isPending && <p role="status">正在查找并核对来源…</p>}
    {search.isError && <p role="alert">{search.error instanceof ApiError && search.error.code === 'INFORMATION_SEARCH_SOURCE_CONFLICT'
      ? '所选来源与问题中指定的来源不同，请调整其中一项后重试。'
      : search.error instanceof ApiError && [404, 409, 422].includes(search.error.status) && scoped
      ? '无法按本次名单检索，请回到导师报告重新核对。' : errorMessage(search.error)}</p>}
    <FollowPanel discovery={discovery} candidates={followCandidates} />
    {search.data && <section aria-label="检索结果">
      <h2>{search.variables?.query}</h2>
      {search.data.blocks.map((block, index) => <article className="information-summary" key={index}>
        <h3>{block.mentor ? [block.mentor.name, block.mentor.school, block.mentor.department].filter(Boolean).join(' · ') : '本次找到的资料'}</h3>
        {block.points.map(point => <blockquote key={point.topic}>
          <strong>{point.topic}</strong><p>{point.excerpt}</p>
          <a href={point.source_url} target="_blank" rel="noreferrer">核对这条依据</a>
        </blockquote>)}
        {!!block.busy_sources?.length && <p>采集队列繁忙，请稍后重试：{block.busy_sources.map(name => platform[name]).join('、')}</p>}
        {block.unavailable_reasons?.zhihu === 'not_configured' && <p role="status">知乎搜索尚未配置，请联系工作台管理员。</p>}
        {block.unavailable_reasons?.zhihu === 'quota_unavailable' && <p role="status">知乎免费额度不足或暂时无法确认，本次未执行知乎搜索。</p>}
        {block.blocked_sources.filter(name => !block.unavailable_reasons?.[name]).length > 0 && <p>来源暂不可用：{block.blocked_sources.filter(name => !block.unavailable_reasons?.[name]).map(name => platform[name]).join('、')}</p>}
        {!block.sources.length && <p>{block.status === 'source_blocked' && !block.busy_sources?.length ? '来源暂不可用，暂时无法给出可核验的结论。' : '没有找到能支持本次问题的证据。'}</p>}
        {block.sources.map(source => <SourceCard key={source.url} source={source} />)}
      </article>)}
      {unattributed.length > 0 && <section className="information-summary" aria-label="待核对知乎线索">
        <h3>待核对知乎线索</h3><p>这些索引摘要尚未核实导师身份。</p>
        {unattributed.map(source => <SourceCard key={source.url} source={source} />)}
      </section>}
    </section>}
  </section>;
}
