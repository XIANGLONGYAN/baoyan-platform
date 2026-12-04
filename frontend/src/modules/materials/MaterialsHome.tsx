import { useEffect, useRef, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { ChevronDown, FileText, Folder, Presentation, Package, Upload } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { fileHash } from '../profile/resume';
import { CertificateRecognition } from '../profile/EvidenceLibrary';
import { Dialog } from '../../shared/Dialog';
import { request } from '../../shared/http';
import { MaterialsHub } from './MaterialsHub';
import { kinds, materialError, type Material } from './api';
import { folderError, folderItemsKey, materialFoldersKey, readFolders, readItems, type FolderItem, type MaterialFolder } from './folders';
import './materialsHome.css';

const label = (item: FolderItem) => item.kind === 'file' ? '文件' : item.material_kind === 'resume' ? '简历' : item.material_kind === 'presentation' ? 'PPT' : item.material_kind === 'submission_package' ? '文件包' : kinds[item.material_kind || 'custom'];
const ItemIcon = ({ item }: { item: FolderItem }) => item.material_kind === 'presentation' ? <Presentation size={20} /> : item.material_kind === 'submission_package' ? <Package size={20} /> : <FileText size={20} />;

function FilePreview({ item, owner, close }: { item: FolderItem; owner: string; close: () => void }) {
  const data = useQuery({ queryKey: ['materials', owner, 'file-preview', item.id], queryFn: ({ signal }) => request<Blob>(`/materials/files/${item.id}/download`, { responseType: 'blob', expectedUser: owner, signal }) });
  const [url, setUrl] = useState('');
  const [text, setText] = useState('');
  useEffect(() => {
    if (!data.data) return;
    const next = URL.createObjectURL(data.data); setUrl(next);
    let active = true;
    if (item.media_type?.startsWith('text/')) void data.data.text().then(value => { if (active) setText(value); });
    return () => { active = false; URL.revokeObjectURL(next); };
  }, [data.data, item.media_type]);
  return <Dialog open title={item.title} onClose={close} className="material-file-dialog">
    {data.isPending && <p role="status">正在读取文件…</p>}
    {data.isError && <p role="alert">{materialError(data.error)}<button className="text-button" onClick={() => void data.refetch()}>重试</button></p>}
    {url && <><div className="material-file-preview">{item.media_type?.startsWith('image/') ? <img src={url} alt={item.title} /> : item.media_type === 'application/pdf' ? <object data={url} type="application/pdf" aria-label={item.title}><p>请下载后查看 PDF。</p></object> : item.media_type?.startsWith('text/') ? <pre>{text}</pre> : <p>此格式请下载后查看。</p>}</div><a className="button button--primary" href={url} download={item.filename || item.title}>下载文件</a></>}
    {item.media_type?.startsWith('image/') && <CertificateRecognition file={item} owner={owner} />}
  </Dialog>;
}

function FolderSection({ folder, owner, legacy, highlight, upload, manage, preview }: { folder: MaterialFolder; owner: string; legacy: boolean; highlight: string; upload: (folder: MaterialFolder) => void; manage: (action: 'rename' | 'delete', folder: MaterialFolder) => void; preview: (item: FolderItem) => void }) {
  const [open, setOpen] = useState(true);
  const items = useQuery({ queryKey: folderItemsKey(owner, folder.id), queryFn: ({ signal }) => readItems(owner, folder, legacy, signal) });
  const highlighted = items.data?.some(item => item.id === highlight);
  useEffect(() => { if (highlighted) setOpen(true); }, [highlighted, highlight]);
  useEffect(() => {
    if (highlighted && open) document.getElementById(`material-${highlight}`)?.scrollIntoView({ behavior: 'smooth', block: 'center' });
  }, [highlighted, highlight, open]);
  return <section className="material-folder" aria-label={`${folder.name}文件夹`}>
    <div className="material-folder-head"><button className="material-folder-toggle" aria-expanded={open} onClick={() => setOpen(value => !value)}><ChevronDown size={18} className={open ? '' : 'closed'} /><Folder size={24} /><h3>{folder.name}</h3><span>{items.data?.length ?? folder.item_count ?? '—'}</span></button>
      <div className="material-folder-actions"><button className="text-button" aria-label={`上传到${folder.name}`} onClick={() => upload(folder)}><Upload size={16} />上传</button>{folder.system_key !== 'documents' && <><button className="text-button" aria-label={`重命名${folder.name}文件夹`} onClick={() => manage('rename', folder)}>改名</button><button className="text-button" aria-label={`删除${folder.name}文件夹`} onClick={() => manage('delete', folder)}>删除</button></>}</div>
    </div>
    {open && <div className="material-folder-content">
      {items.isPending && <p role="status">正在读取材料…</p>}
      {items.isError && <p role="alert">{materialError(items.error)}<button className="text-button" onClick={() => void items.refetch()}>重试</button></p>}
      {items.isSuccess && !items.data.length && <p className="muted">还没有材料，可以上传文件或开始制作。</p>}
      {!!items.data?.length && <ul>{[...items.data].sort((a, b) => b.updated_at.localeCompare(a.updated_at)).map(item => <li key={`${item.kind}:${item.id}`} id={`material-${item.id}`} className={highlight === item.id ? 'material-highlight' : ''}>
        {item.kind === 'document' ? <Link className="material-item" to={`/materials?document=${item.id}`}><ItemIcon item={item} /><strong>{item.title}</strong><span className="material-item-type">{label(item)}</span>{highlight === item.id && <span>刚刚创建</span>}<time dateTime={item.updated_at}>{item.updated_at ? new Date(item.updated_at).toLocaleDateString('zh-CN') : ''}</time></Link> : <button className="material-item" onClick={() => preview(item)}><ItemIcon item={item} /><strong>{item.title}</strong><span className="material-item-type">文件</span><span>{item.bytes == null ? '' : `${Math.max(1, Math.round(item.bytes / 1024))} KB`}</span><time dateTime={item.updated_at}>{item.updated_at ? new Date(item.updated_at).toLocaleDateString('zh-CN') : ''}</time></button>}
      </li>)}</ul>}
    </div>}
  </section>;
}

export function MaterialsHome() {
  const { user } = useAuth(); const owner = user!.id;
  const cache = useQueryClient(); const [params, setParams] = useSearchParams();
  const folders = useQuery({ queryKey: materialFoldersKey(owner), queryFn: ({ signal }) => readFolders(owner, signal) });
  const [creating, setCreating] = useState(!!(params.get('template') || params.get('view') === 'new' || params.get('application') || params.get('kind')));
  const [destination, setDestination] = useState(params.get('folder') || '');
  const defaultFolder = folders.data?.folders.find(f => f.system_key === 'documents');
  const folderId = folders.data?.folders.find(f => f.id === destination)?.id || defaultFolder?.id;
  const highlight = params.get('created') || '';
  const [generating, setGenerating] = useState(false);
  const [preview, setPreview] = useState<FolderItem | null>(null);
  const [dialog, setDialog] = useState<{ action: 'create' | 'rename' | 'delete'; folder?: MaterialFolder } | null>(null);
  const [name, setName] = useState(''), [error, setError] = useState(''), [busy, setBusy] = useState(false);
  const pending = useRef(false), alive = useRef(true), input = useRef<HTMLInputElement>(null), uploadFolder = useRef<string | undefined>(undefined);
  const createId = useRef<{ name: string; id: string } | null>(null);
  const uploadIds = useRef(new Map<string, string>());
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  async function refresh() {
    const queryKey = ['materials', owner];
    await cache.cancelQueries({ queryKey }); await cache.invalidateQueries({ queryKey });
  }
  function manage(action: 'create' | 'rename' | 'delete', folder?: MaterialFolder) { setError(''); setName(folder?.name || ''); setDialog({ action, folder }); }
  async function saveFolder() {
    if (!dialog || pending.current) return;
    pending.current = true; setBusy(true); setError('');
    try {
      if (dialog.action === 'create') {
        if (createId.current?.name !== name.trim()) createId.current = { name: name.trim(), id: crypto.randomUUID() };
        await request('/materials/folders', { method: 'POST', expectedUser: owner, body: JSON.stringify({ name: name.trim(), request_id: createId.current.id }) });
      } else await request(`/materials/folders/${dialog.folder!.id}`, { method: dialog.action === 'delete' ? 'DELETE' : 'PATCH', expectedUser: owner, ...(dialog.action === 'rename' ? { body: JSON.stringify({ name: name.trim() }) } : {}) });
      if (!alive.current) return;
      setDialog(null); createId.current = null; await refresh();
    } catch (value) { if (alive.current) setError(folderError(value)); }
    finally { pending.current = false; if (alive.current) setBusy(false); }
  }
  function upload(folder?: MaterialFolder) { if (pending.current) return; uploadFolder.current = folder?.id || defaultFolder?.id || undefined; input.current?.click(); }
  async function uploadFiles(files: File[]) {
    if (pending.current || !files.length) return;
    const targetFolder = uploadFolder.current;
    pending.current = true; setBusy(true); setError('');
    try {
      for (const file of files) {
        if (!alive.current) return;
        const hash = await fileHash(file);
        if (!alive.current) return;
        const key = `${targetFolder || ''}:${file.name}:${hash}`;
        if (!uploadIds.current.has(key)) uploadIds.current.set(key, crypto.randomUUID());
        const body = new FormData(); body.append('file', file); body.append('request_id', uploadIds.current.get(key)!);
        if (targetFolder) body.append('folder_id', targetFolder);
        await request('/materials/files', { method: 'POST', expectedUser: owner, body });
      }
    } catch (value) { if (alive.current) setError(materialError(value)); }
    finally { pending.current = false; if (alive.current) { setBusy(false); await refresh(); } }
  }
  async function created(record: Material) {
    if (!alive.current) return;
    setCreating(false);
    await refresh();
    if (alive.current) setParams({ created: record.id, ...(folderId ? { folder: folderId } : {}) }, { replace: true });
  }
  const context = new URLSearchParams();
  for (const key of ['application', 'item']) if (params.get(key)) context.set(key, params.get(key)!);
  return <div className="materials-page materials-home">
    <div className="page-head"><h1>我的材料<span className="sub">制作材料，整理文件。</span></h1><button className="button button--secondary" disabled={busy} onClick={() => upload()}>上传材料</button></div>
    <input ref={input} type="file" multiple hidden aria-label="上传材料文件" onChange={event => { const files = Array.from(event.target.files || []); event.target.value = ''; void uploadFiles(files); }} />
    <div className="material-home-entries"><Link aria-disabled={generating} onClick={event => { if (generating) event.preventDefault(); }} className="button button--secondary" to={`/materials/templates${context.size ? '?' + context : ''}`}>模板库</Link><button className="button button--primary" aria-expanded={creating} disabled={generating} onClick={() => setCreating(value => !value)}>开始制作</button></div>
    {creating && <div className="material-create-panel"><label className="material-destination">保存到<select aria-label="保存到" value={folderId || ''} disabled={generating} onChange={e => setDestination(e.target.value)}>{folders.data?.folders.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}</select></label>{folders.isPending ? <p role="status">正在读取文件夹…</p> : <MaterialsHub onBusy={setGenerating} folderId={folderId || undefined} onOpened={record => void created(record)} />}</div>}
    {error && !dialog && <p role="alert">{error}</p>}{busy && !dialog && <p role="status">正在上传…</p>}
    <section className="material-folders" aria-label="材料文件夹"><div className="page-section-head"><h2>文件夹</h2><button className="text-button" disabled={busy} onClick={() => manage('create')}>新建文件夹</button></div>
      {folders.isPending && <p role="status">正在读取文件夹…</p>}{folders.isError && <p role="alert">{materialError(folders.error)}<button className="text-button" onClick={() => void folders.refetch()}>重试</button></p>}
      {folders.data?.folders.slice().sort((a, b) => a.system_key === 'documents' ? -1 : b.system_key === 'documents' ? 1 : a.sort_order - b.sort_order).map(folder => <FolderSection key={folder.id} folder={folder} owner={owner} legacy={folders.data.legacy} highlight={highlight} upload={upload} manage={manage} preview={setPreview} />)}
    </section>
    <Dialog open={!!dialog} onClose={() => { if (!busy) setDialog(null); }} title={dialog?.action === 'delete' ? '删除文件夹' : dialog?.action === 'rename' ? '重命名文件夹' : '新建文件夹'}>
      {error && <p role="alert">{error}</p>}
      {dialog && <form onSubmit={event => { event.preventDefault(); void saveFolder(); }}>{dialog.action === 'delete' ? <p>删除「{dialog.folder?.name}」后，里面的文件和材料都会移到「做好的材料」，内容不会被删除。</p> : <label>文件夹名称<input autoFocus required maxLength={40} value={name} disabled={busy} onChange={event => setName(event.target.value)} /></label>}<div className="form-actions"><button className="button button--secondary" type="button" disabled={busy} onClick={() => setDialog(null)}>取消</button><button className="button button--primary" disabled={busy || dialog.action !== 'delete' && !name.trim()}>{dialog.action === 'delete' ? '确认删除' : '保存'}</button></div></form>}
    </Dialog>
    {preview && <FilePreview key={preview.id} item={preview} owner={owner} close={() => setPreview(null)} />}
  </div>;
}
