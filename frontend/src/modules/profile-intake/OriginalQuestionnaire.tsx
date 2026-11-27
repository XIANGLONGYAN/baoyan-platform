import { useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useBlocker, useNavigate } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Save } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { keepCurrentResume, resumeKey, uploadError } from '../profile/resume';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import { getIntake, intakeError, profileStatusQuery, recordVisit, type ProfileRecord, type ProfileStatus } from './api';
import type { components } from './api.generated';
import { originalDocument } from './original-document';
import './intake.css';

type Json = Record<string, unknown>;
type OriginalState = components['schemas']['OriginalStateRead'];
type OriginalDraft = components['schemas']['OriginalDraftRead'];

const assistOperations = new Set(['parse-resume', 'suggest-fields', 'clarify-direction', 'analyze-profile', 'polish-resume']);
function dump(value: unknown, filename: string) { const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json;charset=utf-8' })); const a = document.createElement('a'); a.href = url; a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
function errorText(error: unknown) {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = { MODEL_NOT_CONFIGURED: 'DeepSeek服务尚未配置，可以先手动填写。', MODEL_QUOTA_EXCEEDED: '模型账户额度不足，请联系管理员检查。', MODEL_RATE_LIMITED: '模型服务请求较频繁，请稍后重试。', MODEL_INVALID_RESPONSE: '模型返回的内容不完整，请减少材料后重试。', MODEL_TIMEOUT: '模型响应超时，当前答案仍保留。', AI_CONSENT_REQUIRED: '请先同意由DeepSeek处理相关资料。', PROFILE_INCOMPLETE: '资料仍有待确认的内容，请返回核对。' };
    if (messages[error.code]) return messages[error.code];
  }
  return intakeError(error);
}

function Head({ children }: { children?: ReactNode }) {
  return <div className="page-head"><div><h1>入门问卷<span className="sub">回答问题，整理经历、研究兴趣与目标。</span></h1></div>{children && <div className="page-actions">{children}</div>}</div>;
}

