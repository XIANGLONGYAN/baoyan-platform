import { useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { Dialog } from '../../shared/Dialog';
import { ApiError, request } from '../../shared/http';
import { proposals, type Facts, type FillSection, type ResumeFile } from './resume';
import type { Profile } from './model';

const titles: Record<FillSection, string> = { basic: '基本情况', scores: '成绩与语言', experience: '经历与成果' };

function readError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.code === 'MODEL_NOT_CONFIGURED') return '智能读取暂未启用，可以手动填写。';
    if (error.code === 'MODEL_DAILY_LIMIT' || error.code === 'MODEL_QUOTA' || error.status === 429) return '今日智能读取已达上限，请稍后再试。';
    if (error.status === 401) return '登录已过期，请重新登录。';
  }
  return '读取没有成功，请稍后重试。';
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
  const items = facts && section ? proposals(facts, profile, section) : [];
  const chosen = picked ?? new Set(items.filter(item => !item.current).map(item => item.id));

  async function read() {
    if (!file) return;
    if (!file.text.trim()) { setProblem('这份简历没有读到文字，请换成可复制文字的 PDF 或 Word。'); return; }
    setReading(true); setProblem('');
    try {
      const result = await request<{ facts: Facts }>('/profile-intake/assist/parse-resume', { method: 'POST',
        body: JSON.stringify({ payload: { text: file.text.slice(0, 45000) }, consent: true, request_id: crypto.randomUUID() }) });
      cache.setQueryData(factsKey, result.facts);
      setFacts(result.facts); setPicked(null);
    } catch (failure) { setProblem(readError(failure)); }
    finally { setReading(false); }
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
        <span>同意保存我的个人资料；使用智能功能时由 DeepSeek 处理相关内容。</span></label>}
      {(problem || error) && <p className="pb-error" role="alert">{problem || error}</p>}
      <div className="form-actions">
        {items.length > 0 && <button className="button button--primary" type="button" disabled={saving || chosen.size === 0} onClick={save}>{saving ? '正在保存…' : '填入所选'}</button>}
        <button className="button button--secondary" type="button" disabled={saving} onClick={onClose}>{items.length ? '取消' : '关闭'}</button>
      </div>
    </>}
  </Dialog>;
}
