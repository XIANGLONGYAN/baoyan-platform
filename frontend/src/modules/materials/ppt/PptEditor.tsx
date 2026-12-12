import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Link, useBlocker, useHref } from 'react-router';
import { useAuth } from '../../accounts/AuthProvider';
import { Dialog } from '../../../shared/Dialog';
import { ApiError, request } from '../../../shared/http';
import type { Material } from '../api';
import * as api from './api';
import { Templates } from './Templates';

type Snapshot = { title: string; template: api.TemplateId; content: api.Content; revision: number };
type Suggestion = { base: api.Slide; next: api.Slide; adopted: boolean };
const equal = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);
const snapshotOf = (record: Material): Snapshot => ({ title: record.title, template: api.isTemplate(record.template) ? record.template : 'ppt-classic', content: { slides: record.ppt_content!.slides.map(s => ({ ...s, id: s.id! })) }, revision: record.revision });

export function usePptPreview(content: api.Content, template: api.TemplateId, page: number, owner: string) {
  const [result, setResult] = useState<api.Rendered | null>(null);
  const [pending, setPending] = useState(true);
  const [error, setError] = useState('');
  const [retry, setRetry] = useState(0);
  const serialized = JSON.stringify([content, template, page]);
  useEffect(() => {
    const controller = new AbortController();
    let retryTimer: ReturnType<typeof setTimeout> | undefined;
    setPending(true); setError('');
    const timer = setTimeout(async () => {
      try {
        const rendered = await api.render({ content, template, page, width: 1280 }, owner, controller.signal);
        if (!controller.signal.aborted) setResult(rendered);
      } catch (value) {
        if (controller.signal.aborted) return;
        setError(api.message(value));
        if (value instanceof ApiError && ['RENDER_RATE_LIMITED', 'RENDER_BUSY'].includes(value.code)) retryTimer = setTimeout(() => setRetry(n => n + 1), 10000);
      } finally { if (!controller.signal.aborted) setPending(false); }
    }, ['ppt-classic', 'ppt-modern'].includes(template) ? 400 : 1200);
    return () => { clearTimeout(timer); clearTimeout(retryTimer); controller.abort(); };
  }, [serialized, owner, retry]);
  return { result, pending, error };
}

