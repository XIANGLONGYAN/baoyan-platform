import PlatformConnections from '../modules/information-search/PlatformConnections';
import bumiluImage from "../assets/bumilu.png";
import { useEffect, useRef } from "react";
import { Link, NavLink, useLocation } from "react-router";
import { Bell, CircleHelp, Menu, PawPrint, WifiOff } from "lucide-react";
import { areas, locate } from "./areas";

export function Brand({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <Link className="brand" to="/" aria-label="研路 AI首页" onClick={onNavigate}>
      <span className="brand-mark">
        <img src={bumiluImage} alt="" />
      </span>
      <span className="brand-name">研路 AI</span>
    </Link>
  );
}

/** Full list of areas and their pages, for the phone drawer. */
export function DrawerNavigation({ onNavigate }: { onNavigate: () => void }) {
  const { pathname } = useLocation();
  const current = locate(pathname)?.tab.path;
  return (
    <nav aria-label="主要导航" className="drawer-nav">
      <NavLink to="/" end onClick={onNavigate}>首页</NavLink>
      {areas.map((area) => (
        <div className="drawer-group" key={area.title}>
          <h3>{area.title}</h3>
          {area.tabs.map((tab) => (
            <Link key={tab.path} to={tab.path} onClick={onNavigate}
              aria-current={current === tab.path ? "page" : undefined}>
              {tab.title}
            </Link>
          ))}
        </div>
      ))}
    </nav>
  );
}

export default function AppHeader({
  accountName,
  unread,
  connectionFailed,
  onRetry,
  petHidden,
  onTogglePet,
  onOpenMenu,
  onOpenHelp,
}: {
  accountName: string;
  unread: number;
  connectionFailed: boolean;
  onRetry: () => void;
  petHidden: boolean;
  onTogglePet: () => void;
  onOpenMenu: () => void;
  onOpenHelp: () => void;
}) {
  const { pathname } = useLocation();
  const located = locate(pathname);
  const tabs = located && located.area.tabs.length > 1 ? located.area.tabs : null;
  const tabRow = useRef<HTMLDivElement>(null);
  // On narrow screens the tab row scrolls; keep the current tab in view.
  useEffect(() => {
    const row = tabRow.current, active = row?.querySelector<HTMLElement>("a.active");
    if (!row || !active || row.scrollWidth <= row.clientWidth) return;
    const box = row.getBoundingClientRect(), tab = active.getBoundingClientRect();
    row.scrollLeft += tab.left - box.left - (box.width - tab.width) / 2;
  }, [pathname]);
  return (
    <header className="app-header">
      <div className="app-header-bar">
        <button className="icon-button mobile-menu-trigger" type="button" aria-label="打开导航" onClick={onOpenMenu}>
          <Menu size={21} aria-hidden="true" />
        </button>
        <Brand />
        <nav aria-label="主要导航" className="primary-nav">
          <NavLink to="/" end>首页</NavLink>
          {areas.map((area) => (
            <Link key={area.title} to={area.path} aria-current={located?.area === area ? "true" : undefined}>
              {area.title}
            </Link>
          ))}
        </nav>
        <div className="header-actions">
          <PlatformConnections key={pathname} />
          {connectionFailed && (
            <div className="connection" role="status">
              <WifiOff size={16} aria-hidden="true" />
              <span>连接失败</span>
              <button onClick={onRetry} type="button">重试</button>
            </div>
          )}
          {unread > 0 && (
            <Link to="/notices" className="header-notice" aria-label={`关注通知，${unread}条未读`}>
              <Bell size={15} aria-hidden="true" />
              <span>新通知 {unread}</span>
            </Link>
          )}
          <button className="icon-button" type="button" aria-pressed={!petHidden}
            aria-label={petHidden ? "唤回不迷鹿" : "隐藏不迷鹿"} title={petHidden ? "唤回不迷鹿" : "隐藏不迷鹿"}
            onClick={onTogglePet}>
            <PawPrint size={18} aria-hidden="true" />
          </button>
          <button className="icon-button help-trigger" type="button" aria-label="使用说明" title="使用说明" onClick={onOpenHelp}>
            <CircleHelp size={18} aria-hidden="true" />
          </button>
          <Link to="/profile" className="account-chip" aria-label={`个人资料：${accountName}`}>
            <span className="avatar" aria-hidden="true">{Array.from(accountName.trim())[0]?.toUpperCase() || "我"}</span>
            <span className="account-name">{accountName}</span>
          </Link>
        </div>
      </div>
      {tabs && (
        <nav className="section-tabs" aria-label={`${located!.area.title}内的功能`}>
          <div className="section-tabs-inner" ref={tabRow}>
            {tabs.map((tab) => (
              <Link key={tab.path} to={tab.path} className={located!.tab.path === tab.path ? "active" : ""}
                aria-current={located!.tab.path === tab.path ? "page" : undefined}>
                {tab.title}
              </Link>
            ))}
          </div>
        </nav>
      )}
    </header>
  );
}
