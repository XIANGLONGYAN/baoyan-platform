import { useEffect, useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, useSearchParams } from 'react-router';
import { useAuth } from '../accounts/AuthProvider';
import { request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';
import { download, materialError } from './api';
import type { components } from './api.generated';
import { PageHead } from '../../shared/PageHead';
import { Skeleton } from '../../shared/Skeleton';
import './templateLibrary.css';

export type FileTemplate = components['schemas']['TemplateMeta'];
import { resumeNames, pptNames } from './templateRegistry';

export function useTemplateLibrary() {
  const { user } = useAuth();
  const query = useQuery({ queryKey: ['materials', user?.id, 'template-library'], queryFn: ({ signal }) => request<FileTemplate[]>('/materials/template-library', { signal, expectedUser: user!.id }), staleTime: Infinity });
  for (const item of query.data || []) {
    if (item.kind === 'resume_docx') resumeNames[item.id] = item.name;
    if (item.kind === 'ppt') pptNames[item.id] = item.name;
  }
  return query;
}

export function TemplateImage({ id, name = 'thumbnail.png', label }: { id: string; name?: string; label: string }) {
  const { user } = useAuth();
  const image = useQuery({ queryKey: ['materials', user?.id, 'library-image', id, name], queryFn: ({ signal }) => request<Blob>(`/materials/template-library/${id}/images/${name}`, { responseType: 'blob', signal, expectedUser: user!.id }), staleTime: Infinity });
  const [url, setUrl] = useState('');
  useEffect(() => {
    if (!image.data) { setUrl(''); return; }
    const next = URL.createObjectURL(image.data); setUrl(next);
    return () => URL.revokeObjectURL(next);
  }, [image.data]);
  return url ? <img src={url} alt={label} /> : <span role="status">{image.isError ? '预览暂不可用' : '加载中…'}</span>;
}

/** Fetch and decode every page before enabling pagination; cached blobs stay owner scoped. */
function TemplatePages({ template }: { template: FileTemplate }) {
  const { user } = useAuth();
  const cache = useQueryClient();
  const [urls, setUrls] = useState<string[]>([]);
  const [page, setPage] = useState(0);
  const [error, setError] = useState(false);
  useEffect(() => {
    let active = true;
    const allocated: string[] = [];
    setUrls([]); setPage(0); setError(false);
    void Promise.all(Array.from({ length: template.pages }, async (_, index) => {
      const name = `preview-${index + 1}.png`;
      const blob = await cache.fetchQuery({ queryKey: ['materials', user!.id, 'library-image', template.id, name], queryFn: ({ signal }) => request<Blob>(`/materials/template-library/${template.id}/images/${name}`, { responseType: 'blob', signal, expectedUser: user!.id }), staleTime: Infinity });
      if (!active) return '';
      const url = URL.createObjectURL(blob); allocated.push(url);
      const image = new Image(); image.src = url; await image.decode();
      return url;
    })).then(next => { if (active) setUrls(next); }).catch(() => { if (active) setError(true); });
    return () => { active = false; allocated.forEach(url => URL.revokeObjectURL(url)); };
  }, [template.id, template.pages, cache, user?.id]);
  return <>
    <div className="template-library-large" data-kind={template.kind}>{urls.length ? <img src={urls[page]} alt={`${template.name}，第 ${page + 1} 页`} /> : <span role="status">{error ? '预览暂不可用，请关闭后重试。' : '正在准备预览…'}</span>}</div>
    <div className="template-library-pages"><button className="text-button" disabled={!urls.length || page === 0} onClick={() => setPage(p => p - 1)}>上一页</button><span>第 {page + 1} / {template.pages} 页</span><button className="text-button" disabled={!urls.length || page + 1 >= template.pages} onClick={() => setPage(p => p + 1)}>下一页</button></div>
  </>;
}

export function TemplateStrip({ kind, href }: { kind: 'resume_docx' | 'ppt'; href: string }) {
  const library = useTemplateLibrary();
  return <div className="template-strip-files">{library.data?.filter(t => t.kind === kind).slice(0, 3).map(item => <Link key={item.id} to={href} aria-label={`查看${item.name}模板`}><TemplateImage id={item.id} label={item.name + '示例'} /></Link>)}</div>;
}

export function MaterialTemplates() {
  const library = useTemplateLibrary();
  const [params] = useSearchParams();
  const [kind, setKind] = useState<FileTemplate['kind']>(params.get('tab') === 'ppt' ? 'ppt' : 'resume_docx');
  const [selected, setSelected] = useState<FileTemplate | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const items = (library.data || []).filter(t => t.kind === kind);
  const usePath = (item: FileTemplate) => {
    const next = new URLSearchParams(params); next.delete('tab'); next.set('view', 'new'); next.set('kind', item.kind === 'ppt' ? 'presentation' : 'resume'); next.set('template', item.id);
    return '/materials?' + next;
  };
  const downloadFile = async () => {
    if (!selected || busy) return;
    setBusy(true); setError('');
    const extension = selected.kind === 'resume_docx' ? 'docx' : selected.kind === 'ppt' ? 'pptx' : 'zip';
    try { await download(`template-library/${selected.id}/download`, selected.name + '.' + extension); }
    catch (value) { setError(materialError(value)); }
    finally { setBusy(false); }
  };
  return <div className="materials-page material-template-library">
    <Link className="back-link" to="/materials">← 我的材料</Link>
    <PageHead title="模板库" description="选择模板，下载或开始制作。" />
    <div className="segmented" role="group" aria-label="模板类型">{([['resume_docx', '简历（Word）'], ['resume_latex', '简历（LaTeX）'], ['ppt', 'PPT']] as const).map(([key, label]) => <button key={key} type="button" aria-pressed={kind === key} onClick={() => { setKind(key); }}>{label}</button>)}</div>

    {library.isPending && <div role="status">正在读取模板…<Skeleton height="var(--space-16)" /></div>}
    {library.isError && <p role="alert">{materialError(library.error)}</p>}
    {library.isSuccess && !items.length && <p>暂无模板。</p>}
    <div className="template-library-grid">{items.map(item => <button type="button" className="template-library-card" aria-label={item.name} key={item.id} onClick={() => { setSelected(item); setError(''); }}><span className="template-library-thumb" data-kind={item.kind}><TemplateImage id={item.id} label={item.name + '示例'} /></span><span>{item.name}</span></button>)}</div>
    <Dialog open={!!selected} title={selected?.name || '模板预览'} onClose={() => setSelected(null)} className="template-library-dialog">{selected && <>
      <div className="template-preview-canvas"><TemplatePages key={selected.id} template={selected} /></div><div className="template-preview-tools"><p>{selected.name}</p>
      {error && <p role="alert">{error}</p>}
      <div className="form-actions"><button className={`button ${selected.kind === 'resume_latex' ? 'button--primary' : 'button--secondary'}`} disabled={busy} onClick={() => void downloadFile()}>下载</button>{selected.kind !== 'resume_latex' && <Link className="button button--primary" to={usePath(selected)}>用这个模板做</Link>}</div></div>
    </>}</Dialog>
  </div>;
}
