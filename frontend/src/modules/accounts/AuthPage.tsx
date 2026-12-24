import { BrandIdentity } from '../../shared/BrandIdentity';
import { useEffect, useRef, useState, type FormEvent, type ReactNode } from 'react';
import { Link, Navigate, useLocation, useNavigate, useSearchParams } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, Check, LoaderCircle, Mail } from 'lucide-react';
import { pageTitle } from '../../app/pageTitle';
import { ApiError } from '../../shared/http';
import { accountError, authConfig, forgotPassword, login, register, resetPassword, sendVerification, verifyEmail, type AuthConfig } from './api';
import { safeReturnPath, useAuth } from './AuthProvider';
import { FormFeedback } from './FormFeedback';
import './accounts.css';

type Page = 'login' | 'register' | 'verify-email' | 'forgot-password' | 'reset-password';
const headings: Record<Page, string> = {
  login: '登录', register: '创建账号', 'verify-email': '验证邮箱',
  'forgot-password': '找回密码', 'reset-password': '设置新密码',
};

function LocalMailNotice({ config }: { config?: AuthConfig }) {
  return config?.email_delivery === 'local' ? <div className="account-local-mail"><Mail size={17} aria-hidden="true" /><p>当前使用本地测试邮件。邮件会保存在运行工作台的电脑上，请联系工作台管理员获取链接。</p></div> : null;
}
function SubmitButton({ busy, children }: { busy: boolean; children: ReactNode }) {
  return <button className="button button--primary account-submit" type="submit" disabled={busy}>
    {busy && <LoaderCircle size={17} className="account-spin" aria-hidden="true" />}{busy ? '正在处理…' : children}
  </button>;
}

