import { useEffect, useState, type PointerEvent, type ReactNode } from 'react';
import * as m from 'motion/react-m';
import { useMotionValue, useReducedMotion, useSpring, useTransform, type MotionStyle } from 'motion/react';

/** Home-only presentation. The shell never becomes an extra keyboard/click target. */
export function HomeCard({ className, children }: { className: string; children: ReactNode }) {
  const reduced = useReducedMotion();
  const [finePointer, setFinePointer] = useState(false);
  const x = useMotionValue(0);
  const y = useMotionValue(0);
  // Overdamped springs return to rest without a bounce.
  const rotateX = useSpring(useTransform(y, [-.5, .5], [7, -7]), { stiffness: 220, damping: 40 });
  const rotateY = useSpring(useTransform(x, [-.5, .5], [-7, 7]), { stiffness: 220, damping: 40 });
  const mx = useTransform(x, value => `${(value + .5) * 100}%`);
  const my = useTransform(y, value => `${(value + .5) * 100}%`);
  const enabled = finePointer && reduced === false;
  useEffect(() => {
    const media = matchMedia('(min-width: 901px) and (hover: hover) and (pointer: fine) and (prefers-reduced-motion: no-preference)');
    const update = () => setFinePointer(media.matches);
    update();
    media.addEventListener('change', update);
    return () => media.removeEventListener('change', update);
  }, []);
  useEffect(() => {
    if (!enabled) { x.set(0); y.set(0); rotateX.jump(0); rotateY.jump(0); }
  }, [enabled, x, y, rotateX, rotateY]);
  function reset() { x.set(0); y.set(0); }
  function focus() { reset(); rotateX.jump(0); rotateY.jump(0); }
  function move(event: PointerEvent<HTMLDivElement>) {
    if (!enabled || event.pointerType !== 'mouse') return;
    // Measure the untransformed shell so the plane does not chase its own bounds.
    const rect = event.currentTarget.getBoundingClientRect();
    x.set(Math.max(-.5, Math.min(.5, (event.clientX - rect.left) / rect.width - .5)));
    y.set(Math.max(-.5, Math.min(.5, (event.clientY - rect.top) / rect.height - .5)));
  }
  return <m.div className={`home-card-shell ${className}`} onPointerMove={move} onPointerLeave={reset}
    onPointerCancel={reset} onFocusCapture={event => { if (event.target.matches(':focus-visible')) focus(); }} data-tilt-enabled={enabled}>
    <m.div className="home-card" style={{ rotateX: enabled ? rotateX : 0, rotateY: enabled ? rotateY : 0, transformPerspective: enabled ? 900 : undefined }}>
      <div className="home-card-content">{children}</div>
      {enabled && <m.div className="home-card-light" aria-hidden="true" style={{ '--mx': mx, '--my': my } as MotionStyle} />}
    </m.div>
  </m.div>;
}
