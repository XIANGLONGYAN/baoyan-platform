import { PageHead } from '../../shared/PageHead';
import { Card } from '../../shared/Card';
import { EmptyState } from '../../shared/EmptyState';
import { ErrorState } from '../../shared/ErrorState';
import { Skeleton } from '../../shared/Skeleton';
import { SearchHistory } from '../../shared/SearchHistory';
import { useState } from 'react';
import { Link, useLocation, useParams, useSearchParams } from 'react-router';
import { ArrowRight, Bookmark, Search } from 'lucide-react';
import { useInfiniteQuery, useQuery } from '@tanstack/react-query';
import * as api from './api';
import './library.css';
import FavoriteButton from './FavoriteButton';

function Value({ value }: { value: unknown }) {
  if (value === null || value === undefined || value === '') return <>暂无记录</>;
  if (Array.isArray(value)) return <>{value.map((v, i) => <div key={i}><Value value={v} /></div>)}</>;
  if (typeof value === 'object') return <dl>{Object.entries(value as Record<string, unknown>).map(([k, v]) => <div key={k}><dt>{k}</dt><dd><Value value={v} /></dd></div>)}</dl>;
  const text = String(value);
  if (/^https?:\/\//.test(text)) return <a href={text} target="_blank" rel="noreferrer">查看来源 ↗</a>;
  return <>{text}</>;
}

function Detail({ id, version }: { id: string; version: string }) {
  const location = useLocation();
  const returnQuery = typeof location.state?.query === 'string' ? location.state.query : '';
  const data = useQuery({ queryKey: ['mentor-library-detail', id, version], queryFn: () => api.detail(id, version), retry: false });
  const [showReviews, setShowReviews] = useState(false);
  const review = useInfiniteQuery({ queryKey: ['mentor-library-reviews', id, data.data?.dataset_version], initialPageParam: 1, queryFn: ({ pageParam }) => api.reviews(id, data.data!.dataset_version, pageParam), getNextPageParam: (last, pages) => pages.reduce((n, page) => n + page.items.length, 0) < last.total ? pages.length + 1 : undefined, enabled: showReviews && !!data.data, retry: false });
  if (data.isPending) return <div role="status"><p>正在读取导师档案…</p><Skeleton height="var(--space-16)" /></div>;
  if (data.isError) return <ErrorState title="导师档案读取失败" description={api.message(data.error)} action={<button className="button button--secondary" onClick={() => void data.refetch()}>重新读取</button>} />;
  const item = data.data;
  const visibleReviews = review.data?.pages.flatMap(page => page.items).flatMap(({ id, data }) =>
    data.display_permission === 'authenticated_display' && typeof data.text === 'string' && data.text.trim()
      ? [{ id, text: data.text }] : []) ?? [];
  const labels: Record<string, string> = { title: '职称', domain: '学科', directions: '研究方向', education: '教育经历', career: '任职经历', honors: '荣誉', limitations: '资料局限', official_profile: '个人主页', additional_sources: '其他来源', admissions_status: '招生核验状态' };
  return <><Link to={{ pathname: '/mentor-library', search: returnQuery }}>← 返回导师查询</Link>
    <PageHead title={item.name} description={`${item.institution} · ${item.department || '院系暂无记录'}`} actions={<FavoriteButton contact id={item.id} version={item.dataset_version} name={item.name} />} />
    {item.warnings.map(w => <p className="ml-notice" key={w}>{w}</p>)}
    <div className="ml-detail-layout layout-grid"><div className="ml-detail-main">
    <Card className="ml-profile"><h2>导师档案</h2><dl className="ml-fields">{Object.entries(labels).map(([key, label]) => <div key={key}><dt>{label}</dt><dd>{key === 'admissions_status' && item.profile[key] === 'not_checked' ? '尚未核验' : <Value value={item.profile[key]} />}</dd></div>)}</dl>
      <details><summary>查看完整入库字段</summary><Value value={item.profile} /></details></Card>
    <Card className="ml-reviews"><h2>评价</h2>
      {!item.review_count && <p>暂无可展示的评价内容。</p>}
      {!!item.review_count && <button type="button" className="button button--secondary" onClick={() => setShowReviews(!showReviews)}>{showReviews ? '收起评价' : '查看评价'}</button>}
      {showReviews && (review.isPending ? <p role="status">正在读取评价…</p> : review.isError ? <p role="alert">{api.message(review.error)}</p> : <>
        {visibleReviews.map(r => <article key={r.id}><p style={{ whiteSpace: 'pre-wrap', overflowWrap: 'anywhere' }}>{r.text}</p></article>)}
        {!visibleReviews.length && !review.hasNextPage && <p>暂无可展示的评价内容。</p>}
      </>)}
      {showReviews && review.hasNextPage && <button className="button button--secondary" disabled={review.isFetchingNextPage} onClick={() => void review.fetchNextPage()}>加载更多评价</button>}
    </Card></div><aside className="ml-detail-aside"><Card><h2>{item.name}</h2><p>{item.institution} · {item.department || '院系暂无记录'}</p><dl className="ml-fields"><div><dt>研究方向</dt><dd><Value value={item.profile.directions} /></dd></div><div><dt>招生核验状态</dt><dd>{item.profile.admissions_status === 'not_checked' ? '尚未核验' : <Value value={item.profile.admissions_status} />}</dd></div></dl><p className="ml-muted">数据版本：{item.dataset_version}</p><Link className="button button--secondary" to="/mentor-intents">意向导师</Link></Card>
    <Card><h2>来源记录</h2>{item.sources.filter(source => source.kind !== 'review_sources').map(source => <details key={source.id}><summary>来源记录 {source.id}</summary><Value value={source.data} /></details>)}</Card></aside></div></>;
}

export default function LibraryPage() {
  const { mentorId } = useParams();
  const [params, setParams] = useSearchParams();
  const [name, setName] = useState(params.get('name') || '');
  const [institution, setInstitution] = useState(params.get('institution') || '');
  const searchParams = new URLSearchParams(params);
  searchParams.set('scope', 'all');
  const submitted = params.has('name');
  const libraryStatus = useQuery({ queryKey: ['mentor-library-status'], queryFn: api.status, enabled: !mentorId, retry: false });
  const mentorCount = libraryStatus.data?.counts?.mentors;
  const reviewCount = libraryStatus.data?.counts?.reviews;
  const results = useQuery({ queryKey: ['mentor-library-search', searchParams.toString()], queryFn: () => api.search(searchParams), enabled: submitted && !mentorId, retry: false });
  const page = Number(params.get('page') || 1);
  const totalPages = results.data ? Math.ceil(results.data.total / 20) : 0;
  function goToPage(target: number) {
    if (!results.data) return;
    const next = new URLSearchParams(params);
    next.set('page', String(target));
    next.set('dataset_version', results.data.dataset_version);
    setParams(next);
  }
  return <div className="ml-page">{mentorId ? <Detail key={mentorId} id={mentorId} version={params.get('dataset_version') || ''} /> : <>
    <PageHead title="发现导师" description={typeof mentorCount === 'number' ? `导师库已收录 ${mentorCount.toLocaleString('zh-CN')} 位导师${typeof reviewCount === 'number' ? `，共 ${reviewCount.toLocaleString('zh-CN')} 条评价` : ''}` : undefined} actions={<Link className="button button--secondary" to="/mentor-intents"><Bookmark size={16} aria-hidden="true" />意向导师</Link>} />
    {libraryStatus.isError && <button type="button" className="text-link" onClick={() => libraryStatus.refetch()}>重新读取导师数量</button>}
    <div className="ml-search-layout"><form className="ml-form" onSubmit={event => { event.preventDefault(); setParams({ name: name.trim(), institution: institution.trim(), page: '1' }); }}>
      <label>导师姓名<SearchHistory field="mentor-library.name" value={name} select={setName}><input required minLength={2} maxLength={150} value={name} onChange={e => setName(e.target.value)} placeholder="请输入导师姓名" /></SearchHistory></label>
      <label>学院或学校<SearchHistory field="mentor-library.institution" value={institution} select={setInstitution}><input maxLength={500} value={institution} onChange={e => setInstitution(e.target.value)} placeholder="选填，支持部分名称" /></SearchHistory></label>
      <button className="button button--primary" type="submit"><Search size={16} aria-hidden="true" />查找导师</button></form>
    <div className="ml-search-results">
    {results.isFetching && <div role="status"><p>正在查询…</p><Skeleton height="var(--space-16)" /></div>}{results.isError && <ErrorState title="导师查询失败" description={api.message(results.error)} action={<button className="button button--secondary" onClick={() => void results.refetch()}>重新读取</button>} />}
    {!submitted && <div className="ml-alternate"><div><h2>还没有目标导师？</h2><p>按研究方向或个人画像，寻找可比较的候选导师。</p></div><Link to="/mentor-discovery">按方向匹配 <ArrowRight size={16} aria-hidden="true" /></Link></div>}
    {results.data && <section aria-label="导师查询结果"><div className="ml-results-heading"><h2>找到 {results.data.total} 位候选</h2><span>数据版本 {results.data.dataset_version}</span></div>{results.data.warnings?.map(w => <p className="ml-notice" key={w}>{w}</p>)}
      {!results.data.total && <EmptyState title="未找到对应导师" description="未找到对应导师。可检查姓名，或缩短学院、学校名称后重试；系统不会补造导师。" action={<Link to="/mentor-library">返回导师查询</Link>} />}
      {!!results.data.items.length && <div className="ml-register">
        <div className="ml-register-head" aria-hidden="true"><span>导师</span><span>学校与院系</span><span>研究方向</span><span /></div>
        {results.data.items.map(item => <article className="ml-result" key={item.id}>
          <div className="ml-result-heading"><h3><Link state={{ query: params.toString() }} to={`/mentor-library/mentors/${encodeURIComponent(item.id)}?${new URLSearchParams({ dataset_version: results.data.dataset_version })}`}>{item.name}</Link></h3>{item.match_method === 'fuzzy_candidate' && <small>模糊候选，请确认身份</small>}</div>
          <div className="ml-affiliation"><strong>{item.institution}</strong><span>{item.department || '院系暂无记录'}</span></div>
          <p className="ml-directions">{item.directions || '研究方向暂无记录'}</p>
          <FavoriteButton id={item.id} version={results.data.dataset_version} name={item.name} />
        </article>)}
      </div>}
      {totalPages > 1 && <nav className="ml-nav" aria-label="导师查询结果分页"><button className="button button--secondary" disabled={page <= 1} onClick={() => goToPage(page - 1)}>上一页</button><span>{page} / {totalPages}</span><button className="button button--secondary" disabled={page >= totalPages} onClick={() => goToPage(page + 1)}>下一页</button></nav>}</section>}
    </div></div>
  </>}</div>;
}