export function PptEditor({ record, listHref }: { record: Material; listHref: string }) {
  const materialListUrl = useHref(listHref);
  const { user } = useAuth();
  const owner = user!.id;
  const cache = useQueryClient();
  const [saved, setSaved] = useState(() => snapshotOf(record));
  const [form, setForm] = useState(() => snapshotOf(record));
  const [page, setPage] = useState(0);
  const [tab, setTab] = useState<'content' | 'template' | 'preview'>('content');
  const [instruction, setInstruction] = useState('');
  const [suggestion, setSuggestion] = useState<Suggestion | null>(null);
  const [busy, setBusy] = useState(false);
  const [aiBusy, setAiBusy] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [conflict, setConflict] = useState(false);
  const [deleteOpen, setDeleteOpen] = useState(false);
  const formRef = useRef(form); formRef.current = form;
  const alive = useRef(true);
  const leaving = useRef(false);
  const draftKey = `baoyan.ppt-draft.${owner}.${record.id}`;
  const hydrated = useRef(false);
  const aiRequest = useRef<{ digest: string; id: string } | null>(null);
  const dirty = !equal(form, saved);
  const dirtyRef = useRef(dirty); dirtyRef.current = dirty;
  const slide = form.content.slides[page] ?? form.content.slides[0];
  const currentSlide = useRef(slide.id); currentSlide.current = slide.id;
  const preview = usePptPreview(form.content, form.template, page + 1, owner);
  const blocker = useBlocker(({ currentLocation, nextLocation }) => dirty && !leaving.current &&
    (currentLocation.pathname !== nextLocation.pathname || currentLocation.search !== nextLocation.search));
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, [owner]);
  useEffect(() => {
    try {
      const value = sessionStorage.getItem(draftKey);
      if (value) {
        const draft = JSON.parse(value) as Snapshot;
        if (typeof draft.title === 'string' && api.isTemplate(draft.template) && Number.isInteger(draft.revision) &&
            draft.content?.slides?.length > 0 && draft.content.slides.length <= 24 && draft.content.slides.every(item =>
              typeof item.id === 'string' && typeof item.title === 'string' && typeof item.notes === 'string' &&
              ['cover', 'agenda', 'section', 'bullets', 'two_column', 'timeline', 'closing'].includes(item.layout || '') && Array.isArray(item.bullets) && item.bullets.every(b => typeof b === 'string'))) {
          setForm(draft); setNotice('已恢复未保存的编辑。');
          if (draft.revision !== record.revision) setConflict(true);
        }
      }
    } catch { /* Optional tab storage. */ }
  }, [draftKey]);
  useEffect(() => {
    if (!hydrated.current) { hydrated.current = true; return; }
    try { if (dirty) sessionStorage.setItem(draftKey, JSON.stringify(form)); else sessionStorage.removeItem(draftKey); } catch { /* Server saving still works. */ }
  }, [form, dirty, draftKey]);
  useEffect(() => {
    if (record.revision <= saved.revision) return;
    if (dirtyRef.current) { setConflict(true); setError(api.message(new ApiError('DOCUMENT_REVISION_CONFLICT', 409))); }
    else { const next = snapshotOf(record); setSaved(next); setForm(next); setSuggestion(null); }
  }, [record]);
  useEffect(() => {
    if (!dirty) return;
    const guard = (event: BeforeUnloadEvent) => event.preventDefault();
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);
  const patchSlide = (patch: Partial<api.Slide>) => {
    setSuggestion(null);
    setForm(value => ({ ...value, content: { slides: value.content.slides.map(item => item.id === slide.id ? { ...item, ...patch } : item) } }));
  };
  const select = (index: number) => { setPage(index); setSuggestion(null); setInstruction(''); };
  const reorder = (direction: number) => {
    const next = page + direction;
    if (next < 0 || next >= form.content.slides.length) return;
    const slides = [...form.content.slides];
    [slides[page], slides[next]] = [slides[next], slides[page]];
    setForm(value => ({ ...value, content: { slides } })); setPage(next); setSuggestion(null);
  };
  const save = async (snapshot = formRef.current) => {
    const target = await api.save(record.id, { title: snapshot.title.trim(), content: snapshot.content,
      template: snapshot.template, expected_revision: snapshot.revision }, owner);
    if (!alive.current) return target;
    const next = snapshotOf(target);
    setSaved(next);
    setForm(current => equal(current, snapshot) ? next : { ...current, revision: next.revision });
    setConflict(false); setNotice('已保存。');
    cache.setQueryData(['materials', owner, 'document', record.id], target);
    void cache.invalidateQueries({ queryKey: ['materials', owner, 'documents'] });
    void cache.invalidateQueries({ queryKey: ['materials', owner, 'versions', record.id] });
    window.dispatchEvent(new Event('yanlu:material-saved'));
    return target;
  };
  const action = async (run: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(true); setError(''); setNotice('');
    try { await run(); } catch (value) {
      if (alive.current) {
        setError(api.message(value));
        if (value instanceof ApiError && value.code === 'DOCUMENT_REVISION_CONFLICT') setConflict(true);
      }
    } finally { if (alive.current) setBusy(false); }
  };
  const exportFile = (format: 'pdf' | 'pptx') => action(async () => {
    const target = dirty ? await save() : record;
    const revision = dirty ? target.revision : saved.revision;
    const blob = await request<Blob>(`/materials/documents/${record.id}/export/${format}?revision=${revision}`, { responseType: 'blob', expectedUser: owner });
    if (!alive.current) return;
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement('a'); anchor.href = url; anchor.download = `${form.title}.${format}`; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  });
  const revise = async () => {
    if (aiBusy || !instruction.trim()) return;
    const base = structuredClone(slide);
    const content = structuredClone(form.content);
    const digest = JSON.stringify([base, content, instruction]);
    if (aiRequest.current?.digest !== digest) aiRequest.current = { digest, id: crypto.randomUUID() };
    setAiBusy(true); setSuggestion(null); setError(''); setNotice('');
    try {
      const result = await api.revise({ document_id: record.id, request_id: aiRequest.current.id, content, slide_id: base.id, instruction }, owner);
      if (!alive.current) return;
      if (currentSlide.current !== base.id || !equal(formRef.current.content.slides.find(s => s.id === base.id), base)) {
        setNotice('这一页已修改，请重新发送 AI 修改。'); return;
      }
      setSuggestion({ base, next: { ...result.slide, id: base.id }, adopted: false });
    } catch (value) {
      if (alive.current) setError(api.message(value));
      if (value instanceof ApiError && value.code !== 'PPT_AI_IN_PROGRESS') aiRequest.current = null;
    } finally { if (alive.current) setAiBusy(false); }
  };
  const decide = (adopt: boolean) => {
    if (!suggestion) return;
    const expected = suggestion.adopted ? suggestion.next : suggestion.base;
    if (!equal(form.content.slides.find(s => s.id === expected.id), expected)) {
      setSuggestion(null); setNotice('这一页已修改，请重新发送 AI 修改。'); return;
    }
    const replacement = adopt ? suggestion.next : suggestion.base;
    setForm(current => ({ ...current, content: { slides: current.content.slides.map(s => s.id === replacement.id ? replacement : s) } }));
    if (adopt) { setSuggestion({ ...suggestion, adopted: true }); setNotice('已采用。'); } else { setSuggestion(null); setNotice('已撤销。'); }
  };
  const submitRef = useRef<() => void>(() => {});
  submitRef.current = () => { if (dirty && !busy && !conflict && form.title.trim()) void action(() => save()); };
  useEffect(() => {
    const key = (event: KeyboardEvent) => { if ((event.ctrlKey || event.metaKey) && event.key.toLowerCase() === 's') { event.preventDefault(); submitRef.current(); } };
    window.addEventListener('keydown', key); return () => window.removeEventListener('keydown', key);
  }, []);

  return <div className="materials-page ppt-editor" data-tab={tab}>
    <Link className="back-link" to={listHref}>← 全部材料</Link>
    <div className="page-head"><h1>{form.title || 'PPT'}<span className="sub">编辑每一页，预览并导出演示稿。</span></h1>
      <div className="page-actions"><button type="button" className="button button--primary" disabled={busy || !dirty || !form.title.trim() || conflict} onClick={() => void action(() => save())}>{busy ? '处理中…' : dirty ? '保存' : '已保存'}</button>
        <button className="button button--secondary" type="button" disabled={busy || conflict || !form.title.trim()} onClick={() => void exportFile('pptx')}>导出 PPTX</button>
        <button className="button button--secondary" type="button" disabled={busy || conflict || !form.title.trim()} onClick={() => void exportFile('pdf')}>导出 PDF</button></div>
    </div>
    <div aria-live="polite">{notice && <p role="status">{notice}</p>}</div>
    {error && <p role="alert">{error}</p>}
    {conflict && <p role="alert">材料已在其他页面更新，请保留当前内容后重新读取。<button className="text-button" type="button" onClick={() => {
      if (!window.confirm('读取最新内容并放弃当前修改？')) return;
      void action(async () => { const next = await request<Material>(`/materials/documents/${record.id}`, { expectedUser: owner });
        if (alive.current) { setSaved(snapshotOf(next)); setForm(snapshotOf(next)); setPage(0); setSuggestion(null); setConflict(false); } });
    }}>重新读取</button></p>}
    <div className="segmented ppt-tabs" role="group" aria-label="PPT 编辑视图">
      <button type="button" aria-pressed={tab === 'content'} onClick={() => setTab('content')}>内容</button>
      <button type="button" aria-pressed={tab === 'template'} onClick={() => setTab('template')}>模板</button>
      <button type="button" className="ppt-phone" aria-pressed={tab === 'preview'} onClick={() => setTab('preview')}>预览</button>
    </div>
    <div className="ppt-grid">
      <div className="ppt-input-side">
        <div hidden={tab === 'template'}>
          <fieldset disabled={busy} className="ppt-form">
            <label>名称<input value={form.title} maxLength={200} onChange={event => setForm(value => ({ ...value, title: event.target.value }))} /></label>
            <section className="page-section">
              <div className="page-section-head"><h2>幻灯片</h2><button type="button" className="text-button" disabled={form.content.slides.length >= 24} onClick={() => {
                const next = api.blankSlide(); setForm(value => ({ ...value, content: { slides: [...value.content.slides, next] } })); select(form.content.slides.length);
              }}>＋ 添加一页</button></div>
              <ol className="ppt-slide-list">{form.content.slides.map((item, index) => <li key={item.id}><button type="button" aria-current={slide.id === item.id ? 'step' : undefined} onClick={() => select(index)}>{index + 1}. {item.title || '未命名'}</button></li>)}</ol>
              <div className="ppt-actions"><button className="button button--secondary" type="button" disabled={page === 0} onClick={() => reorder(-1)}>上移</button>
                <button className="button button--secondary" type="button" disabled={page >= form.content.slides.length - 1} onClick={() => reorder(1)}>下移</button>
                <button className="text-button" type="button" disabled={form.content.slides.length <= 1} onClick={() => {
                  if (!window.confirm('删除这一页？')) return;
                  setForm(value => ({ ...value, content: { slides: value.content.slides.filter(s => s.id !== slide.id) } }));
                  select(Math.max(0, page - 1));
                }}>删除这一页</button></div>
            </section>
            <section className="page-section ppt-form"><h2>当前页</h2>
              <label>版式<select aria-label="版式" value={slide.layout} onChange={event => patchSlide({ layout: event.target.value as api.Slide['layout'] })}><option value="cover">封面</option><option value="agenda">目录</option><option value="section">章节</option><option value="bullets">要点</option><option value="two_column">双栏</option><option value="timeline">时间线</option><option value="closing">结束页</option></select></label>
              <label>标题<input value={slide.title} maxLength={100} onChange={event => patchSlide({ title: event.target.value })} /></label>
              <div className="ppt-form"><div className="page-section-head"><h3>要点</h3><button type="button" className="text-button" disabled={(slide.bullets?.length || 0) >= 8} onClick={() => patchSlide({ bullets: [...(slide.bullets || []), ''] })}>＋ 添加要点</button></div>
                {slide.bullets?.map((bullet, index) => <div className="ppt-bullet" key={index}><label>要点 {index + 1}<textarea value={bullet} rows={2} maxLength={240} onChange={event => patchSlide({ bullets: slide.bullets!.map((v, i) => i === index ? event.target.value : v) })} /></label>
                  <button type="button" className="text-button" aria-label={`删除要点 ${index + 1}`} onClick={() => patchSlide({ bullets: slide.bullets!.filter((_, i) => i !== index) })}>删除</button></div>)}
              </div>
              <label>讲稿<textarea aria-label="讲稿" value={slide.notes} rows={5} maxLength={3000} onChange={event => patchSlide({ notes: event.target.value })} /></label>
            </section>
          </fieldset>
          <section className="page-section ppt-form"><h2>AI 修改</h2>
            <label>修改要求<textarea aria-label="修改要求" value={instruction} maxLength={1000} rows={3} placeholder="例如：精简这一页的要点，讲稿更自然" onChange={event => setInstruction(event.target.value)} /></label>
            <div><button type="button" className="button button--primary" disabled={aiBusy || busy || !instruction.trim()} onClick={() => void revise()}>{aiBusy ? '修改中…' : '修改当前页'}</button></div>
            {suggestion && <div className="ppt-suggestion" aria-label="AI 修改建议"><h3>{suggestion.next.title}</h3>
              <ul>{suggestion.next.bullets?.map((v, i) => <li key={i}>{v}</li>)}</ul><p>{suggestion.next.notes}</p>
              <div className="ppt-actions"><button className="button button--primary" type="button" disabled={suggestion.adopted || busy} onClick={() => decide(true)}>{suggestion.adopted ? '已采用' : '采用'}</button>
                <button className="button button--secondary" type="button" disabled={busy} onClick={() => decide(false)}>撤销</button></div>
            </div>}
          </section>
          <section className="page-section"><button type="button" className="text-button" disabled={busy} onClick={() => setDeleteOpen(true)}>删除 PPT</button></section>
        </div>
        <div hidden={tab !== 'template'}><Templates value={form.template} disabled={busy} onChoose={template => setForm(value => ({ ...value, template }))} /></div>
      </div>
      <section className="ppt-preview-side" aria-label="PPT 预览">
        <div className="page-section-head"><h2>预览</h2><span>{page + 1} / {form.content.slides.length}</span></div>
        <div className="ppt-stage" aria-busy={preview.pending}>{preview.result && <img src={preview.result.image} alt={`第 ${preview.result.page} 页预览`} />}</div>
        {preview.pending && <p role="status">正在更新预览…</p>}
        {preview.error && <p role="alert">{preview.error}</p>}
        <div className="ppt-actions"><button type="button" className="button button--secondary" disabled={page <= 0} onClick={() => select(page - 1)}>上一页</button>
          <button type="button" className="button button--secondary" disabled={page >= form.content.slides.length - 1} onClick={() => select(page + 1)}>下一页</button></div>
      </section>
    </div>
    <Dialog open={blocker.state === 'blocked'} title="修改尚未保存" onClose={() => blocker.reset?.()}><p>离开前保存当前修改？</p><div className="ppt-actions"><button className="button button--primary" type="button" onClick={() => blocker.reset?.()}>继续编辑</button><button className="button button--secondary" type="button" onClick={() => blocker.proceed?.()}>放弃修改并离开</button></div></Dialog>
    <Dialog open={deleteOpen} title="删除 PPT" onClose={() => setDeleteOpen(false)}><p>确定删除这份 PPT 和保存的历史？</p><button className="button button--primary" type="button" disabled={busy} onClick={() => void action(async () => {
      await request(`/materials/documents/${record.id}`, { method: 'DELETE', expectedUser: owner });
      if (!alive.current) return;
      leaving.current = true; setDeleteOpen(false); void cache.invalidateQueries({ queryKey: ['materials', owner] });
      window.location.assign(materialListUrl);
    })}>确认删除</button></Dialog>
  </div>;
}
