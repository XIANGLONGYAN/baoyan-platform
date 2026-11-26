import { useState, type ReactNode } from 'react';
import { ArrowDown, ArrowUp, Pencil, Plus, Trash2, X } from 'lucide-react';
import {
  basicsLine, dates, emptyEntry, emptySection, entryCount, entryLine, limits, move, oneLine, rowKinds, sectionKinds, sectionTitle, sectionTitles,
  type Basics, type Content, type Entry, type Section, type SectionKind,
} from './model';

type Field = 'title' | 'subtitle' | 'meta' | 'start' | 'end';
type Labels = Partial<Record<Field | 'bullets' | 'pairs', string>>;
const fieldLimits: Record<Field, number> = { title: 200, subtitle: 200, meta: 300, start: 20, end: 20 };
const block: Labels = { title: '名称', subtitle: '机构与角色', start: '开始', end: '结束', meta: '说明', bullets: '要点', pairs: '附加信息' };
// Research and projects are title, role, dates and bullets; their other fields appear only when they hold text.
const experience: Labels = { title: '名称', subtitle: '机构与角色', start: '开始', end: '结束', bullets: '要点' };
const labels: Record<SectionKind, Labels> = {
  education: { title: '学校', subtitle: '院系与专业', start: '开始', end: '结束', meta: '成绩与排名', pairs: '课程等', bullets: '要点' },
  research: experience, projects: experience, custom: block,
  publications: { title: '论文或成果', subtitle: '补充', start: '日期', end: '结束' },
  awards: { title: '奖项', subtitle: '级别', start: '日期', end: '结束' },
  skills: { title: '类别', pairs: '技能', bullets: '要点' },
};
const placeholders: Partial<Record<Field, string>> = { start: '2023.09', end: '至今' };

type Change<T> = (next: T) => void;

function Tools({ index, count, noun, onMove, onRemove }: { index: number; count: number; noun: string; onMove: (step: number) => void; onRemove: () => void }) {
  return <span className="resume-tools">
    <button type="button" className="icon-button" aria-label={`上移${noun}`} title="上移" disabled={index === 0} onClick={() => onMove(-1)}><ArrowUp size={16} aria-hidden="true" /></button>
    <button type="button" className="icon-button" aria-label={`下移${noun}`} title="下移" disabled={index === count - 1} onClick={() => onMove(1)}><ArrowDown size={16} aria-hidden="true" /></button>
    <button type="button" className="icon-button resume-remove" aria-label={`删除${noun}`} title="删除" onClick={onRemove}><Trash2 size={16} aria-hidden="true" /></button>
  </span>;
}

function TextField({ label, value, limit, onChange, placeholder, wide, half }: { label: string; value: string; limit: number; onChange: Change<string>; placeholder?: string; wide?: boolean; half?: boolean }) {
  return <label className={wide ? 'resume-wide' : half ? 'resume-half' : undefined}>{label}<input value={value} maxLength={limit} placeholder={placeholder} onChange={event => onChange(oneLine(event.target.value))} /></label>;
}

