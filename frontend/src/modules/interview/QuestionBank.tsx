import { useRef, useState, type ReactNode } from 'react';
import { Link, useLocation, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Search } from 'lucide-react';
import { formatDate } from '../../shared/format';
import * as api from './api';
import { PageHead } from '../../shared/PageHead';
import { EmptyState } from '../../shared/EmptyState';
import { Skeleton } from '../../shared/Skeleton';
import DefenseCard from './DefenseCard';

export function SaveHistoryQuestion({ session, number }: { session: string; number: number }) {
  const requestId = useRef(crypto.randomUUID());
  const cache = useQueryClient();
  const save = useMutation({ mutationFn: () => api.importQuestion({ request_id: requestId.current, session_id: session, question_number: number }), retry: false,
    onSuccess: () => { void cache.invalidateQueries({ queryKey: ['interview-bank'] }); } });
  return <div className="bank-import">{save.data ? <Link to={`?view=preparation&question=${save.data.id}`}>已存入题库，编辑答案要点</Link> : <button type="button" className="text-link" disabled={save.isPending} onClick={() => save.mutate()}>{save.isPending ? '正在保存题目…' : '保存到个人题库'}</button>}{save.isError && <p role="alert">{api.bankMessage(save.error)}</p>}</div>;
}

const empty: api.QuestionWrite = { prompt: '', track: 'comprehensive', category: '', tags: [], school: '', year: null, source_kind: 'personal', source_title: '', source_url: '', source_quote: '', answer_notes: '', archived: false };
const practiceLink = (item: api.BankQuestion) => `?practice=${item.id}&practice_revision=${item.revision}`;

