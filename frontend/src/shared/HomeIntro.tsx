import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type CSSProperties,
  type MouseEvent,
} from "react";
import { createPortal } from "react-dom";
import { useLocation } from "react-router";
import {
  animate,
  useReducedMotion,
  type AnimationSequence,
  type Timeline,
} from "motion/react";
import { BRAND_MARK_DOT, BRAND_MARK_STROKES } from "./BrandMark";
import { DeerSprite } from "./DeerSprite";
import displayFont from "../assets/fonts/yanlu-display.woff2";

export interface HomeIntroProps {
  onComplete: () => void;
}

/**
 * A full page load of the homepage is the only moment the intro may play:
 * react-router marks the initial location with key "default". This module-level
 * flag (false at module evaluation) survives Strict Mode's double mount and
 * stops in-app returns or back/forward navigation from replaying it.
 */
let introClaimed = false;

const deerSize = 54;
const wordChars = [
  { text: "研", ai: false },
  { text: "路", ai: false },
  { text: "A", ai: true },
  { text: "I", ai: true },
];
const taglineChars = ["不", "迷", "路"];

const introStyles = `
@font-face {
  font-family: "Yanlu Intro";
  src: url("${displayFont}") format("woff2");
  font-style: normal;
  font-weight: 400;
  font-display: swap;
}
.home-intro-stack {
  display: flex;
  flex-direction: column;
  align-items: center;
  padding-bottom: max(0px, env(safe-area-inset-bottom));
}
.home-intro-mark { width: 96px; margin-bottom: 22px; }
.home-intro-word {
  display: flex;
  align-items: baseline;
  gap: .02em;
  font-size: 3.875rem;
  line-height: 1;
  color: var(--ink);
}
.home-intro-road {
  position: relative;
  width: min(430px, 78vw);
  height: 64px;
  margin-top: 28px;
  overflow: hidden;
}
.home-intro-tagline {
  display: flex;
  gap: .18em;
  margin-top: 10px;
  font-family: "Yanlu Intro", "Yanlu Display", var(--font);
  font-size: 2.125rem;
  line-height: 1.2;
  color: var(--brand-700);
}
.home-intro-skip {
  position: absolute;
  top: max(20px, env(safe-area-inset-top));
  right: 24px;
  display: inline-flex;
  align-items: center;
  justify-content: center;
  height: 36px;
  padding: 0 16px;
  border: 1px solid var(--line-strong);
  border-radius: 999px;
  background: var(--surface);
  color: var(--brand-700);
  font: inherit;
  font-size: var(--font-sm);
  line-height: 1;
  cursor: pointer;
  -webkit-tap-highlight-color: transparent;
}
.home-intro-skip:focus-visible { outline: 2px solid var(--brand-500); outline-offset: 3px; }
@media (hover: hover) and (pointer: fine) {
  .home-intro-skip:hover { background: var(--surface-sunken); border-color: var(--brand-200); }
}
@media (max-width: 560px) {
  .home-intro-skip { top: max(16px, env(safe-area-inset-top)); right: 16px; height: 44px; }
  .home-intro-mark { width: 76px; margin-bottom: 14px; }
  .home-intro-word { font-size: 2.75rem; }
  .home-intro-road { margin-top: 16px; }
  .home-intro-tagline { margin-top: 4px; font-size: 1.625rem; }
}
`;

function frameStyle(extra: CSSProperties): CSSProperties {
  return {
    position: "fixed",
    inset: 0,
    zIndex: "var(--layer-overlay)",
    display: "grid",
    placeItems: "center",
    overflow: "hidden",
    background: "var(--bg)",
    color: "var(--ink)",
    fontFamily: "var(--font)",
    userSelect: "none",
    ...extra,
  };
}

