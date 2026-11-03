import { useEffect, useMemo, useRef, useState, type ChangeEvent } from 'react';
import { useBlocker } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { Download, FileUp, History, Save } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import { formatDate } from '../../shared/format';
import { getIntake, intakeError, type ProfileRecord } from './api';
import type { components } from './api.generated';
import { originalDocument } from './original-document';
import './intake.css';

type Json = Record<string, unknown>;
type OriginalState = components['schemas']['OriginalStateRead'];
type OriginalDraft = components['schemas']['OriginalDraftRead'];
type OriginalRevision = components['schemas']['OriginalRevisionRead'];

const assistOperations = new Set(['parse-resume', 'suggest-fields', 'clarify-direction', 'analyze-profile', 'polish-resume']);
function dump(value: unknown, filename: string) { const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json;charset=utf-8' })); const a = document.createElement('a'); a.href = url; a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
function details(value: unknown): string { if (value === null || value === undefined || value === '') return '未提供'; if (typeof value === 'object') return JSON.stringify(value, null, 2); return String(value); }
function errorText(error: unknown) {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = { MODEL_NOT_CONFIGURED: 'DeepSeek服务尚未配置，可以先手动填写。', MODEL_QUOTA_EXCEEDED: '模型账户额度不足，请联系管理员检查。', MODEL_RATE_LIMITED: '模型服务请求较频繁，请稍后重试。', MODEL_INVALID_RESPONSE: '模型返回的内容不完整，请减少材料后重试。', MODEL_TIMEOUT: '模型响应超时，当前答案仍保留。', AI_CONSENT_REQUIRED: '请先同意由DeepSeek处理相关资料。', PROFILE_INCOMPLETE: '资料仍有待确认的内容，请返回核对。' };
    if (messages[error.code]) return messages[error.code];
  }
  return intakeError(error);
}

/** A confirmed profile without raw answers is converted only to editable hints.
 * The student must review every section again before saving a new version. */
function snapshotFromFile(input: unknown): Json {
  if (!input || typeof input !== 'object' || Array.isArray(input)) throw Error('请选择画像JSON文件。');
  const root = input as Json;
  if (root.questionnaire_state && typeof root.questionnaire_state === 'object') return root.questionnaire_state as Json;
  const envelope = ((root.data as Json | undefined)?.profile || root) as Json;
  if (envelope.questionnaire_state && typeof envelope.questionnaire_state === 'object') return envelope.questionnaire_state as Json;
  if (envelope.raw_answers && typeof envelope.raw_answers === 'object') return { questionnaire: { v: 6, data: envelope.raw_answers, feedback: {}, resume: {}, ai_consent: false }, page: 18, remember: false };
  if (root.questionnaire && typeof root.questionnaire === 'object') return root;
  const p = envelope.student_profile as Record<string, Json> | undefined;
  if (!p) throw Error('文件缺少原始答卷或student_profile。');
  const data: Record<string, Json> = structuredClone(p);
  for (const [key, field] of [['application', 'progress'], ['path', 'accepted_paths'], ['goal', 'goals'], ['english', 'languages'], ['skills', 'additional_skills'], ['methods', 'accepted_methods'], ['career', 'routes'], ['materials', 'willing_to_provide']] as const) data[key] = { ...data[key], selected: p[key]?.[field] || [] };
  data.path = { ...data.path, primary: p.path?.preferred_path || '' };
  const interest = p.interests || {}, goal = interest.future_goal as Json | undefined;
  data.interests = { ...interest, selected: interest.accepted_topics || [], custom: interest.custom_topic || '', target_domains: goal?.priority_domains || [], target_order: Array.isArray(goal?.domain_ranking) ? '按下面顺序' : '并列，尚无先后', strength: interest.direction_strength || '', domain_method: interest.domain_method_priority || '', matching_mode: (envelope.matching_policy as Json | undefined)?.mode || '', explore: interest.exploration_clues || {} };
  data.methods.primary = p.methods?.preferred_method || '';
  for (const key of ['priorities', 'guidance']) data[key] = { ...data[key], selected: p[key]?.selected || p[key]?.important_factors || [], order_mode: p[key]?.ranking ? '按下面顺序' : '尚无顺序', verify: p[key]?.verify_after_contact || '' };
  data.constraints = { ...data.constraints, selected: Object.keys((p.constraints?.hard_constraints || {}) as Json), requirements: Object.fromEntries(Object.entries((p.constraints?.hard_constraints || {}) as Json).map(([k, v]) => [k, (v as Json)?.description || ''])), direction_confirm: '先作为偏好，不做排除' };
  const discipline = p.transition?.target_discipline as Json | undefined;
  data.transition = { ...data.transition, catalog_field: discipline?.id || '', catalog_group: discipline?.group || '' };
  data.supplement = { ...data.supplement, text: p.supplement?.text || p.supplement?.notes || '' };
  return { questionnaire: { v: 6, data, feedback: {}, resume: {}, ai_consent: false }, page: 18, remember: false };
}

