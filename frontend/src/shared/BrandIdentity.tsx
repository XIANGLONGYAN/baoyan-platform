import yanlu from '../assets/brand/yanlu.svg';

/** Shared contents for linked brands and the noninteractive session header. */
export function BrandIdentity({ wordmark = false }: { wordmark?: boolean } = {}) {
  const mark = <img className="yanlu-lockup" src={yanlu} width="110" height="29" alt="研路 AI" />;
  return wordmark ? <span className="yanlu-wordmark">{mark}</span> : mark;
}
