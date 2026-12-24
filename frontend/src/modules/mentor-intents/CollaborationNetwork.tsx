import { useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Card } from '../../shared/Card';
import { formatDate } from '../../shared/format';
import * as api from './api';
import './collaboration.css';

const active = (job?: api.NetworkJob) => job?.status === 'queued' || job?.status === 'running';
const stages: Record<string, string> = { queued: '等待核查', searching: '检索导师官网', reading: '读取官网资料', identity: '核对学术作者身份', metadata: '核对论文记录', papers: '整理共同论文', auditing: '复核作者身份', complete: '核查结果已保存', stopped: '本轮未完成', interrupted: '核查已暂停', failed: '本轮未完成', cancelled: '已取消' };
const outcomeLabels: Record<string, string> = { complete: '已完成', partial: '部分样本', no_works: '已确认，区间无论文', identity_unconfirmed: '身份待确认', identity_conflict: '身份证据冲突', source_incomplete: '来源不完整', cancelled: '已取消', failed: '核查失败', interrupted: '核查中断' };
const relation = { same_institution: '同机构署名', different_institution: '跨机构署名', mixed: '机构记录随论文不同', unknown: '署名机构待核' };

function summary(job?: api.NetworkJob) {
  if (!job) return '';
  if (active(job)) return `${stages[job.stage] || job.stage}…`;
  if (job.status === 'cancelled') return '已取消';
  if (job.error === 'NETWORK_METADATA_LIMIT') return '学术索引限流';
  if (job.error === 'NETWORK_RETRY_LIMIT') return '重试次数已用完';
  if (job.error === 'NETWORK_METADATA_BUDGET') return '本次检索预算已用完';
  if (job.error === 'NETWORK_TIMEOUT' || job.error === 'NETWORK_INTERRUPTED') return '核查中断';
  if (job.error) return outcomeLabels[job.result.outcome || ''] || '本轮未完成';
  if (job.result.outcome) return outcomeLabels[job.result.outcome] || job.result.outcome;
  return job.result.identity ? '已完成' : '身份待确认';
}

function NetworkGraph({ job, selected, select }: { job: api.NetworkJob; selected: string; select: (id: string) => void }) {
  const nodes = (job.result.collaborators || []).slice(0, 8);
  if (!nodes.length) return null;
  return <svg className="collaboration-graph" viewBox="0 0 600 420" role="img" aria-label={`${job.target.name || '导师'}的共同署名网络，显示合作论文数最多的${nodes.length}位作者`}>
    <title>连线粗细表示本次样本中的共同论文数；关系为共同署名。</title>
    {nodes.map((node, i) => {
      const angle = -Math.PI / 2 + i * Math.PI * 2 / nodes.length;
      const x = 300 + 215 * Math.cos(angle), y = 210 + 145 * Math.sin(angle);
      return <g key={node.id}><line x1="300" y1="210" x2={x} y2={y} className="collaboration-edge" strokeWidth={1 + Math.log2(node.shared_papers + 1)} />
        <g role="button" tabIndex={0} aria-label={`${node.name}，共同署名${node.shared_papers}篇，${relation[node.affiliation_relation]}`} aria-pressed={node.id === selected}
          onClick={() => select(node.id)} onKeyDown={event => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); select(node.id); } }} className={node.id === selected ? 'collaboration-node is-selected' : 'collaboration-node'}>
          <title>{node.name} · {relation[node.affiliation_relation]}</title><circle cx={x} cy={y} r="24" />
          <text x={x} y={y + 5} textAnchor="middle">{node.shared_papers}篇</text><text x={x} y={y + 43} textAnchor="middle">{node.name.length > 17 ? node.name.slice(0, 16) + '…' : node.name}</text>
        </g></g>;
    })}<g className="collaboration-center"><circle cx="300" cy="210" r="48" /><text x="300" y="215" textAnchor="middle">{job.target.name}</text></g>
  </svg>;
}

type SnapshotProps = {
  item: api.Intent;
  job: api.NetworkJob;
  onEdit?: () => void;
  onRetry?: () => void;
  onConfirm: (decision: 'confirm' | 'reject' | 'unsure', authorId?: string) => void;
  confirmPending: boolean;
};

