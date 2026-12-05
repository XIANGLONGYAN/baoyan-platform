import { useArticleReader } from '../modules/information-library/articleReader';
import { lazy, Suspense, useEffect, useRef, useState } from "react";
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link, Navigate, Route, Routes, useLocation } from "react-router";
import { CircleHelp } from "lucide-react";
import { useCapabilities } from "../modules/xiaohongshu/api";
import { checkFollowing, followingFeed } from "../modules/notices/api";
import { Dialog } from "../shared/Dialog";
import { Loading } from "../shared/Loading";
import { withLoadingDelay } from "../shared/loadingTiming";
import HomePage from "./HomePage";
import Bumilu, { initialPetHidden } from "./Bumilu";
import AppHeader, { DrawerNavigation } from "./AppHeader";
import { SiteFooter } from "./SiteFooter";
import { currentFeature } from "./navigation";
import { AuthBoundary, useAuth } from "../modules/accounts/AuthProvider";
import "../modules/accounts/accounts.css";

function LegacySearchRoute() {
  const { search, hash } = useLocation();
  return <Navigate replace to={{ pathname: '/research', search, hash }} />;
}

const AuthPage = lazy(() => withLoadingDelay(() => import("../modules/accounts/AuthPage")));
const ProfilePage = lazy(() => withLoadingDelay(() => import("../modules/profile/ProfilePage")));
const MessageDigestPage = lazy(() => withLoadingDelay(() => import('../modules/information-library/MessageDigestPage')));
const LibraryPage = lazy(() => withLoadingDelay(() => import('../modules/information-library/LibraryPage')));
const ResearchPage = lazy(() => withLoadingDelay(() => import("../modules/xiaohongshu/ResearchPage")));
const IntakePage = lazy(() => withLoadingDelay(() => import("../modules/profile-intake/IntakePage")));
const DiscoveryPage = lazy(() => withLoadingDelay(() => import("../modules/mentor-discovery/DiscoveryPage")));
const IntentsPage = lazy(() => withLoadingDelay(() => import("../modules/mentor-intents/IntentsPage")));
const MentorLibraryPage = lazy(() => withLoadingDelay(() => import("../modules/mentor-library/LibraryPage")));
const OutreachPage = lazy(
  () => withLoadingDelay(() => import("../modules/mentor-outreach/OutreachPage")),
);
const CalendarPage = lazy(() => withLoadingDelay(() => import("../modules/applications/CalendarPage")));
const ApplicationsPage = lazy(
  () => withLoadingDelay(() => import("../modules/applications/ApplicationsPage")),
);
const VideoInterview = lazy(() => withLoadingDelay(() => import("../modules/interview/VideoInterview")));
const InterviewPage = lazy(() => withLoadingDelay(() => import("../modules/interview/InterviewPage")));
const MaterialPreviewPage = lazy(() => withLoadingDelay(() => import("../modules/materials/MaterialPreviewPage")));
const MaterialsPage = lazy(() => withLoadingDelay(() => import("../modules/materials/MaterialsPage")));

function Workbench() {
  const auth = useAuth();
  useArticleReader(auth.user?.id);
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
    (location.pathname === "/" ? "首页" : "页面未找到");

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
      <AppHeader
        unread={followingNews.data?.unread || 0}
        connectionFailed={connection.isError}
        onRetry={() => void connection.refetch()}
        petHidden={petHidden}
        onTogglePet={() => setPetHidden((value) => !value)}
        onOpenMenu={() => setMenuOpen(true)}
        onOpenHelp={() => setHelpOpen(true)}
      />
      <main className="main-content" id="main-content" tabIndex={-1}>
          <Suspense fallback={<Loading />}>
            <Routes>
              <Route path="/" element={<HomePage />} />
              <Route path="/profile" element={<ProfilePage />} />
              <Route path="/files" element={<Navigate replace to="/materials" />} />
              <Route path="/files/materials/:materialId" element={<MaterialPreviewPage />} />
              <Route path="/application-profile" element={<IntakePage />} />
              <Route path="/mentor-intents" element={<IntentsPage />} />
              <Route path="/mentor-library" element={<MentorLibraryPage />} />
              <Route path="/mentor-library/mentors/:mentorId" element={<MentorLibraryPage />} />
              <Route path="/mentor-library/matching" element={<Navigate replace to="/mentor-discovery" />} />
              <Route path="/mentor-matching" element={<Navigate replace to="/mentor-discovery" />} />
              <Route path="/mentor-outreach" element={<OutreachPage />} />
              <Route path="/mentor-discovery" element={<DiscoveryPage />} />
              <Route path="/reading" element={<Navigate to="/research" replace />} />
              <Route path="/notices" element={<MessageDigestPage />} />
              <Route path="/applications" element={<ApplicationsPage />} />
              <Route path="/calendar" element={<CalendarPage />} />
              <Route path="/interview" element={<InterviewPage />} />
              <Route path="/interview/video" element={<VideoInterview />} />
              {/* Preserve the current resume editor destination for old links. */}
              <Route path="/resume-review" element={<Navigate replace to="/materials" />} />
              <Route path="/materials" element={<MaterialsPage />} />
              <Route path="/materials/templates" element={<MaterialsPage />} />
              <Route path="/research/messages" element={<MessageDigestPage />} />
              <Route path="/research/unified" element={<LegacySearchRoute />} />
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
      <SiteFooter onOpenHelp={() => setHelpOpen(true)} />
      <Bumilu hidden={petHidden} onHide={() => setPetHidden(true)} />
      <Dialog
        open={menuOpen}
        onClose={() => setMenuOpen(false)}
        title="研路 AI"
        className="navigation-dialog"
      >
        <DrawerNavigation onNavigate={() => setMenuOpen(false)} />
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
            从顶部选择我的资料、导师、信息、面试或申请，再从下方的标签进入具体功能。
          </p>
          <h3>不迷鹿</h3>
          <p>
            点击右下角的小鹿查看当前页面帮助和调研进度。可以拖动或隐藏，隐藏后点顶部的爪印按钮唤回。
          </p>
          <h3>查看资料来源</h3>
          <p>
            输入问题即可调研并查看来源。也可以选择「自己指定关键词」查找原文，并按需生成总结。
          </p>
          <h3>留意资料的完整性</h3>
          <p>
            采集会保留可读取的正文与出处。招生要求请核对院校官方通知。
          </p>
        </div>
      </Dialog>
    </div>
  );
}

export default function App() {
  return (
    <Suspense fallback={<Loading />}>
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
