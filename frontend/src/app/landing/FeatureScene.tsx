import { ArrowUpRight, BookmarkCheck, CalendarDays, Check, FileText, Link2, Pause, Play, RotateCcw, Search, UserRound } from "lucide-react";
import { Link } from "react-router";
import { ProfileStory } from "./ProfileStory";
import { useChapterPlayback } from "./useChapterPlayback";
import type { Feature } from "./scenes";

type OtherFeature = Exclude<Feature, { id: "profile" }>;

function SceneContent({ id, step }: { id: OtherFeature["id"]; step: number }) {
  switch (id) {
    case "mentor":
      return <>
        <h3>{step === 0 ? "按姓名发现导师" : step === 1 ? "选择对应的院系和研究方向" : "林老师 · 已有评价"}</h3>
        {step === 0 && <p className="campus-query"><Search />林老师</p>}
        {step < 2 ? <ul className="campus-ledger">
          <li className={step === 1 ? "is-selected" : ""}><span className="campus-row-icon"><UserRound /></span><div><strong>林老师 · 示例甲大学</strong><small>交通学院 · 出行行为与城市交通</small></div>{step === 1 && <Check />}</li>
          <li><span className="campus-row-icon"><UserRound /></span><div><strong>林老师 · 示例乙大学</strong><small>计算机学院 · 计算机视觉</small></div></li>
        </ul> : <>
          <p className="campus-source">示例甲大学 · 交通学院</p>
          <blockquote className="campus-quote">组会讨论时，会请学生说明样本如何选取，以及依据是什么。</blockquote>
          <p className="campus-note"><UserRound />示例评价 · 学生个人经历</p>
        </>}
      </>;
    case "research":
      return <>
        <h3>{["交通方向夏令营需要准备哪些材料？", "收藏夹 · 申请参考", "消息速递 · 已关注的来源"][step]}</h3>
        {step === 0 ? <ul className="campus-ledger">
          <li><span className="campus-source-tag">公告</span><div><strong>交通学院夏令营报名通知</strong><small>学院官网 · 招生公告</small></div></li>
          <li><span className="campus-source-tag">经验</span><div><strong>我的材料准备清单</strong><small>学生经验 · 个人分享</small></div></li>
        </ul> : step === 1 ? <>
          <div className="campus-file"><BookmarkCheck /><div><strong>交通学院夏令营报名通知</strong><small>原文出处 · 学院官网</small></div></div>
          <p className="campus-note"><Check />已加入收藏夹</p>
        </> : <>
          <p className="campus-source">关注来源 · 交通学院</p>
          <div className="campus-file"><FileText /><div><strong>夏令营补充材料说明</strong><small>学院发布了与报名相关的新通知</small></div></div>
        </>}
      </>;
    case "interview":
      return <>
        <h3>校园出行研究 · 文字面试</h3>
        {step === 0 && <p className="campus-source"><FileText />提问依据 · 申请简历</p>}
        {step < 2 && <div className="campus-speech"><small>面试官</small>在校园出行问卷中，你怎么处理缺失值？</div>}
        {step >= 1 && <div className="campus-speech is-answer"><small>回答</small>先区分漏答和无效样本，再比较剔除前后的出行比例。</div>}
        {step === 2 && <div className="campus-speech"><small>面试官 · 追问</small>如果漏答主要来自骑行的同学，直接剔除会带来什么偏差？</div>}
      </>;
    case "application":
      return <>
        <h3>{step === 2 ? "六月申请日历" : "交通学院 · 暑期夏令营"}</h3>
        {step === 0 ? <>
          <p className="campus-source">报名截止</p>
          <div className="campus-file"><CalendarDays /><div><strong>6 月 18 日　17:00</strong><small>交通学院 · 暑期夏令营</small></div></div>
        </> : step === 1 ? <>
          <p className="campus-source">材料清单</p>
          <div className="campus-file"><Link2 /><div><strong>申请简历</strong><small>已关联 · 包含校园出行研究经历</small></div></div>
        </> : <div className="campus-date-entry">
          <span className="campus-date"><small>六月</small><strong>18</strong></span>
          <div><strong>夏令营报名截止</strong><p>17:00 · 交通学院</p><small>下一项待办 · 核对并提交申请简历</small></div>
        </div>}
      </>;
  }
}

export function FeatureScene({ feature, reducedMotion }: { feature: Feature; reducedMotion: boolean }) {
  const { id, name, icon: Icon, copy, steps, summaries, entry, action } = feature;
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
          <Link to={entry}>{action}<ArrowUpRight aria-hidden="true" /></Link>
          {id === "interview" && <Link to="/interview/video">视频面试<ArrowUpRight aria-hidden="true" /></Link>}
        </div>
      </div>
      <div className="campus-demo" role="group" aria-label={name + "演示"}>
        <div id={id + "-demo-stage"} className="campus-demo-stage">
          {id === "profile" ? <ProfileStory step={step} onEditStart={pause} /> :
            <div className="campus-sheet">
              <div className="campus-sheet-heading"><Icon size={16} aria-hidden="true" />{steps[step]}</div>
              <div className="campus-scene-content" key={step}><SceneContent id={id} step={step} /></div>
            </div>}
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
