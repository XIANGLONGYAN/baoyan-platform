import { lazy, Suspense, useEffect, useRef, useState } from 'react';
import { Link, NavLink, Route, Routes, useLocation } from 'react-router';
import { BookOpen, ChevronRight, CircleHelp, Compass, Home, Menu, Search, UserRound, WifiOff } from 'lucide-react';
import { useCapabilities } from '../modules/xiaohongshu/api';
import { Dialog } from '../shared/Dialog';
import HomePage from './HomePage';
import { AuthBoundary, useAuth } from '../modules/accounts/AuthProvider';
import '../modules/accounts/accounts.css';

const AuthPage = lazy(() => import('../modules/accounts/AuthPage'));
const ProfilePage = lazy(() => import('../modules/accounts/ProfilePage'));
const ResearchPage = lazy(() => import('../modules/xiaohongshu/ResearchPage'));
const IntakePage = lazy(() => import('../modules/profile-intake/IntakePage'));
const MentorPage = lazy(() => import('../modules/mentor-matching/MentorPage'));
const ReviewPage = lazy(() => import('../modules/resume-review/ReviewPage'));
const OutreachPage = lazy(() => import('../modules/mentor-outreach/OutreachPage'));
const ReadingPage = lazy(() => import('../modules/reading/ReadingPage'));
const NoticesPage = lazy(() => import('../modules/notices/NoticesPage'));
const ApplicationsPage = lazy(() => import('../modules/applications/ApplicationsPage'));
const InterviewPage = lazy(() => import('../modules/interview/InterviewPage'));
const DiscoveryPage = lazy(() => import('../modules/mentor-discovery/DiscoveryPage'));
const MaterialsPage = lazy(() => import('../modules/materials/MaterialsPage'));

function Brand() {
  return <Link className="brand" to="/" aria-label="研路 AI首页">
    <span className="brand-mark"><BookOpen size={23} strokeWidth={1.7} aria-hidden="true" /><i /></span>
    <span>研路 AI<small>让你研路无碍</small></span>
  </Link>;
}

function Navigation({ onNavigate }: { onNavigate?: () => void }) {
  return <nav aria-label="主要导航" className="navigation">
    <NavLink to="/" end onClick={onNavigate}><Home size={18} aria-hidden="true" /><span>首页</span></NavLink>
    <NavLink to="/profile" onClick={onNavigate}><UserRound size={18} aria-hidden="true" /><span>个人资料</span></NavLink>
    <p className="nav-label">已接入功能</p>
    <NavLink to="/application-profile" onClick={onNavigate}><UserRound size={18} aria-hidden="true" /><span>研究画像</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/mentor-discovery" onClick={onNavigate}><Search size={18} aria-hidden="true" /><span>联网找导师</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/mentor-outreach" onClick={onNavigate}><BookOpen size={18} aria-hidden="true" /><span>导师联系准备</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/mentor-matching" onClick={onNavigate}><Compass size={18} aria-hidden="true" /><span>导师匹配</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/research" onClick={onNavigate}><Search size={18} aria-hidden="true" /><span>信息调研</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/reading" onClick={onNavigate}><BookOpen size={18} aria-hidden="true" /><span>图文与扫描件</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/notices" onClick={onNavigate}><Search size={18} aria-hidden="true" /><span>官方公告</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/applications" onClick={onNavigate}><BookOpen size={18} aria-hidden="true" /><span>申请工作台</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/interview" onClick={onNavigate}><BookOpen size={18} aria-hidden="true" /><span>面试练习</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/materials" onClick={onNavigate}><BookOpen size={18} aria-hidden="true" /><span>材料工作台</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
    <NavLink to="/resume-review" onClick={onNavigate}><BookOpen size={18} aria-hidden="true" /><span>简历逐条修改</span><ChevronRight size={15} aria-hidden="true" /></NavLink>
  </nav>;
}

