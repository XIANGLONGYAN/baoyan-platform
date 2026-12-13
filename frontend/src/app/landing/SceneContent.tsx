import { ArrowRight, Bell, BookOpen, BookmarkCheck, CalendarDays, Check, CheckCircle2, Circle, FileText, Link2, Mic, Search, Video } from "lucide-react";
import panel from "../../assets/brand/interview-practice.webp";
import type { Feature } from "./scenes";

const interests = [
  { name: "林老师", school: "示例甲大学 · 交通学院", field: "出行行为", evidence: "通勤方式选择与低碳交通" },
  { name: "周老师", school: "示例乙大学 · 城市规划系", field: "空间规划", evidence: "步行街区与公共空间设计" },
];

function MentorDemo({ step }: { step: number }) {
  return <div className="match-desk">
    <div className="match-query"><Search aria-hidden="true" />校园出行研究</div>
    <div className="match-pair">
      {interests.map((item, index) => <div className="match-person" key={item.name} data-chosen={step > 0 && index === 0}>
        <h3>{item.name}</h3><p>{item.school}</p>
        <strong>{item.field}</strong><p>{item.evidence}</p>
      </div>)}
    </div>
    <div key={step} className="scene-result">
      {step === 0 && <><BookOpen />导师档案 · 两个研究方向</>}
      {step === 1 && <><CheckCircle2 />林老师的研究与你做过的通勤问卷、碳排放分析相关。</>}
      {step === 2 && <blockquote>“组会上，老师会追问样本的选择依据。”<small>林老师 · 学生评价示例</small></blockquote>}
    </div>
  </div>;
}

const channels = ["院校官网", "微信公众号", "知乎", "小红书"];
function ResearchDemo({ step }: { step: number }) {
  return <div className="source-desk">
    <h3><Search />交通学院夏令营要交哪些材料？</h3>
    <div className="source-channels">{channels.map(source => <span key={source}>{source}</span>)}</div>
    <div className="source-headline">
      <div><small>学院官网 · 6 月 2 日</small><strong>夏令营报名通知</strong></div>
      {step > 0 && <span className="source-saved"><BookmarkCheck />已收藏</span>}
    </div>
    <div className="source-news" key={step}>
      {step === 0 && <><BookOpen /><div><small>小红书 · 个人经验</small><strong>我的申请材料准备清单</strong></div></>}
      {step === 1 && <><FileText /><div><small>收藏夹 · 申请参考</small><strong>已保存通知和原文链接</strong></div></>}
      {step === 2 && <><Bell /><div><small>消息速递 · 关注的学院有更新</small><strong>6 月 5 日补充通知：请上传成绩单</strong></div></>}
    </div>
  </div>;
}

function InterviewDemo({ step }: { step: number }) {
  return <div className="practice-desk" data-step={step}>
    <figure className="practice-room">
      <img src={panel} width="960" height="540" loading="lazy" alt="学生在台灯下参加模拟视频面试" />
      <figcaption><Video aria-hidden="true" />模拟面试</figcaption>
    </figure>
    <ol className="practice-transcript" aria-label="校园出行研究面试示例">
      <li>
        <strong>面试官</strong>
        <p>校园出行调查里，有些人没填出行方式。你怎么处理？</p>
      </li>
      <li className="practice-answer" hidden={step < 1}>
        <strong><Mic aria-hidden="true" />我</strong>
        <p>我先<mark>剔除漏答的问卷</mark>，再计算各种出行方式的占比。</p>
      </li>
      <li className="practice-followup" hidden={step < 2}>
        <strong>追问</strong>
        <p>如果漏答的人大多骑车，这样算出的骑行比例会偏高还是偏低？</p>
      </li>
    </ol>
  </div>;
}

function ApplicationDemo({ step }: { step: number }) {
  return <div className="calendar-desk">
    <div className="calendar-date"><CalendarDays /><span>六月</span><strong>18</strong><span>17:00 截止</span></div>
    <div className="calendar-items">
      <small>示例甲大学 · 交通学院</small><h3>夏令营申请</h3>
      <p><Check />报名表</p>
      <p>{step > 0 ? <Link2 /> : <Circle />}申请简历{step > 0 && <b>已关联</b>}</p>
      <p><Circle />成绩单</p>
      <div className="calendar-result" key={step}><ArrowRight />{["已记入申请日历", "已备齐 2 份材料", "还差一份成绩单"][step]}</div>
    </div>
  </div>;
}

export function SceneContent({ id, step }: { id: Exclude<Feature["id"], "profile">; step: number }) {
  switch (id) {
    case "mentor": return <MentorDemo step={step} />;
    case "research": return <ResearchDemo step={step} />;
    case "interview": return <InterviewDemo step={step} />;
    case "application": return <ApplicationDemo step={step} />;
  }
}
