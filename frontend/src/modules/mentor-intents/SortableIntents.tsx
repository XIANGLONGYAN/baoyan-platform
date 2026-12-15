import { GripVertical } from 'lucide-react';
import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from './api';

export default function SortableIntents({ items, selected, params, ids, toggle }: {
  items: api.Intent[]; selected: string; params: URLSearchParams; ids: string[]; toggle: (id: string) => void;
}) {
  const cache = useQueryClient();
  const [rows, setRows] = useState(items);
  const [target, setTarget] = useState('');
  const drag = useRef<{ id: string; target: string; startY: number; moved: boolean } | null>(null);
  const [notice, setNotice] = useState('');
  useEffect(() => { setRows(items); }, [items]);
  const save = useMutation({ mutationFn: (request: {ids: string[]; revisions: Record<string, number>; request_id: string}) => api.reorder(request.ids, request.revisions, request.request_id),
    retry: 1, onSuccess: async result => {
      setNotice('顺序已保存');
      for (const item of result) cache.setQueryData(['mentor-intent', item.id], item);
      await cache.invalidateQueries({ queryKey: ['mentor-intents'] });
    }, onError: () => { setRows(items); void cache.invalidateQueries({ queryKey: ['mentor-intents'] }); } });
  function move(id: string, destination: string) {
    if (id === destination || save.isPending) return;
    const next = [...rows];
    const from = next.findIndex(i => i.id === id), to = next.findIndex(i => i.id === destination);
    if (from < 0 || to < 0) return;
    next.splice(to, 0, next.splice(from, 1)[0]);
    setRows(next); setNotice(''); save.mutate({ids: next.map(i => i.id), revisions: Object.fromEntries(items.map(i => [i.id, i.revision])), request_id: crypto.randomUUID()});
  }
  if (params.get('state') === 'archived') return <ul>{items.map(item => <li key={item.id}>
    <Link className="intent-name" to={`?state=archived&id=${item.id}`}>{item.preferences.personal_info?.name || item.target.name} · {item.target.school}</Link>
  </li>)}</ul>;
  return <><p className="intent-muted">拖动左侧手柄调整顺序；也可聚焦手柄后按上下方向键。</p>
    {save.isPending && <p role="status">正在保存顺序…</p>}{notice && <p role="status">{notice}</p>}
    {save.isError && <p role="alert">顺序未保存，名单可能已在其他页面更新。已重新读取，请重试。</p>}
    <ul>{rows.map((item, index) => <li key={item.id} data-intent-id={item.id} className={`${selected === item.id ? 'is-selected' : ''} ${target === item.id ? 'intent-drop-target' : ''}`}>
      <span className="intent-order-number" aria-label={`第${index + 1}位`}>{index + 1}</span>
      <button className="intent-drag-handle" type="button" aria-label={`拖动排序${item.preferences.personal_info?.name || item.target.name}`} disabled={save.isPending}
        onPointerDown={e => { if (e.button !== 0 || save.isPending) return; e.currentTarget.setPointerCapture(e.pointerId); drag.current = { id: item.id, target: item.id, startY: e.clientY, moved: false }; }}
        onPointerMove={e => {
          if (!drag.current) return;
          if (Math.abs(e.clientY - drag.current.startY) > 5) drag.current.moved = true;
          const element = document.elementFromPoint(e.clientX, e.clientY)?.closest<HTMLElement>('[data-intent-id]');
          if (element?.dataset.intentId) { drag.current.target = element.dataset.intentId; setTarget(element.dataset.intentId); }
          if (e.clientY < 100) window.scrollBy(0, -18);
          else if (e.clientY > window.innerHeight - 80) window.scrollBy(0, 18);
        }}
        onPointerUp={() => { const current = drag.current; drag.current = null; setTarget(''); if (current?.moved) move(current.id, current.target); }}
        onPointerCancel={() => { drag.current = null; setTarget(''); }}
        onKeyDown={e => { if (!['ArrowUp', 'ArrowDown'].includes(e.key)) return; e.preventDefault(); const next = rows[index + (e.key === 'ArrowUp' ? -1 : 1)]; if (next) move(item.id, next.id); }}><GripVertical size={16} aria-hidden="true" /></button>
      <label className="intent-checkbox"><input type="checkbox" aria-label={`比较${item.target.name}（${item.target.school}）`} checked={ids.includes(item.id)} disabled={!ids.includes(item.id) && ids.length >= 4} onChange={() => toggle(item.id)} /></label>
      <div><Link className="intent-name" to={`?${new URLSearchParams({ ...Object.fromEntries(params), id: item.id })}`}>{item.preferences.personal_info?.name || item.target.name}</Link>
        <p>{item.preferences.personal_info?.school || item.target.school} · {item.preferences.personal_info?.department || item.target.department}</p>
        {item.preferences.personal_info?.mentor_role && <span className="intent-role">{item.preferences.personal_info.mentor_role}</span>}
        <p className="intent-tags">{item.preferences.tags?.join(' · ')}</p></div></li>)}</ul></>;
}
