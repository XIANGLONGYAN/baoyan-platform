import { useEffect, useSyncExternalStore } from "react";
import { ArrowDown, ArrowRight, ClipboardCheck, FileText, ListChecks, MessagesSquare } from "lucide-react";
import { Link } from "react-router";
import { BrandIdentity } from "../../shared/BrandIdentity";
import { CampusMap } from "./CampusMap";
import { FeatureScene } from "./FeatureScene";
import { experience, features } from "./scenes";
import "./landing.css";

const reduceQuery = "(prefers-reduced-motion: reduce)";
function subscribeMotion(change: () => void) {
  const query = window.matchMedia(reduceQuery);
  query.addEventListener("change", change);
  return () => query.removeEventListener("change", change);
}

const handoffs = [
  { icon: ClipboardCheck, name: "确认个人画像", line: "从问卷保存科研经历", target: "profile" },
  { icon: FileText, name: "准备申请简历", line: "将这段经历写进项目栏", target: "profile" },
  { icon: MessagesSquare, name: "练习面试追问", line: "结合简历解释样本和方法", target: "interview" },
  { icon: ListChecks, name: "关联申请清单", line: "把简历放入夏令营材料清单", target: "application" },
];

export default function PublicHome() {
  const reducedMotion = useSyncExternalStore(subscribeMotion, () => window.matchMedia(reduceQuery).matches, () => true);
  useEffect(() => {
    document.title = "研路 AI · 保研有问题，来问问研路 AI";
    const anchor = document.getElementById(window.location.hash.slice(1));
    if (anchor) anchor.scrollIntoView();
    else window.scrollTo(0, 0);
  }, []);
  return <div className="campus-home">
    <a className="skip-link" href="#main-content">跳到主要内容</a>
    <header className="campus-header">
      <div className="campus-width campus-bar">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <nav aria-label="主导航"><Link to="/" aria-current="page">首页</Link><Link to="/workspace">工作台<ArrowRight size={15} aria-hidden="true" /></Link></nav>
      </div>
    </header>
    <main id="main-content" tabIndex={-1}>
      <section className="campus-hero" aria-labelledby="campus-title">
        <CampusMap reducedMotion={reducedMotion} />
        <div className="campus-width campus-hero-inner">
          <h1 id="campus-title"><span>保研有问题，</span><span>来问问研路 AI</span></h1>
          <p>从梳理第一段科研经历，到提交最后一份申请。</p>
          <div className="campus-actions">
            <Link to="/workspace" className="campus-primary">进入工作台<ArrowRight aria-hidden="true" size={17} /></Link>
            <a href="#journey" className="campus-secondary">看功能演示<ArrowDown aria-hidden="true" size={17} /></a>
          </div>
        </div>
      </section>
      <nav className="campus-module-nav" aria-label="首页模块">
        <div className="campus-width">{features.map(({ id, icon: Icon, name }) =>
          <a key={id} href={"#" + id}><Icon size={17} aria-hidden="true" />{name}</a>)}</div>
      </nav>
      <section className="campus-story" id="journey" aria-labelledby="journey-title">
        <div className="campus-width">
          <div className="campus-story-intro">
            <div><p className="campus-kicker">示例学生 · 校园出行研究</p><h2 id="journey-title">一段经历，四次用到。</h2></div>
            <blockquote>{experience}</blockquote>
          </div>
          <ol className="campus-flow">{handoffs.map(({ icon: Icon, name, line, target }) =>
            <li key={name}><a href={"#" + target}><Icon size={19} aria-hidden="true" /><span><strong>{name}</strong><small>{line}</small></span></a></li>)}</ol>
        </div>
      </section>
      {features.map(feature => <FeatureScene key={feature.id} feature={feature} reducedMotion={reducedMotion} />)}
    </main>
    <footer className="campus-footer">
      <div className="campus-width">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <nav aria-label="页脚导航"><a href="#campus-title">返回顶部</a><Link to="/workspace">进入工作台<ArrowRight size={15} aria-hidden="true" /></Link></nav>
        <small>© {new Date().getFullYear()} 研路 AI</small>
      </div>
    </footer>
  </div>;
}