function EntryForm({ entry, kind, index, count, total, onChange, onMove, onRemove }: {
  entry: Entry; kind: SectionKind; index: number; count: number; total: number; onChange: Change<Entry>; onMove: (step: number) => void; onRemove: () => void;
}) {
  const names = labels[kind];
  const set = (patch: Partial<Entry>) => onChange({ ...entry, ...patch });
  // Fields a kind does not use stay hidden unless they already hold text.
  const shows = (field: Field | 'bullets' | 'pairs') => !!names[field] || (field === 'bullets' ? entry.bullets.length > 0 : field === 'pairs' ? entry.pairs.length > 0 : !!entry[field]);
  const name = (field: Field | 'bullets' | 'pairs') => names[field] ?? block[field]!;
  const field = (key: Field, wide = false) => shows(key) && <TextField key={key} label={name(key)} value={entry[key]} limit={fieldLimits[key]} placeholder={placeholders[key]} wide={wide} half={key === 'start' || key === 'end'} onChange={value => set({ [key]: value })} />;
  return <fieldset className="resume-entry-form">
    <legend className="sr-only">{`第 ${index + 1} 条`}</legend>
    <div className="resume-entry-form-head"><span>{entryLine(entry) || `第 ${index + 1} 条`}</span><Tools index={index} count={count} noun="条目" onMove={onMove} onRemove={onRemove} /></div>
    <div className="resume-fields">
      {field('title', rowKinds.has(kind) || kind === 'skills')}
      {field('subtitle')}
      {field('start')}
      {field('end')}
      {field('meta', true)}
    </div>
    {shows('pairs') && <div className="resume-list">
      <span className="resume-list-label">{name('pairs')}</span>
      {entry.pairs.map((pair, i) => <div className="resume-pair" key={i}>
        <input aria-label={`${name('pairs')} ${i + 1} 名称`} placeholder="名称" value={pair.label} maxLength={20} onChange={event => set({ pairs: entry.pairs.map((p, j) => j === i ? { ...p, label: oneLine(event.target.value) } : p) })} />
        <input aria-label={`${name('pairs')} ${i + 1} 内容`} placeholder="内容" value={pair.value} maxLength={500} onChange={event => set({ pairs: entry.pairs.map((p, j) => j === i ? { ...p, value: oneLine(event.target.value) } : p) })} />
        <button type="button" className="icon-button" aria-label={`删除${name('pairs')} ${i + 1}`} onClick={() => set({ pairs: entry.pairs.filter((_, j) => j !== i) })}><X size={16} aria-hidden="true" /></button>
      </div>)}
      <button type="button" className="text-button" disabled={entry.pairs.length >= limits.pairs} onClick={() => set({ pairs: [...entry.pairs, { label: '', value: '' }] })}><Plus size={15} aria-hidden="true" />添加{name('pairs')}</button>
    </div>}
    {shows('bullets') && <div className="resume-list">
      <span className="resume-list-label">{name('bullets')}</span>
      {entry.bullets.map((bullet, i) => <div className="resume-bullet" key={i}>
        <textarea aria-label={`要点 ${i + 1}`} rows={2} value={bullet} maxLength={500} onChange={event => set({ bullets: entry.bullets.map((b, j) => j === i ? oneLine(event.target.value) : b) })} />
        <button type="button" className="icon-button" aria-label={`删除要点 ${i + 1}`} onClick={() => set({ bullets: entry.bullets.filter((_, j) => j !== i) })}><X size={16} aria-hidden="true" /></button>
      </div>)}
      <button type="button" className="text-button" disabled={entry.bullets.length >= limits.bullets || total >= limits.text} onClick={() => set({ bullets: [...entry.bullets, ''] })}><Plus size={15} aria-hidden="true" />添加要点</button>
    </div>}
  </fieldset>;
}

function SectionForm({ section, index, count, entries, onChange, onMove, onRemove, onClose }: {
  section: Section; index: number; count: number; entries: number; onChange: Change<Section>; onMove: (step: number) => void; onRemove: () => void; onClose: () => void;
}) {
  const setEntries = (next: Entry[]) => onChange({ ...section, entries: next });
  return <div className="resume-form">
    <div className="resume-form-head">
      <TextField label="分节名称" value={section.title} limit={30} placeholder={sectionTitles[section.kind]} onChange={title => onChange({ ...section, title })} />
      <Tools index={index} count={count} noun="分节" onMove={onMove} onRemove={onRemove} />
    </div>
    {section.entries.map((entry, i) => <EntryForm key={entry.id} entry={entry} kind={section.kind} index={i} count={section.entries.length} total={entries}
      onChange={next => setEntries(section.entries.map(e => e.id === entry.id ? next : e))}
      onMove={step => setEntries(move(section.entries, i, step))}
      onRemove={() => setEntries(section.entries.filter(e => e.id !== entry.id))} />)}
    <div className="resume-form-actions">
      <button type="button" className="button button--secondary" disabled={section.entries.length >= limits.entries || entries >= limits.total} onClick={() => setEntries([...section.entries, emptyEntry()])}><Plus size={16} aria-hidden="true" />添加条目</button>
      <button type="button" className="button button--ghost" onClick={onClose}>完成</button>
    </div>
  </div>;
}

function BasicsForm({ basics, title, onChange, onTitle, onClose }: { basics: Basics; title: string; onChange: Change<Basics>; onTitle: Change<string>; onClose: () => void }) {
  const set = (patch: Partial<Basics>) => onChange({ ...basics, ...patch });
  return <div className="resume-form">
    <div className="resume-fields">
      <label className="resume-wide">简历名称<input value={title} maxLength={200} required onChange={event => onTitle(oneLine(event.target.value))} /></label>
      <TextField label="姓名" value={basics.name} limit={40} onChange={name => set({ name })} />
      <TextField label="电话" value={basics.phone} limit={40} onChange={phone => set({ phone })} />
      <TextField label="邮箱" value={basics.email} limit={120} onChange={email => set({ email })} />
      <TextField label="求学意向" value={basics.intent} limit={120} onChange={intent => set({ intent })} />
    </div>
    <div className="resume-list">
      <span className="resume-list-label">姓名下方</span>
      {basics.extra_lines.map((line, i) => <div className="resume-pair resume-pair--single" key={i}>
        <input aria-label={`姓名下方第 ${i + 1} 行`} value={line} maxLength={120} onChange={event => set({ extra_lines: basics.extra_lines.map((l, j) => j === i ? oneLine(event.target.value) : l) })} />
        <button type="button" className="icon-button" aria-label={`删除姓名下方第 ${i + 1} 行`} onClick={() => set({ extra_lines: basics.extra_lines.filter((_, j) => j !== i) })}><X size={16} aria-hidden="true" /></button>
      </div>)}
      <button type="button" className="text-button" disabled={basics.extra_lines.length >= limits.extra} onClick={() => set({ extra_lines: [...basics.extra_lines, ''] })}><Plus size={15} aria-hidden="true" />添加一行</button>
    </div>
    <div className="resume-form-actions"><button type="button" className="button button--ghost" onClick={onClose}>完成</button></div>
  </div>;
}

