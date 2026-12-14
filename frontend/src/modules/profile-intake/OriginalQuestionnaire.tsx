import { useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Link, useNavigate } from 'react-router';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Download, Save, Trash2 } from 'lucide-react';
import { useAuth } from '../accounts/AuthProvider';
import { getCurrentResume, keepCurrentResume, resumeKey, uploadError, type ResumeFile } from '../profile/resume';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import { getIntake, intakeError, profileStatusQuery, recordVisit, type ProfileRecord, type ProfileStatus } from './api';
import type { components } from './api.generated';
import { originalDocument } from './original-document';
import { ProfileReview } from './ProfileReview';
import { PageHead } from '../../shared/PageHead';
import { Loading } from '../../shared/Loading';
import './intake.css';

type Json = Record<string, unknown>;
type OriginalState = components['schemas']['OriginalStateRead'];
type OriginalDraft = components['schemas']['OriginalDraftRead'];

const assistOperations = new Set(['parse-resume', 'suggest-fields', 'clarify-direction', 'analyze-profile', 'polish-resume']);
function dump(value: unknown, filename: string) { const url = URL.createObjectURL(new Blob([JSON.stringify(value, null, 2)], { type: 'application/json;charset=utf-8' })); const a = document.createElement('a'); a.href = url; a.download = filename; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); }
function errorText(error: unknown) {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = { MODEL_NOT_CONFIGURED: '智能服务尚未配置，可以先手动填写。', MODEL_QUOTA_EXCEEDED: '模型账户额度不足，请联系管理员检查。', MODEL_RATE_LIMITED: '模型服务请求较频繁，请稍后重试。', MODEL_INVALID_RESPONSE: '模型返回的内容不完整，请减少材料后重试。', MODEL_TIMEOUT: '模型响应超时，当前答案仍保留。', AI_CONSENT_REQUIRED: '暂时无法处理资料，请重试。' };
    if (messages[error.code]) return messages[error.code];
  }
  return intakeError(error);
}

function Head({ children }: { children?: ReactNode }) {
  return <PageHead title="入门问卷" description="没有头绪？这份问卷帮你一步步理清。" actions={children} />;
}

