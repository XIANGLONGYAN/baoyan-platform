import { CircleAlert } from 'lucide-react';
import type { StateProps } from './EmptyState';
import './foundation.css';

/** Description must name the cause; action must offer a recovery step. */
export function ErrorState({ title, description, action }: StateProps) {
  return <div className="shared-state shared-state--error" role="alert">
    <CircleAlert size={20} aria-hidden="true" /><h2>{title}</h2><p>{description}</p>
    <div className="shared-state-action">{action}</div>
  </div>;
}