function Block({ heading, open, onToggle, children, form, label, disabled }: { heading: string; open: boolean; onToggle: () => void; children: ReactNode; form: ReactNode; label: string; disabled?: boolean }) {
  return <li className="resume-block" data-open={open || undefined}>
    <h3>{heading}</h3>
    <ul className="resume-entries">{children}</ul>
    <button type="button" className="icon-button resume-edit" aria-label={`编辑${label}`} aria-expanded={open} disabled={disabled} onClick={onToggle}><Pencil size={16} aria-hidden="true" /></button>
    {open && <div className="resume-block-form">{form}</div>}
  </li>;
}

/** The content column: one block per section with an always-visible edit action. */
export function ResumeBlocks({ content, title, onChange, onTitle, pending, locked }: {
  content: Content; title: string; onChange: Change<Content>; onTitle: Change<string>; pending: Set<string>; locked?: boolean;
}) {
  const [open, setOpen] = useState<string | null>(null);
  const [adding, setAdding] = useState<SectionKind | ''>('');
  const entries = entryCount(content);
  const setSections = (sections: Section[]) => onChange({ ...content, sections });
  const toggle = (id: string) => setOpen(value => value === id ? null : id);
  const badge = (id: string) => pending.has(id) && <span className="status-badge" data-status="queued">待确认</span>;
  return <>
    <ul className="resume-blocks">
      <Block heading="基本信息" label="基本信息" open={open === 'basics' && !locked} disabled={locked} onToggle={() => toggle('basics')}
        form={<BasicsForm basics={content.basics} title={title} onChange={basics => onChange({ ...content, basics })} onTitle={onTitle} onClose={() => setOpen(null)} />}>
        <li className="resume-entry"><span className="resume-entry-text">{basicsLine(content.basics) || '未填写'}</span>{badge('basics')}</li>
      </Block>
      {content.sections.map((section, index) => <Block key={section.id} heading={sectionTitle(section)} label={sectionTitle(section)} open={open === section.id && !locked} disabled={locked} onToggle={() => toggle(section.id)}
        form={<SectionForm section={section} index={index} count={content.sections.length} entries={entries}
          onChange={next => setSections(content.sections.map(s => s.id === section.id ? next : s))}
          onMove={step => setSections(move(content.sections, index, step))}
          onRemove={() => { if (!section.entries.some(entryLine) || window.confirm(`删除“${sectionTitle(section)}”及其中全部条目？`)) { setSections(content.sections.filter(s => s.id !== section.id)); setOpen(null); } }}
          onClose={() => setOpen(null)} />}>
        {pending.has(section.id) && <li className="resume-entry">{badge(section.id)}</li>}
        {!section.entries.length ? <li className="resume-entry"><span className="resume-entry-text resume-empty">未填写</span></li> : section.entries.map(entry => <li className="resume-entry" key={entry.id}>
          <span className="resume-entry-text">{entryLine(entry) || '未填写'}</span>{badge(entry.id)}{dates(entry) && <span className="resume-entry-date">{dates(entry)}</span>}
        </li>)}
      </Block>)}
    </ul>
    <div className="resume-add">
      <label><span className="sr-only">分节类型</span><select value={adding} disabled={locked || content.sections.length >= limits.sections} onChange={event => setAdding(event.target.value as SectionKind)}>
        <option value="">添加分节…</option>{sectionKinds.map(kind => <option key={kind} value={kind}>{sectionTitles[kind]}</option>)}
      </select></label>
      <button type="button" className="button button--secondary" disabled={!adding || locked || content.sections.length >= limits.sections || entries >= limits.total}
        onClick={() => { const section = emptySection(adding as SectionKind); setSections([...content.sections, section]); setOpen(section.id); setAdding(''); }}><Plus size={16} aria-hidden="true" />添加</button>
    </div>
  </>;
}
