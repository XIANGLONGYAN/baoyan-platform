import { Plus, Check } from 'lucide-react';
import { Link } from 'react-router';
import type { Job } from './api';
import type { Intent } from '../mentor-intents/api';

export type Selection = { match_index: number | null; use_my_reason: boolean; use_research: boolean; note_ids: number[]; project_ids: number[] };

export function ResearchEvidence({ job, selection, onChange, disabled, revision }: {
  job: Job; revision?: number; selection: Selection; onChange: (selection: Selection) => void; disabled: boolean;
}) {
  const saved = job.intent_snapshot;
  const notes = (saved?.notes || []).map((note, index) => ({ note, index })).filter(({ note }) => note.kind === 'project');
  const reports = saved?.matches ?? [];
  const selected = selection.match_index === null ? undefined : reports[selection.match_index];
  if (saved?.identity_changed) return <p role="status">导师身份已变更，原有的匹配记录与自存资料已隔离。</p>;
  if (!reports.length && !saved?.my_reason && !saved?.research && !notes.length && !job.projects?.length) return null;
  function checkbox(kind: 'project_ids' | 'note_ids', index: number) {
    const ids = selection[kind];
    return <input type="checkbox" checked={ids.includes(index)} disabled={disabled || (!ids.includes(index) && ids.length >= 5)}
      onChange={e => onChange({ ...selection, [kind]: e.target.checked ? [...ids, index] : ids.filter(i => i !== index) })} />;
  }
  return <fieldset className="outreach-research">
    <legend>邮件研究依据</legend>
    {!!reports.length && <label>匹配报告
      <select value={selection.match_index ?? ''} disabled={disabled} onChange={event =>
        onChange({ ...selection, match_index: event.target.value === '' ? null : Number(event.target.value) })}>
        <option value="">不引用报告分析</option>
        {reports.map((r, i) => <option key={i} value={i}>{i + 1} · {r.match_question || '按画像匹配'}{r.profile_revision && ' · 画像 v' + r.profile_revision}</option>)}
      </select>
    </label>}
    {selected && <div>
      {selected.profile_revision && selected.profile_revision !== revision
        ? <p>画像与报告版本不同，仅引用导师原文。</p>
        : <p>{selected.target.fit_reason}</p>}
      {selected.target.research_evidence.map((q, i) => {
        const source = job.sources.find(s => s.id === q.source_id);
        return <details key={i}><summary>研究原文 {i+1}</summary><p>{q.quote}</p>
          {source && <a href={source.url} target="_blank" rel="noreferrer">核对来源</a>}</details>;
      })}
    </div>}
    {saved?.my_reason && <label className="outreach-check">
      <input type="checkbox" checked={selection.use_my_reason} disabled={disabled}
        onChange={e => onChange({ ...selection, use_my_reason: e.target.checked })} />
      <span>我的匹配判断<br />{saved.my_reason}</span>
    </label>}
    {saved?.research && <label className="outreach-check">
      <input type="checkbox" checked={selection.use_research} disabled={disabled}
        onChange={e => onChange({ ...selection, use_research: e.target.checked })} />
      <span>我的研究方向记录<br />{saved.research}</span>
    </label>}
    {notes.map(({ note, index }) => <label key={index} className="outreach-check">
      {checkbox('note_ids', index)}
      <span>我的项目记录 · {note.period || '时间待核实'}<br />{note.text}<br /><small>{note.source}</small></span>
    </label>)}
    {job.projects?.map((project, index) => {
      const source = job.sources.find(item => item.id === project.evidence.source_id);
      return <div key={index}>
        <label className="outreach-check">{checkbox('project_ids', index)}
          <span>已核对项目归属 · {project.title}<br /><small>{project.period || '起止期待核实'}</small></span>
        </label>
        {project.fit_note && <p>{project.fit_note}</p>}
        <details><summary>项目原文</summary><p>{project.evidence.quote}</p>
          {source && <a target="_blank" rel="noreferrer" href={source.url}>查看公开来源</a>}
        </details>
      </div>;
    })}
  </fieldset>;
}

export function identityChanged(item: Intent) {
  const saved = item.preferences.personal_info;
  return (['name', 'school', 'department'] as const).some(key => {
    const edited = saved?.[key];
    return !!edited && edited.trim() !== item.target[key].trim();
  });
}

function identityKey(item: Intent) {
  const saved = item.preferences.personal_info;
  return (['name', 'school', 'department'] as const).map(key => (saved?.[key] || item.target[key] || '').trim()).join('\u0000');
}

function noteKey(note: { kind?: string; text?: string; source?: string; period?: string }) {
  return JSON.stringify([note.kind || '', note.text || '', note.source || '', note.period || '']);
}

/** A note belongs to the identity it was first recorded under, even after a rename round trip. */
export function ownedNotes(versions: Intent[]) {
  const owners = new Map<string, string>();
  for (const version of [...versions].sort((a, b) => a.revision - b.revision)) {
    const identity = identityKey(version);
    for (const note of version.preferences.personal_info?.research_notes ?? []) {
      if (!owners.has(noteKey(note))) owners.set(noteKey(note), identity);
    }
  }
  return owners;
}

export function SavedLinks({ item, urls, setUrls, versions }: { item: Intent; urls: string; setUrls: (text: string) => void; versions?: Intent[] }) {
  const saved = item.preferences.personal_info;
  if (identityChanged(item)) return <section className="outreach-research">
    <div><Link to={`/mentor-intents?id=${item.id}`}>意向导师 v{item.revision}</Link> · {saved?.name || item.target.name}</div>
    <p role="status">导师身份已修改，原有的匹配依据和自存资料已隔离，请重新核对后再填写链接。</p>
  </section>;
  const current = identityKey(item);
  const owners = ownedNotes(versions?.length ? versions : [item]);
  const links = saved?.research_notes?.filter(n => n.kind !== 'training' && /^https?:\/\/[^\s]+$/i.test(n.source)
    && (owners.get(noteKey(n)) ?? current) === current) ?? [];
  const selected = urls.split(/\s+/).filter(Boolean);
  return <section className="outreach-research">
    <div><Link to={`/mentor-intents?id=${item.id}`}>意向导师 v{item.revision}</Link> · {saved?.name || item.target.name}</div>
    {item.origin === 'discovery' && <details><summary>收藏时的匹配依据</summary><p>{item.target.fit_reason}</p></details>}
    {links.map((note, i) => {
      const active = selected.includes(note.source);
      const Icon = active ? Check : Plus;
      return <div key={i}>
        <p>{note.text}</p>
        <button className="text-link" type="button" aria-pressed={active} disabled={!active && selected.length >= 3}
          onClick={() => setUrls((active ? selected.filter(url => url !== note.source) : [...selected, note.source]).join('\n'))}>
          <Icon size={15} aria-hidden="true" /> {active ? '已选' : '核对'}{note.kind === 'paper' ? '论文' : '项目'}链接
        </button>
      </div>;
    })}
  </section>;
}
