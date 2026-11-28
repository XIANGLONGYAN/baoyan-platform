import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { getIntake } from '../profile-intake/api';
import * as api from './api';
import './library.css';
import FavoriteButton from './FavoriteButton';

const statusText: Record<string, string> = { queued: '等待解释', running: '正在分析', succeeded: '已完成', partial: '基础推荐已保存，解释未完成', interrupted: '任务已中断', cancelled: '已取消', failed: '未完成' };

function CandidateCard({ candidate, version, checked, toggle }: { candidate: api.Candidate; version: string; checked: boolean; toggle: () => void }) {
  return <article className="ml-card"><h3><Link to={`/mentor-library/mentors/${encodeURIComponent(candidate.mentor.id)}?${new URLSearchParams({ dataset_version: version })}`}>{candidate.mentor.name}</Link></h3>
    <FavoriteButton id={candidate.mentor.id} version={version} name={candidate.mentor.name} /><p>{candidate.mentor.institution} · {candidate.mentor.department}</p><p>{candidate.mentor.directions}</p>
    <p>研究线索命中：{candidate.matched_terms.join('、')}</p><p>条件：{candidate.condition_status === 'unknown' ? '尚有条件待核实' : '本次可核对条件未发现冲突'}</p>
    {candidate.warnings.map(w => <p className="ml-muted" key={w}>{w}</p>)}
    {candidate.explanation && <p style={{ whiteSpace: 'pre-wrap' }}>{candidate.explanation}</p>}
    <details><summary>查看匹配依据</summary>{candidate.evidence.map((e, i) => <p key={i}>{String(e.text || '')}</p>)}</details>
    <label className="ml-selection"><input type="checkbox" checked={checked} onChange={toggle} />加入比较</label></article>;
}

