import { useEffect, useId, useRef, type ReactNode } from 'react';

/** Show the browser's existing constraint message beside the invalid field.
 * Native validation, focus and submit behavior are left to the browser.
 */
export function FormFeedback({ children }: { children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const prefix = useId();
  useEffect(() => {
    const element = root.current;
    if (!element) return;
    let next = 0;
    const fields = new Map<HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement, HTMLParagraphElement>();
    const clear = (field: HTMLInputElement | HTMLTextAreaElement | HTMLSelectElement) => {
      const message = fields.get(field);
      if (!message) return;
      const remaining = (field.getAttribute('aria-describedby') || '').split(' ').filter(id => id !== message.id).join(' ');
      if (remaining) field.setAttribute('aria-describedby', remaining);
      else field.removeAttribute('aria-describedby');
      field.removeAttribute('aria-invalid');
      message.remove(); fields.delete(field);
    };
    const show = (event: Event) => {
      const field = event.target;
      if (!(field instanceof HTMLInputElement || field instanceof HTMLTextAreaElement || field instanceof HTMLSelectElement)) return;
      if (field.validity.valid) { clear(field); return; }
      let message = fields.get(field);
      if (!message) {
        message = document.createElement('p');
        message.id = `${prefix}-field-${next++}`;
        message.className = 'field-validation-error';
        message.setAttribute('role', 'alert');
        (field.closest('label') || field).insertAdjacentElement('afterend', message);
        fields.set(field, message);
        field.setAttribute('aria-describedby', [field.getAttribute('aria-describedby'), message.id].filter(Boolean).join(' '));
      }
      field.setAttribute('aria-invalid', 'true');
      message.textContent = field.validationMessage;
    };
    const edit = (event: Event) => {
      if (fields.has(event.target as HTMLInputElement)) show(event);
    };
    element.addEventListener('invalid', show, true);
    element.addEventListener('input', edit, true);
    element.addEventListener('change', edit, true);
    return () => {
      element.removeEventListener('invalid', show, true);
      element.removeEventListener('input', edit, true);
      element.removeEventListener('change', edit, true);
      [...fields.keys()].forEach(clear);
    };
  }, [prefix]);
  return <div ref={root} className="form-feedback">{children}</div>;
}
