import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router';
import { useQuery } from '@tanstack/react-query';
import { request, ApiError } from '../../shared/http';
import { useAuth } from '../accounts/AuthProvider';
import { getIntake, type ProfileRecord } from '../profile-intake/api';
import { mentorDocument } from './mentor-document';
import './mentor.css';

type RunReference = { id: string; profile_revision: number };
type ResearchCandidate = { id: string; name?: unknown; school?: unknown; department?: unknown };
type RunReport = { report?: { candidates?: ResearchCandidate[] } };

function identityText(value: unknown) {
  return typeof value === 'string' ? value.trim().replace(/\s+/g, ' ').slice(0, 150) : '';
}
function message(error: unknown) { if (error instanceof ApiError) { if (error.status === 401) return '登录已过期，请重新登录。'; if (error.code === 'PROFILE_NOT_FOUND') return '请先确认并保存研究画像。'; if (error.status === 409) return '画像仍有待澄清内容，请返回画像核对。'; } return '导师服务暂时无法完成请求，请稍后重试；不要重复点击发送咨询。'; }

function MentorWorkspace({ reference, profile }: { reference: RunReference; profile: ProfileRecord }) {
  const frame = useRef<HTMLIFrameElement>(null), channel = useRef(crypto.randomUUID()).current;
  const [height, setHeight] = useState(1100);
  const navigate = useNavigate();
  const document = useMemo(() => mentorDocument({ channel, runId: reference.id, revision: reference.profile_revision, submissionId: profile.submission_id, origin: window.location.origin }), [channel, reference.id]);
  useEffect(() => {
    let active = true;
    let candidates: ResearchCandidate[] = [];
    const receive = async (event: MessageEvent) => {
      if (event.source !== frame.current?.contentWindow || event.origin !== window.location.origin || event.data?.channel !== channel) return;
      const item = event.data;
      if (item.type === 'yanlu-mentor-resize') { if (Number.isFinite(item.height)) setHeight(Math.max(900, Math.min(50000, item.height))); return; }
      if (item.type === 'yanlu-mentor-profile') { navigate('/application-profile'); return; }
      if (item.type === 'yanlu-mentor-research') {
        if (typeof item.candidateId !== 'string') return;
        const candidate = candidates.find(entry => entry.id === item.candidateId);
        const name = identityText(candidate?.name), school = identityText(candidate?.school);
        if (!name || !school) return;
        const department = identityText(candidate?.department);
        const query = `查找${[school, department, name].filter(Boolean).join(' ')}的招生信息和学生评价`;
        navigate({ pathname: '/research', search: `?${new URLSearchParams({ mode: 'research', q: query })}` });
        return;
      }
      if (item.type !== 'yanlu-mentor-request' || typeof item.id !== 'string') return;
      const base = '/mentor-matching', runPath = `${base}/runs/${encodeURIComponent(reference.id)}`;
      const actions = new Set(['chat', 'retry', 'resume', 'feedback', 'candidate-feedback']);
      const reply = (status: number, data: unknown) => { if (active) frame.current?.contentWindow?.postMessage({ type: 'yanlu-mentor-response', channel, id: item.id, status, data }, window.location.origin); };
      try {
        let path: string;
        if (item.action === 'config') path = `${base}/config`;
        else if (item.action === 'profile') path = `${base}/profile/${reference.profile_revision}`;
        else if (item.action === 'run') path = runPath;
        else if (item.action === 'careers') path = `${runPath}/careers/${encodeURIComponent(item.query?.candidate_id || '')}/${encodeURIComponent(item.query?.direction_id || '')}`;
        else if (actions.has(item.action)) path = `${runPath}/${item.action}`;
        else { reply(400, { error: '不支持的导师工作台操作。' }); return; }
        const body = item.body && typeof item.body === 'object' ? { ...item.body, id: reference.id } : null;
        const result = await request<unknown>(path, body ? { method: 'POST', body: JSON.stringify(body) } : {});
        if (item.action === 'run') {
          const reportCandidates = (result as RunReport | null)?.report?.candidates;
          candidates = Array.isArray(reportCandidates) ? reportCandidates : [];
        }
        reply(200, result);
      } catch (problem) { reply(problem instanceof ApiError ? problem.status : 503, { error: message(problem) }); }
    };
    window.addEventListener('message', receive);
    return () => { active = false; window.removeEventListener('message', receive); };
  }, [channel, reference.id, reference.profile_revision, navigate]);
  return <iframe ref={frame} title="原版导师匹配工作台" className="mentor-workspace-frame" sandbox="allow-forms allow-scripts allow-same-origin allow-downloads allow-modals allow-popups allow-popups-to-escape-sandbox" srcDoc={document} style={{ height }} />;
}

export default function MentorPage() {
  const auth = useAuth();
  const profiles = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal) });
  const [reference, setReference] = useState<RunReference | null>(null);
  const [selected, setSelected] = useState<number | null>(null);
  const [busy, setBusy] = useState(false), [error, setError] = useState('');
  const storageKey = `baoyan.mentor-run.${auth.user?.id || ''}`;
  useEffect(() => { try { const saved = JSON.parse(sessionStorage.getItem(storageKey) || 'null'); if (saved?.id && Number.isInteger(saved.profile_revision)) setReference(saved); } catch { /* Server ownership still verifies every run. */ } }, [storageKey]);
  async function start() {
    const revision = selected || profiles.data?.latest?.profile_revision;
    if (!revision || busy) return;
    setBusy(true); setError('');
    try { const result = await request<RunReference>('/mentor-matching/start', { method: 'POST', body: JSON.stringify({ profile_revision: revision }) }); setReference({ id: result.id, profile_revision: revision }); try { sessionStorage.setItem(storageKey, JSON.stringify({ id: result.id, profile_revision: revision })); } catch { /* Optional persistence. */ } }
    catch (problem) { setError(message(problem)); }
    finally { setBusy(false); }
  }
  const latest = profiles.data?.latest;
  return <div className="mentor-page"><div className="welcome-heading"><div><h1>导师匹配</h1></div></div>
    {profiles.isPending ? <p role="status">正在读取你的确认画像…</p> : profiles.isError ? <p className="mentor-error" role="alert">{message(profiles.error)}</p> : !latest ? <div className="mentor-start"><h2>先确认你的研究画像</h2><p>推荐会使用明确版本的研究目标和经历，不默认填入样例学生背景。</p><Link className="button button--primary" to="/application-profile">建立研究画像</Link></div> : <><div className="mentor-start"><label>使用确认版本<select aria-label="选择推荐画像版本" value={selected || latest.profile_revision} onChange={event => setSelected(Number(event.target.value))}>{profiles.data.revisions.map(item => <option key={item.profile_revision} value={item.profile_revision}>画像 v{item.profile_revision}{item.profile_revision === latest.profile_revision ? ' · 最新' : ''}</option>)}</select></label><button className="button button--primary" type="button" disabled={busy} onClick={() => void start()}>{busy ? '正在启动…' : reference ? '读取此版本推荐' : '生成导师推荐'}</button><p>使用DeepSeek分析并复核；当前仅有两位真实导师样本，同版本复用已有运行。</p><Link to="/mentor-discovery">需要跨校查找？进入联网找导师</Link></div>{error && <p className="mentor-error" role="alert">{error}</p>}{reference && <MentorWorkspace key={reference.id} reference={reference} profile={latest} />}</>}
  </div>;
}
