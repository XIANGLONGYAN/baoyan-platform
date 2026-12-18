import { BookOpen, FolderPlus, MessageSquarePlus, Trash2 } from 'lucide-react';
import type { Intent } from './api';
import type { components } from './api.generated';

type Note = components['schemas']['ResearchNote'];
const labels = { paper: '近期论文', project: '科研项目', training: '培养评价' };

export function ResearchNotesEditor({ notes, onChange, disabled = false }: { notes: Note[]; onChange: (notes: Note[]) => void; disabled?: boolean }) {
  const change = (index: number, value: Partial<Note>) =>
    onChange(notes.map((note, i) => i === index ? { ...note, ...value } : note));
  return <section className="intent-research">
    <h4>研究与评价记录</h4>
    {notes.map((note, index) => <fieldset key={index}>
      <legend>{labels[note.kind]}</legend>
      <label>{note.kind === 'training' ? '评价原文' : '题名与研究要点'}
        <textarea required rows={3} maxLength={2000} disabled={disabled} value={note.text} onChange={e => change(index, { text: e.target.value })} />
      </label>
      <div className="intent-form-grid">
        <label>来源或链接<input required maxLength={2000} disabled={disabled} value={note.source} onChange={e => change(index, { source: e.target.value })} /></label>
        <label>{note.kind === 'project' ? '项目起止期' : '日期或年份'}<input maxLength={100} disabled={disabled} value={note.period || ''} onChange={e => change(index, { period: e.target.value })} /></label>
      </div>
      <button type="button" className="text-link" disabled={disabled} onClick={() => onChange(notes.filter((_, i) => i !== index))}>
        <Trash2 size={15} aria-hidden="true" /> 移除{labels[note.kind]}
      </button>
    </fieldset>)}
    <div className="intent-actions">
      {([['paper', BookOpen], ['project', FolderPlus], ['training', MessageSquarePlus]] as const).map(([kind, Icon]) =>
        <button type="button" className="button button--secondary" key={kind} disabled={disabled || notes.length >= 30}
          onClick={() => onChange([...notes, { id: '', kind, text: '', source: '', period: '' }])}>
          <Icon size={16} aria-hidden="true" /> 添加{labels[kind]}
        </button>)}
    </div>
  </section>;
}

export function SavedResearch({ item }: { item: Intent }) {
  const info = item.preferences.personal_info;
  const cited = item.profile_facts?.filter(f => item.target.profile_fact_ids.includes(f.id)) ?? [];
  return <>
    {item.origin === 'discovery' && <section className="intent-research">
      <h3>收藏时的匹配依据</h3>
      {item.match_question && <p className="intent-muted">{item.match_question}</p>}
      <p className="intent-prose">{item.target.fit_reason}</p>
      {item.target.preparation && <p>{item.target.preparation}</p>}
      {!!item.target.unknowns?.length && <details><summary>待核条件</summary>
        <ul>{item.target.unknowns.map((text, i) => <li key={i}>{text}</li>)}</ul>
      </details>}
      {!!cited.length && <details><summary>匹配引用的画像事实</summary>
        <ul>{cited.map(f => <li key={f.id}>{f.source} · {f.text}</li>)}</ul>
      </details>}
    </section>}
    {item.matches?.slice(1).map(report => <details key={report.discovery_id + report.candidate_index}>
      <summary>{report.match_question || '画像匹配'}{report.profile_revision && ' · 画像 v' + report.profile_revision}</summary>
      <p>{report.target.fit_reason}</p>
      <p>{report.target.preparation}</p>
      {report.target.research_evidence.map((q, index) => {
        const source = item.sources?.find(s => s.id === q.source_id);
        return <p key={index}>{q.quote} {source && <a href={source.url} rel="noreferrer" target="_blank">查看原文</a>}</p>;
      })}
      {report.profile_facts?.map(f => <p key={f.id}>{f.source} · {f.text}</p>)}
    </details>)}
    {info?.match_explanation && info.match_explanation !== item.target.fit_reason &&
      <section className="intent-research"><h3>我的匹配判断</h3><p className="intent-prose">{info.match_explanation}</p></section>}
    {!!info?.research_notes?.length && <section className="intent-research">
      <h3>我的记录</h3>
      {info.research_notes.map((note, i) => <div key={i}>
        <strong>{labels[note.kind]}{note.period && ' · ' + note.period}</strong>
        <p className="intent-prose">{note.text}</p>
        {/^https?:\/\/[^\s]+$/i.test(note.source) ? <a href={note.source} target="_blank" rel="noreferrer">查看来源</a> : <small>{note.source}</small>}
      </div>)}
    </section>}
  </>;
}
