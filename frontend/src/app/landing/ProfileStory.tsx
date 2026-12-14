import { useState } from "react";
import { Check, FilePenLine, PencilLine } from "lucide-react";
import { experience } from "./scenes";
import "./profile-story.css";

const sheets = [
  { title: "入门问卷", label: "科研经历", heading: "你在这个项目里做了什么？", footer: "问卷草稿", icon: PencilLine },
  { title: "个人画像", label: "科研与实践", heading: "校园出行研究", footer: "科研经历已更新", icon: Check },
  { title: "申请简历", label: "项目经历", heading: "校园出行研究", footer: "申请简历 · v1", icon: FilePenLine },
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
            <span key={step}>{isResume ? draft + "\u200b" : experience}</span>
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
  </div>;
}
