import { useEffect, useRef, useState, type ReactNode } from 'react';
import { useAuth } from '../modules/accounts/AuthProvider';
import './search-history.css';

import { recentSearches } from './recentSearches';

export function SearchHistory({ field, value, select, live = false, children }: { field: string; value: string; select: (value: string) => void; live?: boolean; children: ReactNode }) {
  const { user } = useAuth();
  const key = user ? `baoyan.mentor-search.${user.id}.${field}` : '';
  const container = useRef<HTMLSpanElement>(null);
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<string[]>([]);
  function read() {
    try { return recentSearches(JSON.parse(localStorage.getItem(key) || '[]')); } catch { return []; }
  }
  function remember(text: string) {
    if (!key || !text.trim()) return;
    const next = recentSearches(read(), text);
    setItems(next);
    try { localStorage.setItem(key, JSON.stringify(next)); } catch { /* Storage is optional. */ }
  }
  useEffect(() => { setOpen(false); setItems([]); }, [key]);
  useEffect(() => {
    const form = container.current?.closest('form');
    const submit = () => { remember(value); setOpen(false); };
    form?.addEventListener('submit', submit);
    return () => form?.removeEventListener('submit', submit);
  });
  return <span ref={container} className="mentor-search-history" onFocusCapture={() => { setItems(read()); setOpen(true); }} onClick={event => { if (event.target instanceof HTMLInputElement || event.target instanceof HTMLTextAreaElement) { setItems(read()); setOpen(true); } }} onBlurCapture={event => {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) { setOpen(false); if (live) remember(value); }
  }} onKeyDown={event => { if (event.key === 'Escape') { setOpen(false); event.stopPropagation(); } }}>
    {children}
    {open && items.length > 0 && <span className="mentor-search-history__menu" role="group" aria-label="最近搜索记录"><span className="mentor-search-history__title">最近搜索（最多10条）</span>{items.map(item => <button key={item} type="button" onMouseDown={event => event.preventDefault()} onClick={event => { event.preventDefault(); select(item); remember(item); setOpen(false); }}>{item}</button>)}</span>}
  </span>;
}
