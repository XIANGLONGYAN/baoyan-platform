import { ApiError } from '../../shared/http';
import { PageHead } from '../../shared/PageHead';
import { DeerSprite } from '../../shared/DeerSprite';
import { Card } from '../../shared/Card';
import { Skeleton } from '../../shared/Skeleton';
import { SearchHistory } from '../../shared/SearchHistory';
import { useEffect, useId, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQueries, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronDown, ChevronUp, ExternalLink, History, Search } from 'lucide-react';
import { getIntake } from '../profile-intake/api';
import { formatDate } from '../../shared/format';
import * as api from './api';
import './discovery.css';
import { TrainingRow } from '../mentor-library/TrainingRow';
import { AddIntent } from '../mentor-intents/AddIntent';
import { search as searchLibrary } from '../mentor-library/api';

import { JobHeading, jobTitle } from './JobHeading';
import { EvidenceLinks } from './EvidenceLinks';
import { candidateSchool } from './identity';

function SourceText({ jobId, source, canRead }: { jobId: string; source: api.Source; canRead: boolean }) {
  const [open, setOpen] = useState(false);
  const text = useQuery({ queryKey: ['mentor-discovery-source', jobId, source.id], queryFn: () => api.source(jobId, source.id), enabled: open && canRead, retry: false });
  return <li><a href={source.url} target="_blank" rel="noopener noreferrer">{source.id} · {source.title || new URL(source.url).hostname}<ExternalLink size={13} aria-hidden="true" /></a><p className="discovery-muted">读取于 {formatDate(source.fetched_at)}{source.text_truncated ? ' · 正文较长，保留前段' : ''}</p>{canRead && <button className="text-link" type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{open ? '收起读取快照' : '查看本次读取快照'}</button>}{canRead && open && (text.isPending ? <p role="status">正在读取…</p> : text.isError ? <p role="alert">{api.message(text.error)}</p> : <pre className="discovery-source-text">{text.data.text}</pre>)}</li>;
}

function AnalysisText({ text, className }: { text: string; className: string }) {
  const id = useId();
  const ref = useRef<HTMLParagraphElement>(null);
  const [expanded, setExpanded] = useState(false);
  const [clipped, setClipped] = useState(false);
  useEffect(() => {
    const node = ref.current;
    if (!node || expanded) return;
    const measure = () => setClipped(node.scrollHeight > node.clientHeight + 1);
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    measure();
    return () => observer.disconnect();
  }, [text, expanded]);
  const Icon = expanded ? ChevronUp : ChevronDown;
  return <>
    <p id={id} ref={ref} className={expanded ? '' : className}>{text}</p>
    {(clipped || expanded) && <button type="button" className="text-link" aria-expanded={expanded}
      aria-controls={id} onClick={() => setExpanded(!expanded)}>
      {expanded ? '收起' : '阅读全文'}<Icon size={16} aria-hidden="true" />
    </button>}
  </>;
}