export default function MatchingPage() {
  const [params, setParams] = useSearchParams();
  const id = params.get('job') || '';
  const cache = useQueryClient();
  const [revision, setRevision] = useState(0);
  const [explain, setExplain] = useState(false);
  const [selected, setSelected] = useState<string[]>([]);
  const pending = useRef<string | null>(null);
  const profiles = useQuery({ queryKey: ['profile-intake'], queryFn: () => getIntake() });
  const history = useInfiniteQuery({ queryKey: ['mentor-library-history'], initialPageParam: 1, queryFn: ({ pageParam }) => api.history(pageParam), getNextPageParam: (last, pages) => last.length === 20 ? pages.length + 1 : undefined });
  const current = useQuery({ queryKey: ['mentor-library-job', id], queryFn: () => api.job(id), enabled: !!id, retry: false, refetchInterval: q => api.active(q.state.data) ? 2500 : false });
  const create = useMutation({ mutationFn: api.create, retry: false, onSuccess: job => { pending.current = null; setSelected([]); cache.setQueryData(['mentor-library-job', job.id], job); setParams({ job: job.id }); void cache.invalidateQueries({ queryKey: ['mentor-library-history'] }); } });
  const action = useMutation({ mutationFn: (name: 'resume' | 'cancel') => api.action(id, name), onSuccess: job => { cache.setQueryData(['mentor-library-job', job.id], job); void cache.invalidateQueries({ queryKey: ['mentor-library-history'] }); } });
  const comparison = useMutation({ mutationFn: () => api.compare(id, selected) });
  const versions = profiles.data?.revisions || [];
  const job = current.data;
  function toggle(mentor: string) { setSelected(old => old.includes(mentor) ? old.filter(x => x !== mentor) : old.length < 3 ? [...old, mentor] : old); comparison.reset(); }
  return <div className="ml-page"><header><p className="ml-eyebrow">从已有画像出发</p><h1>寻找值得进一步了解的导师</h1><p>检索全部入库机构，当前不按国内／境外筛选，也不自动联网。推荐依据是研究线索，不能代表适用于国内保研、招生名额或录取概率。地区限制无法核验时列为待核实。</p></header>
    <form className="ml-card ml-form" onSubmit={e => { e.preventDefault(); const value = revision || versions[0]?.profile_revision; if (!value) return; pending.current ||= crypto.randomUUID(); create.mutate({ request_id: pending.current, profile_revision: value, top_k: 5, explain, institutions: [], cities: [] }); }}>
      <label>确认画像版本<select value={revision || versions[0]?.profile_revision || ''} onChange={e => { setRevision(Number(e.target.value)); pending.current = null; }}>{versions.map(v => <option key={v.profile_revision} value={v.profile_revision}>画像 v{v.profile_revision}</option>)}</select></label>
      <label><span><input style={{ width: 'auto' }} type="checkbox" checked={explain} onChange={e => { setExplain(e.target.checked); pending.current = null; }} /> 请求模型辅助解释</span><small>不勾选时仅使用规则检索，不调用模型。</small></label>
      <button className="button button--primary" disabled={!versions.length || create.isPending}>生成推荐</button>
      {!versions.length && <p>{profiles.isPending ? '正在读取画像…' : <Link to="/application-profile">请先建立并确认研究画像</Link>}</p>}
      {create.isError && <p role="alert">{api.message(create.error)}</p>}{profiles.isError && <p role="alert">{api.message(profiles.error)}</p>}</form>
    <details><summary>历史推荐</summary>{history.isError && <p role="alert">{api.message(history.error)}</p>}{history.data?.pages.flat().map(h => <p key={h.id}><Link to={`?job=${h.id}`} onClick={() => { setSelected([]); comparison.reset(); }}>画像v{h.profile_revision} · {statusText[h.status] || h.status} · {new Date(h.created_at).toLocaleString()}</Link></p>)}{history.hasNextPage && <button disabled={history.isFetchingNextPage} onClick={() => void history.fetchNextPage()}>加载更多历史</button>}</details>
    {current.isError && <p role="alert">{api.message(current.error)}</p>}{id && current.isPending && <p role="status">正在读取推荐…</p>}
    {job && <section aria-label="推荐结果"><h2>{statusText[job.status] || job.status}</h2><p className="ml-muted">画像v{job.profile_revision} · 数据{job.dataset_version} · 规则{job.rule_version}</p>
      {job.warnings.map(w => <p className="ml-notice" key={w}>{w}</p>)}{job.error && <p role="alert">解释任务：{job.error}。基础候选仍可查看。</p>}
      <div className="ml-nav">{api.active(job) && <button disabled={action.isPending} onClick={() => action.mutate('cancel')}>取消解释</button>}{job.can_resume && <button disabled={action.isPending} onClick={() => action.mutate('resume')}>继续解释（可能产生调用费用）</button>}</div>
      {action.isError && <p role="alert">{api.message(action.error)}</p>}
      {!job.candidates.length && <p>当前没有条件已核对的匹配候选；请查看待核实候选或补充研究画像。系统不会凑数。</p>}
      <div className="ml-grid">{job.candidates.map(c => <CandidateCard key={c.mentor.id} candidate={c} version={job.dataset_version} checked={selected.includes(c.mentor.id)} toggle={() => toggle(c.mentor.id)} />)}</div>
      {!!job.pending_candidates?.length && <><h2>待核实候选</h2><p>这些导师存在研究关联，但不能认定已经满足全部限制。</p><div className="ml-grid">{job.pending_candidates.map(c => <CandidateCard key={c.mentor.id} candidate={c} version={job.dataset_version} checked={selected.includes(c.mentor.id)} toggle={() => toggle(c.mentor.id)} />)}</div></>}
      <button className="button button--secondary" disabled={!selected.length || comparison.isPending} onClick={() => comparison.mutate()}>比较已选导师（{selected.length}/3）</button>
      {comparison.isError && <p role="alert">{api.message(comparison.error)}</p>}
      {comparison.data && comparison.data.recommendation_id === job.id && <div className="ml-table"><table><caption>同一画像、数据版本与规则下的比较</caption><thead><tr><th>比较维度</th>{comparison.data.candidates.map(c => <th key={c.mentor.id}>{c.mentor.name}</th>)}</tr></thead><tbody>
        <tr><th>学校</th>{comparison.data.candidates.map(c => <td key={c.mentor.id}>{c.mentor.institution}</td>)}</tr>
        <tr><th>匹配研究线索</th>{comparison.data.candidates.map(c => <td key={c.mentor.id}>{c.matched_terms.join('、')}</td>)}</tr>
        <tr><th>条件核对</th>{comparison.data.candidates.map(c => <td key={c.mentor.id}>{c.condition_status === 'unknown' ? '存在待核实条件' : '可核对条件未发现冲突'}</td>)}</tr>
        <tr><th>数据缺口</th>{comparison.data.candidates.map(c => <td key={c.mentor.id}>{c.warnings.join('；')}</td>)}</tr>
      </tbody></table></div>}
    </section>}
  </div>;
}
