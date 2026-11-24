import bumiluImage from '../../assets/bumilu.png';
import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Navigate, useLocation } from 'react-router';
import { ApiError, cancelPrivateRequests, sessionChangedEvent, sessionExpiredEvent, setExpectedUser } from '../../shared/http';
import { Spinner } from '../../shared/Spinner';
import { currentUser, logout, type User } from './api';
import './session.css';

const changeKey = 'baoyan.auth-change';
const ownerKey = 'baoyan.draft-owner';
type Status = 'checking' | 'authenticated' | 'guest' | 'error';
type Auth = { user: User | null; status: Status; revision: number; refresh: () => Promise<User | null>; signedIn: () => Promise<User | null>; signOut: () => Promise<void> };
const Context = createContext<Auth | null>(null);

function clearDrafts() {
  try {
    for (let index = sessionStorage.length - 1; index >= 0; index--) {
      const key = sessionStorage.key(index);
      if (key?.startsWith('baoyan.')) sessionStorage.removeItem(key);
    }
    for (let index = localStorage.length - 1; index >= 0; index--) {
      const key = localStorage.key(index);
      if (key?.startsWith('baoyan.original.')) localStorage.removeItem(key);
    }
  } catch { /* Browsers can disable storage. */ }
}
function notifyOtherTabs() {
  try { localStorage.setItem(changeKey, crypto.randomUUID()); } catch { /* Focus verification remains available. */ }
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient();
  const [user, setUser] = useState<User | null>(null);
  const [status, setStatus] = useState<Status>('checking');
  const [revision, setRevision] = useState(0);
  const identity = useRef<string | null>(null);
  const check = useRef<AbortController | null>(null);
  const sequence = useRef(0);
  const loggingOut = useRef(false);

  const discard = useCallback(() => {
    cancelPrivateRequests();
    setExpectedUser(null);
    const privateQuery = (query: { queryKey: readonly unknown[] }) => !(query.queryKey[0] === 'auth' && query.queryKey[1] === 'config');
    void queryClient.cancelQueries({ predicate: privateQuery });
    queryClient.removeQueries({ predicate: privateQuery });
    queryClient.getMutationCache().clear();
    clearDrafts();
    setRevision(value => value + 1);
  }, [queryClient]);

  const refresh = useCallback(async () => {
    if (loggingOut.current) return null;
    check.current?.abort();
    const controller = new AbortController();
    check.current = controller;
    const ticket = ++sequence.current;
    // A user the server already confirmed in this tab stays on screen while we re-check quietly.
    // Without one, the workbench stays hidden until the server answers.
    const background = identity.current !== null;
    if (!background) setStatus('checking');
    try {
      const next = await currentUser(controller.signal);
      if (ticket !== sequence.current) return null;
      let previous = identity.current;
      if (!previous) { try { previous = sessionStorage.getItem(ownerKey); } catch { /* Optional storage. */ } }
      if (previous !== next.id) discard();
      identity.current = next.id;
      setExpectedUser(next.id);
      try { sessionStorage.setItem(ownerKey, next.id); } catch { /* Optional storage. */ }
      setUser(next);
      setStatus('authenticated');
      return next;
    } catch (error) {
      if (ticket !== sequence.current || controller.signal.aborted) return null;
      if (error instanceof ApiError && error.status === 401) {
        discard(); identity.current = null; setUser(null); setStatus('guest');
      } else if (!background) setStatus('error');
      // After a network error in a quiet check, the current session stays; the next focus retries.
      return null;
    }
  }, [discard]);

  useEffect(() => {
    void refresh();
    const expired = () => {
      ++sequence.current; check.current?.abort();
      discard(); identity.current = null; setUser(null); setStatus('guest');
      notifyOtherTabs();
    };
    const focus = () => { if (document.visibilityState === 'visible') void refresh(); };
    // Another tab signed in or out, or the server says the session now belongs to someone else:
    // hide the workbench until the server confirms who is signed in.
    const reconfirm = () => { discard(); identity.current = null; void refresh(); };
    const storage = (event: StorageEvent) => { if (event.key === changeKey) reconfirm(); };
    window.addEventListener(sessionExpiredEvent, expired);
    window.addEventListener(sessionChangedEvent, reconfirm);
    window.addEventListener('focus', focus);
    document.addEventListener('visibilitychange', focus);
    window.addEventListener('storage', storage);
    return () => {
      ++sequence.current; check.current?.abort();
      window.removeEventListener(sessionExpiredEvent, expired);
      window.removeEventListener(sessionChangedEvent, reconfirm);
      window.removeEventListener('focus', focus);
      document.removeEventListener('visibilitychange', focus);
      window.removeEventListener('storage', storage);
    };
  }, [refresh, discard]);

  const signedIn = async () => {
    discard(); identity.current = null;
    notifyOtherTabs();
    return refresh();
  };
  const signOut = async () => {
    loggingOut.current = true;
    ++sequence.current; check.current?.abort();
    setStatus('checking'); discard();
    try {
      await logout();
      identity.current = null; setUser(null); setStatus('guest');
      notifyOtherTabs();
    } catch (error) {
      // Do not claim a successful logout when the server has not confirmed it.
      setUser(null); setStatus('error'); throw error;
    } finally { loggingOut.current = false; }
  };

  return <Context.Provider value={{ user, status, revision, refresh, signedIn, signOut }}>{children}</Context.Provider>;
}

export function useAuth() {
  const auth = useContext(Context);
  if (!auth) throw new Error('AuthProvider is required');
  return auth;
}

export function SessionStatus() {
  const auth = useAuth();
  return <div className="app-shell session-frame">
    <header className="app-header">
      <div className="app-header-bar">
        <span className="icon-button mobile-menu-trigger" aria-hidden="true" />
        <span className="brand"><span className="brand-mark"><img src={bumiluImage} alt="" /></span><span>研路 AI</span></span>
      </div>
    </header>
    <div className="main-content">
      {auth.status === 'error'
        ? <div className="session-error" role="alert">
          <h1>暂时无法确认登录状态</h1>
          <p>检查网络连接后重试。</p>
          <button className="button button--primary" type="button" onClick={() => void auth.refresh()}>重新连接</button>
        </div>
        : <Spinner delay={600} />}
    </div>
  </div>;
}

export function AuthBoundary({ children }: { children: ReactNode }) {
  const auth = useAuth();
  const location = useLocation();
  if (auth.status === 'guest') return <Navigate to={`/login?next=${encodeURIComponent(location.pathname + location.search)}`} replace />;
  return <>
    {auth.status !== 'authenticated' && <SessionStatus />}
    {auth.user && <div key={`${auth.user.id}:${auth.revision}`} hidden={auth.status !== 'authenticated'}>{children}</div>}
  </>;
}

export function safeReturnPath(value: string | null) {
  if (!value || !/^\/(?:$|profile$|application-profile$|resume-review(?:\?[^#]*)?$|reading(?:\?[^#]*)?$|notices(?:\?[^#]*)?$|applications(?:\?[^#]*)?$|calendar(?:\?[^#]*)?$|interview(?:\/video)?(?:\?[^#]*)?$|mentor-matching$|mentor-intents(?:\?[^#]*)?$|mentor-outreach(?:\?[^#]*)?$|mentor-discovery(?:\?[^#]*)?$|materials(?:\?[^#]*)?$|research(?:\/[A-Za-z0-9_-]+)?(?:\?[^#]*)?$)/.test(value)) return '/';
  return value;
}
