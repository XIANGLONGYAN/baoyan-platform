import { useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { Folder, FileText, Plus, MoreHorizontal } from 'lucide-react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../accounts/AuthProvider';
import type { MaterialSummary } from '../materials/api';
import { request } from '../../shared/http';
import { EvidenceLibrary, FileThumbnail, portfolioError } from './EvidenceLibrary';
import { Dialog } from './ProfileDialog';
import { filesKey, foldersKey, getFolders, getFiles, type FileFolder } from './portfolio';
import './profile.css';
import './files.css';

const materialTypes: Record<MaterialSummary['kind'] | 'submission_package', string> = {
  submission_package: '提交文件包', resume: '简历', presentation: 'PPT', application_form: '申请表', statement: '个人陈述', introduction: '自我介绍',
  research_plan: '研究计划', outreach: '套磁邮件', recommender_brief: '推荐人提纲', custom: '文字材料',
};
const date = (value: string) => new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
const materialType = (record: MaterialSummary) => record.kind === 'presentation' && !record.template ? '介绍与答辩提纲' : materialTypes[record.kind];

// Kept independent so the material-preview work can replace this view without touching folders.
function FinishedMaterials({ documents, pending, failed }: { documents: MaterialSummary[]; pending: boolean; failed: boolean }) {
  return <section aria-label="做好的材料">
    {documents.length ? <ul className="files-material-grid">{documents.map(record => <li key={record.id}><Link to={`/files/materials/${record.id}`}><FileText size={24} aria-hidden="true" /><strong>{record.title}</strong><span>{materialType(record)}</span><time dateTime={record.updated_at}>{date(record.updated_at)}</time></Link></li>)}</ul> : !pending && !failed && <p className="muted">还没有做好的材料。</p>}
  </section>;
}

export default function FilesPage() {
  const { user } = useAuth(), owner = user!.id;
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams(), requested = params.get('folder');
  const files = useQuery({ queryKey: filesKey(owner), queryFn: ({ signal }) => getFiles(signal, owner) });
  const folderList = useQuery({ queryKey: foldersKey(owner), queryFn: ({ signal }) => getFolders(signal, owner) });
  const documents = useQuery({ queryKey: ['materials', owner, 'file-documents'], queryFn: ({ signal }) => request<MaterialSummary[]>('/materials/documents', { signal, expectedUser: owner }) });
  // Preserve existing example-folder links; new links use persistent folder ids.
  const currentFolder = requested ? (folderList.data ?? []).find(item => item.id === requested || item.system_key === requested) : undefined;
  const materials = requested === 'materials';
  const [dialog, setDialog] = useState<{ action: 'create' | 'rename' | 'delete'; folder?: FileFolder } | null>(null);
  const [name, setName] = useState(''), [error, setError] = useState(''), [pending, setPending] = useState(false);
  const createRequest = useRef<{ name: string; id: string } | null>(null);
  const busy = useRef(false);
  function open(action: 'create' | 'rename' | 'delete', folder?: FileFolder) { setName(folder?.name ?? ''); setError(''); setDialog({ action, folder }); }
  async function saveFolder() {
    if (!dialog || busy.current) return;
    busy.current = true; setPending(true); setError('');
    try {
      if (dialog.action === 'create') {
        if (createRequest.current?.name !== name.trim()) createRequest.current = { name: name.trim(), id: crypto.randomUUID() };
        await request('/materials/files/folders', { method: 'POST', expectedUser: owner, body: JSON.stringify({ name, request_id: createRequest.current!.id }) });
      } else if (dialog.action === 'rename') {
        await request(`/materials/files/folders/${dialog.folder!.id}`, { method: 'PATCH', expectedUser: owner, body: JSON.stringify({ name }) });
      } else {
        await request(`/materials/files/folders/${dialog.folder!.id}`, { method: 'DELETE', expectedUser: owner });
        if (currentFolder?.id === dialog.folder!.id) setParams({});
      }
      setDialog(null); createRequest.current = null;
      await Promise.all([filesKey(owner), foldersKey(owner)].map(queryKey => cache.cancelQueries({ queryKey })));
      await Promise.all([filesKey(owner), foldersKey(owner)].map(queryKey => cache.invalidateQueries({ queryKey })));
    } catch (problem) { setError(portfolioError(problem)); }
    finally { busy.current = false; setPending(false); }
  }
  const sortedFiles = [...files.data ?? []].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const sortedDocuments = [...documents.data ?? []].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return <div className="pb files-page" aria-label="拖拽上传文件">
    <EvidenceLibrary owner={owner} files={files.data ?? []} revision={() => 0} onConfirmed={() => {}} folder={currentFolder?.id ?? null} renderHeader={controls => <>
      {(currentFolder || materials) && <Link className="back-link" to="/files">← 文件夹</Link>}
      <div className="page-head"><div><h1>{materials ? '做好的材料' : currentFolder?.name ?? '文件夹'}<span className="sub">管理上传的文件和做好的材料。</span></h1></div>
        <div className="page-actions files-upload-actions">{controls}<Link className="button button--secondary" to="/materials">制作新材料</Link></div>
      </div>
      {currentFolder && <div className="files-folder-actions"><button className="text-button" onClick={() => open('rename', currentFolder)}>重命名文件夹</button><button className="text-button" onClick={() => open('delete', currentFolder)}>删除文件夹</button></div>}
      {!currentFolder && !materials && <div className="files-folders" aria-label="文件夹总览">
        <Link className="files-folder" to="?folder=materials" aria-label="做好的材料">
          <div className="files-folder-title"><Folder size={32} strokeWidth={1.4} aria-hidden="true" /><h2>做好的材料</h2><span className="files-folder-count" aria-label="做好的材料数量">{documents.isPending || documents.isError ? '—' : sortedDocuments.length}</span></div>
          <div className="files-folder-preview">{sortedDocuments.slice(0, 3).map(record => <div className="files-preview-item" key={record.id}><FileText size={18} aria-hidden="true" /><span>{record.title}</span></div>)}{!documents.isPending && !documents.isError && !sortedDocuments.length && <span className="muted">空</span>}</div>
        </Link>
        {(folderList.data ?? []).map(folder => <div key={folder.id} className="files-folder-shell">
          <Link className="files-folder" to={`?folder=${folder.system_key ?? folder.id}`} aria-label={folder.name}>
            <div className="files-folder-title"><Folder size={32} strokeWidth={1.4} aria-hidden="true" /><h2>{folder.name}</h2><span className="files-folder-count" aria-label={`${folder.name}数量`}>{files.isPending || files.isError ? '—' : folder.file_count}</span></div>
            <div className="files-folder-preview">{sortedFiles.filter(file => file.folder_id === folder.id).slice(0, 2).map(file => <div className="files-preview-item" key={file.id}>{file.media_type.startsWith('image/') ? <FileThumbnail file={file} owner={owner} /> : <FileText size={18} aria-hidden="true" />}<span>{file.filename}</span></div>)}{!files.isPending && !files.isError && !folder.file_count && <span className="muted">空</span>}</div>
          </Link>
          <details className="files-tile-menu"><summary aria-label={`${folder.name}文件夹操作`}><MoreHorizontal size={18} aria-hidden="true" /></summary>
            <div className="files-tile-menu-list"><button type="button" aria-label={`重命名${folder.name}文件夹`} onClick={event => { (event.currentTarget.closest('details') as HTMLDetailsElement).open = false; open('rename', folder); }}>重命名</button><button type="button" className="files-tile-danger" aria-label={`删除${folder.name}文件夹`} onClick={event => { (event.currentTarget.closest('details') as HTMLDetailsElement).open = false; open('delete', folder); }}>删除</button></div>
          </details>
        </div>)}
        <button className="files-folder files-new-folder" onClick={() => open('create')}><Plus size={28} aria-hidden="true" /><span>新建文件夹</span></button>
      </div>}
    </>} />
    {(files.isPending || documents.isPending || folderList.isPending) && <p role="status">正在读取文件…</p>}
    {files.isError && <p role="alert" className="pb-error">文件暂时读不出来。<button className="text-button" onClick={() => void files.refetch()}>重新读取</button></p>}
    {folderList.isError && <p role="alert" className="pb-error">文件夹暂时读不出来。<button className="text-button" onClick={() => void folderList.refetch()}>重新读取</button></p>}
    {documents.isError && <p role="alert" className="pb-error">材料暂时读不出来。<button className="text-button" onClick={() => void documents.refetch()}>重新读取</button></p>}
    {materials && <FinishedMaterials documents={sortedDocuments} pending={documents.isPending} failed={documents.isError} />}
    <Dialog open={!!dialog} onClose={() => { if (!pending) setDialog(null); }} title={dialog?.action === 'delete' ? '删除文件夹' : dialog?.action === 'rename' ? '重命名文件夹' : '新建文件夹'} className="pb">
      {error && <p role="alert" className="pb-error">{error}</p>}
      {dialog && <form onSubmit={event => { event.preventDefault(); void saveFolder(); }}>
        {dialog.action === 'delete' ? <p>删除「{dialog.folder!.name}」？{dialog.folder!.file_count ? '里面的文件会移到「其他」，不会被删除。' : '这个文件夹是空的。'}</p> : <label className="files-folder-name">文件夹名称<input autoFocus required minLength={1} maxLength={40} value={name} onChange={event => setName(event.target.value)} /></label>}
        <div className="files-dialog-actions"><button className="button button--secondary" type="button" disabled={pending} onClick={() => setDialog(null)}>取消</button><button className="button button--primary" disabled={pending || (dialog.action !== 'delete' && !name.trim())}>{pending ? '处理中…' : dialog.action === 'delete' ? '确认删除' : '保存'}</button></div>
      </form>}
    </Dialog>
  </div>;
}
