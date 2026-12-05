import { Skeleton } from '../../shared/Skeleton';
import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import Markdown from 'react-markdown';
import type { Draft } from './useMaterialSave';
import { usePreview } from './resume/usePreview';
import { normalize } from './resume/model';
import * as ppt from './ppt/api';
import { usePptPreview } from './ppt/PptEditor';
import { FormPreview } from './forms/FormWorkspace';

export function MaterialPreview({ draft, page, setPage, owner }: { draft: Draft; page: number; setPage: (page: number) => void; owner: string }) {
  if (draft.content) return <ResumePreview draft={draft} page={page} setPage={setPage} />;
  if (draft.ppt_content) return <PptPreview draft={draft} page={page} setPage={setPage} owner={owner} />;
  if (draft.form) return <FormPreview content={draft.form} values={Object.fromEntries(draft.form.fields.map(f => [f.id, f.value]))} photoId={draft.form.photo_file_id || null} owner={owner} />;
  if (draft.plan) return <div className="material-package-preview"><h2>文件清单</h2><ol>{draft.plan.entries.map((e, i) => <li key={i}>{e.name}</li>)}</ol>{!draft.plan.entries.length && <p>暂无可用材料。</p>}<h2>缺少的材料</h2>{draft.plan.missing?.length ? <ul>{draft.plan.missing.map((m, i) => <li key={i}>{m}</li>)}</ul> : <p>没有缺失材料。</p>}</div>;
  return <TextPreview draft={draft} page={page} setPage={setPage} />;
}
function Pages({ page, count, setPage }: { page: number; count: number; setPage: (page: number) => void }) {
  return <div className="material-preview-pages"><button type="button" className="text-button" disabled={page <= 1} onClick={() => setPage(page - 1)}>上一页</button><span>第 {page} / {count} 页</span><button type="button" className="text-button" disabled={page >= count} onClick={() => setPage(page + 1)}>下一页</button></div>;
}
function ResumePreview({ draft, page, setPage }: { draft: Draft; page: number; setPage: (page: number) => void }) {
  const preview = usePreview(normalize(draft.content), draft.template || 'classic', page, 1240);
  useEffect(() => { if (preview.result && preview.result.page !== page) setPage(preview.result.page); }, [preview.result]);
  return <>{draft.template && !['classic', 'modern'].includes(draft.template) && <p>近似效果，以下载的文件为准</p>}<Pages page={page} count={preview.result?.page_count || 1} setPage={setPage} />{preview.error && <p role="alert">{preview.error}</p>}{!!preview.result?.missing_glyphs.length && <p role="alert">这些字符无法导出：{preview.result.missing_glyphs.join(' ')}</p>}<div className="material-a4-image" aria-busy={preview.pending}>{preview.result ? <img src={preview.result.image} alt={`简历预览，第 ${preview.result.page} 页`} /> : <div role="status">正在生成预览…<Skeleton height="var(--space-16)" /></div>}</div></>;
}
function PptPreview({ draft, page, setPage, owner }: { draft: Draft; page: number; setPage: (page: number) => void; owner: string }) {
  const content = ppt.normalize(draft.ppt_content as ppt.Content);
  const preview = usePptPreview(content, draft.template || 'ppt-classic', page, owner);
  return <>{draft.template && !['ppt-classic', 'ppt-modern'].includes(draft.template) && <p>近似效果，以下载的文件为准</p>}<Pages page={page} count={content.slides.length} setPage={setPage} /><div className="material-slide-paper" aria-busy={preview.pending}>{preview.result ? <img src={preview.result.image} alt={`第 ${preview.result.page} 页预览`} /> : <div role="status">正在生成预览…<Skeleton height="var(--space-16)" /></div>}</div>{preview.error && <p role="alert">{preview.error}</p>}</>;
}

/** CSS columns paginate the same Markdown blocks at the current A4 size, including after resizing. */
function TextPreview({ draft, page, setPage }: { draft: Draft; page: number; setPage: (page: number) => void }) {
  const flow = useRef<HTMLDivElement>(null);
  const [layout, setLayout] = useState({ count: 1, step: 0 });
  useLayoutEffect(() => {
    const node = flow.current!;
    const measure = () => {
      const gap = parseFloat(getComputedStyle(node).columnGap);
      const step = node.clientWidth + gap;
      const count = Math.max(1, Math.round((node.scrollWidth + gap) / step));
      setLayout(previous => previous.count === count && previous.step === step ? previous : { count, step });
    };
    const observer = new ResizeObserver(measure); observer.observe(node); measure();
    return () => observer.disconnect();
  }, [draft.body, draft.title]);
  useEffect(() => { if (page > layout.count) setPage(layout.count); }, [page, layout.count, setPage]);
  return <><Pages page={page} count={layout.count} setPage={setPage} /><div className="material-a4-paper" aria-label="A4 预览">
    <div className="material-text-window"><div ref={flow} className="material-text-flow" style={{ transform: `translateX(-${(page - 1) * layout.step}px)` }}>
      <h2>{draft.title}</h2><Markdown components={{ img: () => null, a: ({ children, href }) => <a href={href} target="_blank" rel="noreferrer">{children}</a> }}>{draft.body}</Markdown>
    </div></div>
  </div></>;
}
