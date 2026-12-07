import type { HTMLAttributes } from 'react';
import './foundation.css';

/** One subject per card. Group its contents with spacing, not nested cards. */
export function Card({ className = '', ...props }: HTMLAttributes<HTMLDivElement>) {
  return <div className={`card ${className}`} {...props} />;
}
