import { useEffect, useRef, useState, type MouseEvent } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import Markdown from 'react-markdown';
import { Download, FilePlus2, FileText, Plus, RefreshCw, Save, Sparkles, Trash2, Upload } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { getIntake } from '../profile-intake/api';
import { ApiError } from '../../shared/http';
import { formatDate } from '../../shared/format';
import * as api from './api';
import { CopyMaterial, CopyOrigin, TextDiagnosis, SavedPdfPreview } from './MaterialTools';
import { MaterialPackages } from './MaterialPackages';
import * as applications from '../applications/api';
import { filterMaterials, kindForItem } from './library';
import { NewResume } from './resume/NewResume';
import { ResumeEditor } from './resume/ResumeEditor';
import { isTemplate, templateNames } from './resume/model';
import { TemplateCards } from './resume/TemplateCards';
import { PptWorkspace } from './ppt/PptWorkspace';
import { isTemplate as isPptTemplate, names as pptTemplateNames } from './ppt/api';
import './materials.css';
import './resume/resume.css';

type Panel = 'edit' | 'preview' | 'export' | 'history' | 'copy';
const panels: [Panel, string][] = [['edit', '编辑'], ['preview', '预览'], ['export', '导出'], ['history', '版本与依据'], ['copy', '另存副本']];

