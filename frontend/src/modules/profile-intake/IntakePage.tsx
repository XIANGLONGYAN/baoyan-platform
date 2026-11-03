import { useEffect, useRef, useState, type ChangeEvent } from 'react';
import { useBlocker } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowLeft, ArrowRight, Check, ClipboardCheck, Download, FileUp, History, Save } from 'lucide-react';
import { Dialog } from '../../shared/Dialog';
import { formatDate } from '../../shared/format';
import { getProfile } from '../accounts/api';
import { confirmProfile, getIntake, getRevision, intakeError, saveDraft, validateProfile, type Issue, type ProfileRecord, type ProfileStatus, type StudentProfile } from './api';
import { normalizeImport, questions, type Key, type Question } from './questions';
import './intake.css';

const labels: Record<string, string> = Object.fromEntries(questions.flatMap(q => q.fields.map(f => [f.key, f.label])));
Object.assign(labels, { projects: '结构化经历', independent_outcomes: '独立成果', future_goal: '结构化未来目标', target_discipline: '目标学科', hard_constraints: '结构化硬性条件', exams: '结构化考试记录', selected: '选择', name: '名称', contribution: '个人贡献', methods: '方法', tools: '工具', outcomes: '成果', priority_domains: '优先领域' });
function present(value: unknown): string {
  if (value === null || value === undefined || value === '') return '未提供';
  if (typeof value === 'boolean') return value ? '是' : '否';
  if (Array.isArray(value)) return value.length ? value.map(present).join('；') : '未提供';
  if (typeof value === 'object') return Object.entries(value).map(([key, v]) => `${labels[key] || key}：${present(v)}`).join('；') || '未提供';
  return String(value);
}
function download(value: unknown, name: string) {
  const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json;charset=utf-8' }));
  const link = document.createElement('a'); link.href = url; link.download = name; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function answers(profile: StudentProfile, key: Key): Record<string, unknown> {
  return (profile[key] || {}) as Record<string, unknown>;
}
function AnswerSummary({ profile }: { profile: StudentProfile }) {
  return <div className="intake-summary">{questions.map((q, index) => <section key={q.key}><h3>{String(index + 1).padStart(2, '0')} · {q.title}</h3><dl>{Object.entries(answers(profile, q.key)).filter(([, v]) => v !== null && v !== '' && !(Array.isArray(v) && !v.length) && !(v && typeof v === 'object' && !Object.keys(v).length)).map(([key, value]) => <div key={key}><dt>{labels[key] || key}</dt><dd>{present(value)}</dd></div>)}</dl>{!Object.keys(answers(profile, q.key)).length && <p className="muted">未提供</p>}</section>)}</div>;
}
function QuestionFields({ question, profile, change }: { question: Question; profile: StudentProfile; change: (key: string, value: unknown) => void }) {
  const section = answers(profile, question.key);
  const extra = Object.fromEntries(Object.entries(section).filter(([k, v]) => !question.fields.some(f => f.key === k) && v !== null && v !== '' && !(Array.isArray(v) && !v.length) && !(v && typeof v === 'object' && !Object.keys(v).length)));
  return <div className="intake-fields">{question.fields.map(field => {
    const value = section[field.key];
    const id = `intake-${question.key}-${field.key}`;
    if (field.kind === 'multi') {
      const selected = Array.isArray(value) ? value.filter((v): v is string => typeof v === 'string') : [];
      const options = [...new Set([...(field.options || []), ...selected])];
      return <fieldset className="intake-choices" key={field.key}><legend>{field.label}</legend>{options.map(option => <label key={option}><input type="checkbox" checked={selected.includes(option)} onChange={e => change(field.key, e.target.checked ? [...selected, option] : selected.filter(v => v !== option))} /><span>{option}</span></label>)}</fieldset>;
    }
    return <div className="intake-field" key={field.key}><label htmlFor={id}>{field.label}</label>
      {field.kind === 'select' ? <select id={id} value={typeof value === 'string' ? value : ''} onChange={e => change(field.key, e.target.value)}><option value="">请选择</option>{[...new Set([...(field.options || []), ...(typeof value === 'string' && value ? [value] : [])])].map(v => <option key={v}>{v}</option>)}</select>
        : field.kind === 'textarea' || field.kind === 'list' ? <textarea id={id} rows={field.kind === 'list' ? 3 : 5} maxLength={6000} value={field.kind === 'list' ? (Array.isArray(value) ? value.join('\n') : '') : typeof value === 'string' ? value : ''} onChange={e => change(field.key, field.kind === 'list' ? e.target.value.split('\n') : e.target.value)} />
          : <input id={id} type={field.kind === 'number' ? 'number' : 'text'} maxLength={300} min={field.min} max={field.max} step={field.key === 'grade_value' ? 'any' : 1} value={typeof value === 'string' || typeof value === 'number' ? value : ''} onChange={e => change(field.key, field.kind === 'number' ? e.target.value === '' ? null : Number(e.target.value) : e.target.value)} />}
      {field.hint && <small>{field.hint}</small>}</div>;
  })}{Object.keys(extra).length > 0 && <details className="intake-imported"><summary>保留的结构化信息</summary><p>这些字段来自已保存或导入的画像，将随本次确认保留；如果与上方修改矛盾，请先核对。</p><p>{present(extra)}</p><button className="button button--secondary" type="button" onClick={() => { if (window.confirm('清除本题导入的结构化信息？本次未确认前不会改动历史画像。')) Object.keys(extra).forEach(key => change(key, undefined)); }}>清除本题补充字段</button></details>}</div>;
}

function IntakeEditor({ initial }: { initial: ProfileStatus }) {
  const cache = useQueryClient();
  const [profile, setProfile] = useState<StudentProfile>(initial.latest?.student_profile || {});
  const [saved, setSaved] = useState(JSON.stringify(initial.latest?.student_profile || {}));
  const [step, setStep] = useState(initial.latest ? questions.length : 0);
  const [record, setRecord] = useState(initial.latest);
  const [baseRevision, setBaseRevision] = useState(initial.latest?.profile_revision || 0);
  const [draftRevision, setDraftRevision] = useState(initial.draft?.revision || 0);
  const [issues, setIssues] = useState<Issue[]>([]);
  const [pending, setPending] = useState(false);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const [consent, setConsent] = useState(false);
  const [archive, setArchive] = useState<ProfileRecord | null>(null);
  const [importOpen, setImportOpen] = useState(false);
  const [imported, setImported] = useState<StudentProfile | null>(null);
  const [importError, setImportError] = useState('');
  const file = useRef<HTMLInputElement>(null);
  const heading = useRef<HTMLHeadingElement>(null);
  const busy = useRef(false);
  const mounted = useRef(true);
  const request = useRef({ signature: '', id: '' });
  const dirty = JSON.stringify(profile) !== saved;
  const blocker = useBlocker(dirty);
  const question = questions[step];
  const status = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal), initialData: initial });

  useEffect(() => { mounted.current = true; return () => { mounted.current = false; }; }, []);
  useEffect(() => { heading.current?.focus({ preventScroll: true }); }, [step]);
  useEffect(() => {
    if (!dirty) return;
    const warn = (e: BeforeUnloadEvent) => { e.preventDefault(); e.returnValue = ''; };
    window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn);
  }, [dirty]);

  function replace(next: StudentProfile) { setProfile(next); setConfirmed(false); setIssues([]); setNotice(''); setError(''); }
  function change(key: string, value: unknown) {
    if (busy.current || !question) return;
    setProfile(current => ({ ...current, [question.key]: { ...answers(current, question.key), [key]: value } }));
    setConfirmed(false); setIssues([]); setNotice(''); setError('');
  }
  async function operation(action: () => Promise<void>) {
    if (busy.current) return;
    busy.current = true; setPending(true); setError(''); setNotice('');
    try { await action(); } catch (e) { if (mounted.current) setError(intakeError(e)); }
    finally { busy.current = false; if (mounted.current) setPending(false); }
  }
  function go(index: number) { setStep(index); setIssues([]); setError(''); }
  async function review() {
    await operation(async () => {
      const result = await validateProfile(profile);
      if (!mounted.current) return;
      setIssues(result.issues); setStep(questions.length); setConfirmed(false);
    });
  }
  async function draft() {
    await operation(async () => {
      const result = await saveDraft({ student_profile: profile, expected_revision: draftRevision });
      if (!mounted.current) return;
      setDraftRevision(result.revision); setSaved(JSON.stringify(profile)); setNotice('草稿已保存到当前账号，尚未作为确认画像提供给下游。');
      void cache.invalidateQueries({ queryKey: ['profile-intake'] });
    });
  }
  async function submit() {
    if (!confirmed || !consent) { setError('请先核对当前内容，并同意保存处理。'); return; }
    await operation(async () => {
      const validation = await validateProfile(profile);
      if (!validation.complete) { setIssues(validation.issues); setConfirmed(false); return; }
      const signature = JSON.stringify([profile, baseRevision]);
      if (request.current.signature !== signature) request.current = { signature, id: crypto.randomUUID() };
      const result = await confirmProfile({ student_profile: profile, expected_revision: baseRevision, request_id: request.current.id, confirmed: true, data_processing_consent: true });
      if (!mounted.current) return;
      setRecord(result); setBaseRevision(result.profile_revision); setProfile(result.student_profile);
      setSaved(JSON.stringify(result.student_profile)); setConfirmed(false); setConsent(false);
      setNotice(`确认画像 v${result.profile_revision} 已保存。历史版本保持原样。`);
      void cache.invalidateQueries({ queryKey: ['profile-intake'] });
    });
  }
  async function importFile(event: ChangeEvent<HTMLInputElement>) {
    const selected = event.target.files?.[0]; event.target.value = '';
    if (!selected) return;
    setImported(null); setImportError(''); setImportOpen(true);
    try {
      if (selected.size > 60_000) throw new Error('请选择不超过60KB的画像JSON。');
      const text = await selected.text(); const value = JSON.parse(text.replace(/^\uFEFF/, ''));
      setImported(normalizeImport(value));
    } catch (e) { setImportError(e instanceof Error ? e.message : '无法读取文件。'); }
  }
  function exportDraft() { download({ schema_version: 'baoyan_student_profile.v1.0', status: 'unconfirmed_draft', student_profile: profile }, '研路AI-画像草稿.json'); }

  return <>
    <div className="intake-toolbar"><button className="button button--secondary" type="button" onClick={() => file.current?.click()} disabled={pending}><FileUp size={16} />导入旧画像</button><input ref={file} className="sr-only" type="file" accept="application/json,.json" aria-label="导入画像JSON" onChange={importFile} /><button className="button button--secondary" type="button" onClick={exportDraft}><Download size={16} />下载当前答案</button><button className="button button--secondary" type="button" onClick={() => void draft()} disabled={pending}><Save size={16} />{pending ? '处理中…' : '保存草稿'}</button></div>
    {status.data.draft && <details className="intake-draft"><summary>账号中有已保存草稿 · {formatDate(status.data.draft.updated_at)}</summary><p>草稿不是确认画像。继续草稿会替换当前编辑内容，历史确认版本不受影响。</p><button type="button" className="button button--secondary" disabled={pending} onClick={() => { if (dirty && !window.confirm('用账号中保存的草稿替换当前未保存内容？')) return; replace(status.data.draft!.student_profile); setSaved(JSON.stringify(status.data.draft!.student_profile)); setDraftRevision(status.data.draft!.revision); setStep(0); }}>继续草稿</button></details>}
    {notice && <p className="intake-notice" role="status"><Check size={17} />{notice}</p>}
    {error && <p className="intake-error" role="alert">{error}</p>}
    <div className="intake-layout"><label className="intake-mobile-nav"><span>当前章节</span><select aria-label="选择画像章节" value={step} disabled={pending} onChange={e => Number(e.target.value) === questions.length ? void review() : go(Number(e.target.value))}>{questions.map((q, i) => <option key={q.key} value={i}>{String(i + 1).padStart(2, '0')} · {q.title}</option>)}<option value={questions.length}>核对与确认</option></select></label><nav className="intake-nav" aria-label="画像章节">{questions.map((q, index) => <button type="button" key={q.key} aria-current={step === index ? 'step' : undefined} onClick={() => go(index)} disabled={pending}><span>{String(index + 1).padStart(2, '0')}</span>{q.title.replace('？', '')}</button>)}<button type="button" aria-current={step === questions.length ? 'step' : undefined} onClick={() => void review()} disabled={pending}><ClipboardCheck size={16} />核对与确认</button></nav>
      <section className="intake-main" aria-busy={pending}>
        {question ? <><p className="intake-kicker">研究画像 · {String(step + 1).padStart(2, '0')} / 18{question.optional ? ' · 选填' : ''}</p><h2 ref={heading} tabIndex={-1}>{question.title}</h2><p className="intake-hint">{question.hint}</p>
          {question.key === 'background' && <button type="button" className="button button--secondary" disabled={pending} onClick={() => void operation(async () => { const account = await getProfile(); if (!mounted.current) return; setProfile(current => ({ ...current, background: { grade_scale: '', qualification: '', rank_basis: '', ...current.background, school: current.background?.school || account.university, major: current.background?.major || account.major } })); setConfirmed(false); setNotice('已预填个人资料中的院校与专业，请核对。不会将账号简介自动解释为未来研究目标。'); })}>从个人资料预填院校与专业</button>}
          <fieldset className="intake-editable" disabled={pending}><QuestionFields question={question} profile={profile} change={change} /></fieldset>
          <div className="intake-actions"><button className="button button--secondary" type="button" disabled={pending || step === 0} onClick={() => go(step - 1)}><ArrowLeft size={16} />上一步</button><button className="button button--primary" type="button" disabled={pending} onClick={() => step === questions.length - 1 ? void review() : go(step + 1)}>{step === questions.length - 1 ? '核对我的画像' : '下一步'}<ArrowRight size={16} /></button></div>
        </> : <><p className="intake-kicker">由你确认，再供后续服务使用</p><h2 ref={heading} tabIndex={-1}>核对你的研究画像</h2><p className="intake-hint">背景自报、未来意愿、偏好与未知分别保留。AI辅助尚未迁移，本页不会向模型发送资料。</p>
          {issues.length > 0 && <div className="intake-error" role="alert"><strong>以下信息仍需确认</strong><ul>{issues.map(issue => <li key={issue.field}><button type="button" onClick={() => go(questions.findIndex(q => q.key === issue.field))}>{issue.message}</button></li>)}</ul></div>}
          <AnswerSummary profile={profile} />
          <div className="intake-confirm"><label><input type="checkbox" checked={confirmed} disabled={pending} onChange={e => setConfirmed(e.target.checked)} />我已核对当前全部内容，确认它表达了我的情况与意愿。</label><label><input type="checkbox" checked={consent} disabled={pending} onChange={e => setConsent(e.target.checked)} />同意将当前画像保存到我的账号，供后续经授权的服务使用。</label><button className="button button--primary" type="button" disabled={pending || !confirmed || !consent || issues.length > 0} onClick={() => void submit()}><ClipboardCheck size={17} />{pending ? '正在保存…' : baseRevision ? '确认保存新版本' : '确认并保存画像'}</button><p>保存不会自动运行导师推荐、发信或调用付费模型。</p></div>
        </>}
      </section></div>
    <section className="intake-history"><h2><History size={19} />已确认版本</h2>{record ? <><p>当前确认版本 <strong>v{record.profile_revision}</strong> · {formatDate(record.created_at)} · {record.gaps.length ? '部分信息保留未知' : '必要信息已确认'}</p><div className="intake-history-buttons">{status.data.revisions.map(rev => <button className="button button--secondary" type="button" key={rev.profile_revision} disabled={pending} onClick={() => void operation(async () => { const result = await getRevision(rev.profile_revision); if (mounted.current) setArchive(result); })}>查看 v{rev.profile_revision}</button>)}<button className="button button--secondary" type="button" onClick={() => download(record, '研路AI-确认画像.json')}><Download size={16} />下载确认画像</button></div></> : <p>还没有确认画像。保存草稿不会创建确认版本。</p>}</section>
    <Dialog open={archive !== null} onClose={() => setArchive(null)} title={`确认画像 v${archive?.profile_revision || ''}`}><p className="intake-hint">{archive && formatDate(archive.created_at)} · 历史快照，不随当前编辑变化。</p>{archive && <><AnswerSummary profile={archive.student_profile} /><p className="intake-hash">画像摘要：{archive.profile_hash}</p><button className="button button--secondary" type="button" onClick={() => download(archive, '研路AI-确认画像.json')}>下载此版本</button></>}</Dialog>
    <Dialog open={importOpen} onClose={() => { setImportOpen(false); setImported(null); }} title="导入后，先核对再确认">{importError ? <p role="alert">{importError}</p> : imported ? <><p className="intake-hint">仅提取 student_profile；旧凭证、旧确认状态、AI建议与对话、画像正文和原始草稿不导入。结构化补充字段会保留展示。导入只影响当前编辑，尚未保存到账号。</p><AnswerSummary profile={imported} /><button type="button" className="button button--primary" onClick={() => { replace(imported); setStep(0); setImportOpen(false); setImported(null); }}>用这些内容替换当前草稿</button></> : <p role="status">正在读取…</p>}</Dialog>
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="画像还有未保存的修改"><p>可以继续编辑并保存草稿，或下载当前答案。离开会丢失尚未保存的修改。</p><div className="intake-actions"><button className="button button--secondary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续编辑</button><button className="button button--primary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.proceed(); }}>放弃修改并离开</button></div></Dialog>
  </>;
}

export default function IntakePage() {
  const status = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal) });
  return <div className="intake-page"><div className="welcome-heading"><div><h1>研究画像</h1><p className="page-description">从真实经历与未来志向出发。每个选择，都由你决定。</p></div></div><p className="intake-scope">手动完善18类信息，或导入原问卷的画像JSON。当前暂不提供材料解析、AI分析与导师匹配。</p>
    {status.isPending ? <div className="page-loading" role="status">正在读取你的画像…</div> : status.data ? <IntakeEditor initial={status.data} /> : <div className="intake-error" role="alert">{intakeError(status.error)}<button className="button button--secondary" type="button" onClick={() => void status.refetch()}>重新读取</button></div>}</div>;
}
