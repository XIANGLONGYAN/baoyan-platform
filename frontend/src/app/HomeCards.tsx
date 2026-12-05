import type { ReactNode } from 'react';

/** Home-only card shell; contents retain their own links and controls. */
export function HomeCard({ className, children }: { className: string; children: ReactNode }) {
  return <div className={`home-card ${className}`}>{children}</div>;
}
