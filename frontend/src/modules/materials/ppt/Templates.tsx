import { useEffect, useState } from 'react';
import { names, preview, type TemplateId } from './api';
import { useTemplateLibrary } from '../templateLibrary';

function Image({ template }: { template: TemplateId }) {
  const [url, setUrl] = useState('');
  const [failed, setFailed] = useState(false);
  useEffect(() => {
    const abort = new AbortController();
    let objectUrl = '';
    preview(template, abort.signal).then(blob => {
      if (abort.signal.aborted) return;
      objectUrl = URL.createObjectURL(blob); setUrl(objectUrl);
    }).catch(() => { if (!abort.signal.aborted) setFailed(true); });
    return () => { abort.abort(); if (objectUrl) URL.revokeObjectURL(objectUrl); };
  }, [template]);
  return url ? <img src={url} alt={`${names[template]}模板预览`} /> : <span>{failed ? '预览暂不可用' : '加载中…'}</span>;
}
export function Templates({ value, onChoose, disabled = false }: { value: TemplateId; onChoose: (id: TemplateId) => void; disabled?: boolean }) {
  const library = useTemplateLibrary();
  const items = [...(library.data || []).filter(t => t.kind === 'ppt').map(t => t.id), ...(['ppt-classic', 'ppt-modern'].includes(value) ? [value] : [])];
  return <div className="ppt-templates" aria-label="PPT 模板">{items.map(id =>
    <button type="button" className="ppt-template" key={id} aria-label={names[id]} aria-pressed={value === id} onClick={() => onChoose(id)} disabled={disabled}>
      <span className="ppt-template-image"><Image template={id} /></span><span>{names[id]}</span>
    </button>)}</div>;
}