function QuestionEditor({ record, onSaved, onReload }: { record?: api.BankQuestion; onSaved: (item: api.BankQuestion) => void; onReload?: () => void }) {
  const [form, setForm] = useState<api.QuestionWrite>(() => record ? Object.fromEntries(Object.keys(empty).map(key => [key, record[key as keyof api.BankQuestion]])) as api.QuestionWrite : { ...empty });
  const [tags, setTags] = useState(record?.tags?.join('、') || '');
  const [notice, setNotice] = useState('');
  const pending = useRef<{ fingerprint: string; id: string } | null>(null);
  const versions = useQuery({ queryKey: ['interview-bank-versions', record?.id], queryFn: () => api.bankVersions(record!.id), enabled: !!record });
  const save = useMutation({ mutationFn: () => {
    const body = { ...form, tags: tags.split(/[,，、]/).map(s => s.trim()).filter(Boolean) };
    const fingerprint = JSON.stringify(body);
    if (pending.current?.fingerprint !== fingerprint) pending.current = { fingerprint, id: crypto.randomUUID() };
    const payload = { ...body, request_id: pending.current.id };
    return record ? api.editQuestion(record.id, { ...payload, expected_revision: record.revision }) : api.createQuestion(payload);
  }, retry: false, onSuccess: item => { onSaved(item); } });
  function change<K extends keyof api.QuestionWrite>(key: K, value: api.QuestionWrite[K]) { setForm(old => ({ ...old, [key]: value })); setNotice(''); }
  const originPrompt = record?.origin ? String(record.origin.round.question && (record.origin.round.question as { prompt?: string }).prompt || '') : '';
  return <div className="bank-editor">
    <form className="bank-form" onSubmit={event => { event.preventDefault(); save.mutate(); }}><fieldset disabled={save.isPending}>
      <label className="bank-prompt">题目<textarea value={form.prompt} required maxLength={2000} rows={3} onChange={e => change('prompt', e.target.value)} /></label>
      <div className="bank-fields"><label>练习方向<select value={form.track} onChange={e => change('track', e.target.value as api.Track)}>{Object.entries(api.tracks).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
      <label>题目类型<select value={form.source_kind} disabled={!!record?.origin} onChange={e => change('source_kind', e.target.value as api.BankQuestion['source_kind'])}>{Object.entries(api.sourceKinds).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
      <label>学校／学院<input maxLength={160} value={form.school} onChange={e => change('school', e.target.value)} /></label>
      <label>申请季年份（可选）<input type="number" min={2000} max={2100} value={form.year ?? ''} onChange={e => change('year', e.target.value ? Number(e.target.value) : null)} /></label>
      <label>分类<input maxLength={160} value={form.category} onChange={e => change('category', e.target.value)} placeholder="例如：方法选择" /></label>
      <label>标签<input maxLength={480} value={tags} onChange={e => setTags(e.target.value)} placeholder="用顿号分隔，最多12个" /></label>
      <label>来源名称<input maxLength={160} value={form.source_title} onChange={e => change('source_title', e.target.value)} /></label>
      <label>来源链接<input type="url" maxLength={2000} value={form.source_url} onChange={e => change('source_url', e.target.value)} placeholder="https://…" /></label></div>
      <label className="bank-quote">来源原句／备注<textarea rows={3} maxLength={6000} value={form.source_quote} onChange={e => change('source_quote', e.target.value)} /></label>
      <label className="bank-answer-notes">我的答案要点<textarea rows={9} maxLength={12000} value={form.answer_notes} onChange={e => change('answer_notes', e.target.value)} placeholder="回答结构、本人依据、待补充内容…" /></label>
      <label className="bank-check"><input type="checkbox" checked={form.archived} onChange={e => change('archived', e.target.checked)} />归档题目</label>
      <div className="bank-submit"><button type="submit" className="button button--primary" disabled={!form.prompt.trim()}>{save.isPending ? '正在保存…' : record ? '保存修改' : '保存题目'}</button></div>
    </fieldset></form>
    {save.isError && <p role="alert" className="interview-error">{api.bankMessage(save.error)}</p>}{notice && <p role="status" className="bank-notice">{notice}</p>}
    {record?.origin && <section className="page-section bank-origin"><div className="page-section-head"><h2>原练习</h2><Link className="text-link" to={`?session=${record.origin.session_id}`}>回看原练习、原答与反馈</Link></div>{originPrompt && <blockquote>{originPrompt}</blockquote>}</section>}
    {record && <section className="page-section bank-history"><div className="page-section-head"><h2>历史版本</h2>{onReload && <button type="button" className="text-link" onClick={onReload}>读取最新版本</button>}</div>{versions.isPending ? <p role="status">正在读取历史…</p> : versions.isError ? <p role="alert">历史读取失败。<button type="button" className="text-link" onClick={() => versions.refetch()}>重试</button></p> : <ol className="row-list bank-versions">{versions.data?.map(item => <li key={item.revision}><div><strong>v{item.revision} · {formatDate(item.updated_at)}</strong><p>{item.answer_notes || '尚未填写答案要点'}</p></div><button type="button" className="text-link" disabled={save.isPending} onClick={() => { change('answer_notes', item.answer_notes); setNotice(`已载入 v${item.revision} 的答案要点，保存后生效。`); }}>载入此版要点</button></li>)}</ol>}</section>}
  </div>;
}

function CreateView({ tabs, onSaved }: { tabs: ReactNode; onSaved: (item: api.BankQuestion) => void }) {
  const location = useLocation();
  const [mode, setMode] = useState<'question' | 'defense'>((location.state as { mode?: string } | null)?.mode === 'defense' ? 'defense' : 'question');
  return <div className="page-narrow bank-detail">{tabs}<Link className="back-link" to="?view=preparation">← 个人题库</Link>
    <PageHead title="新建题目" />
    <div className="segmented bank-modes" role="group" aria-label="新建方式"><button type="button" aria-pressed={mode === 'question'} onClick={() => setMode('question')}>手动录入</button><button type="button" aria-pressed={mode === 'defense'} onClick={() => setMode('defense')}>按经历准备答辩</button></div>
    {/* Both forms stay mounted so switching keeps what was typed. */}
    <div hidden={mode !== 'question'}><QuestionEditor key="new" onSaved={onSaved} /></div>
    <div hidden={mode !== 'defense'}><DefenseCard onSaved={onSaved} /></div>
  </div>;
}

/** `tabs` is the interview page's switch; it sits at the start of whichever column the view uses. */
export default function QuestionBank({ tabs }: { tabs: ReactNode }) {
  const [params, setParams] = useSearchParams();
  const location = useLocation();
  const id = params.get('question') || '';
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [scope, setScope] = useState('active');
  const [offset, setOffset] = useState(0);
  const [savedNotice, setSavedNotice] = useState('');
  const cache = useQueryClient();
  const list = useQuery({ queryKey: ['interview-bank', search, scope, offset], queryFn: () => api.bankQuestions(search, scope, offset) });
  const current = useQuery({ queryKey: ['interview-bank-question', id], queryFn: () => api.bankQuestion(id), enabled: !!id && id !== 'new', retry: false, refetchOnWindowFocus: false });
  const onSaved = (item: api.BankQuestion) => {
    cache.setQueryData(['interview-bank-question', item.id], item);
    void cache.invalidateQueries({ queryKey: ['interview-bank'] });
    void cache.invalidateQueries({ queryKey: ['interview-bank-versions', item.id] });
    setParams({ view: 'preparation', question: item.id }); setSavedNotice('已保存。');
  };
  if (id === 'new') return <CreateView key={location.key} tabs={tabs} onSaved={onSaved} />;
  if (id) return <div className="page-narrow bank-detail">{tabs}<Link className="back-link" to="?view=preparation" onClick={() => setSavedNotice('')}>← 个人题库</Link>
    {current.isPending ? <p role="status">正在读取题目…</p> : current.isError ? <div role="alert"><p>{api.bankMessage(current.error)}</p><button type="button" className="button button--secondary" onClick={() => current.refetch()}>读取最新版本</button></div> : <>
      <PageHead title="编辑题目" actions={!current.data.archived && <Link className="button button--secondary" to={practiceLink(current.data)}>开始练习</Link>} />
      {savedNotice && <p role="status" className="bank-notice">{savedNotice}</p>}
      <QuestionEditor key={`${current.data.id}:${current.data.revision}`} record={current.data} onSaved={onSaved} onReload={() => { setSavedNotice(''); void current.refetch(); }} />
    </>}</div>;
  return <div className="bank-page">{tabs}
    <PageHead title="题库与专项练习" description="整理常见题和答案要点，选题开始练习。" actions={<><Link className="button button--secondary" to="?view=preparation&question=new" state={{ mode: 'defense' }}>按经历准备答辩</Link><Link className="button button--primary" to="?view=preparation&question=new"><Plus size={16} aria-hidden="true" />新建题目</Link></>} />
    <form className="bank-filters" role="search" onSubmit={e => { e.preventDefault(); setSearch(query); setOffset(0); }}>
      <label className="bank-query"><span>搜索题目、学校或答案要点</span><input type="search" maxLength={160} value={query} placeholder="搜索题目、学校或答案要点" onChange={e => setQuery(e.target.value)} /></label>
      <label className="bank-scope"><span>题目范围</span><select value={scope} onChange={e => { setScope(e.target.value); setOffset(0); }}><option value="active">使用中</option><option value="archived">已归档</option><option value="all">全部</option></select></label>
      <button className="button button--secondary" type="submit"><Search size={16} aria-hidden="true" />搜索</button>
    </form>
    {list.isPending ? <div role="status"><span className="sr-only">正在读取题库…</span><Skeleton height="var(--space-16)" /></div> : list.isError ? <div role="alert"><p>{api.bankMessage(list.error)}</p><button type="button" className="text-link" onClick={() => list.refetch()}>重试</button></div> : <>
      {list.data.items.length ? <ul className="row-list bank-rows">{list.data.items.map(item => { const meta = [item.school, item.year, item.category, ...(item.tags || [])].filter(Boolean).join(' · '); return <li key={item.id}>
        <Link className="bank-row-main" to={`?view=preparation&question=${item.id}`}><strong>{item.prompt}</strong>{meta && <span>{meta}</span>}</Link>
        <span className="bank-row-track">{api.tracks[item.track || 'comprehensive']}</span>
        <span className="bank-row-source">{api.sourceKinds[item.source_kind]}</span>
        {item.archived ? <span className="bank-row-action muted">已归档</span> : <Link className="text-link bank-row-action" to={practiceLink(item)}>开始练习</Link>}
      </li>; })}</ul> : <EmptyState title={search ? '没有匹配的题目。' : scope === 'archived' ? '还没有归档题目。' : '还没有题目。'} description="整理常见题和答案要点，选题开始练习。" action={<Link className="button button--primary" to="?view=preparation&question=new">新建题目</Link>} />}
      {(offset > 0 || list.data.total > offset + list.data.items.length) && <div className="bank-pagination"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>上一页</button><span>共 {list.data.total} 题</span><button type="button" disabled={offset + 30 >= list.data.total} onClick={() => setOffset(offset + 30)}>下一页</button></div>}
    </>}
  </div>;
}
