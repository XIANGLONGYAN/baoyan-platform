import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import Markdown from 'react-markdown';
import { useAuth } from '../accounts/AuthProvider';
import { ApiError, request } from '../../shared/http';
import * as api from './api';
import * as hub from './hubApi';
import { composeTextEdits } from './library';
import type { components } from './api.generated';
import { useMaterialSave, equal, type Draft } from './useMaterialSave';
import { MaterialFields } from './MaterialFields';
import { usePreview } from './resume/usePreview';
import { isTemplate, normalize } from './resume/model';
import { compose } from './resume/changes';
import * as ppt from './ppt/api';
import { usePptPreview } from './ppt/PptEditor';
import { FormPreview } from './forms/FormWorkspace';

type Message = { id: string; role: 'user' | 'assistant'; text: string; dropped?: string[]; before?: Draft; proposal?: Draft; expected?: Draft; applied?: boolean; undone?: boolean };

export function MaterialWorkspace({ record, onConverted }: { record: api.Material; onConverted: (record: api.Material) => void }) {
  const { user } = useAuth(); const owner = user!.id;
  const plan = useQuery({ queryKey: ['materials', owner, 'submission-plan', record.id], queryFn: () => request<hub.Plan>(`/materials/submission/plans/${record.submission_plan_id}`, { expectedUser: owner }), enabled: !!record.submission_plan_id, staleTime: Infinity, refetchOnWindowFocus: false });
  if (record.kind === 'submission_package' && !plan.data) return <div className="materials-page"><Link className="back-link" to="/materials">← 材料制作</Link>{plan.isError ? <p role="alert">文件计划读取失败。<button type="button" onClick={() => void plan.refetch()}>重试</button></p> : <p role="status">正在读取文件计划…</p>}</div>;
  return <Editor key={`${owner}:${record.id}`} record={record} plan={plan.data || null} owner={owner} onConverted={onConverted} />;
}
function Editor({ record, owner, plan, onConverted }: { record: api.Material; owner: string; plan: hub.Plan | null; onConverted: (record: api.Material) => void }) {
  const save = useMaterialSave(record, owner, plan);
  const { draft, change } = save;
  const [tab, setTab] = useState('chat');
  const [page, setPage] = useState(1);
  const [ask, setAsk] = useState('');
  const [field, setField] = useState(() => record.form?.fields.find(f => f.kind === 'long' && !f.manual && !f.profile_field)?.id || '');
  const [messages, setMessages] = useState<Message[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const alive = useRef(true);
  useEffect(() => () => { alive.current = false; }, []);
  const current = useRef(draft); current.current = draft;
  const post = <T,>(path: string, body: unknown) => request<T>(`/materials/${path}`, { method: 'POST', body: JSON.stringify(body), expectedUser: owner });
  const update = (next: Draft) => { current.current = next; change(next); };
  const persist = (next: Draft) => { update(next); void save.flush().catch(() => {}); };
  const ai = async (review = false) => {
    if (busy || (!review && !ask.trim())) return;
    const before = structuredClone(current.current);
    const instruction = review ? '帮我审阅一下' : ask.trim();
    setBusy(true); setError(''); setAsk('');
    setMessages(value => [...value, { id: crypto.randomUUID(), role: 'user', text: instruction }]);
    try {
      let next = structuredClone(before), summary = '已按要求调整内容。', dropped: string[] = [], issues: string[] = [];
      if (before.content) {
        const result = await post<components['schemas']['AssistRead']>(`resume/${review ? 'review' : 'revise'}`, { request_id: crypto.randomUUID(), document_id: record.id, content: before.content, ...(review ? { application_id: record.application_id } : { instruction }) });
        next.content = compose(normalize(before.content), normalize(result.content), new Set(result.changes.map(c => c.id)));
        summary = result.changes.length ? '已调整简历的表达和结构。' : '没有需要修改的内容。';
        dropped = (result.dropped || []).map(d => `${d.label}：${d.reason}`); issues = (result.issues || []).map(i => `${i.label}：${i.problem}`);
      } else if (before.ppt_content) {
        const selected = before.ppt_content.slides[page - 1];
        const result = await ppt.revise({ request_id: crypto.randomUUID(), document_id: record.id, content: before.ppt_content, slide_id: selected.id!, instruction }, owner);
        next.ppt_content = { slides: before.ppt_content.slides.map(s => s.id === selected.id ? result.slide : s) }; summary = '已调整当前页的要点和讲稿。';
      } else if (before.form) {
        const selected = before.form.fields.find(f => f.id === field);
        if (!selected) throw new Error('field');
        const result = await post<components['schemas']['FormRevised']>('forms/revise', { request_id: crypto.randomUUID(), document_id: record.id, field_id: field, value: selected.value, instruction });
        next.form = { ...before.form, fields: before.form.fields.map(f => f.id === field ? { ...f, value: result.value, source: result.dropped?.length ? f.source : 'ai' as const } : f) }; summary = result.dropped?.length ? '保留了原来的内容。' : '已按要求改写这一格。'; dropped = result.dropped || [];
      } else if (before.plan) {
        next.plan = await post<hub.Plan>('submission/plans', { request_id: crypto.randomUUID(), application_id: before.plan.application_id, requirements: before.plan.requirements, instruction }); summary = '已按要求重新整理提交计划。';
      } else {
        const result = await hub.assist(review ? 'review' : 'revise', { request_id: crypto.randomUUID(), document_id: record.id, body: before.body, instruction: review ? '' : instruction, application_id: record.application_id }, owner);
        next.body = composeTextEdits(before.body, result.changes, Object.fromEntries(result.changes.map(c => [c.id, true])));
        summary = result.changes.length ? '已按要求调整正文。' : '没有需要修改的内容。'; dropped = result.dropped; issues = result.issues;
      }
      if (!alive.current) return;
      if (!equal(before, current.current)) { setError('内容已有修改，请重新发送。'); return; }
      if (!review && !equal(before, next)) persist(next);
      setMessages(value => [...value, { id: crypto.randomUUID(), role: 'assistant', text: review ? issues.join('\n') || '已完成审阅。' : summary, dropped, before, proposal: review && !equal(before, next) ? next : undefined, expected: before, applied: !review && !equal(before, next) }]);
    } catch (value) {
      if (alive.current) {
        const text = ppt.message(value); setError(text);
        if (value instanceof ApiError && ['PPT_UNSUPPORTED_FACT', 'SMART_UNSUPPORTED_FACT', 'MODEL_UNSUPPORTED_CAPABILITY'].includes(value.code)) {
          setMessages(messages => [...messages, { id: crypto.randomUUID(), role: 'assistant', text: '保留了原来的内容。', dropped: [text], before }]);
        }
      }
    } finally { if (alive.current) setBusy(false); }
  };
  const apply = (message: Message) => {
    if (!equal(current.current, message.expected)) { setError('内容已有修改，请重新审阅。'); return; }
    persist(message.proposal!); setMessages(value => value.map(m => m.id === message.id ? { ...m, applied: true, proposal: undefined } : m));
  };
  const undo = (message: Message) => { persist(structuredClone(message.before!)); setMessages(value => value.map(m => m.id === message.id ? { ...m, undone: true, proposal: undefined } : m)); };
  const exportFile = async (format: string) => {
    if (busy) return; setBusy(true); setError('');
    try {
      const saved = await save.flush();
      let path = `documents/${saved.id}/export/${format}?revision=${saved.revision}`, name = `${saved.title}.${format}`;
      if (saved.submission_plan_id) { const built = await hub.build({ request_id: crypto.randomUUID(), plan_id: saved.submission_plan_id, format: draft.plan!.format }, owner); path = `submission/exports/${built.id}/download`; name = built.filename; }
      const blob = await request<Blob>(`/materials/${path}`, { expectedUser: owner, responseType: 'blob' });
      if (!alive.current) return;
      const url = URL.createObjectURL(blob), anchor = document.createElement('a'); anchor.href = url; anchor.download = name; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 3000);
    } catch (value) { if (alive.current) setError(ppt.message(value)); } finally { if (alive.current) setBusy(false); }
  };
  const formats = draft.plan ? [['download', '下载']] : draft.form ? [[draft.form.format, '下载']] : draft.ppt_content ? [['pptx', '导出 PPTX'], ['pdf', '导出 PDF']] : [['pdf', '导出 PDF'], ['docx', '导出 Word']];
  // Undo is a stack: only the newest applied change can be reverted, so an older undo never discards later edits silently.
  const undoable = [...messages].reverse().find(m => m.applied && !m.undone)?.id;
  const canReview = !!draft.content || (!draft.form && !draft.plan && !draft.ppt_content);
  return <div className="materials-page material-workspace">
    <Link className="back-link" to="/materials">← 材料制作</Link>
    <div className="page-head"><h1>{draft.title || '材料制作'}<span className="sub">对话或手动修改，预览并导出材料。</span></h1><div className="page-actions"><span role="status" aria-label="保存状态">{save.error ? '保存失败' : save.saving || save.dirty ? '正在保存…' : '已保存'}</span></div></div>
    {(error || save.error) && <p role="alert" className="material-error">{error || save.error}</p>}
    {save.conflict ? <button type="button" className="button button--secondary" disabled={save.saving} onClick={() => { void save.reload().then(() => { setMessages([]); setError(''); }).catch(e => setError(api.materialError(e))); }}>读取最新版本</button> : save.error && <button type="button" className="text-button" onClick={save.retry}>重试保存</button>}
    <div className="material-work-grid">
      <section aria-label="材料修改" className="material-edit-side">
        <div className="segmented" role="group" aria-label="编辑方式"><button type="button" aria-pressed={tab === 'chat'} onClick={() => setTab('chat')}>对话</button><button type="button" aria-pressed={tab === 'manual'} onClick={() => setTab('manual')}>手动修改</button></div>
        <div hidden={tab !== 'chat'}>
          <div className="material-chat" aria-label="对话记录" aria-live="polite">{messages.map(m => <article key={m.id} className={`material-chat-${m.role}`}><p>{m.text}</p>{!!m.dropped?.length && <ul aria-label="未应用的修改">{m.dropped.map((v, i) => <li key={i}>{v}</li>)}</ul>}{m.role === 'assistant' && (m.proposal || m.applied) && <div className="material-actions">{m.proposal && <button className="text-button" type="button" disabled={busy || save.conflict} onClick={() => apply(m)}>应用</button>}{m.applied && <button className="text-button" type="button" disabled={busy || save.conflict || m.undone || m.id !== undoable} onClick={() => undo(m)}>{m.undone ? '已撤销' : '撤销'}</button>}</div>}</article>)}</div>
          <form className="material-chat-form" onSubmit={e => { e.preventDefault(); void ai(); }}><fieldset disabled={busy || save.conflict}>
            {draft.form && <label>要修改的格子<select aria-label="要修改的格子" value={field} onChange={e => setField(e.target.value)}><option value="">请选择</option>{draft.form.fields.filter(f => f.kind === 'long' && !f.manual && !f.profile_field).map(f => <option key={f.id} value={f.id}>{f.label}</option>)}</select></label>}
            <label>告诉 AI 怎么改<textarea rows={4} maxLength={1000} placeholder={draft.plan ? '例如：简历放在最前面' : draft.ppt_content ? '例如：精简当前页的要点' : '例如：缩短开头，突出我负责的工作'} value={ask} onChange={e => setAsk(e.target.value)} /></label>
            <div className="material-actions"><button type="submit" className="button button--primary" disabled={!ask.trim() || !!draft.form && !field}>{busy ? '处理中…' : '发送'}</button>{canReview && <button className="button button--secondary" type="button" onClick={() => void ai(true)}>审阅</button>}</div>
          </fieldset></form>
        </div>
        <fieldset hidden={tab !== 'manual'} disabled={busy || save.conflict} className="material-manual"><MaterialFields draft={draft} change={update} page={page} setPage={setPage} owner={owner} /></fieldset>
        {record.kind === 'resume' && !draft.content && <button className="text-button" type="button" disabled={busy || save.conflict} onClick={() => {
          setBusy(true); void save.flush().then(saved => hub.structure(record.id, { request_id: crypto.randomUUID(), expected_revision: saved.revision }, owner)).then(next => { if (alive.current) onConverted(next); }).catch(e => { if (alive.current) setError(api.materialError(e)); }).finally(() => { if (alive.current) setBusy(false); });
        }}>转成结构化简历</button>}
      </section>
      <section className="material-preview-side" aria-label="成品预览"><div className="material-export-bar">{formats.map(([format, label]) => <button type="button" className="button button--secondary" key={format} disabled={busy || save.conflict} onClick={() => void exportFile(format)}>{label}</button>)}</div>
        <Preview draft={draft} page={page} setPage={setPage} owner={owner} />
      </section>
    </div>
  </div>;
}
function Preview({ draft, page, setPage, owner }: { draft: Draft; page: number; setPage: (page: number) => void; owner: string }) {
  if (draft.content) return <ResumePreview draft={draft} page={page} setPage={setPage} />;
  if (draft.ppt_content) return <PptPreview draft={draft} page={page} setPage={setPage} owner={owner} />;
  if (draft.form) return <FormPreview content={draft.form} values={Object.fromEntries(draft.form.fields.map(f => [f.id, f.value]))} photoId={draft.form.photo_file_id || null} owner={owner} />;
  if (draft.plan) return <div className="material-package-preview"><h2>文件清单</h2><ol>{draft.plan.entries.map((e, i) => <li key={i}>{e.name}</li>)}</ol>{!draft.plan.entries.length && <p>暂无可用材料。</p>}<h2>缺少的材料</h2>{draft.plan.missing?.length ? <ul>{draft.plan.missing.map((m, i) => <li key={i}>{m}</li>)}</ul> : <p>没有缺失材料。</p>}</div>;
  return <div className="material-a4-paper" aria-label="A4 预览"><h2>{draft.title}</h2><Markdown components={{ img: () => null, a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>{draft.body}</Markdown></div>;
}
function Pages({ page, count, setPage }: { page: number; count: number; setPage: (page: number) => void }) {
  return <div className="material-preview-pages"><button type="button" className="text-button" disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button><span>第 {page} / {count} 页</span><button type="button" className="text-button" disabled={page >= count} onClick={() => setPage(page + 1)}>下一页</button></div>;
}
function ResumePreview({ draft, page, setPage }: { draft: Draft; page: number; setPage: (page: number) => void }) {
  const preview = usePreview(normalize(draft.content), isTemplate(draft.template) ? draft.template : 'classic', page, 1240);
  useEffect(() => { if (preview.result && preview.result.page !== page) setPage(preview.result.page); }, [preview.result]);
  return <><Pages page={page} count={preview.result?.page_count || 1} setPage={setPage} />{preview.error && <p role="alert">{preview.error}</p>}{!!preview.result?.missing_glyphs.length && <p role="alert">这些字符无法导出：{preview.result.missing_glyphs.join(' ')}</p>}<div className="material-a4-image" aria-busy={preview.pending}>{preview.result ? <img src={preview.result.image} alt={`简历预览，第 ${preview.result.page} 页`} /> : <p role="status">正在生成预览…</p>}</div></>;
}
function PptPreview({ draft, page, setPage, owner }: { draft: Draft; page: number; setPage: (page: number) => void; owner: string }) {
  const content = ppt.normalize(draft.ppt_content as ppt.Content);
  const preview = usePptPreview(content, ppt.isTemplate(draft.template) ? draft.template : 'ppt-classic', page, owner);
  return <><Pages page={page} count={content.slides.length} setPage={setPage} /><div className="material-slide-paper" aria-busy={preview.pending}>{preview.result ? <img src={preview.result.image} alt={`第 ${preview.result.page} 页预览`} /> : <p role="status">正在生成预览…</p>}</div>{preview.error && <p role="alert">{preview.error}</p>}</>;
}