function Result({ job, canRead, refine }: { job: api.Job; canRead: boolean; refine: (school: string, department: string) => void }) {
  const result = { sources: [], candidates: [], trace: [], profile_facts: [], clarifications: [], uncovered_directions: [], warnings: [], summary: '', scope: '', ...job.result,
    usage: { model_requests: 0, search_requests: 0, fetch_requests: 0, ...job.result?.usage } };
  const sources = new Map(result.sources.map(s => [s.id, s]));
  const college = result.college;
  const directory = college?.directory_source_ids.flatMap(id => {
    const source = sources.get(id);
    return source ? [source] : [];
  }) ?? [];
  const faculty = college?.faculty ?? [];
  const facultyLinks = <ul className="discovery-faculty-list">{faculty.map(person =>
    <li key={person.url || person.name}>{person.url
      ? <a href={person.url} target="_blank" rel="noopener noreferrer">{person.name}</a>
      : <span>{person.name}</span>}</li>
  )}</ul>;
  const reportComplete = job.stage === 'complete' && (job.status === 'succeeded' || job.status === 'partial');
  const [comparison, setComparison] = useState<number[]>([]);
  const normalizeIdentity = (value: string) => value.normalize('NFKC').replace(/\s+/g, '');
  const libraryMatches = useQueries({ queries: result.candidates.map(candidate => ({
    queryKey: ['mentor-discovery-library-match', candidate.name, candidateSchool(candidate)],
    queryFn: () => searchLibrary(new URLSearchParams({ name: candidate.name, institution: candidateSchool(candidate), page_size: '100' })),
    enabled: reportComplete && !!candidate.name && !!candidate.school,
    retry: false,
  })) });
  const order = result.recommended_order ?? [];
  const ranked = result.candidates.map((candidate, index) => {
    const page = libraryMatches[index].data;
    const matches = page?.items.filter(item =>
      item.match_method === 'exact_or_verified_alias' &&
      normalizeIdentity(item.name) === normalizeIdentity(candidate.name) &&
      normalizeIdentity(item.institution) === candidateSchool(candidate));
    const exact = matches?.filter(item => item.department && candidate.department &&
      normalizeIdentity(item.department) === normalizeIdentity(candidate.department));
    const entry = page && page.total === page.items.length && exact?.length === 1 ? exact[0] : undefined;
    return { candidate, index, entry, datasetVersion: page?.dataset_version };
  }).sort((a, b) => order.indexOf(a.index) - order.indexOf(b.index));
  const compared = ranked.filter(item => comparison.includes(item.index));
  const profileLink = (url?: string | null) => url && <a href={url} target="_blank" rel="noopener noreferrer">
    {result.sources.some(s => s.url === url) ? '导师个人主页' : '关联链接（未读取）'} <ExternalLink size={13} aria-hidden="true" />
  </a>;
  const searchCandidates = (indices: number[]) => {
    const params = new URLSearchParams({ discovery: job.id });
    indices.forEach(index => params.append('candidate', String(result.candidate_groups?.[index]?.[0] ?? index)));
    return `/research?${params}`;
  };
  return <><div className="discovery-progress" role="status" data-searching={api.active(job)}>{api.active(job) && <div className="discovery-run"><DeerSprite pose="run" size={76} /></div>}<strong>{api.status[job.status]}</strong><span>{api.stages[job.stage] || '正在处理'}</span>{canRead && <span>{job.request.profile_revision ? `画像 v${job.request.profile_revision}` : '不使用画像'} · {result.usage.search_requests} 次搜索 · {result.usage.fetch_requests} 次网页读取 · {result.usage.model_requests} 次模型调用{result.usage.audit_requests ? `（审核 ${result.usage.audit_requests} 次）` : ''}</span>}{job.cancel_requested && api.active(job) && <span>已请求取消，正在等待当前调用结束。</span>}</div>
    {job.error && <p className="discovery-error" role="alert">{api.message(job.error)}</p>}
    {job.official_college_homepage && <p className="discovery-summary"><a href={job.official_college_homepage} target="_blank" rel="noopener noreferrer">
      打开学院官网 <ExternalLink size={13} aria-hidden="true" />
    </a></p>}
    {result.summary && <p className="discovery-summary">{result.summary}</p>}
    {result.warnings.includes('PRIOR_REPORT_RETAINED') && <p role="status">本次补查未形成新名单，保留上次审核通过的报告。</p>}
    {result.warnings.includes('LEGACY_REPORT_UNREVIEWED') && <p role="status">这是旧版本生成的报告，尚未按新的审核标准复核，内容仅供参考。</p>}
    {!result.candidates.length && !!result.notes?.length && <section className="discovery-digest">
      <h3>{api.active(job) ? '阶段报告' : '证据核查报告'}</h3>
      <p className="discovery-muted">以下为官网线索，尚未确认符合全部条件。</p>
      {result.notes.map((note,i) => {
        const source=sources.get(note.source_id);
        return source && <article key={i}>
          <a href={source.url} target="_blank" rel="noreferrer">{source.title || source.url}</a>
          {note.relevance && <p>{note.relevance}</p>}
          <blockquote>{note.quote}</blockquote>
        </article>;
      })}
    </section>}
    {college && directory.length > 0 && <Card>
      <h3>{college.school}{college.department}官网师资</h3>
      <ul>{directory.map(source => <li key={source.id}><a href={source.url} target="_blank" rel="noopener noreferrer">{source.title || '查看官网师资目录'} <ExternalLink size={13} aria-hidden="true" /></a></li>)}</ul>
      {college.history_job_id && <p className="discovery-muted"><Link to={`?job=${college.history_job_id}`}>查看本次复用的查找记录</Link></p>}
      {college.discovered_profiles > 0 && <p className="discovery-muted">{college.discovered_profiles} 位导师已通过审核。{college.topic
        ? `已读取 ${college.profiles_read} 位，已按「${college.topic}」核对 ${college.profiles_checked} 位。`
        : college.remaining_pages == null ? '还有未读链接，所需网页读取次数暂时无法估计。'
        : `按研究方向筛选这些主页预计至少还需要 ${college.remaining_pages} 次网页读取。`}</p>}
      {!!college.faculty_pending_review && <p className="discovery-muted">另有 {college.faculty_pending_review} 条官网线索等待审核。</p>}
      {!!college.faculty_rejected && <p className="discovery-muted">{college.faculty_rejected} 条线索未通过教师身份审核。</p>}
      {college.discovered_profiles === 0 && !college.faculty_pending_review && <p className="discovery-muted">本轮尚无通过审核的导师主页。</p>}
      {faculty.length > 0 && (college.topic
        ? <details><summary>查看官网目录里的全部名单（{faculty.length}）</summary>{facultyLinks}</details>
        : <section aria-label="官网导师名单"><h4>官网导师名单（{faculty.length}）</h4>{facultyLinks}</section>)}
      {college.unreadable_profiles > 0 && <p className="discovery-muted">{college.unreadable_profiles} 位导师的官网页面读取失败，未纳入本次方向判断。</p>}
      {college.directory_incomplete && <p className="discovery-muted">目录仍有待读分页或正文被截断，当前人数为已发现的下限。</p>}
      {!college.topic && <button type="button" className="button button--secondary" onClick={() => refine(college.school, college.department)}>按研究方向筛选</button>}
    </Card>}

    {!result.candidates.length && !result.notes?.length && !api.active(job) && !job.error && (!college || !!college.topic) && <p className="discovery-muted">{result.warnings.includes('DISCOVERY_NO_SEARCH') ? '本轮没有执行官网搜索，可以用明确的学校和院系重新查找。' : '这份任务尚未形成有充分官网身份依据的导师名单。'}</p>}
    {compared.length > 1 && <Card id="discovery-comparison" tabIndex={-1} className="discovery-comparison" role="region" aria-label="候选导师对比"><h2>候选导师对比</h2><div className="discovery-table-scroll" tabIndex={0} role="region" aria-label="可横向滚动的候选导师对比"><table><caption>已选导师的研究方向与依据</caption><thead><tr><th scope="col">比较项</th>{compared.map(({candidate,index}) => <th scope="col" key={index}>{candidate.name}</th>)}</tr></thead><tbody>
      {([
        ['学校 / 院系', (c: (typeof result.candidates)[number]) => `${c.school} · ${c.department}`],
        ['研究契合分析', (c: (typeof result.candidates)[number]) => c.fit_reason],
        ['方向衔接与待核条件', (c: (typeof result.candidates)[number]) => c.preparation],
        ['官网所见邮箱', (c: (typeof result.candidates)[number]) => c.email || '未取得'],
      ] as const).map(([label,value]) => <tr key={label}><th scope="row">{label}</th>{compared.map(({candidate,index}) => <td key={index}>{value(candidate)}</td>)}</tr>)}
      <TrainingRow subjects={compared.map(({ index, entry, datasetVersion }) => ({ key: index, id: entry?.id, version: datasetVersion }))} />
      {compared.some(({candidate}) => candidate.official_profile) && <tr><th scope="row">教师页面</th>{compared.map(({candidate,index}) => <td key={index}>{profileLink(candidate.official_profile) || '尚未核实'}</td>)}</tr>}
      <tr><th scope="row">研究依据</th>{compared.map(({candidate,index}) => <td key={index}><EvidenceLinks quotes={candidate.research_evidence} sources={sources} /></td>)}</tr>
      <tr><th scope="row">身份依据</th>{compared.map(({candidate,index}) => <td key={index}><EvidenceLinks quotes={candidate.identity_evidence} sources={sources} /></td>)}</tr>
    </tbody></table></div></Card>}
    <div className="discovery-candidates">{ranked.map(({ candidate, index, entry, datasetVersion }) => <article key={index} className="card discovery-candidate">
      <header><div><h2>{candidate.name}</h2><p>{candidate.school} · {candidate.department}</p></div></header>
      <div className="discovery-keypoints">
        <h3>研究契合分析</h3><AnalysisText className="discovery-fit" text={candidate.fit_reason} />
        {candidate.preparation && <><h3>方向衔接与待核条件</h3><AnalysisText className="discovery-preparation" text={candidate.preparation} /></>}
      </div>
      <div className="discovery-identity">
        {profileLink(candidate.official_profile)}
        {!entry && <p className="discovery-muted">{libraryMatches[index].isPending ? '正在核对导师库身份…' : libraryMatches[index].isError ? '导师库核对暂不可用' : '尚未核对到唯一的库内身份'}</p>}
      </div>
      <details><summary>查看来源与待核信息</summary>
        <h3>研究依据</h3><EvidenceLinks quotes={candidate.research_evidence} sources={sources} />
        <h3>身份依据</h3><EvidenceLinks quotes={candidate.identity_evidence} sources={sources} />
        {candidate.email && <p>官网所见邮箱：<span className="discovery-email">{candidate.email}</span></p>}
        {candidate.profile_fact_ids.length > 0 && <details><summary>本次参考了哪些本人资料</summary><ul>{candidate.profile_fact_ids.map(id => { const fact = result.profile_facts.find(f => f.id === id); return fact ? <li key={id}><strong>{fact.source}</strong>：{fact.text}</li> : null; })}</ul></details>}
        <div className="discovery-unknowns"><strong>仍需核实</strong><p>当年是否招生、推免接收要求和名额尚未核实。</p>{(candidate.unknowns?.length || 0) > 0 && <ul>{candidate.unknowns?.map((item, i) => <li key={i}>{item}</li>)}</ul>}</div>
      </details>
      <div className="discovery-candidate-actions">
        <div className="discovery-save-row">{reportComplete && <AddIntent discoveryId={job.id} index={index} originalIndices={result.candidate_groups?.[index]} />}
        {reportComplete && result.candidates.length > 1 && <label className="discovery-compare-check"><input type="checkbox" checked={comparison.includes(index)} disabled={!comparison.includes(index) && comparison.length >= 4} onChange={event => setComparison(event.target.checked ? [...comparison, index] : comparison.filter(id => id !== index))} /> 加入比较（最多四位）</label>}{compared.length > 1 && comparison.includes(index) && <a className="text-link" href="#discovery-comparison">查看对比表</a>}</div>
        {entry && <Link to={`/mentor-library/mentors/${encodeURIComponent(entry.id)}?${new URLSearchParams({ dataset_version: datasetVersion || '' })}`}>已入库 · 查看档案和评价</Link>}
        {reportComplete && <Link className="text-link" to={searchCandidates([index])}>查找招生与评价线索</Link>}
      </div>
    </article>)}</div>
    {result.warnings.includes('REPORT_ROWS_SKIPPED') && <p role="status">部分条目未通过校验，已保留审核通过的导师。</p>}
    {result.warnings.includes('COVERAGE_REVIEW_INCOMPLETE') && <p role="status">查漏未完成，可能还有其他符合条件的导师。</p>}
    {reportComplete && !!result.clarifications.length && <section className="discovery-clarifications"><h2>仍需核实</h2><ul>{result.clarifications.map((line, index) => <li key={index}>{line}</li>)}</ul></section>}
    {!!result.sources.length && <details className="discovery-sources"><summary>本次已读官网（{result.sources.length}）</summary><ul>{result.sources.map(source => <SourceText key={`${job.id}-${source.id}`} jobId={job.id} source={source} canRead={canRead} />)}</ul></details>}
    {reportComplete && result.candidates.length > 0 && result.warnings.some(code =>
      code === 'DISCOVERY_TIME_LIMIT' || code.startsWith('MODEL_')) &&
      <p className="discovery-muted">补充核对未全部完成，已有候选可以继续比较。</p>}
    </>;
}

