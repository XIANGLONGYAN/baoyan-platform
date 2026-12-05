import { useCallback, useEffect, useId, useLayoutEffect, useRef, useState, type ReactNode } from 'react';
import { createPortal } from 'react-dom';
import { Link } from 'react-router';
import './menu.css';

export interface MenuItem { id: string; label: string; onSelect?: () => void; to?: string; disabled?: boolean }
export interface MenuProps { label: string; trigger?: ReactNode; items: MenuItem[]; className?: string; align?: 'start' | 'end' }

/** Action menu, not a form select. Portal prevents overflow ancestors clipping the panel. */
export function Menu({ label, trigger = label, items, className = '', align = 'end' }: MenuProps) {
  const id = useId();
  const button = useRef<HTMLButtonElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  const initialIndex = useRef(0);
  const keyboard = useRef(false);
  const [open, setOpen] = useState(false);
  const [position, setPosition] = useState({ left: 0, top: 0, above: false });
  const close = useCallback((restore = true) => {
    setOpen(false);
    if (restore) button.current?.focus({ preventScroll: true });
  }, []);
  const focusItem = useCallback((index: number) => {
    const controls = panel.current?.querySelectorAll<HTMLElement>('[role="menuitem"]:not([aria-disabled="true"])');
    if (controls?.length) controls[(index + controls.length) % controls.length].focus();
    else panel.current?.focus();
  }, []);
  useLayoutEffect(() => {
    if (!open) return;
    const place = () => {
      const rect = button.current!.getBoundingClientRect();
      const box = panel.current!.getBoundingClientRect();
      const above = rect.bottom + box.height + 8 > window.innerHeight && rect.top > window.innerHeight - rect.bottom;
      const left = align === 'end' ? rect.right - box.width : rect.left;
      setPosition({ left: Math.max(8, Math.min(left, window.innerWidth - box.width - 8)),
        top: above ? Math.max(8, rect.top - box.height - 4) : Math.min(rect.bottom + 4, window.innerHeight - box.height - 8), above });
    };
    place(); focusItem(initialIndex.current);
    window.addEventListener('resize', place);
    window.addEventListener('scroll', place, true);
    return () => { window.removeEventListener('resize', place); window.removeEventListener('scroll', place, true); };
  }, [open, align, focusItem]);
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => {
      if (!panel.current?.contains(event.target as Node) && !button.current?.contains(event.target as Node)) close();
    };
    const blur = (event: FocusEvent) => {
      if (!panel.current?.contains(event.target as Node) && !button.current?.contains(event.target as Node)) close(false);
    };
    document.addEventListener('pointerdown', outside); document.addEventListener('focusin', blur);
    return () => { document.removeEventListener('pointerdown', outside); document.removeEventListener('focusin', blur); };
  }, [open, close]);
  return <>
    <button ref={button} className={className || 'button button--secondary'} type="button" aria-label={label}
      aria-haspopup="menu" aria-expanded={open} aria-controls={id}
      onKeyDown={event => {
        if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
          event.preventDefault(); keyboard.current = true; initialIndex.current = event.key === 'ArrowUp' ? -1 : 0; setOpen(true);
        }
      }}
      onClick={event => { keyboard.current = event.detail === 0; initialIndex.current = 0; if (open) close(); else setOpen(true); }}>
      {trigger}
    </button>
    {open && createPortal(<div ref={panel} id={id} className="shared-menu" role="menu" aria-label={label} tabIndex={-1}
      data-keyboard={keyboard.current || undefined}
      style={{ left: position.left, top: position.top, transformOrigin: `${align === 'end' ? 'right' : 'left'} ${position.above ? 'bottom' : 'top'}` }}
      onKeyDown={event => {
        const controls = Array.from(panel.current!.querySelectorAll<HTMLElement>('[role="menuitem"]:not([aria-disabled="true"])'));
        const index = controls.indexOf(document.activeElement as HTMLElement);
        if (event.key === 'Escape') { event.preventDefault(); event.stopPropagation(); close(); }
        else if (event.key === 'Tab') {
          event.preventDefault();
          const outside = Array.from(document.querySelectorAll<HTMLElement>('a[href], button, input, select, textarea, [tabindex="0"]'))
            .filter(element => !panel.current?.contains(element) && !element.matches(':disabled') && element.getClientRects().length > 0);
          const next = outside[outside.indexOf(button.current!) + (event.shiftKey ? -1 : 1)];
          close(false); (next || button.current)?.focus();
        }
        else if (['ArrowDown', 'ArrowUp', 'Home', 'End'].includes(event.key)) {
          event.preventDefault(); focusItem(event.key === 'Home' ? 0 : event.key === 'End' ? -1 : index + (event.key === 'ArrowDown' ? 1 : -1));
        } else if (event.key.length === 1 && !event.ctrlKey && !event.metaKey && !event.altKey) {
          const next = [...controls.slice(index + 1), ...controls.slice(0, index + 1)].find(item => item.textContent?.startsWith(event.key));
          next?.focus();
        }
      }}>
      {items.map(item => item.to && !item.disabled ?
        <Link key={item.id} to={item.to} role="menuitem" tabIndex={-1} onClick={() => { close(); item.onSelect?.(); }}>{item.label}</Link> :
        <button key={item.id} type="button" role="menuitem" tabIndex={-1} disabled={item.disabled} aria-disabled={item.disabled || undefined}
          onClick={() => { close(); item.onSelect?.(); }}>{item.label}</button>)}
    </div>, document.body)}
  </>;
}
