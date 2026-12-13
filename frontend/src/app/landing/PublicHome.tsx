import { useEffect, useState, useSyncExternalStore } from "react";
import { ArrowRight, ArrowUpRight } from "lucide-react";
import { Link } from "react-router";
import { BrandIdentity } from "../../shared/BrandIdentity";
import { SchoolRibbon } from "./SchoolRibbon";
import { Ridge } from "./Ridge";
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
  const [paused, setPaused] = useState(false);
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
      <section className="campus-hero campus-cover" aria-labelledby="campus-title">
        <div className="campus-cover-plate">
          <Ridge paused={paused || reducedMotion} />
        </div>
        <div className="campus-cover-ink campus-width">
          <div className="campus-hero-inner">
            <p className="campus-kicker">保研工作手册</p>
            <h1 id="campus-title"><span>保研有问题，</span><span>来问问研路 <em>AI</em></span></h1>
            <p className="campus-lead">从梳理第一段科研经历，到提交最后一份申请。</p>
            <div className="campus-actions">
              <a href="#profile" className="campus-primary">看模块演示<ArrowRight aria-hidden="true" size={17} /></a>
              <Link to="/workspace" className="campus-secondary">进入工作台<ArrowUpRight aria-hidden="true" size={16} /></Link>
            </div>
          </div>
        </div>
      </section>
      <div className="campus-leaves">
        <SchoolRibbon reducedMotion={reducedMotion} paused={paused} onToggle={() => setPaused(value => !value)} />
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
      </div>
    </footer>
  </div>;
}
