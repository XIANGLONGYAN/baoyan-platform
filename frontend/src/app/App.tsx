import bumiluImage from "../assets/bumilu.png";
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, NavLink, Route, Routes, useLocation } from "react-router";
import {
  BookOpen,
  CircleHelp,
  Home,
  Menu,
  PawPrint,
  UserRound,
  WifiOff,
} from "lucide-react";
import { useCapabilities } from "../modules/xiaohongshu/api";
import { checkFollowing, followingFeed } from "../modules/notices/api";
import { Dialog } from "../shared/Dialog";
import HomePage from "./HomePage";
import Bumilu, { initialPetHidden } from "./Bumilu";
import {
  navigationGroups,
  currentFeature,
  sectionFor,
  navigationPath,
} from "./navigation";
import { AuthBoundary, useAuth } from "../modules/accounts/AuthProvider";
import "../modules/accounts/accounts.css";

const AuthPage = lazy(() => import("../modules/accounts/AuthPage"));
const ProfilePage = lazy(() => import("../modules/accounts/ProfilePage"));
const MessagesPage = lazy(() => import('../modules/information-library/MessagesPage'));
const UnifiedSearchPage = lazy(() => import('../modules/information-search/UnifiedSearchPage'));
const LibraryPage = lazy(() => import('../modules/information-library/LibraryPage'));
const ResearchPage = lazy(() => import("../modules/xiaohongshu/ResearchPage"));
const IntakePage = lazy(() => import("../modules/profile-intake/IntakePage"));
const IntentsPage = lazy(() => import("../modules/mentor-intents/IntentsPage"));
const MentorLibraryPage = lazy(() => import("../modules/mentor-library/LibraryPage"));
const MentorLibraryMatching = lazy(() => import("../modules/mentor-library/MatchingPage"));
const MentorPage = lazy(() => import("../modules/mentor-matching/MentorPage"));
const ReviewPage = lazy(() => import("../modules/resume-review/ReviewPage"));
const OutreachPage = lazy(
  () => import("../modules/mentor-outreach/OutreachPage"),
);
const ReadingPage = lazy(() => import("../modules/reading/ReadingPage"));
const NoticesPage = lazy(() => import("../modules/notices/NoticesPage"));
const CalendarPage = lazy(() => import("../modules/applications/CalendarPage"));
const ApplicationsPage = lazy(
  () => import("../modules/applications/ApplicationsPage"),
);
const InterviewPage = lazy(() => import("../modules/interview/InterviewPage"));
const DiscoveryPage = lazy(
  () => import("../modules/mentor-discovery/DiscoveryPage"),
);
const MaterialsPage = lazy(() => import("../modules/materials/MaterialsPage"));

function Brand() {
  return (
    <Link className="brand" to="/" aria-label="研路 AI首页">
      <span className="brand-mark">
        <img src={bumiluImage} alt="" />
      </span>
      <span>研路 AI</span>
    </Link>
  );
}

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  const location = useLocation();
  return (
    <nav aria-label="主要导航" className="navigation">
      <NavLink to="/" end onClick={onNavigate}>
        <Home size={18} aria-hidden="true" />
        <span>工作台</span>
      </NavLink>
      {navigationGroups.map((group) => (
        <div className="nav-group" key={group.title}>
          <p className="nav-label">{group.title}</p>
          {group.items.map((item) => (
            <Link
              key={item.path}
              aria-current={
                navigationPath(location.pathname) === item.path
                  ? "page"
                  : undefined
              }
              to={item.path}
              onClick={onNavigate}
              className={
                navigationPath(location.pathname) === item.path ? "active" : ""
              }
            >
              <item.icon size={17} strokeWidth={1.7} aria-hidden="true" />
              <span>{item.title}</span>
            </Link>
          ))}
        </div>
      ))}
    </nav>
  );
}

