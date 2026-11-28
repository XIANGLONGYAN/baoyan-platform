import { dates, pairText, sectionTitle, type Content } from './model';

/** Read-only listing of every field, for confirming content extracted from a file. */
export function ResumeOutline({ content }: { content: Content }) {
  const { basics } = content;
  const contact = [basics.phone, basics.email, basics.intent && `意向：${basics.intent}`].filter(Boolean).join(' · ');
  return <div className="resume-outline">
    <section>
      <h3>基本信息</h3>
      {basics.name || contact ? <p><strong>{basics.name}</strong>{basics.name && contact ? ' · ' : ''}{contact}</p> : <p className="material-empty">未填写</p>}
      {basics.extra_lines.filter(Boolean).map((line, index) => <p key={index}>{line}</p>)}
    </section>
    {content.sections.map(section => <section key={section.id}>
      <h3>{sectionTitle(section)}</h3>
      {!section.entries.length ? <p className="material-empty">未填写</p> : <ul>{section.entries.map(entry => <li key={entry.id}>
        <div className="resume-outline-head"><span>{[entry.title, entry.subtitle].filter(Boolean).join(' · ')}</span>{dates(entry) && <time>{dates(entry)}</time>}</div>
        {entry.meta && <p>{entry.meta}</p>}
        {entry.pairs.filter(pair => pair.label || pair.value).map((pair, index) => <p key={index}>{pairText(pair)}</p>)}
        {!!entry.bullets.filter(Boolean).length && <ul>{entry.bullets.filter(Boolean).map((bullet, index) => <li key={index}>{bullet}</li>)}</ul>}
      </li>)}</ul>}
    </section>)}
  </div>;
}