function QuestionnaireSession({ initial, owner, currentResume }: { initial: OriginalState; owner: string; currentResume: ResumeFile | null }) {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const frame = useRef<HTMLIFrameElement>(null);
  const channel = useRef(crypto.randomUUID()).current;
  const [notice, setNotice] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [leave, setLeave] = useState(false);
  const [clear, setClear] = useState(false);
  const [review, setReview] = useState<{ profile: Json; state: Json; latest: ProfileRecord | null } | null>(null);
  const [editing, setEditing] = useState(!initial.last_saved_at);
  const resetOnLoad = useRef(false);
  const [snapshotReady, setSnapshotReady] = useState(initial.state !== null);
  const profileRevision = useRef(initial.profile_revision);
  const draftRevision = useRef(initial.draft_revision);
  const confirmAttempt = useRef<{ signature: string; body: components['schemas']['OriginalConfirmWrite'] | null }>({ signature: '', body: null });
  const busyRef = useRef(false);
  const alive = useRef(true);
  // File hash → stored file id for resumes this session sent, and the queue that keeps their order.
  const resumes = useRef(new Map<string, string>());
  const resumeQueue = useRef(Promise.resolve());
  const draftQueue = useRef(Promise.resolve());
  const draftFailed = useRef(false);
  // Keep the running original document stable when a draft or status query updates.
  const document = useMemo(() => originalDocument({ channel, owner, state: initial.state, ai: initial.ai, currentResume, profileRevision: initial.profile_revision, origin: window.location.origin }), [channel, owner]);

  function command(action: string) { frame.current?.contentWindow?.postMessage({ type: 'yanlu-original-command', channel, action }, window.location.origin); }

  // The app header and title wrap differently on phones. Measure the remaining viewport,
  // never the iframe contents; only the question itself scrolls.
  useLayoutEffect(() => {
    const node = frame.current;
    if (!node || !editing) return;
    const fit = () => {
      const top = node.getBoundingClientRect().top + window.scrollY;
      node.style.height = `${Math.max(300, window.innerHeight - top - 8)}px`;
    };
    const observer = new ResizeObserver(fit);
    if (node.parentElement) observer.observe(node.parentElement);
    window.addEventListener('resize', fit); window.visualViewport?.addEventListener('resize', fit); fit();
    return () => { observer.disconnect(); window.removeEventListener('resize', fit); window.visualViewport?.removeEventListener('resize', fit); };
  }, [editing, error, notice]);

  function autoSave(state: Json) {
    const submitted = structuredClone(state);
    draftQueue.current = draftQueue.current.then(async () => {
      if (!alive.current || draftFailed.current) return;
      try {
        const value = await request<OriginalDraft>('/profile-intake/original/draft', { method: 'POST', body: JSON.stringify({ state: submitted, expected_revision: draftRevision.current }), expectedUser: owner });
        if (!alive.current) return;
        draftRevision.current = value.draft_revision;
      } catch (problem) { if (alive.current) { draftFailed.current = true; setError(errorText(problem)); } }
    });
  }

  /** A resume chosen inside the questionnaire also becomes this session's account's current resume.
   * Choices are handled in order, so the last file chosen ends up current; a file stored earlier is re-marked, not re-sent. */
  function keepResume(file: File) {
    resumeQueue.current = resumeQueue.current.then(async () => {
      try {
        const record = await keepCurrentResume(file, owner, resumes.current, () => alive.current);
        if (!record || !alive.current) return;
        cache.setQueryData(resumeKey(owner), record);
        frame.current?.contentWindow?.postMessage({ type: 'yanlu-original-command', channel, action: 'current-resume', resume: record }, window.location.origin);
        void cache.invalidateQueries({ queryKey: ['materials', owner] });
      } catch (problem) {
        if (alive.current) setError('简历未能保存：' + uploadError(problem));
      }
    });
  }

  useEffect(() => {
    alive.current = true;
    const receive = async (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== window.location.origin || event.data?.channel !== channel) return;
      const message = event.data;
      if (message.type === 'yanlu-review-profile' && !busyRef.current) {
        busyRef.current = true;
        setBusy(true);
        setError('');
        try {
          await draftQueue.current;
          if (draftFailed.current) throw Error('问卷草稿未保存，请先核对页面上的提示。');
          const fresh = await getIntake(undefined, owner);
          if (alive.current) setReview({ ...message.state, latest: fresh.latest });
        } catch (problem) {
          if (alive.current) setError(problem instanceof Error && !(problem instanceof ApiError) ? problem.message : errorText(problem));
        } finally {
          busyRef.current = false;
          if (alive.current) setBusy(false);
        }
        return;
      }
      if (message.type === 'yanlu-original-download') { dump(message.state, '研路AI-填写进度.json'); return; }
      if (message.type === 'yanlu-original-autosave') { autoSave(message.state); return; }
      if (message.type === 'yanlu-original-show-history') { navigate('/profile'); return; }
      if (message.type === 'yanlu-original-resume') { if (message.file instanceof File) void keepResume(message.file); return; }
      if (message.type === 'yanlu-original-snapshot') { setSnapshotReady(true); return; }
      if (message.type !== 'yanlu-original-request' || typeof message.id !== 'string') return;
      const respond = (ok: boolean, data?: unknown, text?: string) => { if (alive.current) frame.current?.contentWindow?.postMessage({ type: 'yanlu-original-response', channel, id: message.id, ok, data, message: text }, window.location.origin); };
      try {
        if (message.action === 'assist' && assistOperations.has(message.body?.operation)) {
          if (!draftFailed.current) setError('');
          const value = await request<unknown>(`/profile-intake/assist/${message.body.operation}`, { method: 'POST', body: JSON.stringify({ payload: message.body.payload, consent: true, request_id: message.body.request_id }), expectedUser: owner });
          respond(true, value); return;
        }
        if (message.action === 'current-resume') {
          if (!draftFailed.current) setError('');
          const current = await getCurrentResume(undefined, owner);
          if (!current) throw Error('当前简历已移除，请重新选择。');
          if (message.body?.file_id !== current.id) throw Error('当前简历已更新，请重新打开问卷后重试。');
          const file = await request<Blob>(`/materials/files/${current.id}/download`, { responseType: 'blob', expectedUser: owner });
          respond(true, new File([file], current.filename, { type: file.type })); return;
        }
        if (message.action === 'confirm') {
          if (busyRef.current) throw Error('正在保存，请稍候。');
          busyRef.current = true; setBusy(true); setError('');
          await draftQueue.current;
          if (!alive.current) return;
          // Fetch the latest revision; the server performs the existing three-way merge.
          const fresh = await getIntake(undefined, owner);
          if (!alive.current) return;
          profileRevision.current = fresh.latest?.profile_revision ?? 0;
          const body = message.body;
          const { exported_at: _exportedAt, ...stableProfile } = body.profile;
          const signature = JSON.stringify(stableProfile);
          if (confirmAttempt.current.signature !== signature) confirmAttempt.current = { signature, body: { profile: body.profile, state: body.state, expected_revision: profileRevision.current, request_id: crypto.randomUUID(), confirmed: true, data_processing_consent: true, allow_incomplete: true } };
          const value = await request<ProfileRecord>('/profile-intake/original/confirm', { method: 'POST', body: JSON.stringify(confirmAttempt.current.body), expectedUser: owner });
          if (!alive.current) return;
          profileRevision.current = value.profile_revision; confirmAttempt.current = { signature: '', body: null }; setNotice('已保存到个人画像。');
          cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => old && { ...old, latest: value, questionnaire_started: true });
          void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
          void cache.invalidateQueries({ queryKey: ['profile-intake-original'] });
          respond(true, value); setLeave(true); return;
        }
        respond(false, undefined, '不支持的问卷操作。');
      } catch (problem) { const text = problem instanceof TypeError ? '连接中断，请重试。' : problem instanceof Error && !(problem instanceof ApiError) ? problem.message : errorText(problem); setError(text); respond(false, undefined, text); }
      finally { if (message.action === 'confirm') { busyRef.current = false; if (alive.current) setBusy(false); } }
    };
    window.addEventListener('message', receive);
    return () => { alive.current = false; window.removeEventListener('message', receive); };
  }, [channel]);
  // 保存到个人画像 opens the profile once the save has settled.
  useEffect(() => { if (leave) navigate('/profile?from=questionnaire'); }, [leave, navigate]);

  if (!editing) return <><Head /><section className="page-narrow questionnaire-status"><h2>{initial.questionnaire_complete ? '问卷已填完' : '问卷还没填完'}</h2><p>上次保存：{new Date(initial.last_saved_at!).toLocaleDateString('zh-CN')}</p><div className="intake-actions">{initial.questionnaire_complete ? <Link className="button button--primary" to="/profile">去个人画像修改</Link> : <button className="button button--primary" onClick={() => setEditing(true)}>继续填写</button>}<button className="button button--secondary" onClick={() => setClear(true)}>重新填一遍</button></div></section><Dialog open={clear} onClose={() => setClear(false)} title="重新填一遍？"><p>清空问卷里的答案？已保存到个人画像的内容不受影响。</p><div className="intake-actions"><button className="button button--secondary" onClick={() => setClear(false)}>取消</button><button className="button button--primary" onClick={() => { setClear(false); resetOnLoad.current = true; setEditing(true); }}>重新填写</button></div></Dialog></>;

  return <>
    {review && <ProfileReview latest={review.latest} owner={owner} questionnaire={{ profile: review.profile, state: review.state }}
      onClose={() => setReview(null)} onSaved={() => { setReview(null); setLeave(true); }} />}
    <Head><button className="button button--primary" type="button" disabled={busy || !snapshotReady} onClick={() => command('save')}><Save size={16} aria-hidden="true" />{busy ? '处理中…' : '保存'}</button><button className="button button--secondary" type="button" onClick={() => command('download')}><Download size={16} aria-hidden="true" />下载</button><button className="button button--secondary" type="button" disabled={busy} onClick={() => setClear(true)}><Trash2 size={16} aria-hidden="true" />清空</button></Head>
    {notice && <p className="intake-notice" role="status">{notice}</p>}{error && <p className="intake-error" role="alert">{error}</p>}
    <iframe ref={frame} className="original-questionnaire-frame" title="入门问卷" srcDoc={document} inert={busy} sandbox="allow-scripts allow-same-origin allow-downloads allow-modals" onLoad={() => { if (resetOnLoad.current) { resetOnLoad.current = false; command('clear'); } }} />
    <Dialog open={clear} onClose={() => setClear(false)} title="清空问卷？"><p>清空问卷里的答案？已保存到个人画像的内容不受影响。</p><div className="intake-actions"><button className="button button--secondary" onClick={() => setClear(false)}>取消</button><button className="button button--primary" onClick={() => { setClear(false); command('clear'); }}>清空</button></div></Dialog>
  </>;
}