function Snapshot({ item, job, onEdit, onRetry, onConfirm, confirmPending }: SnapshotProps) {
  const [selected, setSelected] = useState('');
  const [selectedCandidate, setSelectedCandidate] = useState('');
  const [sourceId, setSourceId] = useState('');
  const [page, setPage] = useState(0);
  const collaborators = job.result.collaborators || [];
  const visible = collaborators.slice(page * 10, page * 10 + 10);
  const node = (job.result.collaborators || []).find(n => n.id === selected) || (job.result.collaborators || [])[0];
  const source = useQuery({ queryKey: ['mentor-network-source', item.id, job.id, sourceId], queryFn: () => api.networkSource(item.id, job.id, sourceId), enabled: !!sourceId, retry: false });
  const papers = node ? (job.result.papers || []).filter(p => node.paper_ids.includes(p.id)) : [];
  const outcome = job.result.outcome;
  const candidates = job.result.identity_candidates || [];
  const pending = !active(job) && !job.result.identity && (!outcome || ['identity_unconfirmed', 'identity_conflict', 'source_incomplete'].includes(outcome));
  const finished = outcome ? ['complete', 'partial', 'no_works'].includes(outcome) : job.status === 'succeeded' || job.status === 'partial';
  const counted = !active(job) && !pending && !!job.result.identity && finished;
  const sourceIssue = outcome === 'source_incomplete' || (job.result.warnings || []).some(text => text.includes('无法读取') || text.includes('被截断'));
  return <div className="collaboration-snapshot">
    <p className="intent-muted">{job.request.year_start}—{job.request.year_end} · {formatDate(job.updated_at)} · 基于意向记录 v{job.intent_revision}</p>
    {job.intent_revision !== item.revision && <p className="intent-muted">这是先前资料版本的快照，可按当前资料新建核查。</p>}
    <p role="status">{summary(job)}</p>
    {job.error && <p role="alert" className="intent-error">{api.message(job.error, '本次合作网络核查中断，请查看已保存的核查进度。')}</p>}
    {job.result.identity && <p>学术作者：<a href={job.result.identity.url} target="_blank" rel="noopener noreferrer">{job.result.identity.name}</a>{job.result.identity.orcid && <> · <a href={job.result.identity.orcid} target="_blank" rel="noopener noreferrer">ORCID</a></>}</p>}
    {pending && <section className="collaboration-identity-pending" aria-label="核对导师身份">
      <p role="status">还不能确定哪位学术作者是这位导师，暂未统计论文。请核对作者信息。</p>
      {job.result.user_decision === 'rejected' && <p role="status">已标记为“都不是”。请补充或更正导师资料后重新核查。</p>}
      {job.result.user_decision === 'unsure' && <p className="intent-muted">你暂时无法判断；稍后可从历史记录继续确认。</p>}
      {job.result.user_decision === 'confirmed' && <p role="status">已确认导师身份，正在重新核查。</p>}
      {(!candidates.length || job.result.user_decision === 'rejected') && <>
        <p>当前导师：{job.target.name} · {job.target.school}{job.target.department ? ` · ${job.target.department}` : ''}</p>
        {job.target.homepage && <p><a href={job.target.homepage} target="_blank" rel="noopener noreferrer">官方主页</a></p>}
        <p className="intent-muted">缺少可对应的英文署名、ORCID 或代表论文依据。</p>
      </>}
      {candidates.length > 0 && job.result.user_decision !== 'rejected' && <>
        <h3>确认导师身份</h3>
        <p className="intent-muted">逐项核对英文署名、机构、代表论文和 ORCID。系统不会默认选择第一位。</p>
        <fieldset className="collaboration-candidates"><legend>候选学术作者</legend>
          {candidates.map(c => <div className="collaboration-candidate" key={c.id}>
            <label><input type="radio" name={`candidate-${job.id}`} value={c.id} checked={selectedCandidate === c.id} onChange={() => setSelectedCandidate(c.id)} /> <strong>{c.name}</strong></label>
            {c.orcid && <p>ORCID：<a href={c.orcid} target="_blank" rel="noopener noreferrer">{c.orcid}</a></p>}
            <p>机构：{c.institutions?.length ? c.institutions.join('；') : '未提供'}</p>
            {(c.match_points || []).length > 0 && <p>匹配点：{(c.match_points || []).join('；')}</p>}
            {(c.concerns || []).length > 0 && <p>疑点：{(c.concerns || []).join('；')}</p>}
            {(c.works || []).length > 0 && <details><summary>代表论文（{(c.works || []).length}）</summary><ul>{(c.works || []).slice(0, 5).map(w => <li key={w.id}><a href={w.url} target="_blank" rel="noopener noreferrer">{w.title}</a>{w.year ? ` · ${w.year}` : ''}{(w.authorships || []).length > 0 && <div className="intent-muted">{(w.authorships || []).slice(0, 8).map((a, i) => <span key={i}>{a.name || '未提供姓名'}{(a.institutions || []).length ? `（${(a.institutions || []).join('、')}）` : ''}{i + 1 < Math.min((w.authorships || []).length, 8) ? '；' : ''}</span>)}</div>}</li>)}</ul></details>}
            <p><a href={c.url} target="_blank" rel="noopener noreferrer">查看学术作者记录</a></p>
          </div>)}
        </fieldset>
        <div className="intent-actions">
          <button type="button" className="button button--primary" disabled={!selectedCandidate || confirmPending} onClick={() => onConfirm('confirm', selectedCandidate)}>{confirmPending ? '正在提交…' : '确认是这位导师并继续'}</button>
          <button type="button" className="button button--secondary" disabled={confirmPending} onClick={() => onConfirm('reject')}>都不是</button>
          <button type="button" className="button button--secondary" disabled={confirmPending} onClick={() => onConfirm('unsure')}>暂时无法判断</button>
        </div>
      </>}
      <div className="intent-actions">
        {onEdit && <button type="button" className="button button--secondary" onClick={onEdit}>核对并补充资料</button>}
        {sourceIssue && onRetry && <button type="button" className="button button--secondary" disabled={confirmPending} onClick={onRetry}>重试读取</button>}
      </div>
    </section>}
    {counted && <p>本次核对 {job.result.sampled_works} 篇去重论文，记录 {job.result.collaborators_total} 位共同署名作者。{job.result.has_more ? `索引在所选年份内有 ${job.result.indexed_works} 条记录，当前结果为部分样本。` : ''}</p>}
    {counted && outcome === 'no_works' && <p className="intent-muted">已确认身份，但所选年份内没有可统计的论文记录。</p>}
    {(job.result.collaborators_total ?? 0) > (job.result.collaborators || []).length && <p className="intent-muted">频次表显示共同论文数最多的 {(job.result.collaborators || []).length} 位作者。</p>}
    {(job.result.warnings || []).map((text, i) => <p className="intent-muted" key={i}>{text}</p>)}
    <NetworkGraph job={job} selected={node?.id || ''} select={setSelected} />
    {(job.result.collaborators || []).length > 0 && <><div className="intent-table-scroll" role="region" aria-label="合作频次表" tabIndex={0}><table><caption>本次论文样本的共同署名记录</caption><thead><tr><th scope="col">作者</th><th scope="col">共同论文</th><th scope="col">论文署名机构</th></tr></thead><tbody>{visible.map(n => <tr key={n.id}><th scope="row"><button type="button" className="text-link" aria-pressed={node?.id === n.id} onClick={() => setSelected(n.id)}>{n.name}</button></th><td>{n.shared_papers} 篇</td><td>{relation[n.affiliation_relation]}<br />{n.institutions.join('；') || '未提供'}</td></tr>)}</tbody></table></div>
      {collaborators.length > 10 && <div className="intent-actions"><button className="text-link" type="button" disabled={page === 0} onClick={() => setPage(p => p - 1)}>上一页作者</button><span>{page + 1} / {Math.ceil(collaborators.length / 10)}</span><button className="text-link" type="button" disabled={(page + 1) * 10 >= collaborators.length} onClick={() => setPage(p => p + 1)}>下一页作者</button></div>}
      {node && <section aria-label="共同论文依据"><h3>{node.name} · 共同论文</h3><p><a href={node.url} target="_blank" rel="noopener noreferrer">查看学术作者记录</a></p><ul>{papers.map(p => <li key={p.id}><a href={p.url} target="_blank" rel="noopener noreferrer">{p.title}</a> · {p.year ?? '年份待核'}{p.authors_truncated ? ' · 作者列表有截断' : ''}</li>)}</ul></section>}</>}
    <details><summary>核查来源与作者身份依据</summary>
      {job.result.identity?.evidence.map((e, i) => <p key={i}>{e.quote} <button type="button" className="text-link" onClick={() => setSourceId(e.source_id)}>查看所引原文</button></p>)}
      <ul>{job.sources.map(s => <li key={s.id}><a href={s.url} target="_blank" rel="noopener noreferrer">{s.title || s.url}</a> · {formatDate(s.fetched_at)} <button type="button" className="text-link" onClick={() => setSourceId(s.id)}>保存的原文</button></li>)}</ul>
      {sourceId && (source.isPending ? <p role="status">正在读取原文…</p> : source.isError ? <p role="alert">{api.message(source.error)}</p> : <pre className="collaboration-source">{source.data?.text}</pre>)}
    </details>
  </div>;
}

