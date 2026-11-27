import { useEffect, useRef, useState } from 'react';
import { flushSync } from 'react-dom';
import { Link, useBlocker, useSearchParams } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, Plus } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { confirmProfile, profileStatusQuery, type StudentProfile } from '../profile-intake/api';
import { Dialog } from './ProfileDialog';
import { ApiError } from '../../shared/http';
import { figures, list, obj, rows, sec, str, type Profile, type ProfileRecord, type ProfileStatus } from './model';
import { GoalsEditor, GoalsView, InterestsEditor, InterestsView, type Editing } from './sections';
import { BasicDetailsEditor, RecordEditor } from './PortfolioEditors';
import { EvidenceLibrary, FileThumbnail, downloadEvidence, portfolioError } from './EvidenceLibrary';
import { categories, deleteRecord, emptyBasic, filesKey, getFiles, newRecord, period, recordPoints, saveBasic, saveRecord, type FileRecord, type ResumeRecord } from './portfolio';
import './profile.css';

function Count({ value }: { value: string }) {
  const [shown, setShown] = useState(value);
  useEffect(() => {
    const target = Number(value);
    if (!value || !Number.isFinite(target) || matchMedia('(prefers-reduced-motion: reduce)').matches) { setShown(value); return; }
    let frame = 0;
    const start = performance.now(), precision = value.split('.')[1]?.length ?? 0;
    const tick = (now: number) => {
      const progress = Math.min(1, (now - start) / 850);
      setShown(progress === 1 ? value : (target * (1 - (1 - progress) ** 3)).toFixed(precision));
      if (progress < 1) frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [value]);
  return <span aria-hidden="true">{shown || '—'}</span>;
}

function RecordCard({ record, featured, files, owner, onOpen, onEdit }: {
  record: ResumeRecord; featured?: boolean; files: FileRecord[]; owner: string; onOpen: () => void; onEdit: () => void;
}) {
  const [flipped, setFlipped] = useState(false);
  const ref = useRef<HTMLElement>(null);
  useEffect(() => {
    const element = ref.current!;
    if (matchMedia('(prefers-reduced-motion: reduce)').matches) return;
    const observer = new IntersectionObserver(entries => {
      if (entries.some(entry => entry.isIntersecting)) {
        element.animate([{ opacity: 0, transform: 'translateY(18px)' }, { opacity: 1, transform: 'translateY(0)' }], { duration: 450, delay: Number(getComputedStyle(element).getPropertyValue('--order') || 0) * 55, easing: 'ease-out', fill: 'backwards' });
        observer.disconnect();
      }
    }, { threshold: .08 });
    observer.observe(element); return () => observer.disconnect();
  }, []);
  const award = ['competition', 'honor'].includes(record.category);
  const proof = files.find(file => record.file_ids?.includes(file.id) && file.media_type.startsWith('image/'));
  return <article ref={ref} className={`pb-record${featured ? ' is-featured' : ''}${flipped ? ' is-flipped' : ''}`} aria-label={record.name}>
    <div className="pb-card-turn">
      <div className="pb-card-front" inert={flipped}>
        <div className="pb-record-top"><span>{categories[record.category]}</span><button className="tile-edit" onClick={onEdit}>编辑</button></div>
        {record.level && <strong className="pb-record-level">{record.level}</strong>}
        <button className="pb-record-open" onClick={() => { if (ref.current) ref.current.style.viewTransitionName = `record-${record.id}`; onOpen(); }}><h3>{record.name}</h3><ArrowUpRight size={18} aria-hidden="true" /></button>
        <p className="pb-record-meta">{[record.organization, record.role, period(record)].filter(Boolean).join(' · ')}</p>
        <p className="pb-record-description">{recordPoints(record).slice(0, 3).join('；')}</p>
        {award && <button className="text-button pb-flip" onClick={() => setFlipped(true)}>翻面看奖状</button>}
      </div>
      <div className="pb-card-back" inert={!flipped}>
        {proof ? <FileThumbnail file={proof} owner={owner} /> : <p className="muted">未上传奖状</p>}
        <button className="text-button" onClick={() => setFlipped(false)}>返回正面</button>
      </div>
    </div>
  </article>;
}

type Editor = { kind: 'basic' | 'interests' | 'study' | 'preferences'; revision: number } | { kind: 'record'; record: ResumeRecord; revision: number; existing: boolean };
export default function ProfilePage() {
  const [searchParams] = useSearchParams();
  const auth = useAuth(), cache = useQueryClient(), owner = auth.user!.id;
  const status = useQuery(profileStatusQuery);
  const files = useQuery({ queryKey: filesKey(owner), queryFn: ({ signal }) => getFiles(signal, owner) });
  const [tab, setTab] = useState('履历'), [editor, setEditor] = useState<Editor | null>(null), [detail, setDetail] = useState<ResumeRecord | null>(null);
  const [dirty, setDirty] = useState(false), [saving, setSaving] = useState(false), [error, setError] = useState(''), [notice, setNotice] = useState('');
  const [consent, setConsent] = useState(false), [conflict, setConflict] = useState(false);
  const attempt = useRef({ key: '', id: '' }), busy = useRef(false), alive = useRef(true);
  const blocker = useBlocker(dirty);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    if (!dirty) return;
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; };
    addEventListener('beforeunload', warn); return () => removeEventListener('beforeunload', warn);
  }, [dirty]);
  const latest = status.data?.latest;
  const profile = (latest?.student_profile ?? {}) as unknown as Profile;
  const records = latest?.resume_records ?? [], basic = latest?.basic ?? emptyBasic, allFiles = files.data ?? [];
  const name = basic.name || auth.user?.email?.split('@')[0] || '我';
  const revision = () => cache.getQueryData<ProfileStatus>(profileStatusQuery.queryKey)?.latest?.profile_revision ?? 0;
  function accept(record: ProfileRecord) {
    cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => ({ draft: null, revisions: [], questionnaire_started: true, ...old, latest: record }));
    void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
  }
  function closeEditor() {
    if (busy.current || (dirty && !window.confirm('当前修改尚未保存，确定放弃吗？'))) return;
    setEditor(null); setDirty(false); setError(''); setConflict(false);
  }
  function open(next: Omit<Extract<Editor, { kind: 'record' }>, 'revision'> | { kind: 'basic' | 'interests' | 'study' | 'preferences' }) {
    setEditor({ ...next, revision: revision() } as Editor); setDirty(false); setError(''); setNotice(''); setConflict(false);
  }
  async function persist(key: unknown, work: (id: string) => Promise<ProfileRecord>) {
    if (busy.current) return;
    if (!latest && !consent) { setError('请先勾选同意保存。'); return; }
    const signature = JSON.stringify([editor?.revision, key]);
    if (attempt.current.key !== signature) attempt.current = { key: signature, id: crypto.randomUUID() };
    busy.current = true; setSaving(true); setError('');
    try {
      const saved = await work(attempt.current.id);
      if (!alive.current) return;
      accept(saved); setEditor(null); setDirty(false); setNotice('已保存。'); attempt.current = { key: '', id: '' };
    } catch (problem) {
      if (!alive.current) return;
      if (problem instanceof ApiError && problem.status === 409 && problem.code !== 'SESSION_CHANGED') setConflict(true);
      setError(portfolioError(problem));
    } finally { busy.current = false; if (alive.current) setSaving(false); }
  }
  function saveGoals(apply: (profile: Profile) => void) {
    if (!editor) return;
    const next = structuredClone(profile); apply(next);
    void persist(next, id => confirmProfile({ student_profile: next as unknown as StudentProfile, expected_revision: editor.revision,
      request_id: id, confirmed: true, data_processing_consent: true, allow_incomplete: true }, owner));
  }
  const ctx: Editing = { save: saveGoals, fail: setError, cancel: closeEditor, touch: () => setDirty(true), saving, error,
    needsConsent: !latest, consent, setConsent };
  function transitionDetail(next: ResumeRecord | null) {
    // Native View Transitions animate the selected card into its expanded view; React flushes inside the snapshot.
    const change = () => flushSync(() => setDetail(next));
    const doc = document as Document & { startViewTransition?: (work: () => void) => unknown };
    if (doc.startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches) doc.startViewTransition(change);
    else change();
  }
  const background = sec(profile, 'background'), interests = sec(profile, 'interests');
  const identity = [str(background.school), str(background.major), [basic.undergraduate_start, basic.undergraduate_end].filter(Boolean).join(' — ')].filter(Boolean);
  const directions = [...list(interests.accepted_topics), str(interests.custom_topic)].filter(Boolean).join(' · ');
  const numbers = figures(profile).figures;
  const grade = numbers.find(item => item.label === '成绩'), rank = numbers.find(item => item.label.includes('排名')), language = numbers.find(item => item !== grade && item !== rank);
  const stats = [{ label: grade?.unit === '/100' ? '均分' : 'GPA', value: grade?.value ?? '', unit: grade?.unit },
    { label: '排名', value: rank?.value ?? '', unit: rank?.unit }, { label: '语言成绩', value: language?.value ?? '', unit: language?.label },
    { label: '获奖数', value: String(records.filter(record => ['competition', 'honor'].includes(record.category)).length) },
    { label: '论文数', value: String(records.filter(record => record.category === 'publication' && str(obj(record.details).type) === '论文').length) }];
  const featured = records.filter(record => record.featured).sort((a, b) => a.featured_order - b.featured_order).slice(0, 4);
  const target = [list(sec(profile, 'path').accepted_paths).join('、'), str(sec(profile, 'path').after_master), list(interests.accepted_topics).join('、'),
    (list(sec(profile, 'location').preferred_regions).length ? list(sec(profile, 'location').preferred_regions) : list(sec(profile, 'location').preferred)).join('、')].filter(Boolean).join(' · ');
  if (status.isPending) return <p role="status">正在读取个人资料…</p>;
  if (status.isError) return <p className="pb-error" role="alert">个人资料暂时读不出来。<button className="text-button" onClick={() => void status.refetch()}>重新读取</button></p>;
  const renderCard = (record: ResumeRecord, isFeatured = false) => <RecordCard key={record.id} record={record} featured={isFeatured} files={allFiles} owner={owner}
    onOpen={() => transitionDetail(record)} onEdit={() => open({ kind: 'record', record, existing: true })} />;
  return <div className="pb">
    {searchParams.get('from') === 'questionnaire' && <p className="intake-notice" role="status">已保存到个人资料。 <Link to="/materials">去申请材料</Link></p>}
    <header className="page-head pb-head">
      <div className="pb-identity"><span className="pb-avatar" aria-hidden="true">{Array.from(name)[0]}</span><div><h1>{name}</h1><p className="sub">{identity.length ? identity.map((part, index) => <span key={index} className={/^\d{4}-/.test(part) ? 'pb-years' : undefined}>{index > 0 && ' · '}{part}</span>) : '个人资料'}</p>{directions && <p className="pb-direction">{directions}</p>}</div></div>
      <section aria-label="基本情况" className="pb-basic-entry"><button className="tile-edit" onClick={() => open({ kind: 'basic' })}>编辑基本情况</button></section>
    </header>
    <dl className="pb-key-numbers">{stats.map(stat => <div key={stat.label}><dt>{stat.label}</dt><dd aria-label={`${stat.label}：${stat.value || '未填写'}${stat.unit || ''}`}><Count value={stat.value} />{stat.unit && <span className="pb-number-unit">{stat.unit}</span>}</dd></div>)}</dl>
    {notice && <p role="status" className="pb-saved">{notice}</p>}
    <div className="pb-tabs" role="tablist" aria-label="个人资料页签">{['履历', '目标', '证明材料'].map((label, index) => <button key={label} role="tab" id={`profile-tab-${index}`} aria-controls="profile-panel" aria-selected={tab === label} tabIndex={tab === label ? 0 : -1}
      onKeyDown={event => { if (['ArrowLeft', 'ArrowRight', 'Home', 'End'].includes(event.key)) { event.preventDefault(); const next = event.key === 'Home' ? 0 : event.key === 'End' ? 2 : (index + (event.key === 'ArrowRight' ? 1 : 2)) % 3; setTab(['履历', '目标', '证明材料'][next]); document.getElementById(`profile-tab-${next}`)?.focus(); } }} onClick={() => { setTab(label); setDetail(null); setNotice(''); }}>{label}</button>)}</div>
    <div id="profile-panel" role="tabpanel" aria-labelledby={`profile-tab-${['履历', '目标', '证明材料'].indexOf(tab)}`}>
      {tab === '履历' && (detail ? <section className="pb-detail page-narrow" style={{ viewTransitionName: `record-${detail.id}` }}>
        <button className="text-button" onClick={() => transitionDetail(null)}>← 履历</button><div className="page-section-head"><h2>{detail.name}</h2><button className="tile-edit" onClick={() => { open({ kind: 'record', record: detail, existing: true }); setDetail(null); }}>编辑</button></div>
        <p>{[categories[detail.category], detail.level, detail.organization, detail.role, period(detail)].filter(Boolean).join(' · ')}</p>
        {recordPoints(detail).map((line, index) => <p className="pb-prose" key={index}>{line}</p>)}
        <dl className="pb-lines">{Object.entries({ grade_value: '成绩', grade_scale: '计分制', rank: '排名', cohort: '总人数', rank_basis: '排名口径', status: '状态', scale: '计分制', venue: '刊物', authorship: '署名', period: '时间', date: '时间' }).map(([key, label]) => str(obj(detail.details)[key]) && <div key={key}><dt>{label}</dt><dd>{str(obj(detail.details)[key])}</dd></div>)}</dl>
        {rows(obj(detail.details).outcomes).map((outcome, index) => <div className="page-section" key={index}><h3>{str(outcome.name) || str(outcome.type) || '成果'}</h3><p>{[str(outcome.type), str(outcome.award), str(outcome.status), str(outcome.date)].filter(Boolean).join(' · ')}</p>{str(outcome.contribution) && <p className="pb-prose">{str(outcome.contribution)}</p>}</div>)}
        <h3>证明文件</h3>{allFiles.filter(file => detail.file_ids?.includes(file.id)).map(file => <button key={file.id} className="text-button" onClick={() => void downloadEvidence(file, owner).catch(problem => setNotice(portfolioError(problem)))}>{file.filename}</button>)}{!detail.file_ids?.length && <p className="muted">未上传</p>}
      </section> : <>
        {!records.length && <div className="pb-empty-profile"><h2>开始记录你的履历</h2><div className="form-actions"><Link className="button button--primary" to="/application-profile">去入门问卷</Link><button className="button button--secondary" onClick={() => setTab('证明材料')}>上传证书</button></div></div>}
        {featured.length > 0 && <section className="pb-featured" aria-label="精选"><div className="page-section-head"><h2>精选</h2></div><div className="pb-featured-grid">{featured.map(record => renderCard(record, true))}</div></section>}
        {Object.entries(categories).map(([key, title]) => { const items = records.filter(record => record.category === key); return <section className="page-section pb-category" key={key} aria-label={title}>
          <div className="page-section-head"><h2>{title}</h2>{items.length > 0 && <button className="tile-edit" aria-label={`新增${title}`} onClick={() => open({ kind: 'record', record: newRecord(key as ResumeRecord['category']), existing: false })}><Plus size={18} aria-hidden="true" /></button>}</div>
          {items.length ? <div className="pb-record-grid">{items.map(record => renderCard(record))}</div> : <div className="pb-category-empty"><span>未填写</span><button className="text-button" onClick={() => open({ kind: 'record', record: newRecord(key as ResumeRecord['category']), existing: false })}>填写</button></div>}
        </section>; })}
      </>)}
      {tab === '目标' && <div className="pb-goals page-narrow"><div className="pb-target"><h2>{target || '未填写目标'}</h2></div>{(['interests', 'study', 'preferences'] as const).map((kind, index) => <section className="page-section" key={kind} aria-label={['研究兴趣', '升学目标', '择校偏好'][index]}><div className="page-section-head"><h2>{['研究兴趣', '升学目标', '择校偏好'][index]}</h2><button className="tile-edit" onClick={() => open({ kind })}>编辑</button></div>{kind === 'interests' ? <InterestsView profile={profile} /> : <GoalsView profile={profile} group={kind} />}</section>)}</div>}
      {tab === '证明材料' && (files.isError ? <p role="alert" className="pb-error">文件暂时读不出来。<button className="text-button" onClick={() => void files.refetch()}>重新读取</button></p> : files.isPending ? <p role="status">正在读取文件…</p> : <EvidenceLibrary owner={owner} files={allFiles} revision={revision} onConfirmed={accept} />)}
    </div>
    <Dialog open={!!editor} onClose={closeEditor} title={editor?.kind === 'record' ? `${editor.existing ? '编辑' : '新增'}履历` : ({ basic: '基本情况', interests: '研究兴趣', study: '升学目标', preferences: '择校偏好' } as const)[editor?.kind ?? 'basic']} className={`pb pb-editor${saving ? ' is-saving' : ''}`}>
      {conflict && <button className="text-button" onClick={() => { if (window.confirm('放弃当前修改并读取最新内容？')) { void status.refetch().then(() => { setEditor(null); setDirty(false); setError(''); setConflict(false); }); } }}>读取最新内容</button>}
      {editor?.kind === 'basic' && <><div className="pb-basic-education"><p>{identity.join(' · ') || '本科背景未填写'}</p><button className="text-button" disabled={saving} onClick={() => { if (dirty && !window.confirm('当前修改尚未保存，确定放弃吗？')) return; const education = records.find(record => record.category === 'education' && record.source_section === 'background') ?? records.find(record => record.category === 'education'); open({ kind: 'record', record: education ?? newRecord('education'), existing: !!education }); }}>编辑本科背景</button></div><BasicDetailsEditor basic={basic} ctx={ctx} onSave={value => void persist(value, id => saveBasic(value, editor.revision, id, owner))} /></>}
      {editor?.kind === 'record' && <RecordEditor record={editor.record} files={allFiles} ctx={ctx} onSave={value => void persist(value, id => saveRecord(value, editor.revision, id, owner))}
        onDelete={editor.existing ? () => void persist(['delete', editor.record.id], id => deleteRecord(editor.record, editor.revision, id, owner)) : undefined} />}
      {editor?.kind === 'interests' && <InterestsEditor profile={profile} ctx={ctx} />}
      {(editor?.kind === 'study' || editor?.kind === 'preferences') && <GoalsEditor profile={profile} ctx={ctx} group={editor.kind} />}
    </Dialog>
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="修改尚未保存"><div className="form-actions"><button className="button button--secondary" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续编辑</button><button className="button button--primary" onClick={() => { if (blocker.state === 'blocked') blocker.proceed(); }}>放弃修改并离开</button></div></Dialog>
  </div>;
}