export default function OriginalQuestionnaire() {
  const auth = useAuth();
  const cache = useQueryClient();
  const original = useQuery({ queryKey: ['profile-intake-original'], queryFn: ({ signal }) => request<OriginalState>('/profile-intake/original/state', { signal }) });
  const resume = useQuery({ queryKey: resumeKey(auth.user?.id), queryFn: ({ signal }) => getCurrentResume(signal, auth.user?.id) });
  useEffect(() => { window.document.body.classList.add('questionnaire-active'); return () => window.document.body.classList.remove('questionnaire-active'); }, []);
  // Opening the questionnaire once makes 我的资料 open 个人画像 from now on, on every device.
  useEffect(() => {
    void recordVisit().then(() => {
      if (!cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => old && { ...old, questionnaire_started: true }))
        void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
    }).catch(() => { /* Retried on the next visit. */ });
  }, [cache]);
  return <div className="intake-page intake-original-page"><Loading active={original.isPending || resume.isPending} label="正在读取问卷…" />{original.isPending || resume.isPending ? <><Head /></> : original.data && auth.user && !resume.isError ? <QuestionnaireSession key={auth.user.id} owner={auth.user.id} initial={original.data} currentResume={resume.data ?? null} /> : <><Head /><div className="intake-error" role="alert">{errorText(original.error || resume.error)}<button className="button button--secondary" type="button" onClick={() => { void original.refetch(); void resume.refetch(); }}>重新读取</button></div></>}</div>;
}
