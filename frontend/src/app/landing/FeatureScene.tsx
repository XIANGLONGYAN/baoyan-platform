import { ArrowUpRight, Pause, Play } from "lucide-react";
import { Link } from "react-router";
import { ProfileStory } from "./ProfileStory";
import { SceneContent } from "./SceneContent";
import { useChapterPlayback } from "./useChapterPlayback";
import type { Feature } from "./scenes";
import "./scenes.css";

export function FeatureScene({ feature, reducedMotion }: { feature: Feature; reducedMotion: boolean }) {
  const { id, name, copy, steps, links } = feature;
  const { ref, step, phase, selectStep, toggle, pause } = useChapterPlayback(reducedMotion, steps.length);
  const ToggleIcon = phase === "playing" ? Pause : Play;
  const controlLabel = phase === "playing" ? "暂停演示" : phase === "paused" ? "继续演示" : "播放演示";
  return <section ref={ref} id={id} className="campus-feature" tabIndex={-1} aria-labelledby={id + "-title"}
    data-phase={phase} data-entered={phase !== "ready" || undefined}>
    <div className="campus-width campus-feature-inner">
      <div className="campus-chapter-heading">
        <h2 id={id + "-title"}>{name}</h2>
        <p className="campus-promise">{copy}</p>
        <div className="campus-entries">
          {links.map(({ path, title }) => (
            <Link key={path} to={path}>{title}<ArrowUpRight aria-hidden="true" /></Link>
          ))}
        </div>
      </div>
      <div className="campus-demo" role="group" aria-label={name + "演示"}>
        <div className="campus-example"><span>{id === "mentor" ? "虚构导师示例" : "申请示例"}</span><span>青岚大学 · 交通学院夏令营</span></div>
        <div id={id + "-demo-stage"} className="campus-demo-stage" data-step={step}>
          {id === "profile" ? <ProfileStory step={step} onEditStart={pause} /> :
            <SceneContent id={id} step={step} />}
        </div>
        <div className="campus-demo-rail">
          <div className="campus-demo-steps" role="group" aria-label={name + "演示步骤"}>
            {steps.map((title, i) => <button className="campus-step" type="button" key={title}
              onClick={() => selectStep(i)} aria-controls={id + "-demo-stage"} aria-pressed={step === i}>{title}</button>)}
          </div>
          {!reducedMotion && <button className="campus-play" type="button" onClick={toggle} title={controlLabel}
            aria-label={name + "：" + controlLabel} aria-controls={id + "-demo-stage"}>
            <ToggleIcon size={15} aria-hidden="true" />
          </button>}
        </div>
      </div>
    </div>
  </section>;
}