function Workbench() {
  const auth = useAuth();
  const location = useLocation();
  const initialPath = useRef(location.pathname);
  const [menuOpen, setMenuOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const [petHidden, setPetHidden] = useState(initialPetHidden);
  const connection = useCapabilities();
  const cache = useQueryClient();
  const followingNews = useQuery({ queryKey: ['following-feed'], queryFn: followingFeed, enabled: auth.status === 'authenticated', refetchInterval: 15000 });
  useEffect(() => {
    if (auth.status !== 'authenticated') return;
    let current = true;
    // AuthProvider revalidates the session on focus/visibility changes too.
    void checkFollowing().then(result => {
      if (current) cache.setQueryData(['notice-following'], result);
    }).catch(() => {
      if (current) void cache.invalidateQueries({ queryKey: ['notice-following'] });
    });
    return () => { current = false; };
  }, [auth.status, auth.user?.id, cache]);
  const pageTitle =
    currentFeature(location.pathname)?.title ||
    (location.pathname === "/" ? "工作台" : "页面未找到");

  useEffect(() => {
    document.title = `${pageTitle} · 研路 AI`;
    if (initialPath.current !== location.pathname) {
      initialPath.current = location.pathname;
      window.scrollTo({ top: 0 });
      requestAnimationFrame(() =>
        document.getElementById("main-content")?.focus({ preventScroll: true }),
      );
    }
  }, [location.pathname, pageTitle]);

  return (
    <div className="app-shell">
      <a className="skip-link" href="#main-content">
        跳到主要内容
      </a>
      <aside className="sidebar">
        <Brand />
        <Navigation />
        <div className="sidebar-bottom">
          <Link to="/profile" className="sidebar-account">
            <UserRound size={17} aria-hidden="true" />
            <span>{auth.user?.display_name || auth.user?.email}</span>
          </Link>
          <button
            className="help-button"
            type="button"
            onClick={() => setHelpOpen(true)}
          >
            <CircleHelp size={17} aria-hidden="true" />
            使用说明
          </button>
        </div>
      </aside>
      <div className="app-body">
        <header className="topbar">
          <button
            className="icon-button mobile-menu-trigger"
            type="button"
            aria-label="打开导航"
            onClick={() => setMenuOpen(true)}
          >
            <Menu size={21} aria-hidden="true" />
          </button>
          <div className="breadcrumb">
            <span>{pageTitle}</span>
          </div>
          <div className="topbar-actions">
            {!!followingNews.data?.unread && <Link to="/notices" className="text-link" aria-label={`关注通知，${followingNews.data.unread}条未读`}>新通知 {followingNews.data.unread}</Link>}
            <button
              className="pet-toggle"
              type="button"
              aria-pressed={!petHidden}
              aria-label={petHidden ? "唤回不迷鹿" : "隐藏不迷鹿"}
              onClick={() => setPetHidden((value) => !value)}
            >
              <PawPrint size={16} aria-hidden="true" />
              <span>{petHidden ? "唤回不迷鹿" : "不迷鹿"}</span>
            </button>
            {connection.isError && (
              <div className="connection" role="status">
                <WifiOff size={16} aria-hidden="true" />
                <span>连接失败</span>
                <button onClick={() => connection.refetch()} type="button">
                  重试
                </button>
              </div>
            )}
          </div>
        </header>
        <main className="main-content" id="main-content" tabIndex={-1}>
          {sectionFor(location.pathname) && (
            <nav className="module-sections" aria-label="模块内功能">
              {sectionFor(location.pathname)!.map((item) => (
                <Link key={item.path} to={item.path}
                  aria-current={currentFeature(location.pathname)?.path === item.path ? "page" : undefined}
                  className={currentFeature(location.pathname)?.path === item.path ? "active" : ""}>
                  {item.title}
                </Link>
              ))}
            </nav>
          )}
          <Suspense
            fallback={
              <div className="page-loading" role="status">
                正在打开页面…
              </div>
            }
          >
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="/application-profile" element={<IntakePage />} />
              <Route path="/mentor-intents" element={<IntentsPage />} />
              <Route path="/mentor-library" element={<MentorLibraryPage />} />
              <Route path="/mentor-library/mentors/:mentorId" element={<MentorLibraryPage />} />
              <Route path="/mentor-library/matching" element={<MentorLibraryMatching />} />
              <Route path="/mentor-matching" element={<MentorPage />} />
              <Route path="/mentor-outreach" element={<OutreachPage />} />
              <Route path="/mentor-discovery" element={<DiscoveryPage />} />
              <Route path="/reading" element={<ReadingPage />} />
              <Route path="/notices" element={<NoticesPage />} />
              <Route path="/applications" element={<ApplicationsPage />} />
              <Route path="/calendar" element={<CalendarPage />} />
              <Route path="/interview" element={<InterviewPage />} />
              <Route
                path="/interview/video"
                element={
                  <section className="video-preview">
                    <h1>视频面试</h1>
                    <p>视频模拟面试正在准备中。</p>
                    <Link className="button button--primary" to="/interview">
                      开始文字面试
                    </Link>
                  </section>
                }
              />
              <Route path="/resume-review" element={<ReviewPage />} />
              <Route path="/materials" element={<MaterialsPage />} />
              <Route path="/research/messages" element={<MessagesPage />} />
              <Route path="/research/unified" element={<UnifiedSearchPage />} />
              <Route path="/research/library" element={<LibraryPage />} />
              <Route path="/research" element={<ResearchPage />} />
              <Route path="/research/:taskId" element={<ResearchPage />} />
              <Route
                path="*"
                element={
                  <div className="not-found">
                    <h1>这个页面还不存在</h1>
                    <p>回到首页，选择已经接入的功能。</p>
                    <Link className="button button--primary" to="/">
                      返回首页
                    </Link>
                  </div>
                }
              />
            </Routes>
          </Suspense>
        </main>
      </div>
      <Bumilu hidden={petHidden} onHide={() => setPetHidden(true)} />
      <Dialog
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        title="研路 AI"
        className="navigation-dialog"
      >
        <Navigation onNavigate={() => setMenuOpen(false)} />
        <button
          className="help-button"
          type="button"
          onClick={() => {
            setMenuOpen(false);
            setHelpOpen(true);
          }}
        >
          <CircleHelp size={17} aria-hidden="true" />
          使用说明
        </button>
      </Dialog>
      <Dialog
        open={helpOpen}
        onClose={() => setHelpOpen(false)}
        title="使用说明"
      >
        <div className="help-copy">
          <p>
            从导航选择我的资料、导师推荐、信息搜集、面试准备或申请与进度，再进入具体功能。
          </p>
          <h3>不迷鹿</h3>
          <p>
            点击角落的小鹿查看当前页面帮助和调研进度。可以拖动、收起或隐藏，也可以从顶部唤回。
          </p>
          <h3>查看资料来源</h3>
          <p>
            输入问题即可调研并查看来源。也可以选择「自己指定关键词」查找原文，并按需生成总结。
          </p>
          <h3>留意资料的完整性</h3>
          <p>
            采集会保留可读取的正文与出处。图片需要在图文与扫描件页面单独选择读取，招生要求请核对院校官方通知。
          </p>
        </div>
      </Dialog>
    </div>
  );
}

export default function App() {
  return (
    <Suspense
      fallback={
        <div className="page-loading" role="status">
          正在打开页面…
        </div>
      }
    >
      <Routes>
        {[
          "login",
          "register",
          "verify-email",
          "forgot-password",
          "reset-password",
        ].map((page) => (
          <Route
            key={page}
            path={`/${page}`}
            element={<AuthPage key={page} />}
          />
        ))}
        <Route
          path="/*"
          element={
            <AuthBoundary>
              <Workbench />
            </AuthBoundary>
          }
        />
      </Routes>
    </Suspense>
  );
}
