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
const platform = { official: '学校 / 学院官网', wechat: '微信公众号', qq: '我的 QQ 群通知', xiaohongshu: '小红书' };
const publisherGroup = { university: '高校 / 学院官方', selected: '精选保研号', unverified: '发布账号待核' };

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
  return <section className="information-page">
    <header className="information-header"><div>
      <h1>跨来源检索</h1><p>查找学校和学院官网、公众号文章、小红书经验和你已收到的 QQ 群通知。</p>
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
          placeholder={source === 'official' ? '输入学校、学院和问题，或粘贴官网文章链接' : '例如：天津大学软件学院今年的夏令营有哪些通知和面试经验？'} />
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
        {block.blocked_sources.length > 0 && <p>部分或全部原文暂不可读：{block.blocked_sources.map(name => platform[name]).join('、')}</p>}
        {!block.sources.length && <p>{block.status === 'source_blocked' ? '来源暂不可用，暂时无法给出可核验的结论。' : '没有找到能支持本次问题的证据。'}</p>}
        {block.sources.map(source => <div className="wechat-result" key={source.url}>
          <p>{[platform[source.platform], source.retrieval_method === 'browser' ? '浏览器读取' : source.retrieval_method === 'official_reader' ? '官网直读' : '',
            source.bucket && publisherGroup[source.bucket], source.publisher,
            source.read_status === 'readable' ? '已读材料' : source.read_status === 'verification_required' ? '原文需验证' : '原文暂不可读'].filter(Boolean).join(' · ')}</p>
          <h4><a href={source.url} target="_blank" rel="noreferrer">{source.title}</a></h4>
          {source.excerpt && <p>{source.excerpt}</p>}
        </div>)}
      </article>)}
    </section>}
  </section>;
}
