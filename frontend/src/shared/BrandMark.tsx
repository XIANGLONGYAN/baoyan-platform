export const BRAND_MARK_STROKES = [
  "M9.5 28.5c4.2-.8 6.5-3.4 6.5-7.2V14",
  "M16 14c-3.4-2.2-6-5.6-7.2-10",
  "M12.2 8.5c-1.5-2-2.4-4-2.6-6.2",
  "M16 14c3.4-2.2 6-5.6 7.2-10",
  "M19.8 8.5c1.5-2 2.4-4 2.6-6.2",
];
export const BRAND_MARK_DOT = { cx: 11.6, cy: 24.6, r: 1.5 };

export interface BrandMarkProps {
  size?: number;
  className?: string;
}
/** 研路 mark: a deer path folded into an antler-shaped 研. */
export function BrandMark({ size = 24, className }: BrandMarkProps) {
  return (
    <svg
      viewBox="0 0 32 32"
      width={size}
      height={size}
      className={className}
      fill="none"
      stroke="currentColor"
      strokeWidth={2.2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {BRAND_MARK_STROKES.map((d) => (
        <path key={d} d={d} />
      ))}
      <circle
        cx={BRAND_MARK_DOT.cx}
        cy={BRAND_MARK_DOT.cy}
        r={BRAND_MARK_DOT.r}
        fill="currentColor"
        stroke="none"
      />
    </svg>
  );
}