export default function MaterialsPage() {
  const { user } = useAuth();
  const cache = useQueryClient();
  const key = ['materials', user?.id];
  const caps = useQuery({ queryKey: [...key, 'capabilities'], queryFn: api.capabilities });
  const sourceFiles = useQuery({ queryKey: [...key, 'files'], queryFn: api.files });
  const documents = useQuery({ queryKey: [...key, 'documents'], queryFn: api.materials });
  const profile = useQuery({ queryKey: ['material-profile', user?.id], queryFn: () => getIntake() });
  const [params,setParams]=useSearchParams();
  const selected=params.get('document')||null;
  const composing = !selected && params.get('view') === 'new';
  const updateParam = (name: string, value: string) => setParams(before => {
    const next = new URLSearchParams(before);
    if (value) next.set(name, value); else next.delete(name);
    return next;
  }, { replace: true });
  const setSelected = (id: string | null) => setParams(before => {
    const next = new URLSearchParams(before);
    if (id) next.set('document', id); else next.delete('document');
    ['view', 'template', 'item'].forEach(name => next.delete(name));
    return next;
  }, { replace: true });
  const href = (changes: Record<string, string | null>) => {
    const next = new URLSearchParams(params);
    Object.entries(changes).forEach(([name, value]) => { if (value) next.set(name, value); else next.delete(name); });
    const search = next.toString();
    return `/materials${search ? `?${search}` : ''}`;
  };
  const listHref = href({ document: null, view: null, application: null, item: null, template: null });
  const nameFilter = params.get('name') || '';
  const kindFilter = params.get('kind') || '';
  const reviewFilter = params.get('review') || 'all';
  const filtering = !!(nameFilter || kindFilter || reviewFilter !== 'all');
  const filteredDocuments = filterMaterials(documents.data || [], nameFilter, kindFilter, reviewFilter);
  const profileRevision = profile.data?.latest?.profile_revision;
  // From 申请进度: /materials?view=new&application=<id>&item=<checklist item id>.
  const applicationId = params.get('application') || null;
  const itemId = params.get('item') || null;
  const templateParam = params.get('template');
  const application = useQuery({ queryKey: ['application', applicationId], queryFn: () => applications.project(applicationId!), enabled: !!applicationId, retry: false });
  const applicationItem = application.data?.data.checklist?.find(item => item.id === itemId) ?? null;
  const applicationLine = application.data ? `用于 ${[application.data.data.school, application.data.data.department, application.data.data.program].filter(Boolean).join(' ')}${applicationItem ? ` · ${applicationItem.title}` : ''}` : '';
  const current = useQuery({ queryKey: [...key, 'document', selected], queryFn: () => api.material(selected!), enabled: !!selected });
  const history = useQuery({ queryKey: [...key, 'versions', selected], queryFn: () => api.versions(selected!), enabled: !!selected });
  const [form, setForm] = useState({ title: '', body: '', reviewed: false });
  const [kind, setKind] = useState<api.Kind>('resume');
  const [resumeBusy, setResumeBusy] = useState(false);
  const prefilled = useRef('');
  const [language, setLanguage] = useState<'zh' | 'en'>('zh');
  const [requirements, setRequirements] = useState('');
  const [attachmentIds, setAttachmentIds] = useState<string[]>([]);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [filePreview, setFilePreview] = useState<api.SourceFile | null>(null);
  const [historySource, setHistorySource] = useState<number | null>(null);
  const [panel, setPanel] = useState<Panel>('edit');
  const generationRequest = useRef<{ fingerprint: string; id: string } | null>(null);
  const loaded = useRef<api.Material | null>(null);
  const selection = useRef(selected);
  selection.current = selected;
  const historyRequest = useRef(0);
  const hydrating = useRef(false);
  const draftKey = (id: string) => `baoyan.material-draft.${user?.id}.${id}`;
  const dirty = !!current.data && (form.title !== current.data.title || form.body !== current.data.body || form.reviewed !== current.data.reviewed);

  useEffect(() => {
    if (current.data) {
      const before = loaded.current;
      if (before?.id === current.data.id && (form.title !== before.title || form.body !== before.body || form.reviewed !== before.reviewed)) {
        if (before.revision !== current.data.revision) setError('材料已在其他页面更新。当前修改仍保留，请复制备份后重新读取最新内容。');
        return;
      }
      hydrating.current = true;
      loaded.current = current.data;
      let restored = false;
      if (before?.id !== current.data.id) {
        try {
          const saved = sessionStorage.getItem(draftKey(current.data.id));
          const draft = saved ? JSON.parse(saved) : null;
          if (draft && typeof draft.title === 'string' && typeof draft.body === 'string' && draft.body.length <= 40000 && draft.title.length <= 200 && Number.isInteger(draft.base_revision) && draft.base_revision > 0) {
            loaded.current = { ...current.data, revision: draft.base_revision };
            setForm({ title: draft.title, body: draft.body, reviewed: draft.reviewed === true });
            setNotice('已恢复未保存的编辑。');
            restored = true;
          }
        } catch { /* Private storage is optional. */ }
      }
      if (!restored) setForm({ title: current.data.title, body: current.data.body, reviewed: current.data.reviewed });
      setHistorySource(null);
    }
  }, [current.data]);
  useEffect(() => {
    if (!selected || loaded.current?.id !== selected || !current.data) return;
    if (hydrating.current) { hydrating.current = false; return; }
    try {
      if (dirty) sessionStorage.setItem(draftKey(selected), JSON.stringify({ ...form, base_revision: loaded.current.revision }));
      else sessionStorage.removeItem(draftKey(selected));
    } catch { /* Server saving remains available when browser storage is disabled. */ }
  }, [selected, form, dirty]);
  useEffect(() => {
    if (!dirty) return;
    const guard = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', guard);
    return () => window.removeEventListener('beforeunload', guard);
  }, [dirty]);
  useEffect(() => { setPanel('edit'); }, [selected]);
  useEffect(() => {
    const marker = `${applicationId}:${itemId}`;
    if (!composing || !applicationItem || prefilled.current === marker) return;
    prefilled.current = marker;
    const inferred = kindForItem(applicationItem.title);
    if (inferred) setKind(inferred);
  }, [composing, applicationItem, applicationId, itemId]);
  // A kind in the URL (the list's kind filter, or a link) picks the material to start; a template means a resume.
  const kindParam = params.get('kind');
  useEffect(() => {
    if (!composing) return;
    if (isTemplate(templateParam)) setKind('resume');
    else if (kindParam && kindParam in api.kinds) setKind(kindParam as api.Kind);
  }, [composing, templateParam, kindParam]);
  const canLeave = () => !dirty || window.confirm('当前修改还未保存。确定离开这份编辑吗？');
  const fail = (value: unknown) => { setError(api.materialError(value)); setNotice(''); };
  const clearMessages = () => { setError(''); setNotice(''); };
  const leave = (event: MouseEvent) => { if (canLeave()) clearMessages(); else event.preventDefault(); };
  const refreshed = () => cache.invalidateQueries({ queryKey: key });
  const open = (record: api.Material) => {
    try { sessionStorage.removeItem(draftKey(record.id)); } catch { /* Optional storage. */ }
    loaded.current = record;
    cache.setQueryData([...key, 'document', record.id], record);
    setSelected(record.id); setForm({ title: record.title, body: record.body, reviewed: record.reviewed });
    setError(''); refreshed();
  };
  /** Link a material made from 申请进度 to its checklist item, as the application editor's 关联材料 does. */
  const linkApplication = async (record: api.Material) => {
    if (!applicationId || !itemId) return;
    for (let attempt = 0; ; attempt++) {
      const project = await applications.project(applicationId);
      const items = project.data.checklist ?? [];
      if (!items.some(item => item.id === itemId)) return;
      const checklist = items.map(item => item.id === itemId ? { ...item, material_id: record.id, material_revision: null } : item);
      try {
        const saved = await applications.edit(applicationId, { request_id: crypto.randomUUID(), expected_revision: project.revision, data: { ...project.data, checklist } });
        cache.setQueryData(['application', applicationId], saved);
        void cache.invalidateQueries({ queryKey: ['applications'] });
        return;
      } catch (value) {
        if (attempt || !(value instanceof ApiError) || value.status !== 409) throw value;
      }
    }
  };
  const created = (record: api.Material, message: string) => {
    open(record);
    setNotice(message);
    linkApplication(record).catch(() => setError('材料已保存，但没能关联到申请项目。'));
  };
  const generation = useMutation({
    mutationFn: async () => {
      const body = { kind, language, requirements, profile_revision: profileRevision!, attachment_ids: attachmentIds };
      const fingerprint = JSON.stringify(body);
      if (generationRequest.current?.fingerprint !== fingerprint) generationRequest.current = { fingerprint, id: crypto.randomUUID() };
      return api.generate({ ...body, request_id: generationRequest.current!.id });
    },
    onSuccess: record => { generationRequest.current = null; created(record, '草稿已生成。'); },
    onError: value => { if (value instanceof ApiError && !['GENERATION_IN_PROGRESS', 'INTERNAL_ERROR'].includes(value.code)) generationRequest.current = null; fail(value); },
  });
  const manual = useMutation({ mutationFn: () => api.create(kind), onSuccess: record => created(record, '空白材料已新建。'), onError: fail });
  const save = useMutation({
    mutationFn: () => api.edit(selected!, { ...form, expected_revision: loaded.current!.revision }),
    onSuccess: record => { open(record); setHistorySource(null); setNotice('已保存。'); }, onError: fail,
  });
  const uploader = useMutation({ mutationFn: api.upload, onSuccess: file => { setNotice(file.parse_warning || '原文件已保存。'); setError(''); if (file.text.trim()) setAttachmentIds(values => values.length < 3 ? [...values, file.id] : values); refreshed(); }, onError: fail });
  const busy = generation.isPending || manual.isPending || save.isPending;
  const execute = async (action: () => Promise<unknown>, message?: string) => {
    try { await action(); setError(''); if (message) setNotice(message); refreshed(); } catch (value) { fail(value); }
  };
  const loadVersion = async (revision: number) => {
    if (!canLeave()) return;
    const request = ++historyRequest.current;
    const identifier = selected!;
    try {
      const record = await api.version(identifier, revision);
      if (selection.current !== identifier || historyRequest.current !== request) return;
      setForm({ title: record.title, body: record.body, reviewed: false });
      setHistorySource(revision); setError(''); setPanel('edit');
      setNotice(`已载入${formatDate(record.updated_at)}保存的版本，保存后生效。`);
    } catch (value) { fail(value); }
  };

  const messages = <>
    <div aria-live="polite">{notice && <p className="material-notice" role="status">{notice}</p>}</div>
    {error && <p className="material-error" role="alert">{error}</p>}
  </>;
  const upload = <label className="button button--secondary material-upload"><Upload size={16} aria-hidden="true" />{uploader.isPending ? '上传中…' : '上传文件'}<input type="file" aria-label="上传原文件" accept=".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg,.webp,.gif" disabled={uploader.isPending} onChange={event => { const file = event.target.files?.[0]; if (file) { if (file.size > 5 * 1024 * 1024) setError('文件超过5MB，请压缩后上传。'); else uploader.mutate(file); } event.currentTarget.value = ''; }} /></label>;

  if ((selected && current.data?.kind === 'presentation' && current.data.ppt_content) || (!selected && composing && (kind === 'presentation' || kindParam === 'presentation' || isPptTemplate(templateParam))))
    return <PptWorkspace record={selected ? current.data : undefined} listHref={listHref} />;

  if (selected && current.data?.content) return <ResumeEditor key={current.data.id} record={current.data} listHref={listHref} banner={messages}
    applicationId={applicationId} notify={message => { setError(''); setNotice(message); }} fail={fail} clear={clearMessages} onDeleted={() => setSelected(null)} />;

  if (selected) return <div className="materials-page material-document page-narrow">
    <Link className="back-link" to={listHref} onClick={leave}>← 全部材料</Link>
    {current.isPending ? <p role="status">正在读取材料…</p> : current.isError ? <div role="alert"><p>{api.materialError(current.error)}</p><button className="button button--secondary" type="button" onClick={() => current.refetch()}>重新读取</button></div> : current.data && <>
      <div className="page-head">
        <div><h1>{current.data.title}<span className="sub">{api.kinds[current.data.kind]}</span></h1></div>
        <div className="page-actions">
          <button type="button" className="button button--ghost" disabled={busy} onClick={() => { if (canLeave()) execute(async () => open(await api.material(selected!)), '已读取最新内容。'); }}><RefreshCw size={15} aria-hidden="true" />读取最新</button>
        </div>
      </div>
      {messages}
      <div className="segmented material-panels" role="group" aria-label="材料功能">{panels.map(([id, label]) => <button key={id} type="button" aria-pressed={panel === id} onClick={() => setPanel(id)}>{label}</button>)}</div>
      <section className="material-panel" aria-label="材料编辑" hidden={panel !== 'edit'}>
        {current.data.mentor_context && <p className="material-notice">导师：{current.data.mentor_context.mentor_name} · {current.data.mentor_context.school}。<Link to={`/mentor-outreach?job=${current.data.mentor_context.preparation_id}`}>查看论文依据</Link></p>}
        {current.data.file_origin && <p className="material-notice">来自原文件：{current.data.file_origin.filename}。{current.data.file_origin.warning}</p>}
        {current.data.copy_context && <CopyOrigin context={current.data.copy_context} />}
        <label>材料标题<input value={form.title} disabled={busy} maxLength={200} onChange={event => setForm(values => ({ ...values, title: event.target.value, reviewed: false }))} /></label>
        <label className="material-body-label">正文<textarea aria-label="正文" value={form.body} disabled={busy} maxLength={40000} onChange={event => setForm(values => ({ ...values, body: event.target.value, reviewed: false }))} rows={22} spellCheck={false} /></label>
        <TextDiagnosis text={form.body} />
        <label className="material-check"><input type="checkbox" disabled={busy} checked={form.reviewed} onChange={event => setForm(values => ({ ...values, reviewed: event.target.checked }))} />我已核对个人事实、目标要求和引用</label>
        <div className="material-actions material-save-row">
          <button className="button button--primary" disabled={!dirty || !form.title.trim() || save.isPending} type="button" onClick={() => save.mutate()}><Save size={16} aria-hidden="true" />{save.isPending ? '正在保存…' : '保存'}</button>
          {dirty && <span className="material-dirty">有未保存修改</span>}
          <button className="button button--ghost material-delete" type="button" disabled={busy} onClick={() => { if (window.confirm('删除这份材料及全部版本？原文件将保留。')) execute(async () => { await api.remove(selected); try { sessionStorage.removeItem(draftKey(selected)); } catch { /* Optional storage. */ } setSelected(null); }, '材料已删除。'); }}><Trash2 size={15} aria-hidden="true" />删除材料</button>
        </div>
      </section>
      <section className="material-panel" aria-label="正文预览" hidden={panel !== 'preview'}>
        {panel === 'preview' && <div className="material-preview"><h2>{form.title}</h2><Markdown components={{ img: () => null, a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>{form.body}</Markdown></div>}
      </section>
      <section className="material-panel" aria-label="导出" hidden={panel !== 'export'}>
        {dirty && <p className="material-notice">有未保存修改，导出的是上次保存的内容。</p>}
        <div className="material-export">{['docx', 'pdf', 'pptx', 'md', 'txt'].map(format => <button key={format} className="button button--secondary" type="button" disabled={save.isPending} onClick={() => execute(() => api.download(`documents/${selected}/export/${format}?revision=${current.data!.revision}`, `${current.data!.title}-v${current.data!.revision}.${format}`))}><Download size={15} aria-hidden="true" />{format.toUpperCase()}</button>)}</div>
        <SavedPdfPreview key={`preview:${current.data.id}:${current.data.revision}`} record={current.data} versions={history.data || []} />
      </section>
      <section className="material-panel" aria-label="版本与依据" hidden={panel !== 'history'}>
        <h2>保存历史</h2>
        <ul className="material-versions">{history.data?.map((record, index) => <li key={record.revision}><span><strong>{formatDate(record.updated_at)}</strong>{index === 0 ? '最新 · ' : ''}{record.reviewed ? '已核对' : '待核对'}</span>{historySource === record.revision ? <span className="material-loaded">已载入</span> : <button className="text-button" type="button" disabled={busy} aria-label={`载入${formatDate(record.updated_at)}保存的版本`} onClick={() => loadVersion(record.revision)}>载入</button>}</li>)}</ul>
        {!!(current.data.missing_information ?? []).length && <><h2>生成时的待补充项</h2><ul className="material-missing">{(current.data.missing_information ?? []).map((value, index) => <li key={index}>{value}</li>)}</ul></>}
        {(current.data.evidence ?? []).some(item => (current.data!.evidence_ids ?? []).includes(item.id)) && <><h2>生成依据</h2><ul className="material-evidence">{(current.data.evidence ?? []).filter(item => (current.data!.evidence_ids ?? []).includes(item.id)).map(item => <li key={item.id}><strong>{item.source}</strong><span> · {item.role === 'mentor_research' ? '导师公开资料' : item.confirmed ? '个人资料' : '未确认附件'}</span><p>{item.text}</p></li>)}</ul></>}
      </section>
      <section className="material-panel" aria-label="另存副本" hidden={panel !== 'copy'}>
        <CopyMaterial key={`${current.data.id}:${current.data.revision}`} record={current.data} versions={history.data || []} canLeave={canLeave} onCopied={record => { open(record); setNotice('副本已保存。'); }} />
      </section>
    </>}
  </div>;

  if (composing) return <div className="materials-page page-narrow">
    <Link className="back-link" to={listHref} onClick={clearMessages}>← 全部材料</Link>
    <section className="material-compose" aria-labelledby="compose-title">
      <div className="page-head"><div><h1 id="compose-title">{kind === 'resume' ? '新建简历' : '新建材料'}<span className="sub">{applicationLine || (kind === 'resume' ? '选模板和起点，开始编辑。' : '按个人资料生成草稿，或从空白开始写。')}</span></h1></div></div>
      {messages}
      {application.isError && <p className="material-error" role="alert">{api.materialError(application.error)}</p>}
      <div className="material-compose-form">
        <div className="material-fields">
          <label>材料类型<select value={kind} onChange={event => setKind(event.target.value as api.Kind)} disabled={generation.isPending || resumeBusy}>{Object.entries(api.kinds).map(([id, label]) => <option value={id} key={id}>{label}</option>)}</select></label>
          {kind !== 'resume' && <label>语言<select value={language} onChange={event => setLanguage(event.target.value as 'zh' | 'en')} disabled={generation.isPending}><option value="zh">中文</option><option value="en">英文</option></select></label>}
        </div>
        {kind === 'resume' ? <NewResume initialTemplate={isTemplate(templateParam) ? templateParam : 'classic'} busy={resumeBusy} onBusy={setResumeBusy}
          onError={message => { setError(message); if (message) setNotice(''); }}
          onCreated={(record, missing) => created(record, missing?.length ? `待补充：${missing.join('；')}` : '简历已新建。')} /> : <>
        {profile.isPending ? <p role="status">正在读取个人资料…</p> : profile.data?.latest ? <div className="material-profile"><Link className="text-link" to="/profile">查看个人资料</Link></div> : !profile.isError && <p>先完善<Link to="/profile">个人资料</Link>。</p>}
        {profile.isError && <p role="alert">个人资料读取失败。<button type="button" className="text-button" onClick={() => profile.refetch()}>重试</button></p>}
        <label>目标与要求<textarea value={requirements} onChange={event => setRequirements(event.target.value)} maxLength={6000} rows={4} placeholder="例如：目标专业、字数或介绍时长；套磁邮件可写导师姓名和论文片段" disabled={generation.isPending} /></label>
        <fieldset className="material-attachments"><legend>参考原文件（可选，最多 3 份）</legend>
          {sourceFiles.isPending ? <p role="status">读取文件中…</p> : sourceFiles.isError ? <p role="alert">文件读取失败。<button type="button" className="text-button" onClick={() => sourceFiles.refetch()}>重试</button></p> : !sourceFiles.data?.length ? <p className="material-empty">还没有原文件。</p> : <ul>{sourceFiles.data.map(file => <li key={file.id}><label><input type="checkbox" aria-label={`用${file.filename}辅助生成`} checked={attachmentIds.includes(file.id)} disabled={!file.text.trim() || (!attachmentIds.includes(file.id) && attachmentIds.length >= 3)} onChange={event => setAttachmentIds(values => event.target.checked ? [...values, file.id] : values.filter(id => id !== file.id))} /><span>{file.filename}</span><small>{file.parse_warning ? '文字提取待检查' : '文字已提取'}</small></label></li>)}</ul>}
          {upload}
        </fieldset>
        {caps.isError && <p role="alert">暂时无法读取生成服务状态。<button type="button" className="text-button" onClick={() => caps.refetch()}>重试</button></p>}
        {caps.data?.generation_ready === false && <p className="material-hint">智能生成暂未配置，可先手动新建。</p>}
        <div className="material-actions"><button className="button button--primary" disabled={busy || !caps.data?.generation_ready || !profileRevision} onClick={() => { if (canLeave()) generation.mutate(); }}><Sparkles size={16} aria-hidden="true" />{generation.isPending ? '正在生成并保存…' : '生成草稿'}</button><button className="button button--secondary" disabled={busy} onClick={() => { if (canLeave()) manual.mutate(); }}><FilePlus2 size={16} aria-hidden="true" />手动新建</button></div>
        </>}
      </div>
    </section>
  </div>;

  return <div className={`materials-page${selected ? ' is-document' : ''}`}>
    <div className="page-head">
      <div><h1>申请材料<span className="sub">制作简历和申请材料，导出或整理成材料包。</span></h1></div>
      <div className="page-actions">{upload}<Link className="button button--primary" to={href({ view: 'new', document: null })} onClick={clearMessages}><Plus size={16} aria-hidden="true" />新建材料</Link></div>
    </div>
    {messages}
    <section className="resume-library" aria-labelledby="templates-title">
      <div className="page-section-head"><h2 id="templates-title">简历模板</h2></div>
      <TemplateCards link={id => `/materials?view=new&template=${id}`} />
    </section>
    <section className="page-section" aria-labelledby="documents-title">
      <div className="page-section-head"><h2 id="documents-title">我的材料</h2><button className="icon-button" type="button" aria-label="刷新材料列表" onClick={() => documents.refetch()}><RefreshCw size={16} aria-hidden="true" /></button></div>
      <div className="material-filters">
        <label className="material-filter-name"><span className="sr-only">按名称查找</span><input type="search" value={nameFilter} maxLength={200} onChange={event => updateParam('name', event.target.value)} placeholder="按名称查找" /></label>
        <label><span className="sr-only">筛选材料类型</span><select value={kindFilter} onChange={event => updateParam('kind', event.target.value)}><option value="">全部类型</option>{Object.entries(api.kinds).map(([id, label]) => <option value={id} key={id}>{label}</option>)}</select></label>
        <label><span className="sr-only">本人核对状态</span><select value={reviewFilter} onChange={event => updateParam('review', event.target.value)}><option value="all">全部状态</option><option value="reviewed">本人已核对</option><option value="pending">待本人核对</option></select></label>
        {filtering && <>{documents.data && <span className="material-hint" role="status">{filteredDocuments.length} / {documents.data.length} 份</span>}<button className="text-button" type="button" onClick={() => setParams(before => { const next = new URLSearchParams(before); ['name', 'kind', 'review'].forEach(key => next.delete(key)); return next; }, { replace: true })}>清除筛选</button></>}
      </div>
      {documents.isPending ? <p role="status">读取材料中…</p> : documents.isError ? <p role="alert">材料列表暂不可用。<button type="button" className="text-button" onClick={() => documents.refetch()}>重试</button></p> : !documents.data?.length ? <p className="material-empty">还没有材料。</p> : !filteredDocuments.length ? <p className="material-empty">没有符合条件的材料。</p> : <ul className="row-list material-documents">{filteredDocuments.map(record => <li key={record.id}><Link to={href({ document: record.id, view: null })} onClick={clearMessages}><FileText className="material-row-icon" size={18} aria-hidden="true" /><span className="material-row-text"><strong>{record.title}</strong><small>{api.kinds[record.kind]}{record.template ? ` · ${(isPptTemplate(record.template) ? pptTemplateNames[record.template] : templateNames[record.template])}` : ''}</small></span><span className="status-badge" data-status={record.reviewed ? 'succeeded' : undefined}>{record.reviewed ? '已核对' : '待核对'}</span><time>{formatDate(record.updated_at)}</time></Link></li>)}</ul>}
    </section>
    <section className="page-section" aria-labelledby="files-title">
      <div className="page-section-head"><h2 id="files-title">原文件</h2></div>
      {sourceFiles.isPending ? <p role="status">读取文件中…</p> : sourceFiles.isError ? <p role="alert">文件读取失败。<button type="button" className="text-button" onClick={() => sourceFiles.refetch()}>重试</button></p> : !sourceFiles.data?.length ? <p className="material-empty">还没有原文件。</p> : <ul className="row-list">{sourceFiles.data.map(file => <li key={file.id}><div className="material-row"><FileText className="material-row-icon" size={18} aria-hidden="true" /><span className="material-row-text"><button className="material-file-name" type="button" onClick={() => setFilePreview(file)}>{file.filename}</button><small>{Math.ceil(file.bytes / 1024)} KB · {file.parse_warning ? '文字提取待检查' : '文字已提取'}</small></span><span className="material-row-actions">{(file.media_type==='application/pdf'||file.media_type.startsWith('image/'))&&<Link to={`/reading?file=${file.id}`}>按页图读取</Link>}<button type="button" onClick={() => execute(() => api.download(`files/${file.id}/download`, file.filename))}>下载</button><button type="button" className="material-danger" onClick={() => execute(async () => { await api.removeFile(file.id); setAttachmentIds(ids => ids.filter(id => id !== file.id)); if (filePreview?.id === file.id) setFilePreview(null); }, '原文件已删除。')}>删除</button></span></div></li>)}</ul>}
      {filePreview && <details open className="material-extracted"><summary>{filePreview.filename} · 提取文字</summary>{filePreview.parse_warning && <p>{filePreview.parse_warning}</p>}<pre>{filePreview.text || '没有提取到可用文字。'}</pre></details>}
    </section>
    <MaterialPackages key={user?.id} />
  </div>;
}
