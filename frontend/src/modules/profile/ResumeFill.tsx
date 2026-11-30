import { useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import { proposals, type Facts, type FillSection, type ResumeFile } from './resume';
import type { Profile } from './model';

const titles: Record<FillSection, string> = { basic: '基本情况', scores: '成绩与语言', experience: '经历与成果' };

function readError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'MODEL_REQUEST_RUNNING') return '仍在读取，请稍后再试。';
    if (error.code === 'MODEL_NOT_CONFIGURED') return '智能读取暂未启用，可以手动填写。';
    if (error.code === 'MODEL_DAILY_LIMIT' || error.code === 'MODEL_QUOTA' || error.status === 429) return '今日智能读取已达上限，请稍后再试。';
    if (error.status === 401) return '登录已过期，请重新登录。';
  }
  return '读取没有成功，请稍后重试。';
}

type Extraction = { requestId: string; pending: Promise<Facts> | null };
/** Per account and resume file: the request id of the paid extraction and the request in flight. A retry after a
 * lost response reuses the id, so the server replays the finished result instead of calling the model again; a
 * dialog closed and reopened while reading joins the same request. */
const extractions = new Map<string, Extraction>();
// The server recorded a definite failure for this id (and would replay it), so a new attempt needs a new id.
const definite = (error: unknown) => error instanceof ApiError && error.code !== 'MODEL_REQUEST_RUNNING'
  && (error.code.startsWith('MODEL_') || error.code === 'INVALID_ASSIST_INPUT');

function extract(owner: string, file: ResumeFile) {
  const key = `${owner}:${file.sha256}`;
  const job = extractions.get(key) ?? { requestId: crypto.randomUUID(), pending: null };
  extractions.set(key, job);
  job.pending ??= request<{ facts: Facts }>('/profile-intake/assist/parse-resume', { method: 'POST', expectedUser: owner,
    body: JSON.stringify({ payload: { text: file.text.slice(0, 45000) }, consent: true, request_id: job.requestId }) })
    .then(result => result.facts)
    .catch(error => { if (definite(error)) job.requestId = crypto.randomUUID(); throw error; })
    .finally(() => { job.pending = null; });
  return job.pending;
}

/** Proposes values from the current resume; nothing is saved until the user ticks items and saves. */
export function ResumeFill({ section, file, owner, profile, needsConsent, saving, error, onSave, onClose }: {
  section: FillSection | null; file: ResumeFile | null; owner: string; profile: Profile; needsConsent: boolean; saving: boolean; error: string;
  onSave: (apply: (profile: Profile) => void) => void; onClose: () => void;
}) {
  const cache = useQueryClient();
  // One paid extraction per resume file and session, shared by all three sections.
  const factsKey = ['profile-resume-facts', owner, file?.sha256];
  const [facts, setFacts] = useState<Facts | undefined>(() => cache.getQueryData<Facts>(factsKey));
  const [aiConsent, setAiConsent] = useState(false);
  const [consent, setConsent] = useState(false);
  const [reading, setReading] = useState(false);
  const [problem, setProblem] = useState('');
  const [picked, setPicked] = useState<Set<string> | null>(null);
  const alive = useRef(true);
  const items = facts && section ? proposals(facts, profile, section) : [];
  const chosen = picked ?? new Set(items.filter(item => !item.current).map(item => item.id));

  async function follow(pending: Promise<Facts>) {
    setReading(true); setProblem('');
    try {
      const result = await pending;
      cache.setQueryData(factsKey, result);
      if (alive.current) { setFacts(result); setPicked(null); }
    } catch (failure) { if (alive.current) setProblem(readError(failure)); }
    finally { if (alive.current) setReading(false); }
  }
  // Reopened while this resume is still being read: show that reading instead of offering a second one.
  useEffect(() => {
    alive.current = true;
    const pending = file && !facts ? extractions.get(`${owner}:${file.sha256}`)?.pending : null;
    if (pending) void follow(pending);
    return () => { alive.current = false; };
  }, []);
  function read() {
    if (!file) return;
    if (!file.text.trim()) { setProblem('这份简历没有读到文字，请换成可复制文字的 PDF 或 Word。'); return; }
    void follow(extract(owner, file));
  }
  function save() {
    if (needsConsent && !consent) { setProblem('请先勾选同意保存。'); return; }
    const selected = items.filter(item => chosen.has(item.id));
    onSave(p => { for (const item of selected) item.apply(p); });
  }
  const toggle = (id: string, on: boolean) => { const next = new Set(chosen); if (on) next.add(id); else next.delete(id); setPicked(next); };

  return <Dialog open={section !== null} onClose={onClose} title={section ? `从简历补全${titles[section]}` : ''} className="pb-fill">
    {file && <p className="pb-fill-file">{file.filename}</p>}
    {!facts ? <>
      <label className="pb-consent"><input type="checkbox" checked={aiConsent} onChange={event => setAiConsent(event.target.checked)} />
        <span>同意将简历文字发送至 DeepSeek，用于提取信息。</span></label>
      {problem && <p className="pb-error" role="alert">{problem}</p>}
      <div className="form-actions">
        <button className="button button--primary" type="button" disabled={!aiConsent || reading || !file} onClick={() => void read()}>{reading ? '正在读取…' : '读取简历'}</button>
        <button className="button button--secondary" type="button" onClick={onClose}>取消</button>
      </div>
    </> : <>
      {items.length === 0 ? <p className="pb-plain">简历里没有找到这部分内容。</p> : <ul className="pb-proposals">
        {items.map(item => <li key={item.id}><label className="pb-check-row">
          <input type="checkbox" checked={chosen.has(item.id)} onChange={event => toggle(item.id, event.target.checked)} />
          <span><strong>{item.label}</strong>{item.value}{item.current && <span className="pb-block muted">现有：{item.current}</span>}</span>
        </label></li>)}
      </ul>}
      {needsConsent && items.length > 0 && <label className="pb-consent"><input type="checkbox" checked={consent} onChange={event => { setConsent(event.target.checked); setProblem(''); }} />
        <span>同意保存我的个人画像；使用智能功能时由 DeepSeek 处理相关内容。</span></label>}
      {(problem || error) && <p className="pb-error" role="alert">{problem || error}</p>}
      <div className="form-actions">
        {items.length > 0 && <button className="button button--primary" type="button" disabled={saving || chosen.size === 0} onClick={save}>{saving ? '正在保存…' : '填入所选'}</button>}
        <button className="button button--secondary" type="button" disabled={saving} onClick={onClose}>{items.length ? '取消' : '关闭'}</button>
      </div>
    </>}
  </Dialog>;
}
