import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { DeerSprite } from './DeerSprite';
import './foundation.css';

const LOADING_DELAY = 400;
const LOADING_MIN_DURATION = 400;

/** The illustrated sprite is a heavier commit than the label; mount it one frame later so the reserved box paints first. */
function DeferredDeer() {
  const [ready, setReady] = useState(false);
  useEffect(() => {
    const frame = requestAnimationFrame(() => setReady(true));
    return () => cancelAnimationFrame(frame);
  }, []);
  return ready ? <DeerSprite pose="run" size={44} /> : null;
}

export interface LoadingProps { active?: boolean; label?: string; className?: string; onVisibilityChange?: (visible: boolean) => void }
/** Keep mounted and change active for async operations; use LoadingBoundary for Suspense. */
export function Loading({ active = true, label = '正在加载', className = '', onVisibilityChange }: LoadingProps) {
  const [visible, setVisible] = useState(false);
  const shownAt = useRef<number | null>(null);
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    if (active && shownAt.current === null) {
      timer = setTimeout(() => setVisible(true), LOADING_DELAY);
    } else if (!active && shownAt.current !== null) {
      timer = setTimeout(() => { shownAt.current = null; setVisible(false); },
        Math.max(0, Math.ceil(LOADING_MIN_DURATION - (performance.now() - shownAt.current))));
    }
    return () => clearTimeout(timer);
  }, [active, visible]);
  useLayoutEffect(() => {
    // Start the minimum when React commits visible DOM, not when its timer fires.
    if (visible && shownAt.current === null) shownAt.current = performance.now();
    onVisibilityChange?.(visible);
  }, [visible, onVisibilityChange]);
  return visible ? <div className={`loading ${className}`} role="status">
    <span className="loading-mark" aria-hidden="true"><DeferredDeer /></span>
    <span>{label}</span>
  </div> : null;
}
