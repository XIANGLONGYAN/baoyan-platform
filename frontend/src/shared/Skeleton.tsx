import type { CSSProperties } from 'react';
import './foundation.css';

export interface SkeletonProps { width?: CSSProperties['width']; height?: CSSProperties['height']; className?: string }
/** Static and decorative. Put an accessible loading label on the containing region. */
export function Skeleton({ width = '100%', height = '1em', className = '' }: SkeletonProps) {
  return <span className={`skeleton ${className}`} style={{ width, height }} aria-hidden="true" />;
}
