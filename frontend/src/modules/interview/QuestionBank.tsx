import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Plus, Search } from 'lucide-react';
import { formatDate } from '../../shared/format';
import * as api from './api';
import DefenseCard from './DefenseCard';

export function SaveHistoryQuestion({ session, number }: { session: string; number: number }) {
  const requestId = useRef(crypto.randomUUID());
  const cache = useQueryClient();
  const save = useMutation({ mutationFn: () => api.importQuestion({ request_id: requestId.current, session_id: session, question_number: number }), retry: false,
    onSuccess: () => { void cache.invalidateQueries({ queryKey: ['interview-bank'] }); } });
  return <div className="bank-import">{save.data ? <Link to={`?view=preparation&question=${save.data.id}`}>已存入题库，编辑答案要点</Link> : <button type="button" className="text-link" disabled={save.isPending} onClick={() => save.mutate()}>{save.isPending ? '正在保存题目…' : '保存到个人题库'}</button>}{save.isError && <p role="alert">{api.bankMessage(save.error)}</p>}</div>;
}

const empty: api.QuestionWrite = { prompt: '', track: 'comprehensive', category: '', tags: [], school: '', year: null, source_kind: 'personal', source_title: '', source_url: '', source_quote: '', answer_notes: '', archived: false };

function QuestionEditor({ record, onSaved }: { record?: api.BankQuestion; onSaved: (item: api.BankQuestion) => void }) {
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
  return <div className="bank-editor"><h2>{record ? `编辑题目 · v${record.revision}` : '新建题目'}</h2>
    <form onSubmit={event => { event.preventDefault(); save.mutate(); }}><fieldset disabled={save.isPending}>
      <label>题目<textarea value={form.prompt} required maxLength={2000} rows={3} onChange={e => change('prompt', e.target.value)} /></label>
      <div className="bank-fields"><label>练习方向<select value={form.track} onChange={e => change('track', e.target.value as api.Track)}>{Object.entries(api.tracks).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
      <label>题目类型<select value={form.source_kind} disabled={!!record?.origin} onChange={e => change('source_kind', e.target.value as api.BankQuestion['source_kind'])}>{Object.entries(api.sourceKinds).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
      <label>学校／学院<input maxLength={160} value={form.school} onChange={e => change('school', e.target.value)} /></label>
      <label>申请季年份（可留空）<input type="number" min={2000} max={2100} value={form.year ?? ''} onChange={e => change('year', e.target.value ? Number(e.target.value) : null)} /></label>
      <label>分类<input maxLength={160} value={form.category} onChange={e => change('category', e.target.value)} placeholder="例如：方法选择" /></label>
      <label>标签<input maxLength={480} value={tags} onChange={e => setTags(e.target.value)} placeholder="用顿号分隔，最多12个" /></label></div>
      <p className="interview-muted">题目类型与来源由本人填报；记录链接不代表已核验来源。</p><label>来源名称<input maxLength={160} value={form.source_title} onChange={e => change('source_title', e.target.value)} /></label>
      <label>来源链接<input type="url" maxLength={2000} value={form.source_url} onChange={e => change('source_url', e.target.value)} placeholder="https://…（可留空）" /></label>
      <label>来源原句／备注<textarea rows={3} maxLength={6000} value={form.source_quote} onChange={e => change('source_quote', e.target.value)} /></label>
      <label>我的答案要点<textarea rows={9} maxLength={12000} value={form.answer_notes} onChange={e => change('answer_notes', e.target.value)} placeholder="记录回答结构、本人依据与待补充内容。每次保存保留旧版本。" /></label>
      <label className="bank-check"><input type="checkbox" checked={form.archived} onChange={e => change('archived', e.target.checked)} />归档题目（保留内容与历史，可恢复）</label>
      <button type="submit" className="button button--primary" disabled={!form.prompt.trim()}>{save.isPending ? '正在保存…' : record ? '保存新版本' : '保存题目'}</button>
    </fieldset></form>
    {save.isError && <p role="alert" className="interview-error">{api.bankMessage(save.error)}</p>}{notice && <p role="status">{notice}</p>}
    {record && !record.archived && <p><Link className="button button--secondary" to={`?practice=${record.id}&practice_revision=${record.revision}`}>选用已保存的 v{record.revision} 开始练习</Link></p>}
    {record && <p className="interview-muted">已保存 v{record.revision} · {formatDate(record.updated_at)}</p>}
    {record?.origin && <details className="bank-origin"><summary>查看冻结的原练习与原题</summary><p>保留导入时原题、原答、反馈与来源；导入于该练习的第{record.origin.question_number}题，原画像 v{record.origin.profile_revision}。后续改题和写要点不会修改原练习。</p><p>{String(record.origin.round.question && (record.origin.round.question as { prompt?: string }).prompt || '')}</p><Link to={`?session=${record.origin.session_id}`}>回看原练习、原答与反馈</Link></details>}
    {record && <details><summary>历史版本</summary>{versions.isPending ? <p role="status">正在读取历史…</p> : versions.isError ? <p role="alert">历史读取失败。<button type="button" onClick={() => versions.refetch()}>重试</button></p> : <ol className="bank-versions">{versions.data?.map(item => <li key={item.revision}><strong>v{item.revision} · {formatDate(item.updated_at)}</strong><p>{item.answer_notes || '尚未填写答案要点'}</p><button type="button" className="text-link" disabled={save.isPending} onClick={() => { change('answer_notes', item.answer_notes); setNotice(`已载入 v${item.revision} 的答案要点，保存后成为新版本。`); }}>载入此版要点</button></li>)}</ol>}</details>}
  </div>;
}

export default function QuestionBank() {
  const [params, setParams] = useSearchParams();
  const id = params.get('question') || '';
  const [query, setQuery] = useState('');
  const [search, setSearch] = useState('');
  const [scope, setScope] = useState('active');
  const [offset, setOffset] = useState(0);
  const [savedNotice, setSavedNotice] = useState('');
  const cache = useQueryClient();
  const list = useQuery({ queryKey: ['interview-bank', search, scope, offset], queryFn: () => api.bankQuestions(search, scope, offset) });
  const current = useQuery({ queryKey: ['interview-bank-question', id], queryFn: () => api.bankQuestion(id), enabled: !!id, retry: false, refetchOnWindowFocus: false });
  const onSaved = (item: api.BankQuestion) => {
    cache.setQueryData(['interview-bank-question', item.id], item);
    void cache.invalidateQueries({ queryKey: ['interview-bank'] });
    void cache.invalidateQueries({ queryKey: ['interview-bank-versions', item.id] });
    setParams({ view: 'preparation', question: item.id }); setSavedNotice(`题目已保存为 v${item.revision}`);
  };
  return <div className="bank-layout"><aside className="bank-list"><div className="interview-section-heading"><h2>个人题库</h2><button type="button" className="text-link" onClick={() => { setParams({ view: 'preparation' }); setSavedNotice(''); }}><Plus size={16} aria-hidden="true" />新建题目</button></div>
    <form className="bank-search" onSubmit={e => { e.preventDefault(); setSearch(query); setOffset(0); }}><label>搜索题目、学校或答案要点<input maxLength={160} value={query} onChange={e => setQuery(e.target.value)} /></label><button className="button button--secondary" type="submit"><Search size={16} aria-hidden="true" />搜索</button></form>
    <label>题目范围<select value={scope} onChange={e => { setScope(e.target.value); setOffset(0); }}><option value="active">使用中</option><option value="archived">已归档</option><option value="all">全部</option></select></label>
    {list.isPending ? <p role="status">正在读取题库…</p> : list.isError ? <p role="alert">{api.bankMessage(list.error)}<button type="button" onClick={() => list.refetch()}>重试</button></p> : <><p className="interview-muted">共 {list.data.total} 题</p>{list.data.items.length ? <ul>{list.data.items.map(item => <li key={item.id}><Link to={`?view=preparation&question=${item.id}`} aria-current={id === item.id ? 'page' : undefined}><strong>{item.prompt}</strong><span>{api.sourceKinds[item.source_kind]} · {item.year || '年份未填'} · v{item.revision}</span><span>{[item.school, item.category, ...(item.tags || [])].filter(Boolean).join(' · ')}</span></Link></li>)}</ul> : <p className="bank-empty">{search ? '没有匹配的题目。可以调整关键词或题目范围。' : scope === 'archived' ? '还没有归档题目。' : '先录入一道题，或从模拟面试的历史问答保存题目。'}</p>}<div className="bank-pagination"><button type="button" disabled={!offset} onClick={() => setOffset(Math.max(0, offset - 30))}>上一页</button><button type="button" disabled={offset + 30 >= list.data.total} onClick={() => setOffset(offset + 30)}>下一页</button></div></>}
    </aside><section aria-label="题目与答案要点">{savedNotice && <p role="status">{savedNotice}</p>}{!id ? <><DefenseCard onSaved={onSaved} /><QuestionEditor key="new" onSaved={onSaved} /></> : current.isPending ? <p role="status">正在读取题目…</p> : current.isError ? <p role="alert">{api.bankMessage(current.error)}<button type="button" onClick={() => current.refetch()}>读取最新版本</button></p> : <><button type="button" className="text-link" onClick={() => current.refetch()}>读取最新版本</button><QuestionEditor key={`${current.data.id}:${current.data.revision}`} record={current.data} onSaved={onSaved} /></>}</section></div>;
}
