import { useEffect, useSyncExternalStore } from "react";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import { BrandIdentity } from "../../shared/BrandIdentity";
import { SchoolRibbon } from "./SchoolRibbon";
import { FeatureScene } from "./FeatureScene";
import { features } from "./scenes";
import { useChapterPaging } from "./useChapterPaging";
import "./landing.css";
import "./cover-motion.css";

const reduceQuery = "(prefers-reduced-motion: reduce)";
function subscribeMotion(change: () => void) {
  const query = window.matchMedia(reduceQuery);
  query.addEventListener("change", change);
  return () => query.removeEventListener("change", change);
}

export default function PublicHome() {
  const home = useChapterPaging();
  const reducedMotion = useSyncExternalStore(subscribeMotion, () => window.matchMedia(reduceQuery).matches, () => true);
  useEffect(() => {
    document.title = "研路 AI · 保研有问题，来问问研路 AI";
    const hash = window.location.hash;
    const anchor = document.getElementById(hash.slice(1));
    if (!anchor) { window.scrollTo(0, 0); return; }
    // The route can mount while LoadingBoundary still hides it. Wait for layout.
    const observer = new ResizeObserver(() => {
      if (window.location.hash !== hash) { observer.disconnect(); return; }
      if (!anchor.getClientRects().length) return;
      observer.disconnect();
      anchor.scrollIntoView({ block: "start", behavior: "instant" });
    });
    observer.observe(anchor);
    return () => observer.disconnect();
  }, []);
  return <div ref={home} className="campus-home">
    <a className="skip-link" href="#main-content">跳到主要内容</a>
    <header className="campus-header">
      <div className="campus-width campus-bar">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <nav aria-label="主导航"><Link to="/" aria-current="page">首页</Link><a href="#profile">模块演示</a><Link to="/workspace">工作台<ArrowUpRight size={15} aria-hidden="true" /></Link></nav>
      </div>
    </header>
    <main id="main-content" tabIndex={-1}>
      <section className="campus-hero campus-cover campus-width" aria-labelledby="campus-title">
        <div className="campus-cover-plate">
          <img className="campus-photo" src={import.meta.env.BASE_URL + "assets/paper/old-library.webp"} alt="" width="1177" height="757" fetchPriority="high" />
        </div>
        <div className="campus-cover-ink">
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
        </div>
      </section>
      <div className="campus-leaves">
        <div className="campus-width"><SchoolRibbon reducedMotion={reducedMotion} /></div>
        <nav className="campus-module-nav campus-width" aria-label="首页模块">
          {features.map(({ id, name }) => <a key={id} href={"#" + id}>{name}<ArrowUpRight size={14} aria-hidden="true" /></a>)}
        </nav>
        {features.map(feature => <FeatureScene key={feature.id} feature={feature} reducedMotion={reducedMotion} />)}
      </div>
    </main>
    <footer tabIndex={-1} className="campus-footer">
      <div className="campus-width">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <nav aria-label="页脚导航"><a href="#campus-title">返回顶部</a><Link to="/workspace">进入工作台<ArrowRight size={15} aria-hidden="true" /></Link></nav>
        <small>© {new Date().getFullYear()} 研路 AI</small>
        <small className="campus-credits" id="photo-credit">老图书馆摄影 <a href="https://commons.wikimedia.org/wiki/File:View_of_the_Old_Library.jpg">Nxzhang17</a> · 双色改编，<a href="https://creativecommons.org/licenses/by-sa/4.0/">CC BY-SA 4.0</a></small>
      </div>
    </footer>
  </div>;
}
