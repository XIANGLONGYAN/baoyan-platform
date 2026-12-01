import { useEffect, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link } from 'react-router';
import { Check } from 'lucide-react';
import { useAuth } from '../../accounts/AuthProvider';
import * as api from './api';
import { templateNames, type TemplateId } from './model';

/** Page 1 of a template's fictional sample, as an object URL revoked when the card unmounts. */
function usePreview(id: TemplateId) {
  const { user } = useAuth();
  const blob = useQuery({ queryKey: ['materials', user?.id, 'template-preview', id], queryFn: ({ signal }) => api.templatePreview(id, signal), staleTime: Infinity, retry: 1 });
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!blob.data) { setUrl(null); return; }
    const value = URL.createObjectURL(blob.data);
    setUrl(value);
    return () => URL.revokeObjectURL(value);
  }, [blob.data]);
  return { url, failed: blob.isError };
}

function Card({ id, name, selected }: { id: TemplateId; name: string; selected?: boolean }) {
  const { url, failed } = usePreview(id);
  return <>
    <span className="resume-template-sheet">{url ? <img src={url} alt={`${name}示例`} /> : <span className="resume-template-wait">{failed ? '预览暂不可用' : ''}</span>}</span>
    <span className="resume-template-name">{selected && <Check size={16} strokeWidth={2.4} aria-hidden="true" />}{name}</span>
  </>;
}

type Props = { value?: TemplateId; onChoose?: (id: TemplateId) => void; link?: (id: TemplateId) => string; disabled?: boolean; className?: string };

/** The two layout styles as large previews. Either picks a template (`onChoose`) or links to a new resume (`link`). */
export function TemplateCards({ value, onChoose, link, disabled, className = '' }: Props) {
  const { user } = useAuth();
  const list = useQuery({ queryKey: ['materials', user?.id, 'templates'], queryFn: api.templates, staleTime: Infinity });
  const items = list.data?.length ? list.data.filter(item => !['classic', 'modern'].includes(item.id) || value === item.id) : value && templateNames[value] ? [{ id: value, name: templateNames[value] }] : [];
  return <div className={`resume-templates ${className}`} role="group" aria-label="模板">
    {items.map(item => link
      ? <Link key={item.id} className="resume-template" to={link(item.id)} aria-label={`用${item.name}新建简历`}><Card id={item.id} name={item.name} /></Link>
      : <button key={item.id} type="button" className="resume-template" aria-pressed={value === item.id} disabled={disabled} onClick={() => onChoose?.(item.id)}>
        <Card id={item.id} name={item.name} selected={value === item.id} />
      </button>)}
  </div>;
}
