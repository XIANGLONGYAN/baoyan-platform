import { useEffect, useId, useMemo } from 'react';
import {
  m,
  useAnimate,
  useMotionValue,
  useReducedMotion,
  type Transition,
} from 'motion/react';
import type { CSSProperties } from 'react';

export interface DeerSpriteProps {
  pose?: 'idle' | 'walk' | 'run' | 'sleep' | 'jump' | 'map';
  facing?: 'left' | 'right';
  paused?: boolean;
  size?: number;
  className?: string;
}

export type DeerPose = NonNullable<DeerSpriteProps['pose']>;

const EASE_OUT: [number, number, number, number] = [0.23, 1, 0.32, 1];
const EASE_IN_OUT: [number, number, number, number] = [0.77, 0, 0.175, 1];
const GROUND = 145;

/*
 * Artwork palette. The mascot is illustration, not interface chrome, so its
 * shading tones live here instead of in the shared token layer.
 */
const FUR = '#c78b59';
const FUR_TOP = '#dba979';
const FUR_DARK = '#a66b3e';
const FUR_FAR = '#8f5c35';
const HOOF = '#43301f';
const ANTLER = '#956134';
const SCARF = '#2c6752';
const SCARF_DARK = '#1f4e3b';
const SCARF_LIGHT = '#4c8f72';
const INK = '#33241a';
const MAP_PAPER = '#f6ead6';
const MAP_LINE = '#2c6752';

function origin(value: string): CSSProperties {
  return { transformBox: 'fill-box', transformOrigin: value };
}

