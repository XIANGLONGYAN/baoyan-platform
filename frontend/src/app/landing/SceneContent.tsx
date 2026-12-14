import { ArrowRight, Bell, BookmarkCheck, CalendarDays, Check, Circle, FileText, FolderOpen, Link2, Mail, Mic, Search, Video } from "lucide-react";
import panel from "../../assets/brand/interview-practice.webp";
import type { Feature } from "./scenes";

const mentors = [
  { name: "林老师", school: "青岚大学 · 交通学院", field: "出行行为与低碳交通", match: "问卷数据能用于通勤方式选择建模" },
  { name: "周老师", school: "青岚大学 · 城市规划系", field: "步行街区与空间设计", match: "可补充步行路线和街区环境分析" },
];

function MentorDemo({ step }: { step: number }) {
  if (step === 2) return <article className="match-desk example-mail">
    <h3><Mail />联系草稿</h3>
    <p>致林老师　·　低碳出行方向夏令营咨询</p>
    <p>林老师您好！</p>
    <p>我在校园出行研究中清洗了 326 份问卷，发现不同通勤距离下，同学们选择骑行的比例差异很大。</p>
    <p>读到您关于通勤方式选择的研究，我想进一步了解，如何把自行车道的连通性纳入分析？</p>
    <div className="demo-file"><FileText />申请简历.pdf</div>
  </article>;
  return <div className="match-desk">
    <h3>{step ? "匹配比较" : "发现导师"}</h3>
    <div className="demo-query"><Search />{step ? "找研究校园通勤与碳排放的导师" : "青岚大学　·　城市交通"}</div>
    {step ? <table className="demo-comparison"><tbody>
      <tr><th>比较项</th>{mentors.map(m => <th key={m.name}>{m.name}</th>)}</tr>
      <tr><th>研究方向</th>{mentors.map(m => <td key={m.name}>{m.field}</td>)}</tr>
      <tr><th>契合分析</th>{mentors.map(m => <td key={m.name}>{m.match}</td>)}</tr>
    </tbody></table> : mentors.map(m => <div className="demo-mentor" key={m.name}>
      <strong>{m.name}</strong><div>{m.school}<p>{m.field}</p></div><BookmarkCheck aria-hidden="true" />
    </div>)}
  </div>;
}

function ResearchDemo({ step }: { step: number }) {
  if (step === 2) return <div className="source-desk">
    <h3><FolderOpen />收藏夹</h3>
    <div className="demo-bookmarks">
      <div><strong>全部收藏</strong><p>夏令营申请</p><p>导师论文</p></div>
      <div><strong>交通学院夏令营报名通知</strong><p>青岚大学交通学院 · 6 月 2 日</p>
        <blockquote>我的笔记<br />6 月 18 日 17:00 截止，记得补交盖章成绩单。</blockquote>
      </div>
    </div>
  </div>;
  if (step === 1) return <div className="source-desk">
    <h3><Bell />消息速递</h3>
    <div className="demo-notice"><time>06.05</time><div><strong>关于补交成绩单的通知</strong><p>交通学院 · 请在报名截止前上传盖章版成绩单。</p></div></div>
    <div className="demo-notice"><time>06.02</time><div><strong>交通学院夏令营报名通知</strong><p>青岚大学研究生院 · 报名通道已开放</p></div></div>
  </div>;
  return <div className="source-desk">
    <h3>经验搜集</h3>
    <div className="demo-query"><Search />青岚大学交通学院夏令营要交哪些材料？</div>
    <div className="demo-notice"><FileText /><div><strong>交通学院夏令营报名通知</strong><p>学院官网 · 报名表、个人简历和本科成绩单</p></div><BookmarkCheck /></div>
    <div className="demo-notice"><FileText /><div><strong>夏令营材料准备清单</strong><p>学生经验 · 提前向教务处申请盖章</p></div></div>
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
        <p>这 326 份问卷中，有些人没填出行方式。你怎么处理？</p>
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
      <small>青岚大学 · 交通学院</small><h3>夏令营申请</h3>
      <p><Check />报名表</p>
      <p>{step > 0 ? <Link2 /> : <Circle />}申请简历{step > 0 && <b>已关联</b>}</p>
      <p><Circle />成绩单</p>
      <div className="calendar-result" key={step}><ArrowRight />{["已记入申请日历", "已备齐 2 份材料", "待办 · 上传盖章成绩单"][step]}</div>
    </div>
  </div>;
}

export function SceneContent({ id, step }: { id: Exclude<Feature["id"], "profile">; step: number }) {
  switch (id) {
    case "mentor": return <MentorDemo key={step} step={step} />;
    case "research": return <ResearchDemo key={step} step={step} />;
    case "interview": return <InterviewDemo step={step} />;
    case "application": return <ApplicationDemo step={step} />;
  }
}
