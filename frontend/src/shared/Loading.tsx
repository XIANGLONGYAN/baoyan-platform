import { useEffect, useRef, useState } from 'react';
import { DeerSprite } from './DeerSprite';
import { LOADING_DELAY, LOADING_MIN_DURATION } from './loadingTiming';
import './foundation.css';

export interface LoadingProps { active?: boolean; label?: string; className?: string }
/** Keep mounted and change active for async operations; lazy routes use withLoadingDelay. */
export function Loading({ active = true, label = '正在加载', className = '' }: LoadingProps) {
  const [visible, setVisible] = useState(false);
  const shownAt = useRef<number | null>(null);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    if (active && shownAt.current === null) {
      timer = setTimeout(() => { shownAt.current = performance.now(); setVisible(true); }, LOADING_DELAY);
    } else if (!active && shownAt.current !== null) {
      timer = setTimeout(() => { shownAt.current = null; setVisible(false); },
        Math.max(0, LOADING_MIN_DURATION - (performance.now() - shownAt.current)));
    }
    return () => clearTimeout(timer);
  }, [active]);
  return visible ? <div className={`loading ${className}`} role="status">
    <DeerSprite pose="run" /><span>{label}</span>
  </div> : null;
}
