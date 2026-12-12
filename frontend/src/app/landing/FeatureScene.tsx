import { useEffect, useRef, useState } from "react";
import { ArrowRight, ArrowUpRight, BookmarkCheck, CalendarDays, Check, ClipboardList, FileText, FolderOpen, Layers, Link2, Pause, Play, RotateCcw, Search, UserRound } from "lucide-react";
import { useInView } from "motion/react";
import { Link } from "react-router";
import { experience, type Feature } from "./scenes";

function SceneContent({ id, step, draft, onEdit }: {
  id: Feature["id"]; step: number; draft: string; onEdit: (value: string) => void;
}) {
  switch (id) {
    case "profile":
      return <>
        <h3>{step === 0 ? "科研经历 · 数据分析" : step === 1 ? "个人画像 · 已确认的经历" : "申请简历 · 项目经历"}</h3>
        {step === 2
          ? <label className="campus-field">简历草稿<textarea aria-label="示例简历中的科研经历" rows={3} value={draft} onChange={e => onEdit(e.target.value)} /></label>
          : <blockquote className="campus-quote">{experience}</blockquote>}
        {step === 1 && <p className="campus-note"><Check />已确认，将作为材料起草的依据</p>}
      </>;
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
        {step >= 1 && <div className="campus-speech is-answer"><small>示例学生</small>先区分漏答和无效样本，再比较剔除前后的出行比例。</div>}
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

const commands = {
  profile: ["确认这段经历", "用于申请材料"],
  mentor: ["核对同名候选", "展开已有评价"],
  research: ["收藏学院通知", "查看订阅更新"],
  interview: ["查看示例回答", "查看关联追问"],
  application: ["关联申请简历", "在日历中查看"],
};

export function FeatureScene({ feature, reducedMotion }: { feature: Feature; reducedMotion: boolean }) {
  const { id, name, icon: Icon, copy, steps, summaries, entry, action } = feature;
  const ref = useRef<HTMLDivElement>(null);
  const visible = useInView(ref, { amount: .45 });
  const [phase, setPhase] = useState<"ready" | "playing" | "paused" | "finished">("ready");
  const [step, setStep] = useState(0);
  const [draft, setDraft] = useState(experience);
  const [savedDraft, setSavedDraft] = useState(false);
  const [tabActive, setTabActive] = useState(() => !document.hidden);
  useEffect(() => {
    const change = () => setTabActive(!document.hidden);
    document.addEventListener("visibilitychange", change);
    return () => document.removeEventListener("visibilitychange", change);
  }, []);
  useEffect(() => {
    if (reducedMotion) {
      setPhase(value => value === "playing" ? "paused" : value);
      return;
    }
    if (!visible || !tabActive) return;
    if (phase === "ready") setPhase("playing");
    if (phase !== "playing") return;
    const timer = window.setTimeout(() => {
      setStep(step + 1);
      if (step + 1 === steps.length - 1) setPhase("finished");
    }, 3300);
    return () => window.clearTimeout(timer);
  }, [phase, reducedMotion, step, steps.length, tabActive, visible]);

  const selectStep = (next: number) => {
    setPhase(next === steps.length - 1 ? "finished" : "paused");
    setStep(next);
  };
  const toggle = () => {
    if (phase === "playing") { setPhase("paused"); return; }
    if (phase === "finished") { setStep(0); setSavedDraft(false); }
    setPhase("playing");
  };
  const StageIcon = [ClipboardList, Layers, FolderOpen][step];
  const ToggleIcon = phase === "playing" ? Pause : phase === "finished" ? RotateCcw : Play;
  const controlLabel = phase === "playing" ? "暂停演示" : phase === "finished" ? "重播演示" : phase === "paused" ? "继续演示" : "播放演示";
  return <section className="campus-feature" id={id} aria-labelledby={id + "-title"}>
    <div className="campus-width">
      <div className="campus-chapter-heading">
        <h2 id={id + "-title"}>{name}</h2>
        <div className="campus-entries">
          <Link to={entry}>{action}<ArrowUpRight aria-hidden="true" /></Link>
          {id === "interview" && <Link to="/interview/video">视频面试<ArrowUpRight aria-hidden="true" /></Link>}
        </div>
      </div>
      <div className="campus-feature-inner">
        <p className="campus-promise">{copy}</p>
        <div ref={ref} className="campus-demo">
          <div className="campus-demo-head">
            <span><Icon size={16} aria-hidden="true" />{name}演示</span>
            <small>示例学生</small>
          </div>
          <div className="campus-demo-steps" role="group" aria-label={name + "演示步骤"}>
            {steps.map((title, i) => <button className="campus-step" type="button" key={title}
              onClick={() => selectStep(i)} aria-pressed={step === i}>{title}</button>)}
          </div>
          <div className="campus-stage">
            <div className="campus-scene-content" key={step} aria-live={phase === "playing" ? "off" : "polite"}>
              <SceneContent id={id} step={step} draft={draft} onEdit={value => { setDraft(value); setSavedDraft(false); }} />
            </div>
            <div className="campus-controls">
              {step < 2 && <button className="campus-command" type="button" onClick={() => selectStep(step + 1)}>{commands[id][step]}<ArrowRight size={15} aria-hidden="true" /></button>}
              {step === 2 && id === "profile" && <button className="campus-command" type="button" onClick={() => setSavedDraft(true)}><Check size={15} aria-hidden="true" />{savedDraft ? "已暂存示例" : "保存示例修改"}</button>}
              {!reducedMotion && <button className="campus-play" type="button" onClick={toggle} aria-label={name + "：" + controlLabel}><ToggleIcon size={15} aria-hidden="true" />{controlLabel}</button>}
            </div>
          </div>
          {reducedMotion && <p className="campus-static"><StageIcon size={15} aria-hidden="true" />{summaries.join(" → ")}</p>}
        </div>
      </div>
    </div>
  </section>;
}
