import { useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { Folder, FileText } from 'lucide-react';
import { useQuery } from '@tanstack/react-query';
import { useAuth } from '../accounts/AuthProvider';
import type { MaterialSummary, MaterialPackage } from '../materials/api';
import { request } from '../../shared/http';
import { EvidenceLibrary, FileThumbnail, portfolioError } from './EvidenceLibrary';
import { filesKey, folders, getFiles } from './portfolio';
import type { FileRecord } from './portfolio';
import './profile.css';
import './files.css';

const materialTypes: Record<MaterialSummary['kind'] | 'submission_package', string> = {
  submission_package: '提交文件包', resume: '简历', presentation: 'PPT', application_form: '申请表', statement: '个人陈述', introduction: '自我介绍',
  research_plan: '研究计划', outreach: '套磁邮件', recommender_brief: '推荐人提纲', custom: '文字材料',
};
const date = (value: string) => new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });
const allFolders = { materials: '做好的材料', ...folders };
type FolderKey = keyof typeof allFolders;
const materialType = (record: MaterialSummary) => record.kind === 'presentation' && !record.template ? '介绍与答辩提纲' : materialTypes[record.kind];

export default function FilesPage() {
  const { user } = useAuth(), owner = user!.id;
  const [params] = useSearchParams(), requested = params.get('folder');
  const folder: FolderKey | null = requested && Object.hasOwn(allFolders, requested) ? requested as FolderKey : null;
  const files = useQuery({ queryKey: filesKey(owner), queryFn: ({ signal }) => getFiles(signal, owner) });
  const documents = useQuery({ queryKey: ['materials', owner, 'file-documents'], queryFn: ({ signal }) => request<MaterialSummary[]>('/materials/documents', { signal, expectedUser: owner }) });
  const packages = useQuery({ queryKey: ['materials', owner, 'file-packages'], queryFn: ({ signal }) => request<MaterialPackage[]>('/materials/packages', { signal, expectedUser: owner }) });
  const [error, setError] = useState('');
  async function downloadPackage(record: MaterialPackage) {
    setError('');
    try {
      const blob = await request<Blob>(`/materials/packages/${record.id}/download`, { expectedUser: owner, responseType: 'blob' });
      const url = URL.createObjectURL(blob), anchor = document.createElement('a');
      anchor.href = url; anchor.download = `${record.title}.zip`; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch (problem) { setError(portfolioError(problem)); }
  }
  const sortedFiles = [...files.data ?? []].sort((a, b) => b.created_at.localeCompare(a.created_at));
  const sortedDocuments = [...documents.data ?? []].sort((a, b) => b.updated_at.localeCompare(a.updated_at));
  return <div className="pb files-page" aria-label="拖拽上传文件">
    <EvidenceLibrary owner={owner} files={files.data ?? []} revision={() => 0} onConfirmed={() => {}} folder={folder && folder !== 'materials' ? folder : null} renderHeader={controls => <>
      {folder && <Link className="back-link" to="/files">← 文件夹</Link>}
      <div className="page-head"><div><h1>{folder ? allFolders[folder] : '文件夹'}<span className="sub">管理上传的文件和做好的材料。</span></h1></div>
        <div className="page-actions files-upload-actions">{controls}<Link className="button button--secondary" to="/materials">制作新材料</Link></div>
      </div>
      {!folder && <div className="files-folders" aria-label="文件夹总览">{Object.entries(allFolders).map(([key, title]) => {
        const isMaterials = key === 'materials';
        const content = isMaterials ? sortedDocuments : sortedFiles.filter(file => file.category === key);
        const count = content.length + (isMaterials ? packages.data?.length ?? 0 : 0);
        const unknown = isMaterials ? documents.isPending || packages.isPending || documents.isError || packages.isError : files.isPending || files.isError;
        return <Link key={key} className="files-folder" to={`?folder=${key}`} aria-label={title}>
          <div className="files-folder-title"><Folder size={32} strokeWidth={1.4} aria-hidden="true" /><h2>{title}</h2><span className="files-folder-count" aria-label={`${title}数量`}>{unknown ? '—' : count}</span></div>
          <div className="files-folder-preview">{content.slice(0, 3).map(record => isMaterials
            ? <div className="files-preview-item" key={record.id}><FileText size={18} aria-hidden="true" /><span>{(record as MaterialSummary).title}</span></div>
            : <div className="files-preview-item" key={record.id}>{(record as FileRecord).media_type.startsWith('image/') ? <FileThumbnail file={record as FileRecord} owner={owner} /> : <FileText size={18} aria-hidden="true" />}<span>{(record as FileRecord).filename}</span></div>)}
            {isMaterials && content.length < 3 && (packages.data ?? []).slice(0, 3 - content.length).map(record => <div className="files-preview-item" key={record.id}><FileText size={18} aria-hidden="true" /><span>{record.title}</span></div>)}
            {!unknown && !count && <span className="muted">空</span>}
          </div>
        </Link>;
      })}</div>}
    </>} />
    {(files.isPending || documents.isPending || packages.isPending) && <p role="status">正在读取文件…</p>}
    {files.isError && <p role="alert" className="pb-error">文件暂时读不出来。<button className="text-button" onClick={() => void files.refetch()}>重新读取</button></p>}
    {documents.isError && <p role="alert" className="pb-error">材料暂时读不出来。<button className="text-button" onClick={() => void documents.refetch()}>重新读取</button></p>}
    {packages.isError && <p role="alert" className="pb-error">材料包暂时读不出来。<button className="text-button" onClick={() => void packages.refetch()}>重新读取</button></p>}
    {folder === 'materials' && <>
      <section aria-label="做好的材料">
        {sortedDocuments.length ? <ul className="files-material-grid">{sortedDocuments.map(record => <li key={record.id}><Link to={`/materials?document=${record.id}`}><FileText size={24} aria-hidden="true" /><strong>{record.title}</strong><span>{materialType(record)}</span><time dateTime={record.updated_at}>{date(record.updated_at)}</time></Link></li>)}</ul> : !documents.isPending && !documents.isError && <p className="muted">还没有做好的材料。</p>}
      </section>
      <section className="page-section" aria-label="以前的材料包"><div className="page-section-head"><h2>以前的材料包</h2></div>
        {packages.data?.length ? <ul className="row-list files-packages">{packages.data.map(record => <li key={record.id}><span>{record.title}</span><span>提交文件包</span><time dateTime={record.created_at}>{date(record.created_at)}</time><button className="text-button" onClick={() => void downloadPackage(record)}>下载</button></li>)}</ul> : !packages.isPending && !packages.isError && <p className="muted">还没有材料包。</p>}
      </section>
    </>}
    {error && <p role="alert" className="pb-error">{error}</p>}
  </div>;
}