function QuestionnaireSession({ initial, owner }: { initial: OriginalState; owner: string }) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const frame = useRef<HTMLIFrameElement>(null);
  const channel = useRef(crypto.randomUUID()).current;
  const [height, setHeight] = useState(1000);
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [dirty, setDirty] = useState(false);
  const [leave, setLeave] = useState(false);
  const [overwrite, setOverwrite] = useState(false);
  const overwriteAnswer = useRef<((ok: boolean) => void) | null>(null);
  const snapshot = useRef<Json | null>(initial.state);
  const [snapshotReady, setSnapshotReady] = useState(initial.state !== null);
  const saved = useRef(JSON.stringify(initial.state));
  const firstSnapshot = useRef(true);
  const profileRevision = useRef(initial.profile_revision);
  const draftRevision = useRef(initial.draft_revision);
  const confirmAttempt = useRef<{ signature: string; body: components['schemas']['OriginalConfirmWrite'] | null }>({ signature: '', body: null });
  const busyRef = useRef(false);
  const alive = useRef(true);
  // File hash → stored file id for resumes this session sent, and the queue that keeps their order.
  const resumes = useRef(new Map<string, string>());
  const resumeQueue = useRef(Promise.resolve());
  const blocker = useBlocker(dirty && !leave);
  // Keep the running original document stable when a draft or status query updates.
  const document = useMemo(() => originalDocument({ channel, owner, state: initial.state, ai: initial.ai, profileRevision: initial.profile_revision, origin: window.location.origin }), [channel, owner]);

  /** Asks before the questionnaire replaces edits made on the 个人资料 page. */
  const askOverwrite = () => new Promise<boolean>(resolve => { overwriteAnswer.current = resolve; setOverwrite(true); });
  const answerOverwrite = (ok: boolean) => { overwriteAnswer.current?.(ok); overwriteAnswer.current = null; setOverwrite(false); };

  /** A resume chosen inside the questionnaire also becomes this session's account's current resume.
   * Choices are handled in order, so the last file chosen ends up current; a file stored earlier is re-marked, not re-sent. */
  function keepResume(file: File) {
    resumeQueue.current = resumeQueue.current.then(async () => {
      try {
        const record = await keepCurrentResume(file, owner, resumes.current, () => alive.current);
        if (!record || !alive.current) return;
        cache.setQueryData(resumeKey(owner), record);
        void cache.invalidateQueries({ queryKey: ['materials', owner] });
      } catch (problem) {
        if (alive.current) setError('简历未能保存到申请材料：' + uploadError(problem));
      }
    });
  }

  useEffect(() => {
    alive.current = true;
    const receive = async (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== window.location.origin || event.data?.channel !== channel) return;
      const message = event.data;
      if (message.type === 'yanlu-original-resize') { if (Number.isFinite(message.height)) setHeight(Math.min(50000, Math.max(600, message.height))); return; }
      if (message.type === 'yanlu-original-scroll') { frame.current?.scrollIntoView({ block: 'start', behavior: 'smooth' }); return; }
      if (message.type === 'yanlu-original-show-history') { navigate('/profile'); return; }
      if (message.type === 'yanlu-original-resume') { if (message.file instanceof File) void keepResume(message.file); return; }
      if (message.type === 'yanlu-original-snapshot') { snapshot.current = message.state; setSnapshotReady(true); if (firstSnapshot.current) { firstSnapshot.current = false; saved.current = JSON.stringify(message.state); } setDirty(JSON.stringify(message.state) !== saved.current); return; }
      if (message.type !== 'yanlu-original-request' || typeof message.id !== 'string') return;
      const respond = (ok: boolean, data?: unknown, text?: string) => { if (alive.current) frame.current?.contentWindow?.postMessage({ type: 'yanlu-original-response', channel, id: message.id, ok, data, message: text }, window.location.origin); };
      try {
        if (message.action === 'assist' && assistOperations.has(message.body?.operation)) {
          const value = await request<unknown>(`/profile-intake/assist/${message.body.operation}`, { method: 'POST', body: JSON.stringify({ payload: message.body.payload, consent: true, request_id: message.body.request_id }), expectedUser: owner });
          respond(true, value); return;
        }
        if (message.action === 'confirm') {
          if (busyRef.current) throw Error('正在保存，请稍候。');
          busyRef.current = true; setBusy(true); setError('');
          // A save from the 个人资料 page (no questionnaire answers) or another tab is newer than this session.
          const fresh = await getIntake(undefined, owner);
          if (fresh.latest && (fresh.latest.questionnaire_state == null || fresh.latest.profile_revision !== profileRevision.current)) {
            if (!await askOverwrite()) { respond(false, undefined, '已取消，个人资料未更新。'); return; }
            profileRevision.current = fresh.latest.profile_revision;
          }
          const body = message.body;
          const { exported_at: _exportedAt, ...stableProfile } = body.profile;
          const signature = JSON.stringify([stableProfile, profileRevision.current]);
          if (confirmAttempt.current.signature !== signature) confirmAttempt.current = { signature, body: { profile: body.profile, state: body.state, expected_revision: profileRevision.current, request_id: crypto.randomUUID(), confirmed: true, data_processing_consent: true } };
          const value = await request<ProfileRecord>('/profile-intake/original/confirm', { method: 'POST', body: JSON.stringify(confirmAttempt.current.body), expectedUser: owner });
          if (!alive.current) return;
          profileRevision.current = value.profile_revision; snapshot.current = body.state; saved.current = JSON.stringify(body.state); setDirty(false); setNotice('已保存到个人资料。');
          cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => old && { ...old, latest: value, questionnaire_started: true });
          void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
          void cache.invalidateQueries({ queryKey: ['profile-intake-original'] });
          respond(true, value); setLeave(true); return;
        }
        respond(false, undefined, '不支持的问卷操作。');
      } catch (problem) { const text = problem instanceof Error && !(problem instanceof ApiError) ? problem.message : errorText(problem); setError(text); respond(false, undefined, text); }
      finally { if (message.action === 'confirm') { busyRef.current = false; if (alive.current) setBusy(false); } }
    };
    window.addEventListener('message', receive);
    return () => { alive.current = false; window.removeEventListener('message', receive); };
  }, [channel]);
  useEffect(() => { if (!dirty || leave) return; const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = ''; }; window.addEventListener('beforeunload', warn); return () => window.removeEventListener('beforeunload', warn); }, [dirty, leave]);
  // 保存到个人资料 opens the profile once the save has settled.
  useEffect(() => { if (leave) navigate('/profile'); }, [leave, navigate]);

  async function saveAccountDraft() {
    if (!snapshot.current || busyRef.current) return;
    busyRef.current = true; setBusy(true); setError('');
    const submitted = structuredClone(snapshot.current);
    try { const value = await request<OriginalDraft>('/profile-intake/original/draft', { method: 'POST', body: JSON.stringify({ state: submitted, expected_revision: draftRevision.current }), expectedUser: owner }); if (!alive.current) return; draftRevision.current = value.draft_revision; saved.current = JSON.stringify(submitted); setDirty(JSON.stringify(snapshot.current) !== saved.current); setNotice('已保存账号草稿。'); }
    catch (problem) { if (alive.current) setError(errorText(problem)); }
    finally { busyRef.current = false; if (alive.current) setBusy(false); }
  }

  return <>
    <Head><button className="button button--secondary" type="button" disabled={busy || !snapshotReady} onClick={() => void saveAccountDraft()}><Save size={16} />{busy ? '处理中…' : '保存账号草稿'}</button><button className="button button--secondary" type="button" onClick={() => { if (snapshot.current) dump(snapshot.current, '研路AI-填写进度.json'); }}><Download size={16} />下载填写进度</button></Head>
    {notice && <p className="intake-notice" role="status">{notice}</p>}{error && <p className="intake-error" role="alert">{error}</p>}
    <iframe ref={frame} className="original-questionnaire-frame" title="入门问卷" srcDoc={document} sandbox="allow-scripts allow-same-origin allow-downloads allow-modals" style={{ height }} />
    <Dialog open={overwrite} onClose={() => answerOverwrite(false)} title="用问卷答案更新个人资料？"><p className="intake-dialog-text">问卷里改过的部分会替换个人资料里的对应内容，其余保持不变。</p><div className="intake-actions"><button className="button button--secondary" type="button" onClick={() => answerOverwrite(false)}>取消</button><button className="button button--primary" type="button" onClick={() => answerOverwrite(true)}>更新</button></div></Dialog>
    <Dialog open={blocker.state === 'blocked'} onClose={() => { if (blocker.state === 'blocked') blocker.reset(); }} title="问卷还有未保存的修改"><p className="intake-dialog-text">离开会丢失未保存的编辑。</p><div className="intake-actions"><button className="button button--secondary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.reset(); }}>继续填写</button><button className="button button--primary" type="button" onClick={() => { if (blocker.state === 'blocked') blocker.proceed(); }}>放弃修改并离开</button></div></Dialog>
  </>;
}

export default function OriginalQuestionnaire() {
  const auth = useAuth();
  const cache = useQueryClient();
  const original = useQuery({ queryKey: ['profile-intake-original'], queryFn: ({ signal }) => request<OriginalState>('/profile-intake/original/state', { signal }) });
  // Opening the questionnaire once makes 我的资料 open 个人资料 from now on, on every device.
  useEffect(() => {
    void recordVisit().then(() => {
      if (!cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => old && { ...old, questionnaire_started: true }))
        void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
    }).catch(() => { /* Retried on the next visit. */ });
  }, [cache]);
  return <div className="intake-page intake-original-page">{original.isPending ? <><Head /><div className="page-loading" role="status">正在读取问卷…</div></> : original.data && auth.user ? <QuestionnaireSession key={auth.user.id} owner={auth.user.id} initial={original.data} /> : <><Head /><div className="intake-error" role="alert">{errorText(original.error)}<button className="button button--secondary" type="button" onClick={() => void original.refetch()}>重新读取</button></div></>}</div>;
}
