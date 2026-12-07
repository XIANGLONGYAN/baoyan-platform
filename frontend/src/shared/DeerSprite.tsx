import { useEffect, useMemo, useState } from "react";
import { m, useReducedMotion } from "motion/react";
import { FAWN_GRID, fawnFrames, type FawnFrame } from "./fawnArt";
import { PixelFrame } from "./PixelGrid";

export interface DeerSpriteProps {
  pose?: "idle" | "walk" | "run" | "sleep" | "jump" | "map";
  facing?: "left" | "right";
  paused?: boolean;
  size?: number;
  className?: string;
}

export type DeerPose = NonNullable<DeerSpriteProps["pose"]>;

type Sequence = {
  /** Indices into the fawn frame list. */
  frames: readonly number[];
  /** Milliseconds per frame. */
  step: number;
};

const FAWN = fawnFrames("fawn");

/*
 * Frame sequences. The artwork holds three idle frames (one blink), four walk
 * frames, two run frames and one curled-up sleep frame, so the cadence lives
 * here rather than in the art.
 */
const SEQUENCES: Record<DeerPose, Sequence> = {
  idle: { frames: [0, 1, 2, 1], step: 560 },
  walk: { frames: [3, 4, 5, 6], step: 150 },
  run: { frames: [7, 8], step: 110 },
  sleep: { frames: [9], step: 0 },
  // Jump reuses the standing frame; the hop is applied to the whole sprite.
  jump: { frames: [0], step: 0 },
  map: { frames: [1], step: 0 },
};

const IDLE: FawnFrame = FAWN[0];

/**
 * A small parchment that floats in front of the chest while the pet reads it.
 * Kept as a sibling of the pixel layers so it can sit on top of the artwork.
 */
function MapProp() {
  return (
    <g>
      <path d="M26 23.5h11.5v10H26z" fill="#f4ecd9" stroke="#8a5a34" strokeWidth=".9" />
      <path
        d="M28 26h7.5M28 28.5h6M28 31h5"
        stroke="#2c6752"
        strokeWidth=".9"
        fill="none"
        strokeLinecap="round"
      />
    </g>
  );
}

/**
 * The pixel fawn mascot: the same artwork as the brand mark and the desktop
 * pet. Frames are swapped on a timer instead of animating joints, because the
 * art is pixel art and tweened joints would fight the grid.
 */
export function DeerSprite({
  pose = "idle",
  facing = "right",
  paused = false,
  size = 32,
  className,
}: DeerSpriteProps) {
  const reduced = useReducedMotion();
  const still = Boolean(reduced) || paused;
  // Reduced motion keeps the sleeping pose but freezes every cycle; walking,
  // running and jumping settle into a standing rest.
  const active: DeerPose = still ? (pose === "sleep" ? "sleep" : "idle") : pose;
  const sequence = SEQUENCES[active];
  const [tick, setTick] = useState(0);

  useEffect(() => {
    if (still || sequence.frames.length < 2 || !sequence.step) return;
    const timer = window.setInterval(
      () => setTick((value) => value + 1),
      sequence.step,
    );
    return () => window.clearInterval(timer);
  }, [sequence, still]);

  const frame = sequence.frames[tick % sequence.frames.length];
  const art = active === "sleep" ? FAWN[9] : (FAWN[frame] ?? IDLE);

  const jump = useMemo(() => {
    if (still || active !== "jump") return { y: 0 };
    // A four-step hop: crouch, rise, peak, land.
    return { y: [0, 1, -7, -9, -2, 0] };
  }, [active, still]);

  const flip =
    facing === "left" ? `translate(${FAWN_GRID} 0) scale(-1 1)` : undefined;

  return (
    <m.svg
      className={className}
      width={size}
      height={size}
      viewBox={`0 0 ${FAWN_GRID} ${FAWN_GRID}`}
      aria-hidden="true"
      focusable="false"
      data-pose={pose}
      data-facing={facing}
      data-paused={paused || undefined}
      animate={jump}
      transition={
        active === "jump" && !still
          ? { duration: 0.62, times: [0, 0.12, 0.42, 0.6, 0.82, 1], ease: "easeOut" }
          : { duration: 0 }
      }
    >
      <g transform={flip}>
        <PixelFrame frame={art} />
        {active === "map" ? <MapProp /> : null}
      </g>
    </m.svg>
  );
}