function Workbench() {
  const auth = useAuth();
  const location = useLocation();
  const initialPath = useRef(location.pathname);
  const [menuOpen, setMenuOpen] = useState(false);
  const [helpOpen, setHelpOpen] = useState(false);
  const connection = useCapabilities();
  const isResearch = location.pathname.startsWith('/research');
  const pageTitle = location.pathname === '/resume-review' ? '简历逐条修改' : location.pathname === '/mentor-outreach' ? '导师联系准备' : location.pathname === '/reading' ? '图文与扫描件' : location.pathname === '/notices' ? '官方公告' : location.pathname === '/applications' ? '申请工作台' : location.pathname === '/interview' ? '面试练习' : location.pathname === '/mentor-discovery' ? '联网找导师' : isResearch ? '信息调研' : location.pathname === '/materials' ? '材料工作台' : location.pathname === '/mentor-matching' ? '导师匹配' : location.pathname === '/application-profile' ? '研究画像' : location.pathname === '/profile' ? '个人资料' : location.pathname === '/' ? '首页' : '页面未找到';

  useEffect(() => {
    document.title = `${pageTitle} · 研路 AI`;
    if (initialPath.current !== location.pathname) {
      initialPath.current = location.pathname;
      window.scrollTo({ top: 0 });
      requestAnimationFrame(() => document.getElementById('main-content')?.focus({ preventScroll: true }));
    }
  }, [location.pathname, pageTitle]);

  return <div className="app-shell">
    <a className="skip-link" href="#main-content">跳到主要内容</a>
    <aside className="sidebar">
      <Brand />
      <Navigation />
      <div className="sidebar-bottom">
        <Link to="/profile" className="sidebar-account"><UserRound size={17} aria-hidden="true" /><span>{auth.user?.display_name || auth.user?.email}</span></Link>
        <div className="sidebar-note"><Compass size={19} aria-hidden="true" /><p>把准备拆成小事，<br />一步一步向前。</p></div>
        <button className="help-button" type="button" onClick={() => setHelpOpen(true)}><CircleHelp size={17} aria-hidden="true" />使用说明</button>
        <span className="version-note">内测版</span>
      </div>
    </aside>
    <div className="app-body">
      <header className="topbar">
        <button className="icon-button mobile-menu-trigger" type="button" aria-label="打开导航" onClick={() => setMenuOpen(true)}><Menu size={21} aria-hidden="true" /></button>
        <div className="breadcrumb"><span>我的工作台</span><ChevronRight size={13} aria-hidden="true" /><span>{pageTitle}</span></div>
        <div className="connection" role="status">
          {connection.isError ? <><WifiOff size={14} aria-hidden="true" /><span>连接待恢复</span><button onClick={() => connection.refetch()} type="button">重试</button></>
            : <><i className={connection.isPending ? 'connection-dot pending' : 'connection-dot'} /><span>{connection.isPending ? '连接中…' : '工作台已连接'}</span></>}
        </div>
      </header>
      <main className="main-content" id="main-content" tabIndex={-1}>
        <Suspense fallback={<div className="page-loading" role="status">正在打开页面…</div>}>
          <Routes>
            <Route path="/" element={<HomePage />} />
            <Route path="/profile" element={<ProfilePage />} />
            <Route path="/application-profile" element={<IntakePage />} />
            <Route path="/mentor-matching" element={<MentorPage />} />
            <Route path="/mentor-outreach" element={<OutreachPage />} />
            <Route path="/mentor-discovery" element={<DiscoveryPage />} />
            <Route path="/reading" element={<ReadingPage />} />
            <Route path="/notices" element={<NoticesPage />} />
            <Route path="/applications" element={<ApplicationsPage />} />
            <Route path="/interview" element={<InterviewPage />} />
            <Route path="/resume-review" element={<ReviewPage />} />
            <Route path="/materials" element={<MaterialsPage />} />
            <Route path="/research" element={<ResearchPage />} />
            <Route path="/research/:taskId" element={<ResearchPage />} />
            <Route path="*" element={<div className="not-found"><h1>这个页面还不存在</h1><p>回到首页，选择已经接入的功能。</p><Link className="button button--primary" to="/">返回首页</Link></div>} />
          </Routes>
        </Suspense>
      </main>
      <footer className="app-footer"><span>认真准备，也留一点从容。</span><span>研路 AI</span></footer>
    </div>
    <Dialog open={menuOpen} onClose={() => setMenuOpen(false)} title="研路 AI" className="navigation-dialog">
      <Navigation onNavigate={() => setMenuOpen(false)} />
      <button className="help-button" type="button" onClick={() => { setMenuOpen(false); setHelpOpen(true); }}><CircleHelp size={17} aria-hidden="true" />使用说明</button>
    </Dialog>
    <Dialog open={helpOpen} onClose={() => setHelpOpen(false)} title="从一次资料调研开始">
      <div className="help-copy">
        <p>进入信息调研，输入想了解的学校、专业或主题关键词。查询提交后，可以离开页面，再从历史记录继续查看。</p>
        <h3>资料与总结都有出处</h3><p>关键词采集返回原始资料；智能调研和整理功能启用后，可进一步生成带来源的总结。</p>
        <h3>留意资料的完整性</h3><p>目前读取笔记正文，尚未识别图片里的文字。页面会标出未读取和部分失败的资料，招生要求仍需核对学校的官方通知。</p>
      </div>
    </Dialog>
  </div>;
}

export default function App() {
  return <Suspense fallback={<div className="page-loading" role="status">正在打开页面…</div>}>
    <Routes>
      {['login', 'register', 'verify-email', 'forgot-password', 'reset-password'].map(page => <Route key={page} path={`/${page}`} element={<AuthPage key={page} />} />)}
      <Route path="/*" element={<AuthBoundary><Workbench /></AuthBoundary>} />
    </Routes>
  </Suspense>;
}