export function HomeIntro({ onComplete }: HomeIntroProps) {
  const location = useLocation();
  const reduced = Boolean(useReducedMotion());
  const [mode] = useState<"play" | "quiet">(() =>
    introClaimed || location.key !== "default" ? "quiet" : "play",
  );
  const [visible, setVisible] = useState(mode === "play" && !reduced);
  const done = useRef(false);
  const started = useRef(false);
  const onCompleteRef = useRef(onComplete);
  onCompleteRef.current = onComplete;
  const cleanupRef = useRef<() => void>(() => {});
  const controlsRef = useRef<Timeline | null>(null);
  const scopeRef = useRef<HTMLDivElement>(null);
  const roadRef = useRef<HTMLDivElement>(null);
  const deerRef = useRef<HTMLDivElement>(null);
  const skipRef = useRef<HTMLButtonElement>(null);

  /** End the intro. `played` decides the data-homeIntro contract with the home page. */
  const finish = useCallback((played: boolean) => {
    if (done.current) return;
    done.current = true;
    if (played) document.documentElement.dataset.homeIntro = "played";
    cleanupRef.current();
    setVisible(false);
    onCompleteRef.current();
    if (played)
      requestAnimationFrame(() =>
        document.getElementById("main-content")?.focus({ preventScroll: true }),
      );
  }, []);

  const skip = useCallback(() => {
    if (done.current) return;
    const controls = controlsRef.current;
    if (!controls) {
      finish(true);
      return;
    }
    // Jump the timeline to its end (the layer is already off-screen). Its
    // completion callback normally calls finish first; the timeout covers a
    // timeline that was stopped before it could resolve.
    controls.complete();
    window.setTimeout(() => finish(true), 0);
  }, [finish]);

  useEffect(() => {
    if (mode !== "play") {
      finish(false);
      return;
    }
    introClaimed = true;
    if (reduced) {
      finish(started.current);
      return;
    }
    if (done.current) return;

    const scope = scopeRef.current;
    const road = roadRef.current;
    const deer = deerRef.current;
    if (!scope || !road || !deer) return;

    started.current = true;
    const appRoot = document.getElementById("root");
    const previousOverflow = document.body.style.overflow;
    const previousInert = appRoot?.inert ?? false;
    document.body.style.overflow = "hidden";
    if (appRoot) appRoot.inert = true;
    skipRef.current?.focus({ preventScroll: true });

    let cleaned = false;
    const cleanup = () => {
      if (cleaned) return;
      cleaned = true;
      window.removeEventListener("keydown", onAnyKey, true);
      window.removeEventListener("wheel", onAnyWheel);
      controlsRef.current?.stop();
      controlsRef.current = null;
      document.body.style.overflow = previousOverflow;
      if (appRoot) appRoot.inert = previousInert;
    };
    const onAnyKey = () => skip();
    const onAnyWheel = () => skip();
    cleanupRef.current = cleanup;
    window.addEventListener("keydown", onAnyKey, true);
    window.addEventListener("wheel", onAnyWheel, { passive: true });

    const strokes = Array.from(
      scope.querySelectorAll<SVGPathElement>("[data-intro-stroke]"),
    );
    const words = Array.from(
      scope.querySelectorAll<HTMLElement>("[data-intro-word]"),
    );
    const tagline = Array.from(
      scope.querySelectorAll<HTMLElement>("[data-intro-tagline]"),
    );
    const dot = scope.querySelector<SVGCircleElement>("[data-intro-dot]");
    const roadPath = scope.querySelector<SVGPathElement>("[data-intro-road]");
    const travel = Math.max(0, road.clientWidth - deerSize);

    // A round linecap paints a dot at a stroke's start the moment its offset
    // leaves the hidden range, so a branch may not start before the stroke it
    // grows from has reached the fork. Measured along the mark: stroke 1 and 3
    // leave the trunk's end (100% of stroke 0), stroke 2 leaves stroke 1 at 55%
    // and stroke 4 mirrors it on stroke 3. Times below follow those fractions.
    const strokeTiming = [
      { at: 0, duration: 0.3 },
      { at: 0.27, duration: 0.28 },
      { at: 0.46, duration: 0.2 },
      { at: 0.28, duration: 0.28 },
      { at: 0.47, duration: 0.2 },
    ];
    const sequence: AnimationSequence = [];
    strokes.forEach((path, index) => {
      const timing = strokeTiming[index] ?? { at: index * 0.085, duration: 0.3 };
      sequence.push([
        path,
        { strokeDashoffset: [1.1, 0] },
        { at: timing.at, duration: timing.duration, ease: "easeInOut" },
      ]);
    });
    if (dot) {
      sequence.push([
        dot,
        { opacity: [0, 1], scale: [0.5, 1] },
        { at: 0.68, duration: 0.3, ease: "easeOut" },
      ]);
    }
    words.forEach((word, index) => {
      sequence.push([
        word,
        { opacity: [0, 1], y: [10, 0] },
        { at: 0.7 + index * 0.06, duration: 0.34, ease: "easeOut" },
      ]);
    });
    if (roadPath) {
      sequence.push([
        roadPath,
        { strokeDashoffset: [1.1, 0] },
        { at: 0.94, duration: 0.52, ease: "easeInOut" },
      ]);
    }
    sequence.push([
      deer,
      { x: [-deerSize, travel] },
      { at: 0.94, duration: 0.52, ease: "easeInOut" },
    ]);
    tagline.forEach((char, index) => {
      sequence.push([
        char,
        { opacity: [0, 1], y: [8, 0] },
        { at: 1.38 + index * 0.06, duration: 0.34, ease: "easeOut" },
      ]);
    });
    sequence.push([
      scope,
      { y: ["0%", "-100%"] },
      { at: 1.84, duration: 0.4, ease: "easeIn" },
    ]);

    controlsRef.current = animate(sequence, {
      onComplete: () => finish(true),
    });

    return cleanup;
  }, [mode, reduced, finish, skip]);

  if (!visible) return null;

  return createPortal(
    <div
      ref={scopeRef}
      className="home-intro"
      role="dialog"
      aria-modal="true"
      aria-label="研路 AI 开场"
      style={frameStyle({})}
      onClick={(event: MouseEvent<HTMLDivElement>) => {
        event.stopPropagation();
        skip();
      }}
    >
      <style>{introStyles}</style>
      <button
        ref={skipRef}
        type="button"
        className="home-intro-skip"
        onClick={skip}
      >
        跳过
      </button>
      <div aria-hidden="true" className="home-intro-stack">
        <div className="home-intro-mark">
          <svg
            viewBox="0 0 32 32"
            width="100%"
            fill="none"
            stroke="var(--brand-700)"
            strokeWidth={2.2}
            strokeLinecap="round"
            strokeLinejoin="round"
          >
            {BRAND_MARK_STROKES.map((d) => (
              <path
                key={d}
                d={d}
                data-intro-stroke
                pathLength={1}
                style={{ strokeDasharray: "1 1.2", strokeDashoffset: 1.1 }}
              />
            ))}
            <circle
              data-intro-dot
              cx={BRAND_MARK_DOT.cx}
              cy={BRAND_MARK_DOT.cy}
              r={BRAND_MARK_DOT.r}
              fill="var(--brand-700)"
              stroke="none"
              style={{ opacity: 0 }}
            />
          </svg>
        </div>
        <div className="home-intro-word">
          {wordChars.map((char, index) => (
            <span
              key={char.text}
              data-intro-word
              style={{
                display: "inline-block",
                opacity: 0,
                fontFamily: char.ai
                  ? "var(--font)"
                  : '"Yanlu Intro", "Yanlu Display", var(--font)',
                fontWeight: char.ai ? 600 : 400,
                fontSize: char.ai ? "0.5em" : undefined,
                color: char.ai ? "var(--brand-600)" : undefined,
                marginLeft: index === 2 ? "0.22em" : undefined,
              }}
            >
              {char.text}
            </span>
          ))}
        </div>
        <div ref={roadRef} aria-hidden="true" className="home-intro-road">
          <svg
            viewBox="0 0 420 26"
            preserveAspectRatio="none"
            style={{ position: "absolute", left: 0, right: 0, bottom: 4, width: "100%", height: 26 }}
            fill="none"
            stroke="var(--brand-700)"
            strokeWidth={2.4}
            strokeLinecap="round"
          >
            <path
              data-intro-road
              d="M4 18C66 10 128 21 196 15C264 9 336 19 416 12"
              pathLength={1}
              vectorEffect="non-scaling-stroke"
              style={{ strokeDasharray: "1 1.2", strokeDashoffset: 1.1 }}
            />
          </svg>
          <div
            ref={deerRef}
            style={{
              position: "absolute",
              left: 0,
              bottom: 14,
              width: deerSize,
              height: deerSize,
              transform: `translateX(-${deerSize}px)`,
            }}
          >
            <DeerSprite pose="run" facing="right" size={deerSize} />
          </div>
        </div>
        <div className="home-intro-tagline">
          {taglineChars.map((char) => (
            <span
              key={char}
              data-intro-tagline
              style={{ display: "inline-block", opacity: 0 }}
            >
              {char}
            </span>
          ))}
        </div>
      </div>
    </div>,
    document.body,
  );
}
