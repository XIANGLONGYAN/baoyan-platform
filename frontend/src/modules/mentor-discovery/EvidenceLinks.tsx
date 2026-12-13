type Evidence = { source_id: string; quote: string };
type Source = { url: string };

export function EvidenceLinks({ quotes, sources, label }: {
  quotes: Evidence[];
  sources: ReadonlyMap<string, Source>;
  label: string;
}) {
  if (!quotes.length) return <span>暂无已核实原文</span>;
  return <>{quotes.map((quote, index) => {
    const source = sources.get(quote.source_id);
    return <p key={`${quote.source_id}-${index}`}>
      {quote.quote}{source && <> · <a href={source.url} target="_blank" rel="noopener noreferrer">{label}</a></>}
    </p>;
  })}</>;
}
