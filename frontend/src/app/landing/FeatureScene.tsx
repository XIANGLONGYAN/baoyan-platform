import { ArrowUpRight, Pause, Play, RotateCcw } from "lucide-react";
import { Link } from "react-router";
import { ProfileStory } from "./ProfileStory";
import { SceneContent } from "./SceneContent";
import { useChapterPlayback } from "./useChapterPlayback";
import type { Feature } from "./scenes";
import "./scenes.css";

export function FeatureScene({ feature, reducedMotion }: { feature: Feature; reducedMotion: boolean }) {
  const { id, name, copy, steps, summaries, entries } = feature;
  const { ref, step, phase, selectStep, toggle, pause, replay } = useChapterPlayback(reducedMotion);
  const ToggleIcon = phase === "playing" ? Pause : phase === "finished" ? RotateCcw : Play;
  const controlLabel = phase === "playing" ? "暂停演示" : phase === "finished" ? "重播演示" : phase === "paused" ? "继续演示" : "播放演示";
  return <section ref={ref} id={id} className="campus-feature" tabIndex={-1} aria-labelledby={id + "-title"}
    data-phase={phase} data-entered={phase !== "ready" || undefined}>
    <div className="campus-width campus-feature-inner">
      <div className="campus-chapter-heading">
        <h2 id={id + "-title"}>{name}</h2>
        <p className="campus-promise">{copy}</p>
        <div className="campus-entries">
          {entries.map(([path, label]) => (
            <Link key={path} to={path}>{label}<ArrowUpRight aria-hidden="true" /></Link>
          ))}
        </div>
      </div>
      <div className="campus-demo" role="group" aria-label={name + "演示"}>
        <div id={id + "-demo-stage"} className="campus-demo-stage">
          {id === "profile" ? <ProfileStory step={step} onEditStart={pause} /> :
            <SceneContent id={id} step={step} />}
        </div>
        <div className="campus-demo-rail">
          <div className="campus-demo-steps" role="group" aria-label={name + "演示步骤"}>
            {steps.map((title, i) => <button className="campus-step" type="button" key={title}
              onClick={() => selectStep(i)} aria-controls={id + "-demo-stage"} aria-pressed={step === i}>{title}</button>)}
          </div>
          {!reducedMotion && <button className="campus-play" type="button" onClick={phase === "finished" ? replay : toggle}
            aria-label={name + "：" + controlLabel} aria-controls={id + "-demo-stage"}>
            <ToggleIcon size={15} aria-hidden="true" />{controlLabel}
          </button>}
        </div>
        {reducedMotion && <p className="campus-static">{summaries.join(" → ")}</p>}
      </div>
    </div>
  </section>;
}
