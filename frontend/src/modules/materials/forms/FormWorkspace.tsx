import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { useAuth } from '../../accounts/AuthProvider';
import { ApiError, request } from '../../../shared/http';
import { getIntake } from '../../profile-intake/api';
import type { components as ApplicationTypes } from '../../applications/api.generated';
import type { Material, SourceFile } from '../api';
import * as api from './api';
import './forms.css';

const sourceLabels = { profile: '个人画像', ai: 'AI 撰写', missing: '需要你填' };
const position = (f: api.FormField) => f.position.table != null
  ? `表格 ${f.position.table + 1} · 行 ${f.position.row! + 1} · 列 ${f.position.column! + 1}`
  : f.position.paragraph != null ? `段落 ${f.position.paragraph + 1}` : `第 ${(f.position.page ?? 0) + 1} 页`;

export function FormPhoto({ id, owner }: { id: string | null | undefined; owner: string }) {
  const [url, setUrl] = useState('');
  useEffect(() => {
    let alive = true, objectUrl = '';
    setUrl('');
    if (id) request<Blob>(`/materials/files/${id}/thumbnail`, { responseType: 'blob', expectedUser: owner }).then(blob => {
      if (alive) { objectUrl = URL.createObjectURL(blob); setUrl(objectUrl); }
    }).catch(() => {});
    return () => { alive = false; if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [id, owner]);
  return url ? <img className="form-photo" src={url} alt="证件照预览" /> : null;
}

export function FormPreview({ content, values, photoId, owner }: { content: api.FormContent; values: Record<string, string>; photoId: string | null; owner: string }) {
  const fields = new Map(content.fields.map(f => [f.id, f]));
  const value = (f: api.FormField) => f.manual ? '需手工处理' : f.kind === 'photo'
    ? photoId ? <FormPhoto id={photoId} owner={owner} /> : '照片' : values[f.id] || '';
  return <section className="page-section form-preview" aria-label="近似预览">
    <h2>近似预览</h2>
    {(content.tables || []).map((table, index) => <div className="form-table-scroll" key={index}>
      <table className="form-school-table" aria-label={`表格 ${index + 1}`}><tbody>
        {Array.from({ length: table.rows }, (_, row) => <tr key={row}>{table.cells.filter(c => c.row === row).map(cell => {
          const f = cell.field_id ? fields.get(cell.field_id) : undefined;
          return <td key={cell.column} colSpan={cell.colspan} rowSpan={cell.rowspan}>{f ? value(f) : cell.text}</td>;
        })}</tr>)}
      </tbody></table>
    </div>)}
    {content.fields.filter(f => f.position.table == null).map(f => <div className="form-preview-line" key={f.id}><strong>{f.label}</strong><div>{value(f)}</div></div>)}
  </section>;
}

/** Own state is keyed by identity/document at the dispatch boundary; no draft can cross accounts. */
export function FormWorkspace({ record: initial, onOpened }: { record?: Material; onOpened: (record: Material) => void }) {
  const { user } = useAuth();
  const owner = user!.id;
  const [params] = useSearchParams();
  const cache = useQueryClient();
  const [record, setRecord] = useState(initial);
  const [application, setApplication] = useState(initial?.form?.application_id || params.get('application') || '');
  const [item, setItem] = useState(initial?.form?.item_id || params.get('item') || '');
  const [file, setFile] = useState<File | null>(null);
  const [selectedFile, setSelectedFile] = useState('');
  const [title, setTitle] = useState(initial?.title || '');
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(initial?.form?.fields.map(f => [f.id, f.value]) || []));
  const [photoId, setPhotoId] = useState<string | null>(initial?.form?.photo_file_id || null);
  const [view, setView] = useState<'review' | 'preview'>('review');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const alive = useRef(true);
  const uploadInput = useRef<HTMLInputElement>(null);
  const requests = useRef({ upload: crypto.randomUUID(), analyze: crypto.randomUUID() });
  const saveRequest = useRef<{ fingerprint: string; payload: api.SaveInput } | null>(null);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const projects = useQuery({ queryKey: ['forms-applications', owner], queryFn: () => request<ApplicationTypes['schemas']['ProjectPage']>('/applications/projects?scope=all', { expectedUser: owner }), enabled: !record });
  const templates = useQuery({ queryKey: ['forms-templates', owner, application], queryFn: () => api.templates(application, owner), enabled: !record });
  const files = useQuery({ queryKey: ['materials', owner, 'files'], queryFn: () => request<SourceFile[]>('/materials/files', { expectedUser: owner }) });
  const photos = files.data?.filter(f => f.media_type.startsWith('image/')) || [];
  const project = projects.data?.items.find(p => p.id === application);
  const content = record?.form;
  const dirty = !!record && (title !== record.title || photoId !== (content?.photo_file_id ?? null) || content?.fields.some(f => !f.manual && f.kind !== 'photo' && values[f.id] !== f.value));
  useEffect(() => {
    if (!dirty) return;
    const handler = (event: BeforeUnloadEvent) => { event.preventDefault(); };
    window.addEventListener('beforeunload', handler);
    return () => window.removeEventListener('beforeunload', handler);
  }, [dirty]);
  const changed = () => { setNotice(''); saveRequest.current = null; };
  const refresh = () => {
    void cache.invalidateQueries({ queryKey: ['materials', owner] });
    void cache.invalidateQueries({ queryKey: ['profile-intake'] });
    void cache.invalidateQueries({ queryKey: ['material-profile', owner] });
    void cache.invalidateQueries({ queryKey: ['applications'] });
    window.dispatchEvent(new Event('yanlu:material-saved'));
  };
  const run = async (task: () => Promise<void>) => {
    setBusy(true); setError(''); setNotice('');
    try { await task(); } catch (e) {
      if (alive.current) {
        if (e instanceof ApiError && e.code === 'PROFILE_REVISION_CONFLICT') saveRequest.current = null;
        setError(api.formError(e));
      }
    }
    finally { if (alive.current) setBusy(false); }
  };
  const start = () => run(async () => {
    let fileId = selectedFile;
    if (file) {
      if (/\.doc$/i.test(file.name)) { setError('请在 Word 里另存为 .docx 后上传'); return; }
      if (file.size > 5 * 1024 * 1024) { setError('文件超过5MB，请压缩后再上传。'); return; }
      fileId = (await api.upload(file, requests.current.upload, owner)).id;
    }
    let result: Material;
    try {
      result = await api.analyze({ requirements: '', file_id: fileId, request_id: requests.current.analyze, application_id: application || null, item_id: item || null }, owner);
    } catch (e) {
      // A new explicit click may retry a terminal model error; uncertain network results reuse the receipt.
      if (e instanceof ApiError && !['MODEL_REQUEST_RUNNING', 'REQUEST_FAILED', 'INTERNAL_ERROR'].includes(e.code)) requests.current.analyze = crypto.randomUUID();
      throw e;
    }
    if (!alive.current) return;
    refresh(); onOpened(result);
  });
  const persist = async () => {
    if (!record || !content) throw new Error('Missing form');
    const snapshot = { expected_revision: record.revision, ai_field_ids: content.fields.filter(f => f.source === 'ai').map(f => f.id), title, photo_file_id: photoId, values: content.fields.map(f => ({ id: f.id, value: values[f.id] || '' })) };
    const fingerprint = JSON.stringify(snapshot);
    if (saveRequest.current?.fingerprint !== fingerprint) {
      const profile = await getIntake(undefined, owner);
      saveRequest.current = { fingerprint, payload: { ...snapshot, expected_profile_revision: profile.latest?.profile_revision || 0, request_id: crypto.randomUUID() } };
    }
    const saved = await api.save(record.id, saveRequest.current.payload, owner);
    if (alive.current) {
      setRecord(saved); setTitle(saved.title); setPhotoId(saved.form?.photo_file_id || null);
      setValues(Object.fromEntries(saved.form!.fields.map(f => [f.id, f.value])));
      saveRequest.current = null;
      cache.setQueryData(['materials', owner, 'document', saved.id], saved);
      refresh(); setNotice('已保存。');
    }
    return saved;
  };
  const download = () => run(async () => {
    const saved = dirty || !content?.output_file_id ? await persist() : record!;
    const blob = await request<Blob>(`/materials/documents/${saved.id}/export/${saved.form!.format}?revision=${saved.revision}`, { responseType: 'blob', expectedUser: owner });
    if (!alive.current) return;
    const url = URL.createObjectURL(blob), anchor = document.createElement('a');
    anchor.href = url; anchor.download = `${saved.title}.${saved.form!.format}`; anchor.click();
    setTimeout(() => URL.revokeObjectURL(url), 3000);
  });
  const feedback = <>{error && <p role="alert" className="material-error">{error}</p>}{notice && <p role="status" className="material-notice">{notice}</p>}</>;
  return <div className={`materials-page form-workspace${record ? '' : ' page-narrow'}`}>
    <Link className="back-link" to="/materials" onClick={event => { if (dirty && !window.confirm('当前修改还未保存。确定离开吗？')) event.preventDefault(); }}>← 申请材料</Link>
    <div className="page-head"><div><h1>申请表<span className="sub">上传报名表，逐项核对后下载。</span></h1></div>
      {record && <div className="page-actions"><button type="button" className="button button--secondary" disabled={busy} onClick={download}>下载</button><button type="button" className="button button--primary" disabled={busy || !title.trim()} onClick={() => run(async () => { await persist(); })}>{busy ? '处理中…' : '保存并生成'}</button></div>}
    </div>
    {feedback}
    {!record ? <form className="form-start" onSubmit={event => { event.preventDefault(); void start(); }}>
      <label>关联申请<select value={application} disabled={busy} onChange={e => { setApplication(e.target.value); setItem(''); setSelectedFile(''); requests.current.analyze = crypto.randomUUID(); }}><option value="">通用</option>{projects.data?.items.map(p => <option key={p.id} value={p.id}>{p.data.school} {p.data.program}</option>)}</select></label>
      {project && <label>清单项目<select value={item} disabled={busy} onChange={e => { setItem(e.target.value); requests.current.analyze = crypto.randomUUID(); }}><option value="">不关联清单项</option>{project.data.checklist?.map(i => <option key={i.id} value={i.id}>{i.title}</option>)}</select></label>}
      <label>上传报名表（.docx 或可填写的 PDF）<input ref={uploadInput} aria-label="上传报名表" type="file" accept=".doc,.docx,.pdf" disabled={busy} onChange={e => { setFile(e.target.files?.[0] || null); setSelectedFile(''); setError(''); requests.current = { upload: crypto.randomUUID(), analyze: crypto.randomUUID() }; }} /></label>
      <label>{application ? '从该申请选择报名表' : '从文件库选择报名表'}<select disabled={busy} value={selectedFile} onChange={e => { setSelectedFile(e.target.value); setFile(null); if (uploadInput.current) uploadInput.current.value = ''; requests.current.analyze = crypto.randomUUID(); }}><option value="">请选择</option>{templates.data?.map(f => <option key={f.id} value={f.id}>{f.filename}</option>)}</select></label>
      {(templates.isError || projects.isError) && <p role="alert">申请或文件读取失败。<button className="text-button" type="button" onClick={() => { void templates.refetch(); void projects.refetch(); }}>重试</button></p>}
      <button className="button button--primary" disabled={busy || !(file || selectedFile)} type="submit">{busy ? '正在识别…' : '识别并填写'}</button>
    </form> : content && <>
      <label className="form-title">材料名称<input value={title} maxLength={200} disabled={busy} onChange={e => { setTitle(e.target.value); changed(); }} /></label>
      <div className="segmented" role="group" aria-label="申请表视图"><button type="button" aria-pressed={view === 'review'} onClick={() => setView('review')}>逐项核对</button><button type="button" aria-pressed={view === 'preview'} onClick={() => setView('preview')}>近似预览</button></div>
      <section hidden={view !== 'review'} aria-label="逐项核对" className="page-section">
        {content.fields.some(f => f.kind === 'photo') && <label className="form-photo-picker">证件照<select disabled={busy} value={photoId || ''} onChange={e => { setPhotoId(e.target.value || null); changed(); }}><option value="">需要你填</option>{photos.map(f => <option key={f.id} value={f.id}>{f.filename}</option>)}</select><FormPhoto id={photoId} owner={owner} /></label>}
        <div className="form-table-scroll"><table className="form-review"><thead><tr><th scope="col">表格项目</th><th scope="col">填入内容</th><th scope="col">来源</th></tr></thead><tbody>
          {[...content.fields].sort((a, b) => Number(b.source === 'missing' && !b.manual) - Number(a.source === 'missing' && !a.manual)).map(f => <tr key={f.id} data-source={f.source}>
            <th scope="row"><label htmlFor={`value-${f.id}`}>{f.label}</label><span className="form-position">{position(f)}</span></th>
            <td>{f.manual ? '需手工处理' : f.kind === 'photo' ? <FormPhoto id={photoId} owner={owner} /> : f.options?.length ? <select id={`value-${f.id}`} value={values[f.id] || ''} disabled={busy} onChange={e => { setValues(v => ({ ...v, [f.id]: e.target.value })); changed(); }}><option value="">请选择</option>{f.options.map(v => <option key={v}>{v}</option>)}</select> : <textarea id={`value-${f.id}`} aria-label={f.label} rows={f.kind === 'long' ? 4 : 1} maxLength={f.limit_unit === 'words' ? 6000 : f.max_length} value={values[f.id] || ''} disabled={busy} onChange={e => { setValues(v => ({ ...v, [f.id]: e.target.value })); changed(); }} />}</td>
            <td>{f.manual ? '需手工处理' : f.kind === 'photo' ? photoId ? '个人画像' : '需要你填' : sourceLabels[f.source]}</td>
          </tr>)}
        </tbody></table></div>
      </section>
      {view === 'preview' && <FormPreview content={content} values={values} photoId={photoId} owner={owner} />}
    </>}
  </div>;
}