export default function AuthPage() {
  const location = useLocation();
  const page = location.pathname.slice(1) as Page;
  const auth = useAuth();
  const navigate = useNavigate();
  const [params] = useSearchParams();
  const destination = safeReturnPath(params.get('next'));
  const [token] = useState(() => new URLSearchParams(location.hash.slice(1)).get('token') || '');
  const [email, setEmail] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [success, setSuccess] = useState(false);
  const [resent, setResent] = useState(false);
  const [needsVerification, setNeedsVerification] = useState(false);
  const errorRef = useRef<HTMLDivElement>(null);
  const working = useRef(false);
  const config = useQuery({ queryKey: ['auth', 'config'], queryFn: ({ signal }) => authConfig(signal), retry: false, staleTime: 60_000 });
  const registrationClosed = config.data?.registration_mode === 'closed';
  const mailDisabled = config.data?.email_delivery === 'disabled';
  const pageUnavailable = registrationClosed && page === 'register'
    || mailDisabled && (page === 'forgot-password' || page === 'verify-email' && !token);

  useEffect(() => {
    document.title = `${headings[page]} · 研路 AI`;
    if (location.hash) {
      // Tokens stay in memory for the form; remove them from the visible URL/history.
      window.history.replaceState(window.history.state, '', window.location.pathname + location.search);
    }
  }, [page, location.hash, location.pathname, location.search]);
  useEffect(() => { if (error) errorRef.current?.focus(); }, [error]);

  async function run(action: () => Promise<void>) {
    if (working.current) return;
    working.current = true; setBusy(true); setError(null);
    try { await action(); } catch (problem) { setError(problem); if (problem instanceof ApiError && problem.code === 'LOGIN_USER_NOT_VERIFIED') setNeedsVerification(true); }
    finally { working.current = false; setBusy(false); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const mail = String(form.get('email') || email).trim();
    const password = String(form.get('password') || '');
    void run(async () => {
      if (page === 'login') {
        await login(mail, password);
        const user = await auth.signedIn();
        if (user) navigate(destination, { replace: true });
      } else if (page === 'register') {
        if (!config.data) { throw new Error('Registration settings unavailable'); }
        await register({ email: mail, password, display_name: String(form.get('display_name') || '').trim(),
          invite_code: config.data.registration_mode === 'invite' ? String(form.get('invite_code') || '').trim() : null });
        setEmail(mail); setSuccess(true);
      } else if (page === 'forgot-password') {
        await forgotPassword(mail); setEmail(mail); setSuccess(true);
      } else if (page === 'verify-email') {
        await verifyEmail(token); setSuccess(true);
      } else {
        await resetPassword(token, password); setSuccess(true); await auth.refresh();
      }
    });
  }
  const resend = () => void run(async () => { await sendVerification(email); setResent(true); });
  const unverified = needsVerification;
  const alreadyVerified = error instanceof ApiError && error.code === 'VERIFY_USER_ALREADY_VERIFIED';
  const invalidField = (field: 'email' | 'password' | 'invite_code') => error instanceof ApiError && ({
    email: ['LOGIN_BAD_CREDENTIALS', 'REGISTER_USER_ALREADY_EXISTS', 'LOGIN_USER_NOT_VERIFIED'],
    password: ['LOGIN_BAD_CREDENTIALS', 'REGISTER_INVALID_PASSWORD', 'RESET_PASSWORD_INVALID_PASSWORD'],
    invite_code: ['INVITE_CODE_INVALID'],
  }[field]).includes(error.code || '');
  const canLogin = success && page === 'verify-email' || alreadyVerified || success && page === 'reset-password';
  if (auth.status === 'authenticated' && (page === 'login' || page === 'register')) return <Navigate to={destination} replace />;

  return <div className="auth-page">
    <a className="skip-link" href="#auth-content">跳到主要内容</a>
    <header className="auth-header"><div>
      <Link className="brand" to="/" aria-label="研路 AI首页"><BrandIdentity /></Link>
      <Link className="account-home" to="/"><ArrowLeft size={15} aria-hidden="true" />返回首页</Link>
    </div></header>
    <div className="auth-layout">
      <figure className="account-campus">
        <img src={import.meta.env.BASE_URL + "assets/paper/old-library.webp"} alt="" />
        <figcaption><a href={import.meta.env.BASE_URL + "assets/licenses/old-library.txt"}>摄影 Nxzhang17 · CC BY-SA 4.0</a></figcaption>
      </figure>
      <FormFeedback><main className="auth-panel" id="auth-content" tabIndex={-1}>
        <h1>{headings[page]}</h1>
        {page === 'login' && <p className="account-destination">登录后进入「{pageTitle(destination.split('?')[0])}」</p>}
        {Boolean(error) && <div id="account-error" className="account-error" role="alert" ref={errorRef} tabIndex={-1}>{accountError(error)}</div>}
        {auth.status === 'error' && page === 'login' && <div className="account-error" role="alert">暂时无法确认登录状态。<button className="account-text-button" type="button" onClick={() => void auth.refresh()}>重新检查</button></div>}
        {canLogin ? <div className="account-complete"><span className="account-check"><Check size={26} aria-hidden="true" /></span><h2>{page === 'reset-password' ? '密码已更新' : '邮箱已验证'}</h2>{page === 'reset-password' && <p>请使用新密码重新登录。</p>}<Link className="button button--primary" to="/login">前往登录</Link></div>
          : success ? <div className="account-complete"><span className="account-check"><Mail size={25} aria-hidden="true" /></span><h2>{page === 'register' ? '账号已创建，请验证邮箱' : config.data?.email_delivery === 'local' ? '请获取测试重置链接' : '重置邮件已请求'}</h2><p>{page === 'register' ? <>请获取 <strong>{email}</strong> 的验证邮件，打开其中的链接完成验证后登录。</> : <>如果 <strong>{email}</strong> 已注册，{config.data?.email_delivery === 'local' ? '测试重置邮件会保存在运行工作台的电脑上。' : '系统会尝试发送重置密码邮件。'}</>}</p>{config.data?.email_delivery === 'smtp' && <p className="account-hint">几分钟后仍没收到？请检查垃圾邮件，并确认邮箱填写正确。{page === 'register' && '部分学校邮箱可能拦截外部邮件，可以换一个常用邮箱注册。'}</p>}<LocalMailNotice config={config.data} />{page === 'register' && <button className="button button--secondary" type="button" disabled={busy} onClick={resend}>{busy ? '正在发送…' : '重新发送验证邮件'}</button>}{resent && <p className="account-success" role="status">验证邮件已重新请求。请按当前邮件方式获取链接。</p>}<Link className="account-return" to="/login"><ArrowLeft size={15} aria-hidden="true" />返回登录</Link></div>
          : <>
            {pageUnavailable ? <div className="account-missing-token"><p>当前为团队内测，账号由管理员开通。需要设置或重置密码时，请联系管理员获取一次性链接。</p><Link className="button button--primary" to="/login">返回登录</Link></div>
            : page === 'register' && !config.data ? <div className="inline-notice" role={config.isError ? 'alert' : 'status'}>{config.isError ? <>暂时无法读取注册设置。<button className="account-text-button" type="button" onClick={() => void config.refetch()}>重试</button></> : '正在读取注册设置…'}</div>
            : page === 'verify-email' && !token ? <div className="account-missing-token"><p>请从验证邮件中的完整链接打开此页面。</p><form className="account-form" onSubmit={event => { event.preventDefault(); resend(); }}><label htmlFor="resend-email">注册邮箱</label><input id="resend-email" aria-describedby={error ? "account-error" : undefined} name="email" type="email" autoComplete="email" spellCheck={false} value={email} onChange={event => setEmail(event.target.value)} required maxLength={320} /><SubmitButton busy={busy}>重新发送验证邮件</SubmitButton></form>{resent && <p className="account-success" role="status">验证邮件已请求。如账号需要验证，请按当前邮件方式获取链接。</p>}<LocalMailNotice config={config.data} /></div>
            : page === 'reset-password' && !token ? <div className="account-missing-token"><p>{mailDisabled ? '请联系管理员获取完整的一次性密码设置链接。' : '这个页面没有重置链接，请重新申请找回密码。'}</p><Link to={mailDisabled ? '/login' : '/forgot-password'} className="button button--primary">{mailDisabled ? '返回登录' : '重新获取重置链接'}</Link></div>
            : <form className="account-form" onSubmit={submit}>
              <fieldset disabled={busy}>
                {page === 'register' && <div className="account-field"><label htmlFor="display-name">称呼</label><input id="display-name" name="display_name" autoComplete="nickname" maxLength={80} required placeholder="例如：小林…" /></div>}
                {['login', 'register', 'forgot-password'].includes(page) && <div className="account-field"><label htmlFor="account-email">邮箱</label><input id="account-email" aria-invalid={invalidField('email') || undefined} aria-describedby={error ? "account-error" : undefined} name="email" type="email" autoComplete="email" spellCheck={false} required maxLength={320} value={email} onChange={event => setEmail(event.target.value)} placeholder="name@example.com…" /></div>}
                {['login', 'register', 'reset-password'].includes(page) && <div className="account-field"><div className="account-label-row"><label htmlFor="account-password">{page === 'reset-password' ? '新密码' : '密码'}</label>{page === 'login' && config.data && !mailDisabled && <Link to="/forgot-password">忘记密码？</Link>}</div><input id="account-password" aria-invalid={invalidField('password') || undefined} name="password" type="password" autoComplete={page === 'login' ? 'current-password' : 'new-password'} required minLength={10} maxLength={128} aria-describedby={[page !== 'login' ? 'password-hint' : '', error ? 'account-error' : ''].filter(Boolean).join(' ') || undefined} placeholder={page !== 'login' ? '至少 10 个字符' : undefined} />{page !== 'login' && <p className="sr-only" id="password-hint">10 至 128 个字符，建议使用独立的长密码。</p>}</div>}
                {page === 'register' && config.data?.registration_mode === 'invite' && <div className="account-field"><label htmlFor="invite-code">邀请码</label><input id="invite-code" aria-invalid={invalidField('invite_code') || undefined} name="invite_code" autoComplete="off" spellCheck={false} required maxLength={200} aria-describedby={error ? "invite-hint account-error" : "invite-hint"} /><p className="sr-only" id="invite-hint">目前开放邀请试用，请向邀请你的人获取。</p></div>}
                <SubmitButton busy={busy}>{({ login: '登录工作台', register: '创建账号', 'forgot-password': '发送重置邮件', 'reset-password': '保存新密码', 'verify-email': '确认验证邮箱' })[page]}</SubmitButton>
              </fieldset>
            </form>}
            {unverified && !mailDisabled && <div className="account-resend"><button className="account-text-button" type="button" disabled={busy} onClick={resend}>{busy ? '正在发送…' : '重新发送验证邮件'}</button>{resent && <p className="account-success" role="status">验证邮件已重新请求。请按当前邮件方式获取链接。</p>}<LocalMailNotice config={config.data} /></div>}
            {(page === 'register' || page === 'forgot-password') && <LocalMailNotice config={config.data} />}
            {page === 'verify-email' && token && error && !alreadyVerified && !mailDisabled && <Link className="account-return" to="/verify-email" reloadDocument>重新发送验证邮件</Link>}
            {page === 'reset-password' && token && error && (mailDisabled ? <p className="account-hint">请联系管理员获取新的密码设置链接。</p> : <Link className="account-return" to="/forgot-password">重新获取重置链接</Link>)}
            <p className="account-switch">{page === 'login' ? registrationClosed ? '团队内测中，账号由管理员开通。' : config.data ? <>还没有账号？<Link to={`/register?next=${encodeURIComponent(destination)}`}>创建账号</Link></> : null : page === 'register' ? <>已有账号？<Link to={`/login?next=${encodeURIComponent(destination)}`}>登录工作台</Link></> : <Link to="/login">返回登录</Link>}</p>
          </>}
      </main></FormFeedback>
    </div>
  </div>;
}
