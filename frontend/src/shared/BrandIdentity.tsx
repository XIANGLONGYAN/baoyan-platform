import { BrandMark } from './BrandMark';

/** Shared contents for linked brands and the noninteractive session header. */
export function BrandIdentity() {
  return <><span className="brand-mark"><BrandMark /></span>
    <span className="brand-name"><span className="brand-wordmark">研路</span><span className="brand-ai">AI</span></span></>;
}
