import { Fragment, useEffect, useRef, useState, type ChangeEvent, type ReactNode } from 'react';
import { Link, useBlocker, useSearchParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ClipboardList, FileText, Pencil, Upload } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { getProfile, type Profile as AccountProfile } from '../accounts/api';
import { confirmProfile, profileStatusQuery, type StudentProfile } from '../profile-intake/api';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import { num, sec, sectionEmpty, str, type Profile, type ProfileStatus, type SectionKey } from './model';
import { getCurrentResume, keepCurrentResume, resumeAccept, resumeKey, uploadError, type FillSection } from './resume';
import { ResumeFill } from './ResumeFill';
import { BasicEditor, BasicView, ExperienceEditor, ExperienceView, GoalsEditor, GoalsView, InterestsEditor, InterestsView, ScoresEditor, ScoresView, contactOf, type Contact, type Editing } from './sections';
import './profile.css';

const tiles: { key: SectionKey; title: string; className: string; resume?: FillSection }[] = [
  { key: 'basic', title: '基本情况', className: 't-basic', resume: 'basic' },
  { key: 'scores', title: '成绩与语言', className: 't-scores', resume: 'scores' },
  { key: 'experience', title: '经历与成果', className: 't-exp', resume: 'experience' },
  { key: 'interests', title: '研究兴趣', className: 't-interests' },
  { key: 'goals', title: '目标与偏好', className: 't-goals' },
];
const dayParts = new Intl.DateTimeFormat('en-US', { month: 'numeric', day: 'numeric', timeZone: 'Asia/Shanghai' });
const day = (value: string) => { const parts = Object.fromEntries(dayParts.formatToParts(new Date(value)).map(p => [p.type, p.value])); return `${parts.month}月${parts.day}日`; };

function saveError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 422) return '请检查填写格式：排名与总人数、成绩与计分制要成对填写。';
    if (error.status === 413) return '内容过长，请删减后重试。';
    if (error.status === 401) return '登录已过期，请重新登录。';
  }
  return '保存没有成功，请稍后重试。';
}

function Tile({ tile, empty, editing, saved, locked, onEdit, children }: {
  tile: (typeof tiles)[number]; empty: boolean; editing: boolean; saved: boolean; locked: boolean; onEdit: () => void; children: ReactNode;
}) {
  const id = `pb-${tile.key}`;
  return <section className={`tile ${tile.className}${editing ? ' is-editing' : empty ? ' is-empty' : ''}`} aria-labelledby={id}>
    <div className="tile-head">
      <h2 id={id}>{tile.title}</h2>
      {saved && <span className="pb-saved" role="status">已保存。</span>}
      {!editing && <button className="tile-edit" type="button" aria-label={`编辑${tile.title}`} disabled={locked} onClick={onEdit}><Pencil size={14} aria-hidden="true" />{empty ? '填写' : '编辑'}</button>}
    </div>
    {children}
  </section>;
}

