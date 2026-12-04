import { useEffect, useId, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';

/** Keep close requests controlled so rejecting a dirty-form dismissal also keeps the dialog open. */
export function Dialog({ open, onClose, title, children, className = '' }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; className?: string;
}) {
  const ref = useRef<HTMLDialogElement>(null), titleId = useId();
  useEffect(() => {
    const dialog = ref.current!;
    if (!open) { if (dialog.open) dialog.close(); return; }
    const previous = document.body.style.overflow;
    dialog.showModal(); document.body.style.overflow = 'hidden';
    return () => { if (dialog.open) dialog.close(); document.body.style.overflow = previous; };
  }, [open]);
  return <dialog ref={ref} className={`dialog ${className}`} aria-labelledby={titleId}
    // A nested dialog must not dismiss its containing file preview through React event bubbling.
    onClose={event => event.stopPropagation()}
    onCancel={event => { event.stopPropagation(); event.preventDefault(); onClose(); }}
    onClick={event => { if (event.target === event.currentTarget) onClose(); }}>
    <div className="dialog-content"><div className="dialog-heading"><h2 id={titleId}>{title}</h2>
      <button className="icon-button" type="button" aria-label="关闭" onClick={onClose}><X size={20} aria-hidden="true" /></button>
    </div>{children}</div>
  </dialog>;
}
