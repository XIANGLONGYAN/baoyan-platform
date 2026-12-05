import { createContext, useContext, useId, useState, type ReactNode } from 'react';
import { Plus, X } from 'lucide-react';
import { exclusive } from './model';

export const FieldError = createContext<{ id: string; message: string } | null>(null);

export function Text({ label, value, onChange, wide, multiline, type = 'text', ...rest }: {
  label: string; value: string; onChange: (value: string) => void; wide?: boolean; multiline?: boolean; type?: string;
  placeholder?: string; min?: number; max?: number; step?: number | 'any'; inputMode?: 'numeric' | 'decimal' | 'tel' | 'email'; maxLength?: number; required?: boolean;
}) {
  const id = useId();
  const error = useContext(FieldError);
  const invalid = !!error?.message.includes(label);
  return <div className={`pb-field${wide ? ' wide' : ''}`}>
    <label htmlFor={id}>{label}</label>
    {multiline
      ? <textarea aria-invalid={invalid} aria-describedby={invalid ? error?.id : undefined} id={id} rows={3} value={value} maxLength={rest.maxLength ?? 6000} placeholder={rest.placeholder} onChange={event => onChange(event.target.value)} />
      : <input aria-invalid={invalid} aria-describedby={invalid ? error?.id : undefined} id={id} type={type} value={value} maxLength={type === 'text' ? rest.maxLength ?? 300 : undefined} {...rest} onChange={event => onChange(event.target.value)} />}
  </div>;
}

/** Single choice; a stored value outside the known options stays selectable. */
export function Choice({ label, value, options, onChange, wide, labels }: { label: string; value: string; options: string[]; onChange: (value: string) => void; wide?: boolean; labels?: Record<string, string> }) {
  const id = useId();
  const error = useContext(FieldError);
  const invalid = !!error?.message.includes(label);
  const all = value && !options.includes(value) ? [...options, value] : options;
  return <div className={`pb-field${wide ? ' wide' : ''}`}>
    <label htmlFor={id}>{label}</label>
    <select aria-invalid={invalid} aria-describedby={invalid ? error?.id : undefined} id={id} value={value} onChange={event => onChange(event.target.value)}>
      <option value="">未选择</option>
      {all.map(option => <option key={option} value={option}>{labels?.[option] ?? option}</option>)}
    </select>
  </div>;
}

/** Multiple choice as toggle chips; stored values outside the options are kept and shown. */
export function Checks({ label, value, options, onChange }: { label: string; value: string[]; options: string[]; onChange: (value: string[]) => void }) {
  const all = [...options, ...value.filter(item => !options.includes(item))];
  const toggle = (option: string, on: boolean) => {
    if (!on) return onChange(value.filter(item => item !== option));
    onChange(exclusive.includes(option) ? [option] : [...value.filter(item => !exclusive.includes(item)), option]);
  };
  return <fieldset className="pb-field wide pb-checks">
    <legend>{label}</legend>
    <div>{all.map(option => <label key={option} className="pb-check">
      <input type="checkbox" checked={value.includes(option)} onChange={event => toggle(option, event.target.checked)} /><span>{option}</span>
    </label>)}</div>
  </fieldset>;
}

/** Free list (topics, regions): chips with remove buttons and one input; Enter, 添加 or leaving the input adds. */
export function Tags({ label, value, onChange, placeholder }: { label: string; value: string[]; onChange: (value: string[]) => void; placeholder?: string }) {
  const [text, setText] = useState('');
  const id = useId();
  const add = () => {
    const parts = text.split(/[、,，;；\n]/).map(part => part.trim().slice(0, 300)).filter(Boolean);
    if (parts.length) onChange([...new Set([...value, ...parts])].slice(0, 40));
    setText('');
  };
  return <div className="pb-field wide pb-tags">
    <label htmlFor={id}>{label}</label>
    {value.length > 0 && <ul className="chips">{value.map(item => <li key={item} className="chip chip--removable">{item}
      <button type="button" aria-label={`删除${item}`} onClick={() => onChange(value.filter(other => other !== item))}><X size={14} aria-hidden="true" /></button></li>)}</ul>}
    <div className="pb-tag-add">
      <input id={id} value={text} maxLength={300} placeholder={placeholder} onChange={event => setText(event.target.value)} onBlur={add}
        onKeyDown={event => { if (event.key === 'Enter') { event.preventDefault(); add(); } }} />
      <button className="text-button" type="button" onClick={add}><Plus size={16} aria-hidden="true" />添加</button>
    </div>
  </div>;
}

/** Repeating rows (exams, experiences): each row gets a remove button; one add button below. */
export function Repeat<T>({ label, items, render, onChange, create, addLabel }: {
  label: string; items: T[]; render: (item: T, update: (item: T) => void, index: number) => ReactNode; onChange: (items: T[]) => void; create: () => T; addLabel: string;
}) {
  return <fieldset className="pb-field wide pb-repeat">
    <legend>{label}</legend>
    {items.map((item, index) => <div className="pb-repeat-row" key={index}>
      <div className="pb-repeat-fields">{render(item, next => onChange(items.map((old, i) => i === index ? next : old)), index)}</div>
      <button className="icon-button" type="button" aria-label={`删除第 ${index + 1} 项`} onClick={() => onChange(items.filter((_, i) => i !== index))}><X size={18} aria-hidden="true" /></button>
    </div>)}
    <button className="text-button add-row" type="button" onClick={() => onChange([...items, create()])}><Plus size={16} aria-hidden="true" />{addLabel}</button>
  </fieldset>;
}

export function Lines({ children }: { children: ReactNode }) { return <dl className="pb-lines">{children}</dl>; }
export function Line({ label, children, show = true }: { label: string; children: ReactNode; show?: boolean }) {
  return show ? <div><dt>{label}</dt><dd>{children}</dd></div> : null;
}
export function Chips({ items, primary, want }: { items: string[]; primary?: string; want?: string[] }) {
  return <ul className="chips">{items.map(item => <li key={item} className={`chip${item === primary ? ' chip--main' : ''}${want?.includes(item) ? ' chip--want' : ''}`}>{item}</li>)}</ul>;
}
