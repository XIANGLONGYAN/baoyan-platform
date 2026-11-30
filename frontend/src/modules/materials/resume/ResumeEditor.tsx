import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { Link, useBlocker } from 'react-router';
import { ChevronLeft, ChevronRight, Download, RefreshCw, Trash2 } from 'lucide-react';
import { useAuth } from '../../accounts/AuthProvider';
import { ApiError } from '../../../shared/http';
import { Dialog } from '../../../shared/Dialog';
import * as materials from '../api';
import * as api from './api';
import { AssistPanel } from './AssistPanel';
import * as assistApi from './assist';
import { ResumeBlocks } from './ResumeBlocks';
import { TemplateCards } from './TemplateCards';
import { renderWidth, usePreview } from './usePreview';
import { isTemplate, normalize, sameContent, templateNames, withinLimits, type Content, type TemplateId } from './model';

type Tab = 'content' | 'template' | 'preview';
type Snapshot = { title: string; template: TemplateId; content: Content };

const savedOn = (value: string) => {
  const date = new Date(value);
  return Number.isNaN(date.getTime()) ? '' : `上次保存 ${date.getMonth() + 1}月${date.getDate()}日`;
};

export type EditorProps = {
  record: materials.Material; listHref: string; banner: ReactNode; applicationId: string | null;
  notify: (message: string) => void; fail: (error: unknown) => void; clear: () => void; onDeleted: () => void;
};

