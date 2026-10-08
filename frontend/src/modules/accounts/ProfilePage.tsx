import { useEffect, useRef, useState, type FormEvent } from 'react';
import { useBlocker } from 'react-router';
import { Dialog } from '../../shared/Dialog';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Check, LoaderCircle, LogOut, UserRound } from 'lucide-react';
import { useAuth } from './AuthProvider';
import { accountError, getProfile, saveProfile, type Profile } from './api';
import './accounts.css';

function ProfileForm({ profile }: { profile: Profile }) {
  const auth = useAuth();
  const queryClient = useQueryClient();
  const [draft, setDraft] = useState(profile);
  const [saved, setSaved] = useState(profile);
  const [pending, setPending] = useState(false);
  const [error, setError] = useState<unknown>(null);
  const [notice, setNotice] = useState('');
  const formRef = useRef<HTMLFormElement>(null);
  const mounted = useRef(true);
  const submitting = useRef(false);
  const dirty = JSON.stringify(draft) !== JSON.stringify(saved);
  const blocker = useBlocker(dirty);

  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => { window.removeEventListener('beforeunload', warn); };
  }, [dirty]);

  function change<K extends keyof Profile>(key: K, value: Profile[K]) {
    if (submitting.current) return;
    setDraft(current => ({ ...current, [key]: value })); setNotice(''); setError(null);
  }
  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (submitting.current) return;
    if (!draft.display_name.trim()) { formRef.current?.querySelector<HTMLInputElement>('[name="display_name"]')?.focus(); setError(new Error('empty_name')); return; }
    submitting.current = true; setPending(true); setError(null); setNotice('');
    try {
      const updated = await saveProfile(draft);
      if (!mounted.current) return;
      setSaved(updated); setDraft(updated); queryClient.setQueryData(['account', 'profile'], updated); setNotice('个人资料已保存。'); void auth.refresh();
    } catch (problem) { if (mounted.current) setError(problem); }
    finally { submitting.current = false; if (mounted.current) setPending(false); }
  }
  async function signOut() {
    if (dirty && !window.confirm('个人资料尚未保存，确定退出登录吗？')) return;
    if (submitting.current) return;
    submitting.current = true; setPending(true);
    try { await auth.signOut(); } catch (problem) { if (mounted.current) setError(problem); }
    finally { submitting.current = false; if (mounted.current) setPending(false); }
  }

  return <>
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="个人资料尚未保存">
      <p className="account-description">离开后，这次未保存的修改会丢失。</p><div className="account-dialog-actions"><button className="button button--secondary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续编辑</button><button className="button button--primary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.proceed(); }}>放弃修改并离开</button></div>
    </Dialog>
    <section className="profile-account" aria-labelledby="account-heading"><div className="profile-avatar"><UserRound size={24} aria-hidden="true" /></div><div><h2 id="account-heading">登录账号</h2><p>{auth.user?.email}</p><span><Check size={13} aria-hidden="true" />邮箱已验证</span></div><button className="button button--secondary" type="button" disabled={pending} onClick={() => void signOut()}><LogOut size={15} aria-hidden="true" />退出登录</button></section>
    <form className="profile-form account-form" onSubmit={submit} ref={formRef}>
      <div className="profile-section-heading"><h2>基本资料</h2><p>称呼用于识别你的账号。其他内容可以按准备进度逐步补充。</p></div>
      <fieldset disabled={pending}>
        <div className="profile-grid">
          <div className="account-field"><label htmlFor="profile-name">称呼</label><input id="profile-name" name="display_name" autoComplete="nickname" required maxLength={80} value={draft.display_name} onChange={event => change('display_name', event.target.value)} /></div>
          <div className="account-field"><label htmlFor="profile-year">预计本科毕业年份 <span>选填</span></label><input id="profile-year" name="graduation_year" type="number" inputMode="numeric" autoComplete="off" min={2000} max={2100} step={1} value={draft.graduation_year ?? ''} onChange={event => change('graduation_year', event.target.value === '' ? null : Number(event.target.value))} placeholder="例如：2027…" /></div>
          <div className="account-field"><label htmlFor="profile-university">本科院校 <span>选填</span></label><input id="profile-university" name="university" autoComplete="off" maxLength={160} value={draft.university} onChange={event => change('university', event.target.value)} placeholder="填写你的本科院校…" /></div>
          <div className="account-field"><label htmlFor="profile-major">本科专业 <span>选填</span></label><input id="profile-major" name="major" autoComplete="off" maxLength={160} value={draft.major} onChange={event => change('major', event.target.value)} placeholder="填写你的本科专业…" /></div>
        </div>
        <div className="account-field"><label htmlFor="profile-direction">意向研究方向 <span>选填</span></label><input id="profile-direction" name="target_direction" autoComplete="off" maxLength={160} value={draft.target_direction} onChange={event => change('target_direction', event.target.value)} placeholder="例如：传播学、社会计算…" /></div>
        <div className="account-field"><div className="account-label-row"><label htmlFor="profile-bio">个人简介 <span>选填</span></label><span className="account-counter">{new Intl.NumberFormat('zh-CN').format(draft.bio.length)} / 2,000</span></div><textarea id="profile-bio" name="bio" autoComplete="off" rows={5} maxLength={2000} value={draft.bio} onChange={event => change('bio', event.target.value)} placeholder="可以记录你的研究兴趣、项目经历，或当前最想解决的问题…" /><p className="account-hint">目前用于保存你的资料；调研任务仍以你提交的需求为准。</p></div>
        {Boolean(error) && <div className="account-error" role="alert">{error instanceof Error && error.message === 'empty_name' ? '请填写称呼，不要只输入空格。' : accountError(error)}</div>}
        <div className="profile-save"><p role="status">{notice ? <><Check size={15} aria-hidden="true" />{notice}</> : dirty ? '有尚未保存的修改' : '资料保存在当前账号下'}</p><button className="button button--primary" type="submit" disabled={pending}>{pending && <LoaderCircle size={16} className="account-spin" aria-hidden="true" />}{pending ? '正在保存…' : '保存个人资料'}</button></div>
      </fieldset>
    </form>
  </>;
}

export default function ProfilePage() {
  const profile = useQuery({ queryKey: ['account', 'profile'], queryFn: ({ signal }) => getProfile(signal), retry: false, refetchOnWindowFocus: false });
  return <div className="profile-page"><div className="welcome-heading"><div><h1>个人资料</h1><p className="page-description">记录你的背景与方向，按自己的节奏慢慢完善。</p></div></div>
    {profile.isPending ? <div className="page-loading" role="status">正在读取个人资料…</div> : profile.data ? <ProfileForm profile={profile.data} /> : <div className="account-error" role="alert">{accountError(profile.error)}<button className="button button--secondary" type="button" onClick={() => void profile.refetch()}>重新读取</button></div>}
  </div>;
}