export default function CollaborationNetwork({ item, onEdit }: { item: api.Intent; onEdit?: () => void }) {
  const cache = useQueryClient();
  const request = useRef<string | null>(null);
  const [selectedJob, setSelectedJob] = useState('');
  const year = new Date().getFullYear();
  const [yearStart, setYearStart] = useState(year - 4);
  const [yearEnd, setYearEnd] = useState(year);
  const [maxWorks, setMaxWorks] = useState(50);
  const query = useQuery({ queryKey: ['mentor-networks', item.id], queryFn: () => api.networks(item.id), retry: false,
    refetchInterval: q => q.state.data?.some(j => active(j)) ? 3000 : false });
  const latest = query.data?.[0];
  const job = query.data?.find(j => j.id === selectedJob) || latest;
  const update = (result: api.NetworkJob) => { setSelectedJob(result.id); cache.setQueryData<api.NetworkJob[]>(['mentor-networks', item.id], old => [result, ...(old || []).filter(j => j.id !== result.id)].slice(0, 8)); };
  const create = useMutation({ mutationFn: (range?: {year_start: number; year_end: number; max_works: number}) => { request.current ||= crypto.randomUUID(); const selected = range || {year_start: yearStart, year_end: yearEnd, max_works: maxWorks}; return api.createNetwork(item.id, { request_id: request.current, expected_revision: item.revision, ...selected }); }, retry: false,
    onSuccess: result => { request.current = null; update(result); } });
  const action = useMutation({ mutationFn: (name: 'resume' | 'cancel') => api.networkAction(item.id, job!.id, name), retry: false, onSuccess: update });
  const confirm = useMutation({ mutationFn: ({ decision, authorId }: { decision: 'confirm' | 'reject' | 'unsure'; authorId?: string }) => api.networkConfirm(item.id, job!.id, { decision, author_id: authorId }), retry: false, onSuccess: update });
  return <Card><section className="collaboration-panel"><h2>合作网络</h2><p>从官网核对学术作者，再按共同论文查看合作线索。</p>
    <form className="collaboration-controls" onSubmit={event => { event.preventDefault(); create.mutate(); }}>
      <label>起始年份<input type="number" min={Math.max(1900, yearEnd - 20)} max={yearEnd} required value={yearStart} onChange={e => { setYearStart(Number(e.target.value)); request.current = null; }} /></label>
      <label>结束年份<input type="number" min={yearStart} max={year} required value={yearEnd} onChange={e => { setYearEnd(Number(e.target.value)); request.current = null; }} /></label>
      <label>最多读取论文<select value={maxWorks} onChange={e => { setMaxWorks(Number(e.target.value)); request.current = null; }}>{[25, 50, 100].map(n => <option key={n} value={n}>{n} 篇</option>)}</select></label>
      <button className="button button--secondary" type="submit" disabled={item.preferences.archived || create.isPending || active(latest)}>{create.isPending ? '正在创建…' : latest ? '按当前资料重新核查' : '核查合作网络'}</button>
    </form>
    {item.preferences.archived && <p className="intent-muted">恢复这条意向后可创建新的核查。</p>}
    {(create.isError || action.isError || confirm.isError) && <p className="intent-error" role="alert">{api.message(create.error || action.error || confirm.error)}</p>}
    {query.isPending ? <p role="status">正在读取合作网络记录…</p> : query.isError ? <p role="alert">{api.message(query.error)} <button type="button" className="text-link" onClick={() => query.refetch()}>重试</button></p> : !job ? <p className="intent-muted">尚无核查记录。任务只使用导师公开资料，不使用你的画像、备注或联系记录。</p> : <>
      {(query.data?.length || 0) > 1 && <label>历史核查<select value={job.id} onChange={e => setSelectedJob(e.target.value)}>{query.data?.map(j => <option key={j.id} value={j.id}>{formatDate(j.created_at)} · {j.request.year_start}—{j.request.year_end} · {summary(j)}</option>)}</select></label>}
      <div className="intent-actions">{active(job) && <button className="text-link" disabled={action.isPending || job.cancel_requested} onClick={() => action.mutate('cancel')}>{job.cancel_requested ? '正在取消…' : '取消核查'}</button>}{job.can_resume && <button className="text-link" disabled={action.isPending} onClick={() => action.mutate('resume')}>继续这次核查</button>}</div>
      <Snapshot key={job.id} item={item} job={job} onEdit={onEdit} onRetry={() => create.mutate({year_start: job.request.year_start ?? yearStart, year_end: job.request.year_end ?? yearEnd, max_works: job.request.max_works ?? maxWorks})} onConfirm={(decision, authorId) => confirm.mutate({ decision, authorId })} confirmPending={confirm.isPending} />
    </>}
  </section></Card>;
}
