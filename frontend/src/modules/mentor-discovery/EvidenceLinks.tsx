import { ExternalLink } from 'lucide-react';

type Evidence = { source_id: string; quote: string };
type Source = { url: string; title?: string | null };

export function EvidenceLinks({ quotes, sources }: {
  quotes: Evidence[];
  sources: ReadonlyMap<string, Source>;
}) {
  if (!quotes.length) return <span>暂无可核对的摘录</span>;
  const groups = new Map<string, Evidence[]>();
  for (const quote of quotes) {
    const key = sources.get(quote.source_id)?.url || quote.source_id;
    if (!groups.has(key)) groups.set(key, []);
    groups.get(key)!.push(quote);
  }
  return <>{Array.from(groups, ([key, excerpts]) => {
    const source = sources.get(excerpts[0].source_id);
    return <div key={key}>
      {excerpts.map(({ quote }, i) => quote.length > 240
        ? <details key={i}><summary>{Array.from(quote).slice(0, 90).join('')}… 展开摘录</summary><p>{quote}</p></details>
        : <p key={i}>{quote}</p>)}
      {source && <p className="discovery-muted">出处 · <a href={source.url} target="_blank" rel="noopener noreferrer">
        {source.title?.trim() || new URL(source.url).hostname} <ExternalLink size={13} aria-hidden="true" />
      </a></p>}
    </div>;
  })}</>;
}
