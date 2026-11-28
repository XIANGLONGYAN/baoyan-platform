import { useState } from 'react';
import { Link } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useAuth } from '../accounts/AuthProvider';
import { profileStatusQuery } from '../profile-intake/api';
import type { MaterialSummary, MaterialPackage } from '../materials/api';
import { request } from '../../shared/http';
import { EvidenceLibrary, portfolioError } from './EvidenceLibrary';
import { filesKey, getFiles } from './portfolio';
import type { ProfileRecord, ProfileStatus } from './model';
import './profile.css';

const materialTypes: Record<MaterialSummary['kind'] | 'submission_package', string> = {
  submission_package: '提交文件包', resume: '简历', presentation: 'PPT', application_form: '申请表', statement: '个人陈述', introduction: '自我介绍',
  research_plan: '研究计划', outreach: '套磁邮件', recommender_brief: '推荐人提纲', custom: '文字材料',
};
const date = (value: string) => new Date(value).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' });

export default function FilesPage() {
  const { user } = useAuth(), owner = user!.id, cache = useQueryClient();
  const status = useQuery(profileStatusQuery);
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
  function accept(record: ProfileRecord) {
    cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => ({ draft: null, revisions: [], questionnaire_started: true, ...old, latest: record }));
    void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
  }
  return <div className="pb files-page">
    <div className="page-head"><div><h1>文件夹<span className="sub">管理上传的文件和做好的材料。</span></h1></div></div>
    <section className="page-section" aria-label="做好的材料">
      <div className="page-section-head"><h2>做好的材料</h2><Link className="text-link" to="/materials">去制作</Link></div>
      {documents.isPending ? <p role="status">正在读取材料…</p> : documents.isError ? <p role="alert" className="pb-error">材料暂时读不出来。<button className="text-button" onClick={() => void documents.refetch()}>重新读取</button></p> : documents.data.length ? <ul className="row-list files-documents">{documents.data.map(record => <li key={record.id}><Link to={`/materials?document=${record.id}`}><strong>{record.title}</strong><span>{record.kind === 'presentation' && !record.template ? '介绍与答辩提纲' : materialTypes[record.kind]}</span><time dateTime={record.updated_at}>{date(record.updated_at)}</time></Link></li>)}</ul> : <p className="muted">还没有做好的材料。</p>}
    </section>
    {files.isPending ? <p role="status">正在读取文件…</p> : files.isError ? <p role="alert" className="pb-error">文件暂时读不出来。<button className="text-button" onClick={() => void files.refetch()}>重新读取</button></p> : <EvidenceLibrary owner={owner} files={files.data} revision={() => status.data?.latest?.profile_revision ?? 0} onConfirmed={accept} />}
    <section className="page-section" aria-label="以前的材料包"><div className="page-section-head"><h2>以前的材料包</h2></div>
      {packages.isPending ? <p role="status">正在读取材料包…</p> : packages.isError ? <p role="alert" className="pb-error">材料包暂时读不出来。<button className="text-button" onClick={() => void packages.refetch()}>重新读取</button></p> : packages.data.length ? <ul className="row-list files-packages">{packages.data.map(record => <li key={record.id}><span>{record.title}</span><span>提交文件包</span><time dateTime={record.created_at}>{date(record.created_at)}</time><button className="text-button" onClick={() => void downloadPackage(record)}>下载</button></li>)}</ul> : <p className="muted">还没有材料包。</p>}
    </section>
    {error && <p role="alert" className="pb-error">{error}</p>}
  </div>;
}
