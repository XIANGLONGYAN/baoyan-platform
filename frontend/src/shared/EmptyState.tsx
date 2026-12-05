import type { ReactNode } from 'react';
import { Inbox } from 'lucide-react';
import './foundation.css';

export interface StateProps { title: string; description: string; action: ReactNode }
export function EmptyState({ title, description, action }: StateProps) {
  return <div className="shared-state"><Inbox size={20} aria-hidden="true" />
    <h2>{title}</h2><p>{description}</p><div className="shared-state-action">{action}</div>
  </div>;
}
