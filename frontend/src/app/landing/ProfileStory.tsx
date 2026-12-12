import { useState } from "react";
import { Check, FilePenLine, PencilLine } from "lucide-react";
import { experience } from "./scenes";
import "./profile-story.css";

const sheets = [
  { title: "入门问卷", label: "科研经历", heading: "你在这个项目里做了什么？", footer: "校园出行研究 · 问卷原稿", icon: PencilLine },
  { title: "个人画像", label: "科研与实践", heading: "校园出行研究", footer: "核对原文，存入个人画像", icon: Check },
  { title: "申请简历", label: "项目经历", heading: "校园出行研究", footer: "简历草稿 · 可编辑", icon: FilePenLine },
] as const;

export function ProfileStory({ step, onEditStart }: { step: number; onEditStart: () => void }) {
  const [draft, setDraft] = useState<string>(experience);
  const [savedDraft, setSavedDraft] = useState<string | null>(null);
  const sheet = sheets[step];
  const FootIcon = sheet.icon;
  const isResume = step === 2;

  return <div className="profile-desk" data-step={step}>
    <div className="profile-stack">
      <article className="profile-document" aria-label={sheet.title + "演示"}>
        <div className="profile-masthead"><h3>{sheet.title}</h3></div>
        <div className="profile-fields">
          <span className="profile-field-label">{sheet.label}</span>
          <h4>{sheet.heading}</h4>
          <span className="profile-annotation" aria-hidden={step !== 1}>已确认</span>
        </div>
        <div className="profile-writing">
          <p className="profile-sentence" aria-hidden={isResume || undefined}>
            <span>{isResume ? draft + "\u200b" : experience}</span>
          </p>
          {isResume && <textarea className="profile-revision" aria-label="示例简历中的科研经历"
            rows={2} value={draft} onFocus={onEditStart} onChange={event => setDraft(event.target.value)} />}
        </div>
        <div className="profile-foot">
          <span><FootIcon aria-hidden="true" size={15} />{sheet.footer}</span>
          {isResume && <button type="button" className="profile-save" onClick={() => setSavedDraft(draft)}>
            <Check size={14} aria-hidden="true" />{draft === savedDraft ? "已暂存示例" : "保存示例修改"}
          </button>}
        </div>
      </article>
    </div>
    <p className="campus-next-uses profile-uses" aria-hidden={!isResume} inert={!isResume}>
      用这段经历<a href="#interview">练习面试追问</a>，或将简历<a href="#application">关联到申请清单</a>。
    </p>
  </div>;
}
