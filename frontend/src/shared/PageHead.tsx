import type { ReactNode } from 'react';
import './foundation.css';

export interface PageHeadProps { title: ReactNode; description?: string; actions?: ReactNode }
export function PageHead({ title, description, actions }: PageHeadProps) {
  return <header className="page-head shared-page-head">
    <div><h1>{title}</h1>{description && <p title={description}>{description}</p>}</div>
    {actions && <div className="page-actions">{actions}</div>}
  </header>;
}
