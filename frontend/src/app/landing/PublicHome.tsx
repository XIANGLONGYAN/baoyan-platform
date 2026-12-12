import { useEffect, useSyncExternalStore } from "react";
import { ArrowRight, ArrowUpRight, ClipboardCheck, FileText, ListChecks, MessagesSquare } from "lucide-react";
import { Link } from "react-router";
import { BrandIdentity } from "../../shared/BrandIdentity";
import { SchoolRibbon } from "./SchoolRibbon";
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
        <nav aria-label="主导航"><Link to="/" aria-current="page">首页</Link><a href="#profile">模块演示</a><Link to="/workspace">工作台<ArrowUpRight size={15} aria-hidden="true" /></Link></nav>
      </div>
    </header>
    <main id="main-content" tabIndex={-1}>
      <div className="campus-width">
        <section className="campus-hero" aria-labelledby="campus-title">
          <img className="campus-photo" src={import.meta.env.BASE_URL + "assets/paper/old-library.webp"} alt="" width="1177" height="757" fetchPriority="high" />
          <div className="campus-hero-inner">
            <p className="campus-kicker">保研工作手册</p>
            <h1 id="campus-title"><span>保研有问题，</span><span>来问问研路 <em>AI</em></span></h1>
            <p className="campus-lead">从梳理第一段科研经历，到提交最后一份申请。</p>
            <div className="campus-actions">
              <a href="#profile" className="campus-primary">看模块演示<ArrowRight aria-hidden="true" size={17} /></a>
              <Link to="/workspace" className="campus-secondary">进入工作台<ArrowUpRight aria-hidden="true" size={16} /></Link>
            </div>
          </div>
          <span className="campus-seal" aria-hidden="true">研<br />路</span>
          <a className="campus-photo-caption" href="#photo-credit">清华大学老图书馆</a>
        </section>
        <SchoolRibbon reducedMotion={reducedMotion} />
      </div>
      <FeatureScene feature={features[0]} reducedMotion={reducedMotion} />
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
      <nav className="campus-module-nav campus-width" aria-label="首页模块">
        {features.map(({ id, name }) => <a key={id} href={"#" + id}>{name}<ArrowUpRight size={14} aria-hidden="true" /></a>)}
      </nav>
      {features.slice(1).map(feature => <FeatureScene key={feature.id} feature={feature} reducedMotion={reducedMotion} />)}
    </main>
    <footer className="campus-footer">
      <div className="campus-width">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <nav aria-label="页脚导航"><a href="#campus-title">返回顶部</a><Link to="/workspace">进入工作台<ArrowRight size={15} aria-hidden="true" /></Link></nav>
        <small>© {new Date().getFullYear()} 研路 AI</small>
        <small className="campus-credits" id="photo-credit">老图书馆摄影 <a href="https://commons.wikimedia.org/wiki/File:View_of_the_Old_Library.jpg">Nxzhang17</a> · 双色改编，<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a></small>
      </div>
    </footer>
  </div>;
}
