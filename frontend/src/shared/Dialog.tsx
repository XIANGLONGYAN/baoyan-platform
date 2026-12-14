import { useEffect, useId, useRef, type ReactNode } from 'react';
import { X } from 'lucide-react';

export function Dialog({ open, onClose, title, children, className = '', dismissible = true }: {
  open: boolean; onClose: () => void; title: string; children: ReactNode; className?: string; dismissible?: boolean;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const closeRef = useRef(onClose);
  closeRef.current = onClose;
  useEffect(() => {
    const dialog = ref.current!;
    if (!open) { if (dialog.open) dialog.close(); return; }
    const previous = document.body.style.overflow;
    dialog.showModal();
    document.body.style.overflow = 'hidden';
    return () => {
      if (dialog.open) dialog.close();
      document.body.style.overflow = previous;
    };
  }, [open]);
  return <dialog ref={ref} className={`dialog ${className}`} aria-labelledby={titleId}
    onClose={() => closeRef.current()}
    onCancel={event => { if (!dismissible) event.preventDefault(); }}
    onClick={event => { if (dismissible && event.target === event.currentTarget) ref.current?.close(); }}>
    <div className="dialog-content">
      <div className="dialog-heading"><h2 id={titleId}>{title}</h2>
        <button className="icon-button" type="button" aria-label="关闭" disabled={!dismissible} onClick={() => ref.current?.close()}><X size={20} aria-hidden="true" /></button>
      </div>
      {children}
    </div>
  </dialog>;
}
