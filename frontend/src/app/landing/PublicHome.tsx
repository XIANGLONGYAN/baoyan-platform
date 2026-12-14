import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { ArrowDown, ArrowRight, ArrowUpRight, Menu, X } from "lucide-react";
import { Link } from "react-router";
import desk from "../../assets/brand/application-desk.webp";
import mobileDesk from "../../assets/brand/application-desk-mobile.webp";
import { BrandIdentity } from "../../shared/BrandIdentity";
import { FeatureScene } from "./FeatureScene";
import { features } from "./scenes";
import { useChapterPaging } from "./useChapterPaging";
import "./landing.css";
import "./cover.css";

const reduceQuery = "(prefers-reduced-motion: reduce)";
function subscribeMotion(change: () => void) {
  const query = window.matchMedia(reduceQuery);
  query.addEventListener("change", change);
  return () => query.removeEventListener("change", change);
}

export default function PublicHome() {
  const home = useChapterPaging();
  const [expanded, setExpanded] = useState(false);
  const toggleMenu = useRef<HTMLButtonElement>(null);
  const closeMenu = () => setExpanded(false);
  const reducedMotion = useSyncExternalStore(subscribeMotion, () => window.matchMedia(reduceQuery).matches, () => true);
  useEffect(() => {
    document.title = "研路 AI · 你的全程保研搭子";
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
  return <div ref={home} className="campus-home" id="home">
    <a className="skip-link" href="#main-content">跳到主要内容</a>
    <header className="campus-header" onKeyDown={event => {
      if (expanded && event.key === "Escape") { closeMenu(); toggleMenu.current?.focus(); }
    }} onBlur={event => { if (!event.currentTarget.contains(event.relatedTarget)) closeMenu(); }}>
      <div className="campus-width campus-bar">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <button className="campus-menu-toggle" ref={toggleMenu} type="button"
          aria-controls="home-navigation" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {expanded ? <X aria-hidden="true" /> : <Menu aria-hidden="true" />}导航
        </button>
        <nav id="home-navigation" aria-label="主导航" data-open={expanded}>
          <Link to="/workspace" onClick={closeMenu}>工作台</Link>
          {features.map(({ id, name, path }) => <Link key={id} to={path} onClick={closeMenu}>{name}</Link>)}
        </nav>
        <Link to="/workspace" className="campus-workspace">进入工作台<ArrowUpRight size={17} aria-hidden="true" /></Link>
      </div>
    </header>
    <main id="main-content" tabIndex={-1}>
      <section className="campus-cover" aria-labelledby="campus-title">
        <picture>
          <source media="(max-width: 600px), (max-width: 990px) and (max-aspect-ratio: 4/5)" srcSet={mobileDesk} />
          <img src={desk} width="2400" height="1233" fetchPriority="high" alt="研路工作台示例，消息中心列出给林老师发简历、上传盖章成绩单、6 月 18 日夏令营申请截止和面试练习" />
        </picture>
        <div className="campus-width campus-cover-ink">
          <h1 id="campus-title"><BrandIdentity wordmark /></h1>
          <p className="campus-slogan">你的全程<span>保研搭子</span></p>
          <p className="campus-lead">一起查通知、找导师、改简历，<br />陪你练面试，记住每所学校的截止日。</p>
          <div className="campus-actions">
            <Link to="/workspace" className="campus-primary">开始准备<ArrowRight aria-hidden="true" size={18} /></Link>
            <a href="#profile" className="campus-secondary">看模块演示<ArrowDown aria-hidden="true" size={17} /></a>
          </div>
        </div>
      </section>
      <nav className="campus-module-nav" aria-label="首页模块">
        {features.map(({ id, icon: Icon, name }) =>
          <a key={id} href={"#" + id}>
            <Icon aria-hidden="true" strokeWidth={1.6} />
            <strong>{name}</strong>
          </a>)}
      </nav>
      {features.map(feature => <FeatureScene key={feature.id} feature={feature} reducedMotion={reducedMotion} />)}
    </main>
    <footer tabIndex={-1} className="campus-footer">
      <div className="campus-width">
        <Link to="/" className="campus-brand" aria-label="研路 AI 首页"><BrandIdentity /></Link>
        <nav aria-label="页脚导航"><a href="#home">返回顶部</a><Link to="/workspace">进入工作台<ArrowRight size={15} aria-hidden="true" /></Link></nav>
        <small>© {new Date().getFullYear()} 研路 AI</small>
      </div>
    </footer>
  </div>;
}
