import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import * as applications from '../applications/api';
import * as api from './api';
import * as hub from './hubApi';
import { MaterialsHub } from './MaterialsHub';
import { SmartNew, SmartEditor } from './SmartWorkspace';
import { NewResume } from './resume/NewResume';
import { ResumeEditor } from './resume/ResumeEditor';
import { isTemplate } from './resume/model';
import { PptWorkspace } from './ppt/PptWorkspace';
import { isTemplate as isPptTemplate } from './ppt/api';
import { serviceForItem } from './library';
import './materials.css';
import './resume/resume.css';
import './hub.css';

export default function MaterialsPage() {
  const { user } = useAuth();
  // Re-mount private local editor state whenever the selected account or route changes.
  const [params] = useSearchParams();
  return <Workspace key={`${user?.id}:${params.get('document') || params.toString()}`} />;
}

function Workspace() {
  const { user } = useAuth();
  const [params, setParams] = useSearchParams();
  const cache = useQueryClient();
  const selected = params.get('document');
  const composing = !selected && params.get('view') === 'new';
  const applicationId = params.get('application');
  const itemId = params.get('item');
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [unlinked, setUnlinked] = useState<api.Material | null>(null);
  const current = useQuery({ queryKey: ['materials', user?.id, 'document', selected], queryFn: () => api.material(selected!), enabled: !!selected });
  const project = useQuery({ queryKey: ['material-application', user?.id, applicationId], queryFn: () => applications.project(applicationId!), enabled: !!applicationId });
  const listHref = '/materials';
  const item = project.data?.data.checklist?.find(i => i.id === itemId);
  const inferred = item ? serviceForItem(item.title) : 'resume';
  const template = params.get('template');
  const kind = isPptTemplate(template) ? 'presentation' : isTemplate(template) ? 'resume' : params.get('kind') || inferred;
  const fail = (value: unknown) => { setError(api.materialError(value)); setNotice(''); };
  const open = (record: api.Material) => {
    cache.setQueryData(['materials', user?.id, 'document', record.id], record);
    void cache.invalidateQueries({ queryKey: ['materials', user?.id] });
    void cache.invalidateQueries({ queryKey: ['applications'] });
    setParams({ document: record.id }, { replace: true });
  };
  const created = async (record: api.Material) => {
    const owner = user!.id;
    try {
      if (applicationId) await hub.link({ request_id: crypto.randomUUID(), application_id: applicationId,
        item_id: itemId, document_id: record.id, revision: record.revision }, owner);
      open(applicationId ? { ...record, application_id: applicationId } : record);
    } catch (value) {
      // The saved material is kept available if the checklist changed while it was created.
      setUnlinked(record); setError(`材料已保存，关联申请失败。${api.materialError(value)}`);
    }
  };
  const banner = <>{notice && <p role="status" className="material-notice">{notice}</p>}{error && <p role="alert" className="material-error">{error}</p>}</>;
  if (selected) {
    if (current.isPending) return <p role="status">正在读取材料…</p>;
    if (current.isError || !current.data) return <div className="materials-page"><Link className="back-link" to={listHref}>← 全部材料</Link><p role="alert">{api.materialError(current.error)}</p><button className="button button--secondary" onClick={() => current.refetch()}>重新读取</button></div>;
    const record = current.data;
    if (record.kind === 'presentation' && record.ppt_content) return <PptWorkspace record={record} listHref={listHref} />;
    // Agent F adds the application_form editor branch here.
    if (record.kind === 'resume' && record.content) return <ResumeEditor record={record} listHref={listHref} banner={banner}
      applicationId={record.application_id || applicationId || null} notify={setNotice} fail={fail} clear={() => { setError(''); setNotice(''); }} onDeleted={() => setParams({})} />;
    return <SmartEditor record={record} listHref={listHref} onConverted={open} />;
  }
  if (!composing) return <MaterialsHub />;
  if (kind === 'presentation') return <PptWorkspace listHref={listHref} />;
  // Agent F adds the application_form creation branch here.
  if (kind === 'application_form') return <div className="materials-page page-narrow"><Link className="back-link" to={listHref}>← 全部材料</Link><div className="page-head"><h1>申请表</h1></div><p role="alert">申请表服务暂不可用。</p></div>;
  if (applicationId && project.isPending) return <p role="status">正在读取申请…</p>;
  if (applicationId && project.isError) return <p role="alert">{applications.message(project.error)}</p>;
  if (kind !== 'resume') return <SmartNew initialKind={kind} applicationId={applicationId} itemId={itemId} project={project.data} onCreated={open} />;
  return <div className="materials-page page-narrow">
    <Link className="back-link" to={listHref}>← 全部材料</Link>
    <div className="page-head"><h1>新建简历<span className="sub">{project.data ? `用于 ${[project.data.data.school,project.data.data.department,project.data.data.program].filter(Boolean).join(' ')}${item ? ` · ${item.title}` : ''}` : '选模板和起点，开始编辑。'}</span></h1></div>
    {banner}
    {unlinked ? <div className="material-actions"><button className="button button--primary" type="button" onClick={() => open(unlinked)}>打开已保存的简历</button><button className="button button--secondary" type="button" onClick={() => void created(unlinked)}>重新关联申请</button></div> : <NewResume initialTemplate={isTemplate(template) ? template : 'classic'} busy={busy} onBusy={setBusy} onError={setError} onCreated={record => { void created(record); }} />}
  </div>;
}
