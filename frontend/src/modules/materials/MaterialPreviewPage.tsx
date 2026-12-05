import { PageHead } from '../../shared/PageHead';
import { ErrorState } from '../../shared/ErrorState';
import { Loading } from '../../shared/Loading';
import { useEffect, useRef, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useParams } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import { request } from '../../shared/http';
import type { Material } from './api';
import { materialError, kinds } from './api';
import type { Plan } from './hubApi';
import { draftOf } from './useMaterialSave';
import { MaterialPreview } from './MaterialPreview';
import { downloadMaterial, materialFormats } from './materialExport';
import './materials.css';
import './resume/resume.css';
import './ppt/ppt.css';
import './forms/forms.css';
import './hub.css';

export default function MaterialPreviewPage() {
  const { user } = useAuth();
  const { materialId } = useParams();
  return <PreviewPage key={`${user!.id}:${materialId}`} owner={user!.id} id={materialId!} />;
}
function PreviewPage({ owner, id }: { owner: string; id: string }) {
  const current = useQuery({ queryKey: ['materials', owner, 'document', id], queryFn: ({ signal }) => request<Material>(`/materials/documents/${id}`, { expectedUser: owner, signal }) });
  const record = current.data;
  const plan = useQuery({ queryKey: ['materials', owner, 'submission-plan', record?.submission_plan_id], queryFn: ({ signal }) => request<Plan>(`/materials/submission/plans/${record!.submission_plan_id}`, { expectedUser: owner, signal }), enabled: !!record?.submission_plan_id });
  const [page, setPage] = useState(1), [busy, setBusy] = useState(false), [error, setError] = useState('');
  const alive = useRef(true);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const back = <Link className="back-link" to="/materials">← 做好的材料</Link>;
  if (current.isPending || (record?.submission_plan_id && plan.isPending)) return <div className="materials-page material-preview-page">{back}<Loading active label="正在读取材料…" /></div>;
  if (current.isError || !record || (record.submission_plan_id && plan.isError)) return <div className="materials-page material-preview-page">{back}<Loading active={false} label="正在读取材料…" /><ErrorState title={materialError(current.error || plan.error)} description="" action={<button className="button button--secondary" onClick={() => { void current.refetch(); if (record?.submission_plan_id) void plan.refetch(); }}>重新读取</button>} /></div>;
  const draft = draftOf(record, plan.data || null);
  const exportFile = async (format: string) => {
    if (busy) return;
    setBusy(true); setError('');
    try { await downloadMaterial(record, draft.plan, format, owner, () => alive.current); }
    catch (value) { if (alive.current) setError(materialError(value)); }
    finally { if (alive.current) setBusy(false); }
  };
  return <div className="materials-page material-preview-page">
    {back}<Loading active={false} label="正在读取材料…" /><PageHead title={record.title} /><div className="material-reading-layout layout-grid"><aside className="material-reading-tools"><p className="material-preview-meta"><span>{kinds[record.kind]}</span><time dateTime={record.updated_at}>{new Date(record.updated_at).toLocaleString('zh-CN', { dateStyle: 'medium', timeStyle: 'short' })}</time></p>
      <div className="page-actions">{materialFormats(draft).map(([format, label]) => <button className="button button--secondary" type="button" key={format} disabled={busy} onClick={() => void exportFile(format)}>{label}</button>)}<Link className="button button--primary" to={`/materials?document=${id}`}>去修改</Link></div>
    </aside>
    {error && <p role="alert" className="material-error">{error}</p>}
    <section className="material-preview-side" aria-label="材料预览"><div className="material-preview-content"><MaterialPreview draft={draft} page={page} setPage={setPage} owner={owner} /></div></section></div>
  </div>;
}
