import { useEffect, useReducer, useRef, useState } from "react";

type Phase = "ready" | "playing" | "paused" | "finished";
type Playback = { step: number; phase: Phase };
type Action = "enter" | "advance" | "pause" | "toggle" | "replay" | { select: number };
const last = 2;
const initial: Playback = { step: 0, phase: "ready" };

function playback(state: Playback, action: Action): Playback {
  if (typeof action === "object") return { step: action.select, phase: action.select === last ? "finished" : "paused" };
  switch (action) {
    case "enter": return state.phase === "ready" ? { ...state, phase: "playing" } : state;
    case "advance": {
      if (state.phase !== "playing") return state;
      const step = Math.min(last, state.step + 1);
      return { step, phase: step === last ? "finished" : "playing" };
    }
    case "pause": return state.phase === "finished" ? state : { ...state, phase: "paused" };
    case "toggle": return state.phase === "finished" ? { step: 0, phase: "playing" }
      : { ...state, phase: state.phase === "playing" ? "paused" : "playing" };
    case "replay": return { step: 0, phase: "playing" };
  }
}

export function useChapterPlayback(reducedMotion: boolean) {
  const ref = useRef<HTMLElement>(null);
  const [{ step, phase }, dispatch] = useReducer(playback, initial);
  const [active, setActive] = useState(false);
  useEffect(() => {
    const section = ref.current;
    if (!section || reducedMotion) return;
    let observer: IntersectionObserver;
    let centered = false;
    const sync = () => setActive(centered && !document.hidden);
    const observe = () => {
      observer?.disconnect();
      centered = false;
      sync();
      // Observe a narrow strip at viewport center, including on short landscape screens.
      const inset = Math.max(0, Math.floor(window.innerHeight / 2) - 1);
      observer = new IntersectionObserver(([entry]) => { centered = entry.isIntersecting; sync(); },
        { rootMargin: `-${inset}px 0px -${inset}px 0px` });
      observer.observe(section);
    };
    observe();
    window.addEventListener("resize", observe);
    document.addEventListener("visibilitychange", sync);
    return () => {
      observer.disconnect();
      window.removeEventListener("resize", observe);
      document.removeEventListener("visibilitychange", sync);
    };
  }, [reducedMotion]);
  useEffect(() => {
    if (reducedMotion || !active) return;
    if (phase === "ready") { dispatch("enter"); return; }
    if (phase !== "playing") return;
    const timer = window.setTimeout(() => dispatch("advance"), 3200);
    return () => window.clearTimeout(timer);
  }, [active, phase, reducedMotion, step]);
  return {
    ref, step, phase, selectStep: (i: number) => dispatch({ select: i }),
    toggle: () => dispatch("toggle"), pause: () => dispatch("pause"), replay: () => dispatch("replay"),
  };
}
