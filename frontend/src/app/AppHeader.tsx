import PlatformConnections from '../modules/information-search/PlatformConnections';
import { BrandIdentity } from "../shared/BrandIdentity";
import { useEffect, useId, useRef, useState } from "react";
import { Link, NavLink, useLocation } from "react-router";
import { useQuery } from "@tanstack/react-query";
import { Bell, CircleHelp, LogOut, Menu, PawPrint, WifiOff } from "lucide-react";
import { useAuth } from "../modules/accounts/AuthProvider";
import { profileStatusQuery } from "../modules/profile-intake/api";
import { areas, locate, type Area } from "./areas";

/** 我的资料 opens the questionnaire until the user has entered it once (recorded server-side). */
function useAreaPath() {
  const status = useQuery({ ...profileStatusQuery, staleTime: 60_000, refetchOnWindowFocus: false });
  return (area: Area) =>
    area.tabs.some((tab) => tab.path === "/profile")
      ? status.data?.questionnaire_started === false ? "/application-profile" : "/profile"
      : area.path;
}

function AccountMenu({ accountName }: { accountName: string }) {
  const auth = useAuth();
  const [open, setOpen] = useState(false);
  const [pending, setPending] = useState(false);
  const [failed, setFailed] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const trigger = useRef<HTMLButtonElement>(null);
  const panelId = useId();
  useEffect(() => {
    if (!open) return;
    const outside = (event: PointerEvent) => { if (!root.current?.contains(event.target as Node)) setOpen(false); };
    const key = (event: KeyboardEvent) => { if (event.key === "Escape") { setOpen(false); trigger.current?.focus(); } };
    const focus = (event: FocusEvent) => { if (event.target instanceof Node && !root.current?.contains(event.target)) setOpen(false); };
    document.addEventListener("pointerdown", outside);
    document.addEventListener("keydown", key);
    document.addEventListener("focusin", focus);
    return () => {
      document.removeEventListener("pointerdown", outside);
      document.removeEventListener("keydown", key);
      document.removeEventListener("focusin", focus);
    };
  }, [open]);
  async function signOut() {
    setPending(true); setFailed(false);
    try { await auth.signOut(); } catch { setFailed(true); setPending(false); }
  }
  return (
    <div className="account-menu" ref={root}>
      <button ref={trigger} className="account-chip" type="button" aria-expanded={open} aria-controls={panelId}
        aria-label={`账号：${accountName}`} onClick={() => { setOpen((value) => !value); setFailed(false); }}>
        <span className="avatar" aria-hidden="true">{Array.from(accountName.trim())[0]?.toUpperCase() || "我"}</span>
        <span className="account-name">{accountName}</span>
      </button>
      <div className="account-menu-panel" id={panelId} hidden={!open}>
        <p className="account-menu-name">{accountName}</p>
        {auth.user?.email && <p className="account-menu-email">{auth.user.email}</p>}
        <button className="account-menu-logout" type="button" disabled={pending} onClick={() => void signOut()}>
          <LogOut size={16} aria-hidden="true" />{pending ? "正在退出…" : "退出登录"}
        </button>
        {failed && <p className="account-menu-error" role="alert">退出失败，请重试。</p>}
      </div>
    </div>
  );
}

export function Brand({ onNavigate }: { onNavigate?: () => void }) {
  return (
    <Link className="brand" to="/" aria-label="研路 AI首页" onClick={onNavigate}>
      <BrandIdentity />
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
      <NavLink to="/workspace" end onClick={onNavigate}>工作台</NavLink>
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
  unread,
  connectionFailed,
  onRetry,
  petHidden,
  onTogglePet,
  onOpenMenu,
  onOpenHelp,
}: {
  unread: number;
  connectionFailed: boolean;
  onRetry: () => void;
  petHidden: boolean;
  onTogglePet: () => void;
  onOpenMenu: () => void;
  onOpenHelp: () => void;
}) {
  const { pathname } = useLocation();
  const auth = useAuth();
  const [guideHost, setGuideHost] = useState<HTMLDivElement | null>(null);
  const profile = useQuery(profileStatusQuery);
  const accountName = profile.data?.latest?.basic?.name || auth.user?.email?.split('@')[0] || '我';
  const located = locate(pathname);
  const areaPath = useAreaPath();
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
    <><header className="app-header">
      <div className="app-header-bar">
        <button className="icon-button mobile-menu-trigger" type="button" aria-label="打开导航" onClick={onOpenMenu}>
          <Menu size={20} aria-hidden="true" />
        </button>
        <Brand />
        <nav aria-label="主要导航" className="primary-nav">
          <NavLink to="/workspace" end>工作台</NavLink>
          {areas.map((area) => (
            <Link key={area.title} to={areaPath(area)} aria-current={located?.area === area ? "true" : undefined}>
              {area.title}
            </Link>
          ))}
        </nav>
        <div className="header-actions">
          <PlatformConnections key={pathname} guideHost={guideHost} />
          {unread > 0 && (
            <Link to="/notices" className="header-notice" aria-label={`关注通知，${unread}条未读`}>
              <Bell size={18} aria-hidden="true" />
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
          <AccountMenu accountName={accountName} />
        </div>
      </div>
      {connectionFailed && (
        <div className="connection" role="status">
          <WifiOff size={18} aria-hidden="true" />
          <span>连接失败</span>
          <button onClick={onRetry} type="button">重试</button>
        </div>
      )}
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
    </header><div className="platform-guide-host" ref={setGuideHost} /></>
  );
}