export default function ProfilePage() {
  const [searchParams] = useSearchParams();
  const auth = useAuth();
  const cache = useQueryClient();
  const owner = auth.user?.id;
  const status = useQuery(profileStatusQuery);
  const account = useQuery({ queryKey: ['account', 'profile'], queryFn: ({ signal }) => getProfile(signal), retry: false, refetchOnWindowFocus: false });
  const resume = useQuery({ queryKey: resumeKey(owner), queryFn: ({ signal }) => getCurrentResume(signal), refetchOnWindowFocus: false });
  const [editing, setEditing] = useState<SectionKey | null>(null);
  const [saved, setSaved] = useState<SectionKey | null>(null);
  const [fill, setFill] = useState<FillSection | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState('');
  const [consent, setConsent] = useState(false);
  const [dirty, setDirty] = useState(false);
  // Bumped after a conflict so the open form re-reads the latest stored values.
  const [generation, setGeneration] = useState(0);
  const [uploading, setUploading] = useState(false);
  const [uploadProblem, setUploadProblem] = useState('');
  const busy = useRef(false);
  // An operation that awaits must not continue for another account, nor after this page left.
  const alive = useRef(true);
  const signedIn = useRef(owner);
  signedIn.current = owner;
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  const known = useRef(new Map<string, string>());
  const attempt = useRef({ signature: '', id: '' });
  // Each opened form or fill dialog is one edit session; a save only closes the session it was made from.
  const session = useRef(0);
  // Revision the open form or fill dialog was based on; a save made elsewhere since then is a conflict.
  const opened = useRef(0);
  const fileInput = useRef<HTMLInputElement>(null);
  const uploadFor = useRef<FillSection | null>(null);
  const blocker = useBlocker(dirty);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  const latest = status.data?.latest ?? null;
  const profile = (latest?.student_profile ?? {}) as unknown as Profile;
  const name = account.data?.display_name || auth.user?.display_name || auth.user?.email || '我';
  const needsConsent = !latest;

  const revisionNow = () => cache.getQueryData<ProfileStatus>(profileStatusQuery.queryKey)?.latest?.profile_revision ?? 0;
  /** Applies one section's change to the latest stored profile and saves it as a new confirmed revision. */
  async function persist(apply: (profile: Profile) => void, displayName: string | undefined, consented: boolean, contact?: Contact) {
    const user = owner;
    if (busy.current || !user) return false;
    const current = cache.getQueryData<ProfileStatus>(profileStatusQuery.queryKey)?.latest ?? null;
    const base = (current?.student_profile ?? {}) as unknown as Profile;
    const next = structuredClone(base);
    apply(next);
    const contactChanged = !!contact && JSON.stringify(contact) !== JSON.stringify(contactOf(current));
    const changed = contactChanged || JSON.stringify(next) !== JSON.stringify(base);
    if (changed && !current && !consented) { setError('请先勾选同意保存。'); return false; }
    busy.current = true; setSaving(true); setError('');
    try {
      if (changed) {
        const expected = opened.current;
        if ((current?.profile_revision ?? 0) !== expected) throw new ApiError('PROFILE_REVISION_CONFLICT', 409);
        // A retry of the same content reuses its request id, so a lost response cannot save twice.
        const signature = JSON.stringify([next, expected, contactChanged ? contact : null]);
        if (attempt.current.signature !== signature) attempt.current = { signature, id: crypto.randomUUID() };
        const record = await confirmProfile({ student_profile: next as unknown as StudentProfile, expected_revision: expected, request_id: attempt.current.id,
          confirmed: true, data_processing_consent: true, allow_incomplete: true, ...(contactChanged ? { contact } : {}) }, user);
        cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => ({ draft: null, revisions: [], ...old, latest: record, questionnaire_started: true }));
        void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
        opened.current = record.profile_revision;
      }
      if (displayName !== undefined && displayName !== name) {
        const updated = await request<AccountProfile>('/account/profile', { method: 'PATCH', body: JSON.stringify({ display_name: displayName }), expectedUser: user });
        cache.setQueryData(['account', 'profile'], updated);
        void auth.refresh();
      }
      return true;
    } catch (problem) {
      if (problem instanceof ApiError && problem.status === 409) {
        // The open form holds the whole section, so it must not re-save values read before the other save.
        await cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
        opened.current = revisionNow(); setGeneration(value => value + 1); setDirty(false);
        setError('这份资料刚在别处更新过，已换成最新内容，请重新修改后保存。');
      } else setError(saveError(problem));
      return false;
    } finally { busy.current = false; setSaving(false); }
  }

  function open(key: SectionKey) {
    // While a save is in flight no other section opens, so its result cannot close a newer draft.
    if (editing === key || busy.current) return;
    if (dirty && !window.confirm('当前修改尚未保存，确定放弃吗？')) return;
    session.current++; opened.current = revisionNow(); setEditing(key); setSaved(null); setError(''); setDirty(false);
  }
  function startFill(section: FillSection) {
    if (busy.current) return;
    session.current++; opened.current = revisionNow(); setError(''); setFill(section);
  }
  const ctx: Editing = {
    save: (apply, displayName, contact) => {
      const section = editing, mine = session.current;
      void persist(apply, displayName, consent, contact).then(ok => { if (ok && session.current === mine) { setDirty(false); setEditing(null); setSaved(section); } });
    },
    fail: setError,
    cancel: () => { session.current++; setEditing(null); setError(''); setDirty(false); },
    touch: () => setDirty(true),
    saving, error, needsConsent, consent,
    setConsent: value => { setConsent(value); setError(''); },
  };

  function chooseFile(section: FillSection | null) { uploadFor.current = section; fileInput.current?.click(); }
  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0], target = uploadFor.current;
    event.target.value = ''; uploadFor.current = null;
    if (!file) return;
    setUploading(true); setUploadProblem('');
    try {
      const user = owner;
      if (!user) return;
      // Re-selecting the current resume does not store a second copy.
      const record = await keepCurrentResume(file, user, known.current, () => alive.current && signedIn.current === user);
      if (!record || !alive.current) return;
      cache.setQueryData(resumeKey(user), record);
      void cache.invalidateQueries({ queryKey: ['materials', user] });
      if (target) startFill(target);
    } catch (problem) { if (alive.current) setUploadProblem(uploadError(problem)); }
    finally { if (alive.current) setUploading(false); }
  }

  if (status.isPending) return <div className="pb"><div className="page-loading" role="status">正在读取个人资料…</div></div>;
  if (status.isError) return <div className="pb"><p className="pb-error" role="alert">个人资料暂时读不出来。<button className="text-button" type="button" onClick={() => void status.refetch()}>重新读取</button></p></div>;

  const b = sec(profile, 'background');
  const identity = [str(b.school), str(b.major), num(b.entry_year) !== null ? `申请 ${b.entry_year} 年入学` : ''].filter(Boolean);
  const fallback = { school: account.data?.university.trim() ?? '', major: account.data?.major.trim() ?? '' };
  const views: Record<SectionKey, () => ReactNode> = {
    basic: () => <BasicView profile={profile} name={name} contact={contactOf(latest)} />, scores: () => <ScoresView profile={profile} />, experience: () => <ExperienceView profile={profile} />,
    interests: () => <InterestsView profile={profile} />, goals: () => <GoalsView profile={profile} />,
  };
  const forms: Record<SectionKey, () => ReactNode> = {
    basic: () => <BasicEditor profile={profile} name={name} contact={contactOf(latest)} fallback={fallback} ctx={ctx} />, scores: () => <ScoresEditor profile={profile} ctx={ctx} />,
    experience: () => <ExperienceEditor profile={profile} ctx={ctx} />, interests: () => <InterestsEditor profile={profile} ctx={ctx} />, goals: () => <GoalsEditor profile={profile} ctx={ctx} />,
  };

  return <div className="pb">
    {searchParams.get('from') === 'questionnaire' && <p className="intake-notice" role="status">已保存到个人资料。 <Link to="/materials">去申请材料</Link></p>}
    <header className="pb-head">
      <div className="pb-id">
        <span className="pb-avatar" aria-hidden="true">{Array.from(name.trim())[0]?.toUpperCase() || '我'}</span>
        <h1>{name}<span className="sub">{identity.length ? identity.map((part, i) => <Fragment key={part}>{i > 0 && ' '}<span className="nw">{part}{i < identity.length - 1 ? ' ·' : ''}</span></Fragment>) : '补全背景、经历与目标。'}</span></h1>
      </div>
      {!resume.isError && <div className="pb-resume">
        <span className="pb-resume-icon"><FileText size={20} aria-hidden="true" /></span>
        <span className="pb-resume-text">{resume.data
          ? <><strong>{resume.data.filename}</strong><span>{day(resume.data.created_at)}上传</span></>
          : <><strong>简历</strong><span>{resume.isPending ? '正在读取…' : '未上传'}</span></>}</span>
        <button className="text-button" type="button" disabled={uploading || resume.isPending} onClick={() => chooseFile(null)}>{uploading ? '正在上传…' : resume.data ? '替换' : '上传'}</button>
      </div>}
      <input ref={fileInput} type="file" accept={resumeAccept} className="sr-only" tabIndex={-1} aria-label="上传简历" onChange={event => void upload(event)} />
    </header>
    {uploadProblem && <p className="pb-error pb-head-error" role="alert">{uploadProblem}</p>}
    <div className={`pb-grid${editing ? ' is-editing' : ''}`}>
      {tiles.map(tile => {
        const empty = sectionEmpty(profile, tile.key), isEditing = editing === tile.key;
        return <Tile key={tile.key} tile={tile} empty={empty} editing={isEditing} saved={saved === tile.key} locked={saving} onEdit={() => open(tile.key)}>
          {isEditing ? <Fragment key={generation}>{forms[tile.key]()}</Fragment> : empty ? <div className="pb-empty">
            <p>未填写。</p>
            <div className="pb-empty-actions">
              <Link className="button button--secondary" to="/application-profile"><ClipboardList size={16} aria-hidden="true" />用入门问卷填写</Link>
              {tile.resume && (resume.data
                ? <button className="button button--secondary" type="button" disabled={saving} onClick={() => startFill(tile.resume!)}><FileText size={16} aria-hidden="true" />从简历补全</button>
                : <button className="button button--secondary" type="button" disabled={saving || uploading || resume.isPending} onClick={() => chooseFile(tile.resume!)}><Upload size={16} aria-hidden="true" />上传简历</button>)}
            </div>
          </div> : views[tile.key]()}
        </Tile>;
      })}
    </div>
    <ResumeFill key={fill ?? 'closed'} section={fill} file={resume.data ?? null} owner={owner ?? ''} profile={profile} needsConsent={needsConsent}
      saving={saving} error={fill ? error : ''} onClose={() => { setFill(null); setError(''); }}
      onSave={apply => { const section = fill, mine = session.current; void persist(apply, undefined, true).then(ok => { if (ok && session.current === mine) { setFill(null); setSaved(section); } }); }} />
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="修改尚未保存">
      <div className="form-actions pb-dialog-actions">
        <button className="button button--secondary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续编辑</button>
        <button className="button button--primary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.proceed(); }}>放弃修改并离开</button>
      </div>
    </Dialog>
  </div>;
}