function QuestionnaireSession({ initial, owner }: { initial: OriginalState; owner: string }) {
  const frame = useRef<HTMLIFrameElement>(null);
  const channel = useRef(crypto.randomUUID()).current;
  const [height, setHeight] = useState(1000);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [latest, setLatest] = useState(initial.latest);
  const [archive, setArchive] = useState<OriginalRevision | null>(null);
  const [imported, setImported] = useState<Json | null>(null);
  const [importError, setImportError] = useState('');
  const [importOpen, setImportOpen] = useState(false);
  const file = useRef<HTMLInputElement>(null);
  const snapshot = useRef<Json | null>(initial.state);
  const [snapshotReady, setSnapshotReady] = useState(initial.state !== null);
  const saved = useRef(JSON.stringify(initial.state));
  const firstSnapshot = useRef(true);
  const profileRevision = useRef(initial.profile_revision);
  const draftRevision = useRef(initial.draft_revision);
  const confirmAttempt = useRef<{ signature: string; body: components['schemas']['OriginalConfirmWrite'] | null }>({ signature: '', body: null });
  const busyRef = useRef(false);
  const alive = useRef(true);
  const history = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal) });
  const blocker = useBlocker(dirty);
  // Keep the running original document stable when a draft or history query updates.
  const document = useMemo(() => originalDocument({ channel, owner, state: initial.state, ai: initial.ai, profileRevision: initial.profile_revision, origin: window.location.origin }), [channel, owner]);
  const command = (action: string, state?: Json) => frame.current?.contentWindow?.postMessage({ type: 'yanlu-original-command', channel, action, state }, window.location.origin);

  useEffect(() => {
    alive.current = true;
    const receive = async (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== window.location.origin || event.data?.channel !== channel) return;
      const message = event.data;
      if (message.type === 'yanlu-original-resize') { if (Number.isFinite(message.height)) setHeight(Math.min(50000, Math.max(600, message.height))); return; }
      if (message.type === 'yanlu-original-scroll') { frame.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); return; }
      if (message.type === 'yanlu-original-show-history') { window.document.getElementById('original-profile-history')?.scrollIntoView({ behavior: 'smooth' }); return; }
      if (message.type === 'yanlu-original-snapshot') { snapshot.current = message.state; setSnapshotReady(true); if (firstSnapshot.current) { firstSnapshot.current = false; saved.current = JSON.stringify(message.state); } setDirty(JSON.stringify(message.state) !== saved.current); return; }
      if (message.type !== 'yanlu-original-request' || typeof message.id !== 'string') return;
      const respond = (ok: boolean, data?: unknown, text?: string) => { if (alive.current) frame.current?.contentWindow?.postMessage({ type: 'yanlu-original-response', channel, id: message.id, ok, data, message: text }, window.location.origin); };
      try {
        if (message.action === 'assist' && assistOperations.has(message.body?.operation)) {
          const value = await request<unknown>(`/profile-intake/assist/${message.body.operation}`, { method: 'POST', body: JSON.stringify({ payload: message.body.payload, consent: true, request_id: message.body.request_id }) });
          respond(true, value); return;
        }
        if (message.action === 'confirm') {
          if (busyRef.current) throw Error('正在保存，请稍候。');
          busyRef.current = true; setBusy(true); setError('');
          const body = message.body;
          const { exported_at: _exportedAt, ...stableProfile } = body.profile;
          const signature = JSON.stringify([stableProfile, profileRevision.current]);
          if (confirmAttempt.current.signature !== signature) confirmAttempt.current = { signature, body: { profile: body.profile, state: body.state, expected_revision: profileRevision.current, request_id: crypto.randomUUID(), confirmed: true, data_processing_consent: true } };
          const value = await request<ProfileRecord>('/profile-intake/original/confirm', { method: 'POST', body: JSON.stringify(confirmAttempt.current.body) });
          if (!alive.current) return;
          profileRevision.current = value.profile_revision; snapshot.current = body.state; saved.current = JSON.stringify(body.state); setDirty(false); setLatest(value); setNotice(`确认画像 v${value.profile_revision} 已保存。`); void history.refetch(); respond(true, value); return;
        }
        respond(false, undefined, '不支持的问卷操作。');
      } catch (problem) { const text = problem instanceof Error && !(problem instanceof ApiError) ? problem.message : errorText(problem); setError(text); respond(false, undefined, text); }
      finally { if (message.action === 'confirm') { busyRef.current = false; if (alive.current) setBusy(false); } }
    };
    window.addEventListener('message', receive);
    return () => { alive.current = false; window.removeEventListener('message', receive); };
  }, [channel]);
  useEffect(() => { if (!dirty) return; const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; }; window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn); }, [dirty]);

  async function saveAccountDraft() {
    if (!snapshot.current || busyRef.current) return;
    busyRef.current = true; setBusy(true); setError('');
    const submitted = structuredClone(snapshot.current);
    try { const value = await request<OriginalDraft>('/profile-intake/original/draft', { method: 'POST', body: JSON.stringify({ state: submitted, expected_revision: draftRevision.current }) }); if (!alive.current) return; draftRevision.current = value.draft_revision; saved.current = JSON.stringify(submitted); setDirty(JSON.stringify(snapshot.current) !== saved.current); setNotice('原版填写进度、材料核对与分析已保存为账号草稿，尚未成为确认画像。'); }
    catch (problem) { if (alive.current) setError(errorText(problem)); }
    finally { busyRef.current = false; if (alive.current) setBusy(false); }
  }
  async function readHistory(revision: number) { if (busyRef.current) return; setBusy(true); try { const result = await request<OriginalRevision>(`/profile-intake/original/revisions/${revision}`); if (alive.current) setArchive(result); } catch (problem) { setError(errorText(problem)); } finally { if (alive.current) setBusy(false); } }
  async function importFile(event: ChangeEvent<HTMLInputElement>) { const selected = event.target.files?.[0]; event.target.value = ''; if (!selected) return; setImportError(''); setImported(null); setImportOpen(true); try { if (selected.size > 600_000) throw Error('请选择600KB以内的画像JSON。'); const parsed = JSON.parse((await selected.text()).replace(/^\uFEFF/, '')); setImported(snapshotFromFile(parsed)); } catch (problem) { setImportError(problem instanceof Error ? problem.message : '文件无法读取。'); } }

  return <>
    <div className="intake-toolbar"><button className="button button--secondary" type="button" disabled={busy || !snapshotReady} onClick={() => void saveAccountDraft()}><Save size={16} />{busy ? '处理中…' : '保存账号草稿'}</button><button className="button button--secondary" type="button" disabled={busy} onClick={() => file.current?.click()}><FileUp size={16} />导入原画像</button><input ref={file} type="file" accept=".json,application/json" className="sr-only" aria-label="导入原画像JSON" onChange={importFile} /><button className="button button--secondary" type="button" onClick={() => { if (snapshot.current) dump(snapshot.current, '研路AI-填写进度.json'); }}><Download size={16} />下载填写进度</button><button className="button button--secondary" type="button" onClick={() => window.document.getElementById('original-profile-history')?.scrollIntoView({ behavior: 'smooth' })}><History size={16} />已保存档案</button></div>
    {initial.state && <p className="intake-original-note">已恢复此账号的填写进度。AI建议与用户确认信息仍分别保留，可继续核对或修改。</p>}
    {notice && <p className="intake-notice" role="status">{notice}</p>}{error && <p className="intake-error" role="alert">{error}</p>}
    <iframe ref={frame} className="original-questionnaire-frame" title="原版研究画像问卷" srcDoc={document} sandbox="allow-scripts allow-same-origin allow-downloads allow-modals" style={{ height }} />
    <section className="intake-history" id="original-profile-history"><h2>已保存档案</h2>{latest ? <><p>最新确认版本 v{latest.profile_revision} · {formatDate(latest.created_at)}</p><div className="intake-history-buttons">{history.data?.revisions.map(revision => <button className="button button--secondary" type="button" disabled={busy} key={revision.profile_revision} onClick={() => void readHistory(revision.profile_revision)}>查看 v{revision.profile_revision}</button>)}<button className="button button--secondary" type="button" onClick={() => dump(latest, '研路AI-确认画像.json')}>下载确认画像</button></div><p>导师匹配将通过独立模块接入，当前保存不会自动发起推荐。</p></> : <p>还没有确认画像。保存账号草稿不会创建确认版本。</p>}</section>
    <Dialog open={archive !== null} onClose={() => setArchive(null)} title={`确认画像 v${archive?.record.profile_revision || ''}`}>{archive && <><p className="intake-hint">{formatDate(archive.record.created_at)} · 历史快照不随当前编辑变化。</p><pre className="original-profile-json">{details(archive.profile || archive.record.student_profile)}</pre><div className="intake-actions"><button className="button button--secondary" type="button" onClick={() => dump(archive.record, '研路AI-确认画像.json')}>下载此版本</button><button className="button button--primary" type="button" disabled={!archive.state} onClick={() => { if (archive.state) { command('restore', archive.state); setArchive(null); setNotice('已将此版本恢复为待核对内容，重新确认后才会建立新版本。'); } }}>以此版本继续编辑</button></div></>}</Dialog>
    <Dialog open={importOpen} onClose={() => setImportOpen(false)} title="导入后先核对">{importError ? <p role="alert">{importError}</p> : imported ? <><p className="intake-hint">导入仅替换当前编辑内容，不带入旧凭证或确认授权；请重新核对。包含原始答卷的文件会恢复原版全部字段，没有原始答卷时将结构化信息转换为待核对填写内容。</p><button className="button button--primary" type="button" onClick={() => { command('restore', imported); setImportOpen(false); setImported(null); }}>恢复到原版问卷核对</button></> : <p>正在读取…</p>}</Dialog>
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="问卷还有未保存的修改"><p>请先保存账号草稿或下载填写进度。离开会丢失未保存的编辑。</p><div className="intake-actions"><button className="button button--secondary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续填写</button><button className="button button--primary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.proceed(); }}>放弃修改并离开</button></div></Dialog>
  </>;
}

export default function OriginalQuestionnaire() {
  const auth = useAuth();
  const original = useQuery({ queryKey: ['profile-intake-original'], queryFn: ({ signal }) => request<OriginalState>('/profile-intake/original/state', { signal }) });
  return <div className="intake-page intake-original-page"><div className="welcome-heading"><div><h1>研究画像</h1><p className="page-description">从原版材料辅助与18个问题开始，核对后保存为你的研究档案。</p></div></div>{original.isPending ? <div className="page-loading" role="status">正在读取原版问卷与账号进度…</div> : original.data && auth.user ? <QuestionnaireSession key={auth.user.id} owner={auth.user.id} initial={original.data} /> : <div className="intake-error" role="alert">{errorText(original.error)}<button className="button button--secondary" type="button" onClick={() => void original.refetch()}>重新读取</button></div>}</div>;
}
