import { Route } from 'lucide-react';

export interface BrandMarkProps { size?: number; className?: string }
/** Temporary mark; batch two replaces only this component's internals. */
export function BrandMark({ size = 24, className }: BrandMarkProps) {
  return <Route size={size} className={className} aria-hidden="true" focusable="false" />;
}
