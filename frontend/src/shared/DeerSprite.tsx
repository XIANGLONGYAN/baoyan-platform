import { useReducedMotion } from "motion/react";
import qinglan from "../assets/brand/qinglan.svg";
import "./deer.css";

export interface DeerSpriteProps {
  pose?: "idle" | "walk" | "run" | "sleep" | "jump" | "map";
  facing?: "left" | "right";
  paused?: boolean;
  size?: number;
  className?: string;
}

export type DeerPose = NonNullable<DeerSpriteProps["pose"]>;

export function DeerSprite({ pose = "idle", facing = "right", paused = false, size = 32, className }: DeerSpriteProps) {
  const reduced = useReducedMotion();
  return <svg className={className} width={size} height={size} viewBox="0 0 460 528"
    aria-hidden="true" focusable="false" data-pose={pose} data-facing={facing} data-paused={paused || reduced || undefined}>
    <g transform={facing === "left" ? "translate(460 0) scale(-1 1)" : undefined}>
      <image className="qinglan" href={qinglan} width="460" height="528" />
    </g>
  </svg>;
}