/** Structured resume editor: content on the left, the rendered PDF page on the right (mockups/resume/editor.html). */
export function ResumeEditor({ record, listHref, banner, applicationId, notify, fail, clear, onDeleted }: EditorProps) {
  const { user } = useAuth();
  const cache = useQueryClient();
  const key = ['materials', user?.id];
  const [saved, setSaved] = useState(record);
  const [title, setTitle] = useState(record.title);
  const [template, setTemplate] = useState<TemplateId>(isTemplate(record.template) ? record.template : 'classic');
  const [content, setContent] = useState(() => normalize(record.content));
  const [tab, setTab] = useState<Tab>('content');
  const [page, setPage] = useState(1);
  const [conflict, setConflict] = useState(false);
  const [width, setWidth] = useState(0);
  const [assist, setAssist] = useState<assistApi.Assist | null>(null);
  const [assistBusy, setAssistBusy] = useState(false);
  const stage = useRef<HTMLDivElement>(null);
  const savedContent = useMemo(() => normalize(saved.content), [saved]);
  const dirty = title !== saved.title || template !== (isTemplate(saved.template) ? saved.template : 'classic') || !sameContent(content, savedContent);
  const dirtyRef = useRef(dirty);
  dirtyRef.current = dirty;
  const contentRef = useRef(content);
  contentRef.current = content;
  // Set once the document is gone, so leaving it is never blocked.
  const leaving = useRef(false);

  const adopt = (next: materials.Material) => {
    setSaved(next); setTitle(next.title); setTemplate(isTemplate(next.template) ? next.template : 'classic'); setContent(normalize(next.content)); setConflict(false); setAssist(null);
  };
  const undecided = assistApi.undecided(assist);
  const decide = (ids: string[], decision: assistApi.Decision) => {
    if (!assist) return;
    const next = { ...assist, decisions: { ...assist.decisions, ...Object.fromEntries(ids.map(id => [id, decision])) } };
    if (decision === 'adopted') {
      const adopted = assistApi.adoptedContent(next);
      // Adopting an addition without the matching removal can exceed the section and entry limits.
      if (!withinLimits(adopted)) { fail(new ApiError('RESUME_LIMIT_REACHED', 422)); return; }
      setContent(adopted);
    }
    setAssist(next);
  };
  // A result that arrives after the editor reloaded other content belongs to text that is no longer here.
  const receive = (result: assistApi.Assist) => { if (sameContent(result.base, contentRef.current)) setAssist(result); };
  // While AI changes wait for a decision the preview shows them applied; the content list holds only what was adopted.
  const shown = useMemo(() => {
    const proposed = assist && undecided.length ? assistApi.previewContent(assist) : null;
    return proposed && withinLimits(proposed) ? proposed : content;
  }, [assist, content, undecided.length]);
  const pendingTargets = useMemo(() => assistApi.pendingTargets(assist), [assist]);
  // A newer revision saved elsewhere replaces the editor only while nothing here is unsaved.
  // An older one (a refetch that started before this tab saved) is ignored.
  useEffect(() => {
    if (record.id !== saved.id || record.revision <= saved.revision) return;
    if (!dirtyRef.current) adopt(record);
    else { setConflict(true); fail(new ApiError('DOCUMENT_REVISION_CONFLICT', 409)); }
  }, [record]);

  const preview = usePreview(shown, template, page, renderWidth(width));
  const rendered = preview.result;
  useEffect(() => { if (rendered && rendered.page !== page) setPage(rendered.page); }, [rendered]);
  useEffect(() => {
    const node = stage.current;
    if (!node) return;
    const observer = new ResizeObserver(([entry]) => { if (entry.contentRect.width) setWidth(entry.contentRect.width); });
    observer.observe(node);
    return () => observer.disconnect();
  }, []);

  const save = useMutation({
    mutationFn: (snapshot: Snapshot) => api.save(saved.id, { expected_revision: saved.revision, title: snapshot.title.trim(), template: snapshot.template, content: snapshot.content, reviewed: false }),
    onMutate: () => clear(),
    onSuccess: (next, snapshot) => {
      setSaved(next); setConflict(false);
      // The server trims fields; take its copy unless the user kept typing during the request.
      setContent(value => sameContent(value, snapshot.content) ? normalize(next.content) : value);
      setTitle(value => value === snapshot.title ? next.title : value);
      cache.setQueryData([...key, 'document', next.id], next);
      void cache.invalidateQueries({ queryKey: [...key, 'documents'] });
      void cache.invalidateQueries({ queryKey: [...key, 'versions', next.id] });
    },
    onError: error => { if (error instanceof ApiError && error.code === 'DOCUMENT_REVISION_CONFLICT') setConflict(true); fail(error); },
  });
  const snapshot = (): Snapshot => ({ title, template, content });
  const canSave = dirty && !!title.trim() && !save.isPending;
  const submit = () => { if (canSave) save.mutate(snapshot()); };
  const submitRef = useRef(submit);
  submitRef.current = submit;
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if ((event.metaKey || event.ctrlKey) && !event.altKey && event.key.toLowerCase() === 's') { event.preventDefault(); submitRef.current(); }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, []);
  useEffect(() => {
    if (!dirty) return;
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);
  // Any navigation away from this document (links, the header, Back) asks first while edits are unsaved.
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && !leaving.current
    && (currentLocation.pathname !== nextLocation.pathname || currentLocation.search !== nextLocation.search));

  const reload = useMutation({
    mutationFn: () => materials.material(saved.id),
    onSuccess: next => { cache.setQueryData([...key, 'document', next.id], next); adopt(next); notify('已读取最新内容。'); },
    onError: fail,
  });
  const exportFile = useMutation({
    // Export reads a saved revision, so unsaved edits are saved first; a failed save reports its own error.
    mutationFn: async (format: 'pdf' | 'docx') => {
      let target = saved;
      if (dirty) {
        try { target = await save.mutateAsync(snapshot()); } catch { return; }
      }
      await materials.download(`documents/${target.id}/export/${format}?revision=${target.revision}`, `${target.title}.${format}`);
    },
    onError: fail,
  });
  const remove = useMutation({
    mutationFn: () => materials.remove(saved.id),
    onSuccess: () => { leaving.current = true; void cache.invalidateQueries({ queryKey: [...key, 'documents'] }); notify('简历已删除。'); onDeleted(); },
    onError: fail,
  });
  const busy = save.isPending || reload.isPending || remove.isPending;
  const pageCount = rendered?.page_count ?? 1;

  return <div className="materials-page resume-editor" data-tab={tab}>
    <Link className="back-link" to={listHref} onClick={() => { if (!dirty) clear(); }}>← 全部材料</Link>
    <div className="page-head">
      <div><h1>{title.trim() || saved.title}<span className="sub">{[templateNames[template], savedOn(saved.updated_at)].filter(Boolean).join(' · ')}</span></h1></div>
      <div className="page-actions">
        {conflict && <button type="button" className="button button--ghost" disabled={busy} onClick={() => { if (!dirty || window.confirm('放弃当前修改，读取最新内容？')) reload.mutate(); }}><RefreshCw size={15} aria-hidden="true" />读取最新</button>}
        <button type="button" className="button button--primary" disabled={!canSave || busy} onClick={submit}>{save.isPending ? '正在保存…' : dirty ? '保存' : '已保存'}</button>
      </div>
    </div>
    {banner}
    <div className="resume-grid">
      <div className="resume-side">
        <div className="segmented resume-tabs" role="group" aria-label="编辑视图">
          <button type="button" aria-pressed={tab === 'content'} onClick={() => setTab('content')}>内容</button>
          <button type="button" aria-pressed={tab === 'template'} onClick={() => setTab('template')}>模板</button>
          <button type="button" className="resume-phone-only" aria-pressed={tab === 'preview'} onClick={() => setTab('preview')}>预览</button>
        </div>
        <div className="resume-panel resume-panel--content">
          <ResumeBlocks content={content} title={title} onChange={setContent} onTitle={setTitle} pending={pendingTargets} locked={assistBusy || undecided.length > 0} />
          <AssistPanel documentId={saved.id} content={content} applicationId={applicationId} assist={assist} onResult={receive} onDecide={decide} onBusy={setAssistBusy} />
          <div className="resume-danger"><button type="button" className="text-button" disabled={busy} onClick={() => { if (window.confirm('删除这份简历及全部版本？')) remove.mutate(); }}><Trash2 size={15} aria-hidden="true" />删除简历</button></div>
        </div>
        <div className="resume-panel resume-panel--template">
          <TemplateCards value={template} onChoose={setTemplate} />
        </div>
      </div>
      <section className="resume-preview" aria-label="预览">
        <div className="resume-preview-bar">
          <div className="resume-pages">
            {pageCount > 1 && <button type="button" className="icon-button" aria-label="上一页" disabled={page <= 1} onClick={() => setPage(p => Math.max(1, p - 1))}><ChevronLeft size={18} aria-hidden="true" /></button>}
            <span className="resume-page-count" aria-live="polite">第 {rendered?.page ?? page} / {pageCount} 页</span>
            {pageCount > 1 && <button type="button" className="icon-button" aria-label="下一页" disabled={page >= pageCount} onClick={() => setPage(p => Math.min(pageCount, p + 1))}><ChevronRight size={18} aria-hidden="true" /></button>}
            {pageCount > 1 && <span className="status-badge resume-overflow">超出一页</span>}
          </div>
          <div className="page-actions">
            <button type="button" className="button button--secondary" disabled={exportFile.isPending || busy || undecided.length > 0} onClick={() => exportFile.mutate('pdf')}><Download size={15} aria-hidden="true" />导出 PDF</button>
            <button type="button" className="button button--secondary" disabled={exportFile.isPending || busy || undecided.length > 0} onClick={() => exportFile.mutate('docx')}><Download size={15} aria-hidden="true" />导出 Word</button>
          </div>
        </div>
        {undecided.length > 0 && <div className="resume-preview-change">
          <p>AI 修改了 {undecided.length} 处</p>
          <button type="button" className="button button--secondary" onClick={() => decide(undecided.map(c => c.id), 'rejected')}>撤销</button>
          <button type="button" className="button button--primary" onClick={() => decide(undecided.map(c => c.id), 'adopted')}>采用</button>
        </div>}
        {preview.error && <p className="material-error resume-preview-error" role="alert">{preview.error}</p>}
        {!!rendered?.missing_glyphs.length && <p className="material-error resume-preview-error" role="alert">这些字符无法导出：{rendered.missing_glyphs.join(' ')}</p>}
        <div className="resume-stage" ref={stage}>
          <div className="resume-sheet" aria-busy={preview.pending}>
            {rendered ? <img src={rendered.image} alt={`简历预览，第 ${rendered.page} 页`} /> : <span className="resume-sheet-wait" role="status">{preview.error ? '' : '正在生成预览…'}</span>}
          </div>
        </div>
      </section>
    </div>
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="修改尚未保存">
      <div className="resume-dialog-actions">
        <button className="button button--secondary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续编辑</button>
        <button className="button button--primary" type="button" onClick={() => { if (blocker.state === 'blocked') { clear(); blocker.proceed(); } }}>放弃修改并离开</button>
      </div>
    </Dialog>
  </div>;
}
