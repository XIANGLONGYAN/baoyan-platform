import { PawPrint } from 'lucide-react';

export interface DeerSpriteProps {
  pose?: 'idle' | 'walk' | 'run' | 'sleep' | 'jump' | 'map';
  facing?: 'left' | 'right';
  paused?: boolean;
  size?: number;
  className?: string;
}
/** Decorative static placeholder. Movement and artwork belong to batch two. */
export function DeerSprite({ pose = 'idle', facing = 'right', paused = false, size = 32, className }: DeerSpriteProps) {
  return <span className={className} data-pose={pose} data-facing={facing} data-paused={paused || undefined} aria-hidden="true">
    <PawPrint size={size} focusable="false" />
  </span>;
}
