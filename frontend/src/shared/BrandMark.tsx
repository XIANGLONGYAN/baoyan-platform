import { fawnFrames } from "./fawnArt";
import { PixelFrame } from "./PixelGrid";

const HEAD = fawnFrames("head");

export interface BrandMarkProps {
  size?: number;
  className?: string;
}

/**
 * 研路 mark: the mascot's face, drawn from the same pixel artwork the desktop
 * pet uses. Rendering it as an SVG grid (rather than shipping a PNG) keeps the
 * edges sharp at every size and lets the art live in review like code.
 *
 * The head grid is 40 units wide but the drawing sits inside columns 0..39 and
 * rows 0..39, so no cropping is needed; the box is the art.
 */
export function BrandMark({ size = 24, className }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 40 40"
      width={size}
      height={size}
      className={className}
      aria-hidden="true"
      focusable="false"
    >
      <PixelFrame frame={HEAD[0]} />
    </svg>
  );
}
