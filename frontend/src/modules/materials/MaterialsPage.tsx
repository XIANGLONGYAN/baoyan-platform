import { useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import Markdown from 'react-markdown';
import { Download, FilePlus2, FileText, RefreshCw, Save, Sparkles, Trash2, Upload } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { getIntake, getRevision } from '../profile-intake/api';
import { ApiError } from '../../shared/http';
import { formatDate } from '../../shared/format';
import * as api from './api';
import { CopyMaterial, CopyOrigin, TextDiagnosis, SavedPdfPreview } from './MaterialTools';
import { MaterialPackages } from './MaterialPackages';
import { filterMaterials, profileSelection } from './library';
import './materials.css';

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
  const updateParam = (name: string, value: string) => setParams(before => {
    const next = new URLSearchParams(before);
    if (value) next.set(name, value); else next.delete(name);
    return next;
  }, { replace: true });
  const setSelected = (id: string | null) => updateParam('document', id || '');
  const nameFilter = params.get('name') || '';
  const kindFilter = params.get('kind') || '';
  const reviewFilter = params.get('review') || 'all';
  const filteredDocuments = filterMaterials(documents.data || [], nameFilter, kindFilter, reviewFilter);
  const profileRevision = profileSelection(params.get('profileRevision'), profile.data?.revisions.map(row => row.profile_revision) || [], profile.data?.latest?.profile_revision);
  const selectedProfile = useQuery({ queryKey: ['material-profile-version', user?.id, profileRevision], queryFn: () => getRevision(profileRevision!), enabled: !!profileRevision });
  const current = useQuery({ queryKey: [...key, 'document', selected], queryFn: () => api.material(selected!), enabled: !!selected });
  const history = useQuery({ queryKey: [...key, 'versions', selected], queryFn: () => api.versions(selected!), enabled: !!selected });
  const [form, setForm] = useState({ title: '', body: '', reviewed: false });
  const [kind, setKind] = useState<api.Kind>('resume');
  const [language, setLanguage] = useState<'zh' | 'en'>('zh');
  const [requirements, setRequirements] = useState('');
  const [attachmentIds, setAttachmentIds] = useState<string[]>([]);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [filePreview, setFilePreview] = useState<api.SourceFile | null>(null);
  const [historySource, setHistorySource] = useState<number | null>(null);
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
            setNotice(`已恢复本标签页未保存的编辑，基于版本 ${draft.base_revision}。`);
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
  const canLeave = () => !dirty || window.confirm('当前修改还未保存。确定离开这份编辑吗？');
  const fail = (value: unknown) => { setError(api.materialError(value)); setNotice(''); };
  const refreshed = () => cache.invalidateQueries({ queryKey: key });
  const open = (record: api.Material) => {
    try { sessionStorage.removeItem(draftKey(record.id)); } catch { /* Optional storage. */ }
    loaded.current = record;
    cache.setQueryData([...key, 'document', record.id], record);
    setSelected(record.id); setForm({ title: record.title, body: record.body, reviewed: record.reviewed });
    setError(''); refreshed();
  };
  const generation = useMutation({
    mutationFn: async () => {
      const body = { kind, language, requirements, profile_revision: profileRevision!, attachment_ids: attachmentIds };
      const fingerprint = JSON.stringify(body);
      if (generationRequest.current?.fingerprint !== fingerprint) generationRequest.current = { fingerprint, id: crypto.randomUUID() };
      return api.generate({ ...body, request_id: generationRequest.current!.id });
    },
    onSuccess: record => { generationRequest.current = null; open(record); setNotice('草稿已生成并保存，请核对事实与待补充项。'); },
    onError: value => { if (value instanceof ApiError && !['GENERATION_IN_PROGRESS', 'INTERNAL_ERROR'].includes(value.code)) generationRequest.current = null; fail(value); },
  });
  const manual = useMutation({ mutationFn: () => api.create(kind), onSuccess: record => { open(record); setNotice('空白材料已新建。'); }, onError: fail });
  const save = useMutation({
    mutationFn: () => api.edit(selected!, { ...form, expected_revision: loaded.current!.revision }),
    onSuccess: record => { open(record); setHistorySource(null); setNotice(`已保存为版本 ${record.revision}。`); }, onError: fail,
  });
  const uploader = useMutation({ mutationFn: api.upload, onSuccess: file => { setNotice(file.parse_warning || '原文件已保存。提取结果不会自动改写已确认画像。'); setError(''); if (file.text.trim()) setAttachmentIds(values => values.length < 3 ? [...values, file.id] : values); refreshed(); }, onError: fail });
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
      setHistorySource(revision); setError('');
      setNotice(`已载入历史版本 ${revision}。保存时会创建新版本，现有历史保留。`);
    } catch (value) { fail(value); }
  };

  return <div className="materials-page">
    <div className="welcome-heading"><div><h1>材料工作台</h1></div></div>
    <div aria-live="polite">{notice && <p className="material-notice" role="status">{notice}</p>}</div>
    {error && <p className="material-error" role="alert">{error}</p>}
    <section className="material-compose" aria-labelledby="compose-title">
      <h2 id="compose-title">准备一份新材料</h2>
      <div className="material-input-row">
        <label>材料类型<select value={kind} onChange={event => setKind(event.target.value as api.Kind)} disabled={generation.isPending}>{Object.entries(api.kinds).map(([id, label]) => <option value={id} key={id}>{label}</option>)}</select></label>
        <label>语言<select value={language} onChange={event => setLanguage(event.target.value as 'zh' | 'en')} disabled={generation.isPending}><option value="zh">中文</option><option value="en">英文</option></select></label>
        <div className="material-profile-note">{profile.isPending ? '正在读取画像…' : profile.data?.latest ? <><label>起草采用的档案版本<select value={params.get('profileRevision') || ''} disabled={generation.isPending} onChange={event => updateParam('profileRevision', event.target.value)}><option value="">最新确认版 v{profile.data.latest.profile_revision}</option>{profile.data.revisions.map(row => <option key={row.profile_revision} value={row.profile_revision}>v{row.profile_revision} · {formatDate(row.created_at)}</option>)}</select></label><Link to="/application-profile">查看档案与历史</Link></> : <>先确认一版研究画像，再使用智能生成<Link to="/application-profile">完善画像</Link></>}</div>
      </div>
      {profile.isError && <p role="alert">档案读取失败。<button type="button" onClick={() => profile.refetch()}>重新读取档案</button></p>}
      {profile.data?.latest && !profileRevision && <p className="material-error" role="alert">所选档案版本不存在，请重新选择后起草。</p>}
      {profileRevision && <p className="muted" role="status">{selectedProfile.isPending ? `正在读取档案 v${profileRevision}…` : selectedProfile.isError ? <><span>档案版本读取失败。</span><button type="button" onClick={() => selectedProfile.refetch()}>重试</button></> : <>本次采用档案 v{profileRevision}：{selectedProfile.data?.student_profile.background?.school || '院校未填写'} · {selectedProfile.data?.student_profile.background?.major || '专业未填写'}。生成后固定保存该版本。</>}</p>}
      <label className="material-requirements">目标与要求<textarea value={requirements} onChange={event => setRequirements(event.target.value)} maxLength={6000} rows={3} placeholder="例如：目标专业、字数或介绍时长。套磁邮件可提供导师姓名、论文片段和出处；未知信息会保留待补充。" disabled={generation.isPending} /></label>
      <p className="muted">生成会使用指定画像和勾选附件。附件内容尚未经本人确认；若有矛盾，请核对后再更新研究画像。</p>
      {caps.isError && <p role="alert">暂时无法读取生成服务状态。<button type="button" className="button button--ghost" onClick={() => caps.refetch()}>重试</button></p>}
      {caps.data?.generation_ready === false && <p className="muted">智能生成暂未配置，可以先手动新建、上传和保存材料。</p>}
      <div className="material-actions"><button className="button button--primary" disabled={busy || !caps.data?.generation_ready || !profileRevision || !selectedProfile.data || selectedProfile.isError} onClick={() => { if (canLeave()) generation.mutate(); }}><Sparkles size={16} aria-hidden="true" />{generation.isPending ? '正在生成并保存…' : '生成草稿'}</button><button className="button button--secondary" disabled={busy} onClick={() => { if (canLeave()) manual.mutate(); }}><FilePlus2 size={16} aria-hidden="true" />手动新建</button></div>
    </section>
    <MaterialPackages key={user?.id} />
    <div className="material-layout">
      <aside className="material-library">
        <section aria-labelledby="files-title"><div className="material-section-heading"><h2 id="files-title">原文件</h2><label className="button button--secondary material-upload"><Upload size={15} aria-hidden="true" />{uploader.isPending ? '上传中…' : '上传文件'}<input type="file" aria-label="上传原文件" accept=".pdf,.docx,.pptx,.txt,.md,.png,.jpg,.jpeg,.webp,.gif" disabled={uploader.isPending} onChange={event => { const file = event.target.files?.[0]; if (file) { if (file.size > 5 * 1024 * 1024) setError('文件超过5MB，请压缩后上传。'); else uploader.mutate(file); } event.currentTarget.value = ''; }} /></label></div>
          <p className="muted">PDF、DOCX、PPTX、TXT、MD和PNG/JPEG/WebP/GIF；每份最多5MB。图片可从“按页图读取”识别。可勾选至多3份辅助生成。</p>
          {sourceFiles.isPending ? <p role="status">读取文件中…</p> : sourceFiles.isError ? <p role="alert">文件读取失败。<button type="button" onClick={() => sourceFiles.refetch()}>重试</button></p> : !sourceFiles.data?.length ? <p className="muted">上传已有简历或项目材料，原文件会按当前账号保存。</p> : <ul className="material-file-list">{sourceFiles.data.map(file => <li key={file.id}><div className="material-file-name"><input type="checkbox" aria-label={`用${file.filename}辅助生成`} checked={attachmentIds.includes(file.id)} disabled={!file.text.trim() || (!attachmentIds.includes(file.id) && attachmentIds.length >= 3)} onChange={event => setAttachmentIds(values => event.target.checked ? [...values, file.id] : values.filter(id => id !== file.id))} /><button className="text-link" type="button" onClick={() => setFilePreview(file)}>{file.filename}</button></div><small>{Math.ceil(file.bytes / 1024)} KB · {file.parse_warning ? '文字提取待检查' : '文字已提取'}</small><div className="material-file-actions">{(file.media_type==='application/pdf'||file.media_type.startsWith('image/'))&&<Link to={`/reading?file=${file.id}`}>按页图读取</Link>}<button type="button" onClick={() => execute(() => api.download(`files/${file.id}/download`, file.filename))}>下载</button><button type="button" onClick={() => execute(async () => { await api.removeFile(file.id); setAttachmentIds(ids => ids.filter(id => id !== file.id)); if (filePreview?.id === file.id) setFilePreview(null); }, '原文件及提取文字已删除；已有草稿版本单独保留。')}>删除</button></div></li>)}</ul>}
          {filePreview && <details open className="material-extracted"><summary>{filePreview.filename} · 提取文字</summary>{filePreview.parse_warning && <p>{filePreview.parse_warning}</p>}<pre>{filePreview.text || '没有提取到可用文字。'}</pre></details>}
        </section>
        <section aria-labelledby="documents-title"><div className="material-section-heading"><h2 id="documents-title">我的材料</h2><button className="icon-button" type="button" aria-label="刷新材料列表" onClick={() => documents.refetch()}><RefreshCw size={16} aria-hidden="true" /></button></div>
          <div className="material-filters">
            <label>按名称查找<input type="search" value={nameFilter} maxLength={200} onChange={event => updateParam('name', event.target.value)} placeholder="材料名称" /></label>
            <label>筛选材料类型<select value={kindFilter} onChange={event => updateParam('kind', event.target.value)}><option value="">全部类型</option>{Object.entries(api.kinds).map(([id, label]) => <option value={id} key={id}>{label}</option>)}</select></label>
            <label>本人核对状态<select value={reviewFilter} onChange={event => updateParam('review', event.target.value)}><option value="all">全部状态</option><option value="reviewed">本人已核对</option><option value="pending">待本人核对</option></select></label>
            {(nameFilter || kindFilter || reviewFilter !== 'all') && <button className="text-link" type="button" onClick={() => setParams(before => { const next = new URLSearchParams(before); ['name', 'kind', 'review'].forEach(key => next.delete(key)); return next; }, { replace: true })}>清除筛选</button>}
          </div>
          {documents.data && <p className="muted" role="status">显示 {filteredDocuments.length} / {documents.data.length} 份材料</p>}
          {documents.isPending ? <p role="status">读取材料中…</p> : documents.isError ? <p role="alert">材料列表暂不可用。<button type="button" onClick={() => documents.refetch()}>重试</button></p> : !documents.data?.length ? <p className="muted">生成或手动新建后，版本和内容会保存在这里。</p> : !filteredDocuments.length ? <p className="muted">没有符合筛选条件的材料。可以更换条件或清除筛选，当前编辑仍保留。</p> : <ul className="material-document-list">{filteredDocuments.map(record => <li key={record.id}><button type="button" disabled={busy} aria-current={selected === record.id ? 'true' : undefined} onClick={() => { if (canLeave()) { setSelected(record.id); setError(''); } }}><FileText size={17} aria-hidden="true" /><span><strong>{record.title}</strong><small>{api.kinds[record.kind]} · v{record.revision} · {record.reviewed ? '已核对' : '待核对'}</small></span></button></li>)}</ul>}
        </section>
      </aside>
      <section className="material-editor" aria-label="材料编辑">
        {!selected ? <div className="material-empty"><FileText size={35} aria-hidden="true" /><h2>选一份材料，继续完善</h2><p>可以先手动写，也可以让助手根据已确认的画像起草。</p></div> : current.isPending ? <p role="status">正在读取材料…</p> : current.isError ? <div role="alert"><p>{api.materialError(current.error)}</p><button className="button button--secondary" type="button" onClick={() => current.refetch()}>重新读取</button></div> : current.data && <>
          <div className="material-section-heading"><h2>{api.kinds[current.data.kind]}</h2><span className="muted">v{current.data.revision}{dirty ? ' · 有未保存修改' : ' · 已保存'}</span><button type="button" className="button button--secondary" disabled={busy} onClick={() => { if (canLeave()) execute(async () => open(await api.material(selected!)), '已读取最新保存内容。'); }}>读取最新</button></div>
          {current.data.model && current.data.generation_version === 'materials.v1' && <p className="material-notice">这份草稿使用了早期字段说明。请重点核对申请入学年份与能力表述，必要时重新生成；原稿不会自动改写。</p>}
          {current.data.mentor_context && <p className="material-notice">导师：{current.data.mentor_context.mentor_name} · {current.data.mentor_context.school}。<Link to={`/mentor-outreach?job=${current.data.mentor_context.preparation_id}`}>回看论文依据与准备记录</Link>；实际发送状态请在申请项目中另行记录。</p>}
          {current.data.kind === 'resume' && <p><Link className="button button--secondary" to={`/resume-review?document=${current.data.id}&revision=${current.data.revision}`}>按目标逐条修改本版本</Link></p>}
          {current.data.file_origin && <p className="material-notice">原文件来源：{current.data.file_origin.filename}。{current.data.file_origin.warning||'提取文字仍需核对。'}</p>}
          {current.data.revision_context && <p className="material-notice">来自原简历v{current.data.revision_context.source_revision}的逐条选择，<Link to={`/resume-review?job=${current.data.revision_context.review_id}`}>回看修改依据与原文</Link>。本次手工修订{current.data.revision_context.manual_ids.length}条，仍需核对全文。</p>}
          {current.data.copy_context && <CopyOrigin context={current.data.copy_context} />}
          <label>材料标题<input value={form.title} disabled={busy} maxLength={200} onChange={event => setForm(values => ({ ...values, title: event.target.value, reviewed: false }))} /></label>
          <label className="material-body-label">正文<textarea aria-label="正文" value={form.body} disabled={busy} maxLength={40000} onChange={event => setForm(values => ({ ...values, body: event.target.value, reviewed: false }))} rows={20} spellCheck={false} /></label>
          <TextDiagnosis text={form.body} />
          <label className="material-review-check"><input type="checkbox" disabled={busy} checked={form.reviewed} onChange={event => setForm(values => ({ ...values, reviewed: event.target.checked }))} />我已核对这版内容中的个人事实、目标要求和引用</label>
          <div className="material-actions"><button className="button button--primary" disabled={!dirty || !form.title.trim() || save.isPending} type="button" onClick={() => save.mutate()}><Save size={16} aria-hidden="true" />{save.isPending ? '正在保存…' : '保存新版本'}</button><button className="button button--ghost" type="button" disabled={busy} onClick={() => { if (window.confirm('删除这份材料及全部版本？原文件将保留。')) execute(async () => { await api.remove(selected); try { sessionStorage.removeItem(draftKey(selected)); } catch { /* Optional storage. */ } setSelected(null); }, '材料及版本已删除。'); }}><Trash2 size={15} aria-hidden="true" />删除材料</button></div>
          <CopyMaterial key={`${current.data.id}:${current.data.revision}`} record={current.data} versions={history.data || []} canLeave={canLeave} onCopied={record => { open(record); setNotice('副本已保存，可继续编辑；原稿及档案保持原样。'); }} />
          <div className="material-export"><span><Download size={15} aria-hidden="true" />导出已保存的 v{current.data.revision}</span>{['docx', 'pdf', 'pptx', 'md', 'txt'].map(format => <button key={format} className="button button--secondary" type="button" disabled={save.isPending} onClick={() => execute(() => api.download(`documents/${selected}/export/${format}?revision=${current.data!.revision}`, `${current.data!.title}-v${current.data!.revision}.${format}`))}>{format.toUpperCase()}</button>)}{dirty && <p className="muted">请先保存新修改，再导出对应内容。</p>}</div>
          <details className="material-details"><summary>版本与生成依据</summary><p>最近保存：{formatDate(current.data.updated_at)}{current.data.profile_revision ? `；使用画像 v${current.data.profile_revision}` : '；手工创建'}</p>{historySource && <p>当前编辑载入了历史 v{historySource}，尚未保存。</p>}<div className="material-actions">{history.data?.map(record => <button className="button button--secondary" type="button" disabled={busy} key={record.revision} onClick={() => loadVersion(record.revision)}>载入 v{record.revision}</button>)}</div>
            {!!(current.data.missing_information ?? []).length && <><h3>生成时的待补充项</h3><ul>{(current.data.missing_information ?? []).map((value, index) => <li key={index}>{value}</li>)}</ul><p className="muted">此列表保留生成时的记录。编辑正文后，请自行核对是否已经补齐。</p></>}
            <h3>本次采用的资料片段</h3><ul className="material-evidence">{(current.data.evidence ?? []).filter(item => (current.data!.evidence_ids ?? []).includes(item.id)).map(item => <li key={item.id}><strong>{item.source} · {item.role === 'mentor_research' ? '导师/论文公开线索，需核对' : item.confirmed ? '本人已确认画像' : '未确认附件'}</strong><p>{item.text}</p></li>)}</ul><p className="muted">编号引用检查只验证出处存在，不能代替对每一句生成内容的核对。</p>
          </details>
          <SavedPdfPreview key={`preview:${current.data.id}:${current.data.revision}`} record={current.data} versions={history.data || []} />
          <details className="material-details"><summary>正文预览（当前编辑）</summary><div className="material-preview"><h2>{form.title}</h2><Markdown components={{ img: () => null, a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>{form.body}</Markdown></div></details>
        </>}
      </section>
    </div>
  </div>;
}