/** A young deer drawn as a layered SVG so every joint can animate on its own. */
export function DeerSprite({
  pose = 'idle',
  facing = 'right',
  paused = false,
  size = 32,
  className,
}: DeerSpriteProps) {
  const uid = useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const id = (name: string) => `${name}-${uid}`;
  const reduced = useReducedMotion();
  const still = Boolean(reduced) || paused;
  // Reduced motion keeps the sleeping pose (an opacity swap) but freezes every
  // continuous cycle; walking, running and jumping fall back to a standing rest.
  const active: DeerPose = still ? (pose === 'sleep' ? 'sleep' : 'idle') : pose;
  const walking = active === 'walk';
  const running = active === 'run';
  const sleeping = active === 'sleep';
  const jumping = active === 'jump';
  const mapping = active === 'map';
  const gait = walking || running;

  const [scope, animate] = useAnimate<SVGSVGElement>();
  const pupilX = useMotionValue(0);
  const pupilY = useMotionValue(0);

  const legAngle = running ? 26 : 13;
  const gaitDuration = running ? 0.44 : 0.9;

  const legTransition = useMemo<Transition>(
    () =>
      gait && !still
        ? { duration: gaitDuration, repeat: Infinity, ease: EASE_IN_OUT }
        : { duration: 0.3, ease: EASE_OUT },
    [gait, gaitDuration, still],
  );

  // Blink and ear flicks are tiny, irregular secondary actions.
  useEffect(() => {
    if (still || active === 'sleep' || active === 'jump') return;
    let timer = 0;
    let cancelled = false;
    const schedule = () => {
      timer = window.setTimeout(async () => {
        if (cancelled) return;
        try {
          await animate('[data-deer-blink]', { scaleY: [1, 0.08, 1] }, { duration: 0.17, ease: 'easeInOut' });
        } catch {
          /* The element can disappear during a pose change. */
        }
        if (!cancelled) schedule();
      }, 2200 + Math.random() * 3600);
    };
    schedule();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [active, still, animate]);

  useEffect(() => {
    if (still || active !== 'idle') return;
    let timer = 0;
    let cancelled = false;
    const schedule = () => {
      timer = window.setTimeout(async () => {
        if (cancelled) return;
        try {
          await animate('[data-deer-ear-flick]', { rotate: [0, -7, 0] }, { duration: 0.3, ease: 'easeInOut' });
        } catch {
          /* The element can disappear during a pose change. */
        }
        if (!cancelled) schedule();
      }, 6200 + Math.random() * 7000);
    };
    schedule();
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [active, still, animate]);

  // The eyes drift a little toward the pointer while the deer is awake.
  useEffect(() => {
    if (still || active === 'sleep' || active === 'jump' || active === 'map') return;
    const move = (event: PointerEvent) => {
      const node = scope.current;
      if (!node) return;
      const rect = node.getBoundingClientRect();
      if (!rect.width) return;
      const dx = (event.clientX - (rect.left + rect.width * 0.62)) / (rect.width * 2.6);
      const dy = (event.clientY - (rect.top + rect.height * 0.2)) / (rect.height * 2.6);
      pupilX.set(Math.max(-1, Math.min(1, dx)) * 2.8);
      pupilY.set(Math.max(-1, Math.min(1, dy)) * 1.8);
    };
    window.addEventListener('pointermove', move, { passive: true });
    return () => window.removeEventListener('pointermove', move);
  }, [active, still, pupilX, pupilY, scope]);

  const bodyAnimation = useMemo(() => {
    if (still) return { y: 0, scaleY: 1 };
    if (jumping) {
      return {
        y: [0, 2, -21, 0, 0],
        scaleY: [1, 0.95, 1.03, 0.94, 1],
      };
    }
    if (running) return { y: [0, -2.6, 0], scaleY: 1 };
    if (walking) return { y: [0, -1.3, 0], scaleY: 1 };
    return { y: [0, -0.8, 0], scaleY: [1, 1.012, 1] };
  }, [jumping, running, walking, still]);

  const bodyTransition = useMemo<Transition>(() => {
    if (still) return { duration: 0.2, ease: EASE_OUT };
    if (jumping) return { duration: 0.7, times: [0, 0.14, 0.44, 0.74, 1], ease: EASE_OUT };
    if (gait) return { duration: gaitDuration / 2, repeat: Infinity, ease: EASE_IN_OUT };
    return { duration: 3.6, repeat: Infinity, ease: EASE_IN_OUT };
  }, [jumping, gait, gaitDuration, still]);

  const headAnimation = useMemo(() => {
    if (still) return { rotate: 0, y: 0 };
    if (mapping) return { rotate: 13, y: 3 };
    if (jumping) return { rotate: -5, y: 0 };
    if (running) return { rotate: -4, y: [0, -1.4, 0] };
    if (walking) return { rotate: [1, -1, 1], y: 0 };
    return { rotate: [0, -1.2, 0], y: 0 };
  }, [mapping, jumping, running, walking, still]);

  const headTransition = useMemo<Transition>(() => {
    if (still) return { duration: 0.2, ease: EASE_OUT };
    if (mapping || jumping) return { duration: 0.4, ease: EASE_OUT };
    if (gait) return { duration: gaitDuration, repeat: Infinity, ease: EASE_IN_OUT };
    return { duration: 4.4, repeat: Infinity, ease: EASE_IN_OUT };
  }, [mapping, jumping, gait, gaitDuration, still]);

  const earAnimation = useMemo(() => {
    if (still) return { rotate: 0 };
    if (running) return { rotate: -13 };
    if (walking) return { rotate: [-2, 2, -2] };
    if (mapping) return { rotate: [2, 5, 2] };
    return { rotate: 0 };
  }, [running, walking, mapping, still]);

  const earTransition = useMemo<Transition>(
    () =>
      gait && !still
        ? { duration: gaitDuration, repeat: Infinity, ease: EASE_IN_OUT }
        : { duration: 0.35, ease: EASE_OUT },
    [gait, gaitDuration, still],
  );

  const tailAnimation = useMemo(() => {
    if (still) return { rotate: 0 };
    if (running) return { rotate: [8, -8, 8] };
    if (walking) return { rotate: [4, -4, 4] };
    return { rotate: [-5, 5, -5] };
  }, [running, walking, still]);

  const tailTransition = useMemo<Transition>(
    () =>
      gait && !still
        ? { duration: gaitDuration, repeat: Infinity, ease: EASE_IN_OUT }
        : { duration: 4.8, repeat: still ? 0 : Infinity, ease: EASE_IN_OUT },
    [gait, gaitDuration, still],
  );

  const eyeAnimation = { scaleY: 1 };
  const mapAnimation = mapping ? { opacity: 1 } : { opacity: 0 };
  const mapTransition: Transition = { duration: mapping ? 0.25 : 0.15, ease: EASE_OUT };

  const sleepBreath = still ? {} : { scaleY: [1, 1.018, 1] };

  return (
    <svg
      ref={scope}
      className={className}
      width={size}
      height={size}
      viewBox="0 0 160 160"
      fill="none"
      aria-hidden="true"
      focusable="false"
      data-pose={pose}
      data-facing={facing}
      data-paused={paused || undefined}
    >
      <defs>
        <linearGradient id={id('fur')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={FUR_TOP} />
          <stop offset=".55" stopColor={FUR} />
          <stop offset="1" stopColor={FUR_DARK} />
        </linearGradient>
        <linearGradient id={id('fur-far')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor={FUR_FAR} />
          <stop offset="1" stopColor="#7c4d2b" />
        </linearGradient>
        <linearGradient id={id('neck')} x1="0" y1="0" x2="1" y2="0">
          <stop offset="0" stopColor="#bd8150" />
          <stop offset="1" stopColor="#e0ad7c" />
        </linearGradient>
        <linearGradient id={id('belly')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#f6e2c8" />
          <stop offset="1" stopColor="#e6c5a1" />
        </linearGradient>
        <linearGradient id={id('head')} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#e3b082" />
          <stop offset=".65" stopColor="#cc905d" />
          <stop offset="1" stopColor="#b4774a" />
        </linearGradient>
        <linearGradient id={id('scarf')} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor={SCARF_LIGHT} />
          <stop offset="1" stopColor={SCARF_DARK} />
        </linearGradient>
        <radialGradient id={id('ground')} cx=".5" cy=".5" r=".5">
          <stop offset="0" stopColor="#6d5542" stopOpacity=".28" />
          <stop offset="1" stopColor="#6d5542" stopOpacity="0" />
        </radialGradient>
        <radialGradient id={id('neck-shade')} cx=".5" cy=".5" r=".5">
          <stop offset="0" stopColor="#6b4426" stopOpacity=".3" />
          <stop offset="1" stopColor="#6b4426" stopOpacity="0" />
        </radialGradient>
      </defs>

      <g transform={facing === 'left' ? 'translate(160 0) scale(-1 1)' : undefined}>
        <m.g
          data-standing=""
          animate={{ opacity: sleeping ? 0 : 1 }}
          transition={{ duration: 0.3, ease: EASE_OUT }}
        >
          <m.ellipse
            cx="90"
            cy={GROUND + 7}
            rx="50"
            ry="5.5"
            fill={`url(#${id('ground')})`}
            animate={{ scaleX: jumping ? 0.72 : 1, opacity: jumping ? 0.55 : 1 }}
            transition={{ duration: jumping ? 0.35 : 0.4, ease: EASE_OUT }}
            style={origin('50% 50%')}
          />

          <m.g animate={bodyAnimation} transition={bodyTransition} style={origin('50% 100%')}>
            {/* Far legs, then near legs; the torso covers both hip joints. */}
            <m.g
              data-leg="back-far"
              animate={gait ? { rotate: [-legAngle, legAngle, -legAngle] } : { rotate: jumping ? 22 : 0 }}
              transition={legTransition}
              style={origin('62% 2%')}
            >
              <path d="M60 98l10-1-3 26-4 20h-8l1-20z" fill={`url(#${id('fur-far')})`} />
              <rect x="54" y="144" width="7" height="7.5" rx="2.4" fill="#35271c" />
            </m.g>
            <m.g
              data-leg="front-far"
              animate={gait ? { rotate: [legAngle, -legAngle, legAngle] } : { rotate: jumping ? 40 : 0 }}
              transition={legTransition}
              style={origin('40% 2%')}
            >
              <path d="M95 96h8l5 27 2 20h-8l-4-20z" fill={`url(#${id('fur-far')})`} />
              <rect x="100" y="144" width="7" height="7.5" rx="2.4" fill="#35271c" />
            </m.g>


            <m.g
              data-leg="back-near"
              animate={gait ? { rotate: [legAngle, -legAngle, legAngle] } : { rotate: jumping ? 26 : 0 }}
              transition={legTransition}
              style={origin('72% 2%')}
            >
              <path d="M70 100l9 1-4 30-3 14h-8l2-18z" fill={`url(#${id('fur')})`} />
              <rect x="65" y="144" width="7" height="7.5" rx="2.4" fill={HOOF} />
            </m.g>
            <m.g
              data-leg="front-near"
              animate={gait ? { rotate: [-legAngle, legAngle, -legAngle] } : { rotate: jumping ? 44 : 0 }}
              transition={legTransition}
              style={origin('55% 2%')}
            >
              <path d="M89 98l9-1 1 32v15h-8v-16z" fill={`url(#${id('fur')})`} />
              <rect x="88" y="144" width="7" height="7.5" rx="2.4" fill={HOOF} />
            </m.g>

            <g transform="translate(0 -6)">
            {/* Tail, behind the torso so only its flick shows past the rump */}
            <m.g
              data-tail=""
              animate={tailAnimation}
              transition={tailTransition}
              style={origin('100% 100%')}
            >
              <path d="M57 82c-6-1-10-5-13-11 6 0 11 3 15 8 1 2 0 3-2 3z" fill={`url(#${id('fur')})`} />
              <path d="M52 78c-3-2-5-5-6-8 3 1 5 3 7 6z" fill="#f6e2c8" opacity=".75" />
            </m.g>

            {/* Torso, slimmer through the belly than a loaf silhouette */}
            <g data-torso="">
              <path
                d="M50 91c0-8 6-13 15-15 10-2 21-1 30 1 9 2 13 8 13 17 0 6-3 12-9 15-7 4-17 5-27 5-9-1-16-3-20-8-3-4-3-11-2-15z"
                fill={`url(#${id('fur')})`}
              />
              <path d="M86 79c8 1 15 4 19 10 2 4 2 9 0 13-2-7-6-12-13-15z" fill="#b97e4d" opacity=".45" />
              <path d="M55 88c1-6 5-10 12-12-3 5-4 10-3 15 1 5 3 9 6 12-5-2-9-5-12-9-1-2-2-4-3-6z" fill="#b97e4d" opacity=".35" />
              <path d="M59 105c5 4 13 6 22 6 9 0 17-2 22-6-4 5-12 8-23 8-9 0-17-2-21-8z" fill={`url(#${id('belly')})`} opacity=".8" />
              <path d="M57 84c5-4 12-6 20-6 8-1 17 0 24 3" fill="none" stroke="#f2d5b1" strokeWidth="2.1" strokeLinecap="round" opacity=".85" />
            </g>

            {/* Neck */}
            <g data-neck="">
              <path
                d="M96 94c2-11 7-22 14-31l10 6c-6 9-10 20-12 31-1 8-1 15 0 20l-11-1c-1-8-2-17-1-25z"
                fill={`url(#${id('neck')})`}
              />
              <ellipse cx="109" cy="85" rx="13" ry="8" fill={`url(#${id('neck-shade')})`} />
              <path d="M98 94c2 6 3 12 3 18-3-4-5-9-5-14z" fill="#efd5b6" opacity=".85" />
            </g>

            {/* Head, ears, antlers, face */}
            <m.g animate={headAnimation} transition={headTransition} style={origin('40% 92%')}>
              <m.g animate={earAnimation} transition={earTransition} style={origin('20% 90%')}>
                <path d="M113 49c-5-6-8-14-5-20 4 4 8 10 9 16z" fill="#a46c3d" />
                <path d="M114 46c-3-4-5-9-5-13 2 3 5 7 6 11z" fill="#d6a578" opacity=".6" />
              </m.g>
              <path
                d="M108 55c0-7 5-11 12-11 8 0 15 4 17 9 2 4 0 7-3 9-3 2-7 3-12 3h-7c-4 0-7-4-7-10z"
                fill={`url(#${id('head')})`}
              />
              <path d="M128 51c5 1 8 4 9 7-2 3-6 5-10 5-3 0-5-1-6-3 1-4 3-7 7-9z" fill="#e7c096" opacity=".9" />
              <m.g animate={earAnimation} transition={earTransition} style={origin('80% 92%')}>
                <g data-deer-ear-flick style={origin('50% 92%')}>
                  <path d="M120 47c-2-7 0-16 5-22 3 5 3 13 0 20z" fill="#c98e5d" />
                  <path d="M122 44c-1-5 0-10 2-14 1 4 1 9 0 12z" fill="#f1cda8" />
                </g>
              </m.g>
              <g fill="none" stroke={ANTLER} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
                <path d="M117 44c-2-6-3-12-2-18" />
                <path d="M115 34c-3-3-5-7-5-11" />
                <path d="M115 27c2-3 4-6 4-9" />
                <path d="M123 43c0-6 2-12 5-17" />
                <path d="M127 32c3-2 5-5 6-9" />
              </g>
              <path d="M120 50c1-1 3-1 4 0" fill="none" stroke="#9c6238" strokeWidth="1.4" strokeLinecap="round" />
              <m.g animate={eyeAnimation} transition={{ duration: 0.25, ease: EASE_OUT }} style={origin('50% 50%')}>
                <g data-deer-blink style={origin('50% 50%')}>
                  <ellipse cx="123.5" cy="54.5" rx="3.1" ry="3.3" fill={INK} />
                  <m.g style={{ x: pupilX, y: pupilY }}>
                    <circle cx="124.7" cy="53.3" r="1.05" fill="#fff" />
                  </m.g>
                </g>
              </m.g>
              <path d="M134.5 60c1.8 0 3 1 3 2.1s-1.2 2-3 2c-1.4 0-2.4-.9-2.4-2s1-2.1 2.4-2.1z" fill="#3c2a1d" />
              <path d="M130 65c2 1 4 1 6 0" fill="none" stroke="#8d5c34" strokeWidth="1.2" strokeLinecap="round" />
            </m.g>

            {/* Scarf, tied at the base of the neck */}
            <g data-scarf="">
              <path d="M96 84c5-4 12-5 18-1l-2 7c-4-3-9-2-14 1z" fill={`url(#${id('scarf')})`} />
              <path d="M97 90c5-3 11-4 16-1l-2 5c-4-2-8-1-12 1z" fill={SCARF_DARK} />
              <path d="M107 87c2.6 0 4.6 2 4.6 4.5 0 2.8-2 4.8-4.8 4.8-2.6 0-4.6-2-4.6-4.5 0-2.8 2-4.8 4.8-4.8z" fill="#357559" />
              <path d="M107 94c-1 6-2 12-3 17-.3 2 .6 3 2 3 1.5 0 2.4-1 2.7-2.8 1-5.5 2.2-11 3.8-16z" fill={SCARF} />
              <path d="M99 92c-1.6 5-3.6 9-6 12.5-1 1.6-.6 3 .8 3.6 1.4.6 2.5 0 3.4-1.6 2.6-4.2 4.4-8.5 5.6-13z" fill={SCARF_LIGHT} />
              <path d="M96 82c4-2 9-2 13 0" fill="none" stroke="#6da98c" strokeWidth="1.3" strokeLinecap="round" opacity=".85" />
            </g>

            {/* Folding map, held up beside the head while reading it */}
            <m.g
              data-map=""
              animate={mapAnimation}
              transition={mapTransition}
              style={{ transformBox: 'fill-box', transformOrigin: '50% 80%' }}
            >
              <g transform="rotate(-11 136 86)">
                <rect x="118" y="75" width="36" height="21" rx="1.6" fill={MAP_PAPER} stroke="#c8a97e" strokeWidth="1.1" />
                <path d="M130 75v21M142 75v21" fill="none" stroke="#ddc4a0" strokeWidth="1" />
                <path d="M122 89c4-3 7-3 10 0 2 2 4 2 6 1" fill="none" stroke={MAP_LINE} strokeWidth="1.3" strokeLinecap="round" strokeDasharray="2.2 2.2" />
                <path d="M143 83l3 3-3 3" fill="none" stroke="#b4553c" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" />
                <circle cx="149" cy="84" r="1.5" fill="#b4553c" />
              </g>
            </m.g>
            </g>
          </m.g>
        </m.g>

        {/* Curled-up sleeping pose, drawn separately so the silhouette reads at 60px */}
        <m.g
          data-sleeping=""
          animate={{ opacity: sleeping ? 1 : 0 }}
          transition={{ duration: 0.35, ease: EASE_OUT }}
        >
          <ellipse cx="88" cy={GROUND + 7} rx="52" ry="5.3" fill={`url(#${id('ground')})`} />
          <m.g animate={sleepBreath} transition={still ? { duration: 0 } : { duration: 4.2, repeat: Infinity, ease: EASE_IN_OUT }} style={origin('50% 100%')}>
            <path
              d="M41 130c-1-10 8-19 24-23 17-4 35-3 46 3 9 5 13 12 10 19-3 7-12 11-25 12-16 1-31 0-41-3-8-2-13-5-14-8z"
              fill={`url(#${id('fur')})`}
            />
            <ellipse cx="66" cy="126" rx="22" ry="16" fill="#d9a577" opacity=".55" />
            <path d="M45 119c8-7 24-11 40-11 17 0 29 3 36 8-7-2-16-3-25-4-19-1-37 2-51 7z" fill="#f0cba2" opacity=".6" />
            <path d="M44 132c7 5 20 7 35 7 15 0 27-2 35-6-5 7-17 10-34 10-15 0-28-4-36-11z" fill="#8f5a34" opacity=".28" />
            <path d="M42 124c-4 0-7 2-7 5 0 2 2 4 5 4 3 0 5-2 5-4z" fill="#eccaa4" />
            <path d="M38 131c2-1 4-1 5 0" fill="none" stroke="#c08a58" strokeWidth="1.1" strokeLinecap="round" />
            <path d="M51 137c6-2 12-2 18 0l-1 6c-6 2-12 1-17-1z" fill="#b97c4b" />
            <rect x="54" y="140" width="13" height="6" rx="2.6" fill={HOOF} transform="rotate(-6 60.5 143)" />
            <path d="M63 140c5-1 9 0 13 2l-2 5c-4-1-8-2-12-1z" fill="#b97c4b" />
            <rect x="66" y="143" width="10" height="5" rx="2.2" fill={HOOF} transform="rotate(-4 71 145.5)" />

            {/* Antlers behind the resting head */}
            <g fill="none" stroke={ANTLER} strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round">
              <path d="M108 110c-2-6-2-12 0-17" />
              <path d="M108 99c-3-2-5-5-5-8" />
              <path d="M108 94c2-2 3-4 3-6" />
              <path d="M116 110c1-6 3-10 6-13" />
              <path d="M120 102c2-1 4-2 5-5" />
            </g>
            <path d="M112 112c-3-4-5-9-3-13 3 3 6 7 7 11z" fill="#a46c3d" />
            <path d="M94 129c4 2 8 2 12 1l1 6c-5 2-10 1-14-1z" fill="#d9a577" />
            <rect x="87" y="130" width="7" height="5.5" rx="2.2" fill={HOOF} transform="rotate(-8 90.5 132.7)" />
            <path d="M99 112c2-4 6-6 10-5l4 8c-3 5-8 7-14 5z" fill={`url(#${id('neck')})`} />
            <path
              d="M94 117c2-8 9-12 16-11 8 1 12 7 11 14-1 7-7 11-14 11-8 0-14-6-13-14z"
              fill={`url(#${id('head')})`}
            />
            <ellipse cx="97" cy="124" rx="7" ry="5.2" fill="#dda878" />
            <ellipse cx="91" cy="123.5" rx="2.5" ry="2.1" fill="#3c2a1d" />
            <path d="M93 128c2 1 4 1 6 0" fill="none" stroke="#8d5c34" strokeWidth="1.1" strokeLinecap="round" />
            <path d="M100 116c2 1.6 4.5 1.6 6.5 0" fill="none" stroke={INK} strokeWidth="1.4" strokeLinecap="round" />
            <path d="M99 108c4-2 8-2 12 0" fill="none" stroke="#e7c096" strokeWidth="1.6" strokeLinecap="round" opacity=".8" />
            <path d="M113 110c1-5 4-8 8-9-1 4-3 8-6 10z" fill="#c98e5d" />
            <path d="M116 108c1-3 2-5 4-6-1 2-1 4-2 6z" fill="#f1cda8" />
            <path d="M105 119c3-2 7-2 10 0l-1 5c-2-1-5-1-7 0z" fill={SCARF_DARK} />
            <path d="M104 123c3-2 7-2 10 0l-1 4c-2-1-5-1-7 0z" fill={SCARF} />
            <circle cx="111" cy="127" r="3.6" fill="#357559" />
            <path d="M111 130c-2 4-5 6-8 8" fill="none" stroke={SCARF_LIGHT} strokeWidth="3.2" strokeLinecap="round" />
            <path d="M113 130c0 3-1 5-3 7" fill="none" stroke={SCARF} strokeWidth="2.6" strokeLinecap="round" />
          </m.g>
        </m.g>
      </g>
    </svg>
  );
}