export default function DiscoveryPage() {
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const selected = params.get('job') || '';
  const [question, setQuestion] = useState(params.get('q')?.slice(0, 2000) || '');
  const [revision, setRevision] = useState(0);
  const [profileChoice, setUseProfile] = useState<boolean | null>(null);
  const [maxSearches, setMaxSearches] = useState(15);
  const [maxPages, setMaxPages] = useState(30);
  const [resumePages, setResumePages] = useState<number | null>(null);
  const goalField = useRef<HTMLTextAreaElement>(null);
  const pending = useRef<{ signature: string; requestId: string } | null>(null);
  const profiles = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal) });
  const useProfile = profileChoice ?? (!!profiles.data?.latest && !params.has('q'));
  const capabilities = useQuery({ queryKey: ['mentor-discovery-capabilities'], queryFn: api.capabilities });
  const history = useQuery({ queryKey: ['mentor-discovery-jobs'], queryFn: api.jobs });
  const current = useQuery({ queryKey: ['mentor-discovery-job', selected], queryFn: () => api.job(selected), enabled: !!selected, retry: false, refetchInterval: query => api.active(query.state.data) ? 3000 : false });
  const handleScopeError = (error: unknown, originalQuestion: string) => {
    if (error instanceof ApiError && error.code === 'DISCOVERY_PROFILE_MISMATCH') {
      pending.current = null;
      setUseProfile(false);
      setQuestion(originalQuestion);
      goalField.current?.scrollIntoView({ block: 'center' });
    }
  };
  const create = useMutation({ mutationFn: api.create, retry: false, onError: (error, request) => handleScopeError(error, request.question || ''), onSuccess: item => { pending.current = null; cache.setQueryData(['mentor-discovery-job', item.id], item); setParams({ job: item.id }); void cache.invalidateQueries({ queryKey: ['mentor-discovery-jobs'] }); } });
  const action = useMutation({ mutationFn: ({ name, pages }: { name: 'cancel' | 'resume'; pages?: number }) => api.action(selected, name, pages), retry: false, onError: error => handleScopeError(error, current.data?.request.question || question), onSuccess: item => { setResumePages(null); cache.setQueryData(['mentor-discovery-job', item.id], item); void cache.invalidateQueries({ queryKey: ['mentor-discovery-jobs'] }); } });
  useEffect(() => setResumePages(null), [selected]);
  const pageCap = capabilities.data?.max_pages ?? 300;
  const formPageCap = pageCap;
  useEffect(() => setMaxPages(value => Math.min(value, formPageCap)), [formPageCap]);
  const college = current.data?.result?.college;
  const atPageLimit = !!current.data?.resume_requires_increase;
  const pageCapReached = (current.data?.request.max_pages ?? 0) >= pageCap;
  const refine = (school: string, department: string) => {
    setUseProfile(false);
    setQuestion(`${school}${department}研究`);
    goalField.current?.focus();
  };
  useEffect(() => { if (current.data && !api.active(current.data)) void cache.invalidateQueries({ queryKey: ['mentor-discovery-jobs'] }); }, [current.data?.status, current.data?.id, cache]);
  const results = useRef<HTMLElement>(null);
  const searching = api.active(current.data);
  const loaded = !!current.data;
  useEffect(() => {
    if (!loaded || !selected) return;
    const node = results.current;
    const layout = node?.parentElement;
    if (!node || !layout) return;
    const centerResults = () => {
      const header = document.querySelector('.app-header')?.getBoundingClientRect().height ?? 0;
      const report = node.getBoundingClientRect();
      const tall = report.height > window.innerHeight - header;
      // Keep the start of a long report visible when centering the first match.
      const focus = searching ? node.querySelector('.discovery-progress')
        : tall ? node.querySelector('.discovery-candidate header') : node;
      const box = (focus ?? node).getBoundingClientRect();
      const centered = box.top + box.height / 2 - (window.innerHeight + header) / 2;
      const shift = tall && !searching ? Math.min(centered, report.top - header - 12) : centered;
      const top = Math.max(0, window.scrollY + shift);
      // A collapsed history may leave too little room below the waiting panel to center it.
      const extra = Math.ceil(top + window.innerHeight - document.documentElement.scrollHeight);
      if (extra > 0) layout.style.paddingBottom = `${extra}px`;
      window.scrollTo({
        top,
        behavior: window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'instant' : 'smooth',
      });
    };
    // Suspense may still hide the page. Measure after the first visible layout,
    // then stop observing so follow-up matches and manual scrolling stay put.
    let frame = 0;
    const observer = new ResizeObserver(([entry]) => {
      if (!entry.contentRect.height) return;
      observer.disconnect();
      frame = requestAnimationFrame(centerResults);
    });
    observer.observe(node);
    return () => {
      observer.disconnect();
      cancelAnimationFrame(frame);
      layout.style.removeProperty('padding-bottom');
    };
  }, [selected, loaded, searching]);
  const start = () => {
    const body = { profile_revision: useProfile ? revision || profiles.data?.latest?.profile_revision || 0 : null, question: question.trim(), max_searches: maxSearches, max_pages: maxPages };
    const signature = JSON.stringify(body);
    if (pending.current?.signature !== signature) pending.current = { signature, requestId: crypto.randomUUID() };
    create.mutate({ ...body, request_id: pending.current.requestId });
  };
  return <div className="discovery-page"><PageHead title="匹配比较" description="匹配与你契合度高的导师" actions={<Link className="button button--secondary" to="/mentor-intents">意向导师</Link>} />
    <div className={`discovery-layout ${selected ? 'has-job' : 'new-search'}`}><form className="card discovery-form" onSubmit={event => { event.preventDefault(); start(); }}>
      <label className="discovery-mode">查找方式<select value={useProfile ? 'profile' : 'question'} onChange={event => setUseProfile(event.target.value === 'profile')}><option value="profile">使用研究画像联网查找</option><option value="question">直接描述需求（不使用画像）</option></select></label>
      {useProfile && (profiles.isPending ? <p role="status">正在读取研究画像…</p> : profiles.isError ? <p role="alert">画像读取失败。<button type="button" className="text-link" onClick={() => profiles.refetch()}>重新读取</button></p> : !profiles.data.latest ? <p>先确认一版<Link to="/application-profile">研究画像</Link>，或切换为直接描述需求。</p> : <label>研究画像<select name="profile-revision" value={revision || profiles.data.latest.profile_revision} onChange={event => setRevision(Number(event.target.value))}>{profiles.data.revisions.map(item => <option value={item.profile_revision} key={item.profile_revision}>画像 v{item.profile_revision}</option>)}</select></label>)}
      <label className="discovery-goal">目标院校、学科或研究问题<SearchHistory field="mentor-discovery.question" value={question} select={setQuestion}><textarea ref={goalField} name="research-goal" autoComplete="off" rows={3} value={question} maxLength={2000} onChange={event => setQuestion(event.target.value)} placeholder="例如：寻找长三角高校研究数字劳动、平台治理的社会学导师…" /></SearchHistory></label>
      {!useProfile && profiles.isSuccess && !profiles.data.latest && <Link className="text-link" to="/application-profile">完善研究画像</Link>}
      <details className="discovery-limits"><summary>单次查找范围</summary><label>搜索次数上限（最多 {capabilities.data?.max_searches ?? 50} 次）<input name="max-searches" type="number" required min={1} max={capabilities.data?.max_searches ?? 50} step={1} value={maxSearches || ''} onChange={e => setMaxSearches(Number(e.target.value))} /></label><label>网页读取上限<input name="max-pages" type="number" min={1} max={formPageCap} step={1} required value={maxPages || ''} onChange={e => setMaxPages(Number(e.target.value))} /></label><p className="discovery-muted">含自动补查。每次打开新的官网页面或分页均计入额度，已读页面可复用。</p></details>
      <button className="button button--primary" disabled={create.isPending || (useProfile ? !profiles.data?.latest : !question.trim()) || !capabilities.data?.ready} type="submit"><Search size={16} aria-hidden="true" />{create.isPending ? (useProfile && question.trim() ? '正在核对研究方向…' : '正在提交…') : '开始查找导师'}</button>
      {capabilities.isError && <p className="discovery-error" role="alert">服务状态读取失败。<button className="text-link" type="button" onClick={() => capabilities.refetch()}>重试</button></p>}{capabilities.data?.ready === false && <p className="discovery-muted">联网搜索尚未配置，请联系管理员。</p>}{create.isError && <p className="discovery-error" role="alert">{api.message(create.error)}</p>}
      </form>

    {selected && <section ref={results} className="discovery-workspace" aria-label="导师查找结果">{current.isPending ? <div role="status"><p>正在读取查找进度…</p><Skeleton height="var(--space-16)" /></div> : current.isError ? <div role="alert"><p>{api.message(current.error)}</p><button className="button button--secondary" type="button" onClick={() => current.refetch()}>重新读取</button></div> : current.data && <><div className="discovery-result-heading"><JobHeading key={current.data.id} question={current.data.request.question} /><div>{api.active(current.data) && <button className="button button--secondary" type="button" disabled={action.isPending || current.data.cancel_requested} onClick={() => action.mutate({ name: 'cancel' })}>取消查找</button>}{current.data.can_resume && (!atPageLimit || current.data.status !== 'partial') && <button className="button button--secondary" type="button" disabled={action.isPending} onClick={() => action.mutate({ name: 'resume' })}>继续这次查找</button>}</div></div>{atPageLimit && !api.active(current.data) && <Card>
      <h3>已达到基础网页读取上限</h3>
      <p>当前上限 {current.data.request.max_pages} 次。{college
        ? `覆盖已发现链接至少需要 ${college.minimum_page_limit} 次${college.remaining_pages == null ? '，剩余待读次数暂时无法估计' : `，已知还有 ${college.remaining_pages} 页待读`}。`
        : '可以提高读取上限，继续核对已发现的官网线索。'}</p>
      {current.data.can_resume && !pageCapReached ? <form onSubmit={event => {
        event.preventDefault();
        if (resumePages) action.mutate({ name: 'resume', pages: resumePages });
      }}>
        <label>提高本次基础网页读取上限 <input type="number" required min={current.data.request.max_pages + 1} max={pageCap} step={1}
          value={resumePages ?? ''} placeholder={String(Math.min(pageCap, college?.minimum_page_limit ?? current.data.request.max_pages + 6))}
          onChange={event => setResumePages(event.target.value ? Number(event.target.value) : null)} /></label>
        <button className="button button--secondary" type="submit" disabled={action.isPending || resumePages === null}>提高上限并继续</button>
      </form> : <p>本次已达到可设上限 {pageCap} 次，已读结果仍可查看。</p>}
    </Card>}{current.data.can_resume && <p className="discovery-muted">继续会复用已读来源，尚未完成的外部调用可能重新计费。</p>}{action.isError && <p role="alert" className="discovery-error">{api.message(action.error)}</p>}<Result key={current.data.id} job={current.data} canRead={capabilities.data?.can_view_snapshots === true} refine={refine} /></>}</section>}
      <details className="discovery-history"><summary><History size={18} aria-hidden="true" />查找记录{history.data && <span>{history.data.length}</span>}</summary><div className="discovery-history-heading"><button type="button" className="text-link" onClick={() => history.refetch()}>刷新</button></div>{history.isPending ? <p role="status">正在读取…</p> : history.isError ? <p role="alert">{api.message(history.error)}</p> : history.data.length ? <ul>{history.data.map(item => <li key={item.id}><Link to={`?job=${item.id}`} aria-current={selected === item.id ? 'page' : undefined}><strong>{jobTitle(item.request.question)}</strong><span>{selected === item.id && current.data ? api.status[current.data.status] : api.status[item.status]} · {item.request.profile_revision ? `画像 v${item.request.profile_revision}` : '不使用画像'}</span><time>{formatDate(item.created_at)}</time></Link></li>)}</ul> : <p className="discovery-muted">第一份查找结果会保存在这里。</p>}</details>
    </div>
  </div>;
}
