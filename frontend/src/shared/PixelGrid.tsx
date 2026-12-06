import type { CSSProperties, ReactNode } from "react";
import {
  FAWN_GRID,
  FAWN_PALETTE,
  paletteIndex,
  type FawnFrame,
} from "./fawnArt";

export interface PixelGridProps {
  frame: FawnFrame;
  /** Rendered box in CSS pixels. */
  size: number;
  /** Offset in grid cells, for frames whose art sits off-centre. */
  offsetX?: number;
  offsetY?: number;
  className?: string;
  style?: CSSProperties;
  /** Drawn on top of the pixels, after the artwork. */
  children?: ReactNode;
}

type Layer = { fill: string; d: string };

/**
 * One path per colour, made of one-unit rects.
 *
 * The mascot is pixel art, so antialiasing it into a 32px box erases exactly
 * the edges that make it readable. Discrete rects on the integer grid keep
 * every pixel square at every size.
 */
const RECT_CACHE = new WeakMap<FawnFrame, Layer[]>();

function pixelLayers(frame: FawnFrame): Layer[] {
  const cached = RECT_CACHE.get(frame);
  if (cached) return cached;
  const byColour = new Map<string, string[]>();
  frame.forEach((row, y) => {
    let x = 0;
    while (x < row.length) {
      const index = paletteIndex(row[x]);
      if (!index) {
        x += 1;
        continue;
      }
      let end = x + 1;
      while (end < row.length && paletteIndex(row[end]) === index) end += 1;
      const colour = FAWN_PALETTE[index];
      const width = end - x;
      const run = `M${x} ${y}h${width}v1h-${width}z`;
      const runs = byColour.get(colour);
      if (runs) runs.push(run);
      else byColour.set(colour, [run]);
      x = end;
    }
  });
  const layers = [...byColour].map(([fill, runs]) => ({
    fill,
    d: runs.join(""),
  }));
  RECT_CACHE.set(frame, layers);
  return layers;
}

/** The pixels of one frame, as a group inside any SVG with the FAWN_GRID viewBox. */
export function PixelFrame({
  frame,
  offsetX = 0,
  offsetY = 0,
}: Pick<PixelGridProps, "frame" | "offsetX" | "offsetY">) {
  const layers = pixelLayers(frame);
  const transform =
    offsetX || offsetY ? `translate(${offsetX} ${offsetY})` : undefined;
  return (
    <g transform={transform}>
      {layers.map((layer) => (
        <path key={layer.fill} d={layer.d} fill={layer.fill} />
      ))}
    </g>
  );
}

/** Draw one FAWN_GRID-sized frame into a square box. */
export function PixelGrid({
  frame,
  size,
  offsetX = 0,
  offsetY = 0,
  className,
  style,
  children,
}: PixelGridProps) {
  return (
    <svg
      viewBox={`0 0 ${FAWN_GRID} ${FAWN_GRID}`}
      width={size}
      height={size}
      className={className}
      style={style}
      aria-hidden="true"
      focusable="false"
    >
      <PixelFrame frame={frame} offsetX={offsetX} offsetY={offsetY} />
      {children}
    </svg>
  );
}
