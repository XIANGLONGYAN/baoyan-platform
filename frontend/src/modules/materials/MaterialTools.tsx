import { useRef, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import * as api from './api';
import { diagnoseText } from './library';
import { formatDate } from '../../shared/format';

// Saved versions are named by when they were saved, never by a number.
const savedLabel = (row: api.MaterialSummary | api.Material, index: number) => `${index === 0 ? '最新 · ' : ''}${formatDate(row.updated_at)} · ${row.title}`;

export const copyPurposes: Record<api.CopyInput['purpose'] & string, string> = {
  target: '定向材料', short: '短版', long: '长版', translation: '翻译版', general: '通用副本',
};

export function TextDiagnosis({ text }: { text: string }) {
  const result = diagnoseText(text);
  return <details className="material-details"><summary>文本检查 · {result.characters.toLocaleString('zh-CN')} 字符</summary>
    <p>{result.characters.toLocaleString('zh-CN')} 个非空白字符 · {result.englishWords.toLocaleString('zh-CN')} 个英文词 · {result.paragraphs} 段</p>
    {result.issues.length ? <ul className="material-diagnosis">{result.issues.map((issue, index) => <li key={index}><strong>第{issue.line}行：{issue.reason}</strong><p>{issue.text}</p></li>)}</ul> : <p>未发现过长句段或占位内容。</p>}
  </details>;
}

export function CopyMaterial({ record, versions, canLeave, onCopied }: {
  record: api.Material; versions: api.MaterialSummary[]; canLeave: () => boolean; onCopied: (record: api.Material) => void;
}) {
  const [revision, setRevision] = useState(record.revision);
  const [title, setTitle] = useState((record.title.slice(0, 185) + ' · 目标版'));
  const [target, setTarget] = useState('');
  const [purpose, setPurpose] = useState<api.CopyInput['purpose']>('target');
  const pending = useRef<{ fingerprint: string; id: string } | null>(null);
  const copy = useMutation({ mutationFn: () => {
    const body = { source_revision: revision, title, target, purpose };
    const fingerprint = JSON.stringify(body);
    if (pending.current?.fingerprint !== fingerprint) pending.current = { fingerprint, id: crypto.randomUUID() };
    return api.copyMaterial(record.id, { ...body, request_id: pending.current.id });
  }, retry: false, onSuccess: result => { pending.current = null; onCopied(result); } });
  return <div className="material-copy">
    <div className="material-fields">
      <label>副本来源<select value={revision} disabled={copy.isPending} onChange={event => setRevision(Number(event.target.value))}>{(versions.length ? versions : [record]).map((row, index) => <option key={row.revision} value={row.revision}>{savedLabel(row, index)}</option>)}</select></label>
      <label>副本用途<select value={purpose} disabled={copy.isPending} onChange={event => setPurpose(event.target.value as api.CopyInput['purpose'])}>{Object.entries(copyPurposes).map(([id, name]) => <option value={id} key={id}>{name}</option>)}</select></label>
    </div>
    <label>副本标题<input value={title} maxLength={200} disabled={copy.isPending} onChange={event => setTitle(event.target.value)} /></label>
    <label className="material-body-label">副本目标与要求<textarea rows={2} maxLength={2000} value={target} disabled={copy.isPending} onChange={event => setTarget(event.target.value)} placeholder="例如：某院校夏令营、目标导师、字数或语言要求" /></label>
    <div className="material-actions"><button type="button" className="button button--primary" disabled={copy.isPending || !title.trim()} onClick={() => { if (canLeave()) copy.mutate(); }}>{copy.isPending ? '正在另存…' : '另存副本'}</button></div>
    {copy.isError && <p className="material-error" role="alert">{api.materialError(copy.error)}</p>}
  </div>;
}

export function CopyOrigin({ context }: { context: NonNullable<api.Material['copy_context']> }) {
  return <p className="material-notice">{copyPurposes[context.purpose]}，来源：<Link to={`/materials?document=${context.source_document_id}`}>{context.source_title}</Link>。{context.target && <>目标：{context.target}。</>}</p>;
}


export function SavedPdfPreview({ record, versions }: { record: api.Material; versions: api.MaterialSummary[] }) {
  const { user } = useAuth();
  const [active, setActive] = useState(false);
  const [revision, setRevision] = useState(record.revision);
  const [page, setPage] = useState(1);
  const preview = useQuery({ queryKey: ['materials', user?.id, 'pdf-preview', record.id, revision, page],
    queryFn: () => api.pdfPreview(record.id, revision, page), enabled: active, retry: false });
  return <details className="material-details" onToggle={event => setActive(event.currentTarget.open)}><summary>PDF 版式预览</summary>
    <label>预览的版本<select value={revision} onChange={event => { setRevision(Number(event.target.value)); setPage(1); }}>{(versions.length ? versions : [record]).map((row, index) => <option value={row.revision} key={row.revision}>{savedLabel(row, index)}</option>)}</select></label>
    <div className="material-actions"><button type="button" className="button button--secondary" disabled={page <= 1 || preview.isFetching} onClick={() => setPage(value => value - 1)}>上一页</button><span role="status">第{page}页{preview.data ? ` / 共${preview.data.page_count}页` : ''}</span><button type="button" className="button button--secondary" disabled={!preview.data || page >= preview.data.page_count || preview.isFetching} onClick={() => setPage(value => value + 1)}>下一页</button></div>
    {preview.isPending ? <p role="status">正在生成PDF页图…</p> : preview.isError ? <p className="material-error" role="alert">{api.materialError(preview.error)}<button type="button" className="text-button" onClick={() => preview.refetch()}>重新预览</button></p> : preview.data && <img className="material-pdf-page" src={preview.data.image} alt={`${record.title} 的PDF第${page}页`} />}
  </details>;
}
