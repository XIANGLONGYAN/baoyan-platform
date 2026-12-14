import { useEffect, useRef, useState } from 'react';
import { ArrowRight, Check, ChevronLeft, LoaderCircle, Send, Sparkles } from 'lucide-react';
import { useQueryClient } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import { Dialog } from '../../shared/Dialog';
import { intakeError, profileStatusQuery, type ProfileRecord, type ProfileStatus, type StudentProfile } from './api';
import type { components } from './api.generated';
import './review.css';

type Change = components['schemas']['ProfileCorrection'];
type Reply = components['schemas']['ReviewReply'];
type Turn = components['schemas']['ReviewTurn'];
type Questionnaire = Pick<components['schemas']['OriginalConfirmWrite'], 'profile' | 'state'>;
const labels: Record<Change['field'], string> = {
  experience: '个人经历', topic: '研究方向', regions: '意向地区', guidance: '指导期望',
  career: '发展计划', supplement: '补充说明',
};
const topics = ['核对经历', '确认偏好', '补充遗漏'];

function previous(change: Change, student: Partial<StudentProfile>, record?: components['schemas']['ReviewExperience']) {
  switch (change.field) {
    case 'experience': return record?.contribution;
    case 'topic': return student.interests?.custom_topic;
    case 'regions': return student.location?.preferred_regions?.join('、') || student.location?.mode;
    case 'guidance': return student.guidance?.notes;
    case 'career': return student.career?.notes;
    case 'supplement': {
      const supplement = student.supplement;
      return [...new Set([supplement?.text, supplement?.notes].filter(v => typeof v === 'string' && v.trim()))].join('；');
    }
  }
}

function explain(e: unknown) {
  if (e instanceof ApiError) {
    if (e.code === 'MODEL_NOT_CONFIGURED') return '当前未启用 AI，仍可手动修改或直接保存问卷。';
    if (e.code === 'MODEL_INVALID_OUTPUT') return '这次整理的内容不完整，请重新整理。';
    if (e.code === 'MODEL_DAILY_LIMIT') return '今日智能分析额度已用完，可以手动修改或明天继续。';
    if (e.code === 'MODEL_QUOTA') return '模型服务暂时限流或额度不足，回答已保留，请稍后重试。';
    if (e.status === 429) return '本次 AI 调用达到限额，请稍后重试。';
    if (e.status === 409) return '个人画像已更新，或上次请求还未结束。请先保留回答，重新打开核对。';
    if (e.status === 422) return '请检查申请信息、地区和经历内容后再试。';
    if (e.status >= 500) return '服务暂时不可用，已保留本次填写。请稍后重试。';
  }
  return intakeError(e);
}

type ReviewProps = {
  owner: string;
  latest: ProfileRecord | null;
  questionnaire?: Questionnaire;
  onClose: () => void;
  onSaved: (result: ProfileRecord) => void;
};

export function ProfileReview({ owner, latest, questionnaire, onClose, onSaved }: ReviewProps) {
  const cache = useQueryClient();
  const [base] = useState(latest);
  const revision = base?.profile_revision ?? 0;
  const editing = !questionnaire;
  const student = (questionnaire?.profile.student_profile ?? base?.student_profile ?? {}) as Partial<StudentProfile>;
  const [dialogue, setDialogue] = useState<{ question: string; answer: string }[]>([]);
  const [reply, setReply] = useState<Reply>();
  const [draft, setDraft] = useState('');
  const [chosen, setChosen] = useState<number[]>([]);
  const [busy, setBusy] = useState<'model' | 'saving'>();
  const [error, setError] = useState('');
  const [consent, setConsent] = useState(false);
  const alive = useRef(true);
  const attempt = useRef({ signature: '', id: '' });
  const input = useRef<HTMLTextAreaElement>(null);
  const panel = useRef<HTMLDivElement>(null);
  useEffect(() => { alive.current = true; return () => { alive.current = false; }; }, []);
  useEffect(() => {
    if (!reply) return;
    if (reply.question) input.current?.focus({ preventScroll: true });
    panel.current?.scrollIntoView({ block: 'nearest', behavior: 'instant' });
  }, [reply?.question, dialogue.length]);
  function requestId(value: unknown) {
    const signature = JSON.stringify(value);
    if (attempt.current.signature !== signature) attempt.current = { signature, id: crypto.randomUUID() };
    return attempt.current.id;
  }
  const final = !!reply && !reply.question;
  const selection = reply?.changes.filter((_, i) => chosen.includes(i)) ?? [];
  async function ask(skip = false) {
    if (busy || !consent || ((editing || reply) && !draft.trim() && !skip)) return;
    const answer = skip ? '' : draft.trim();
    const next = reply ? [...dialogue, { question: reply.question, answer }] : dialogue;
    const body: Omit<Turn, 'request_id'> = {
      mode: editing ? 'edit' : 'questionnaire', expected_revision: revision, consent: true,
      questions: next.map(t => t.question), answers: editing ? [answer] : next.map(t => t.answer),
      ...(questionnaire ? { student_profile: student } : {}),
    };
    setBusy('model'); setError('');
    try {
      const result = await request<Reply>('/profile-intake/review', {
        method: 'POST', expectedUser: owner, body: JSON.stringify({ ...body, request_id: requestId(body) }),
      });
      if (!alive.current) return;
      setDialogue(next); setReply(result); if (!editing) setDraft(''); setChosen([]);
    } catch (e) {
      // Only a confirmed model failure needs a new ID. Keep it for interrupted requests.
      if (e instanceof ApiError && ['MODEL_QUOTA', 'MODEL_INVALID_OUTPUT', 'MODEL_UNAVAILABLE', 'MODEL_TIMEOUT'].includes(e.code)) {
        attempt.current.signature = '';
      }
      if (alive.current) setError(explain(e));
    } finally { if (alive.current) setBusy(undefined); }
  }
  async function save(changes: Change[]) {
    if (busy || (editing && !changes.length)) return;
    const common = {
      confirmed: true, data_processing_consent: true, allow_incomplete: true, expected_revision: revision,
      review_changes: changes, request_id: requestId(['save', changes]),
    } as const;
    const body = questionnaire ? { ...common, ...questionnaire } : { ...common, student_profile: student };
    setBusy('saving'); setError('');
    try {
      const saved = await request<ProfileRecord>(questionnaire ? '/profile-intake/original/confirm' : '/profile-intake/confirm',
        { method: 'POST', expectedUser: owner, body: JSON.stringify(body) });
      if (!alive.current) return;
      cache.setQueryData<ProfileStatus>(profileStatusQuery.queryKey, old => old && { ...old, latest: saved, questionnaire_started: true });
      void cache.invalidateQueries({ queryKey: profileStatusQuery.queryKey });
      void cache.invalidateQueries({ queryKey: ['profile-intake-original'] });
      onSaved(saved);
    } catch (e) { if (alive.current) setError(explain(e)); }
    finally { if (alive.current) setBusy(undefined); }
  }
  return <Dialog open onClose={onClose} dismissible={busy !== 'saving'} title={editing ? '用一句话修改画像' : '和研路核对画像'} className="profile-review">
    <div className="review-body">
      {!reply && <>
        {!editing && <ol className="review-steps">{topics.map((t, i) => <li key={t}><b>0{i + 1}</b>{t}</li>)}</ol>}
        {editing && <label>想改什么？
          <textarea value={draft} rows={4} maxLength={1800} placeholder="例如，我想在上海或杭州读研，研究方向改为城市交通。"
            onChange={event => setDraft(event.target.value)} disabled={!!busy} /></label>}
        <label className="review-check"><input type="checkbox" checked={consent} disabled={!!busy}
          onChange={event => setConsent(event.target.checked)} />同意将相关经历、偏好和本次回答交给 DeepSeek 整理。</label>
      </>}
      {dialogue.length > 0 && <details className="review-history">
        <summary>已核对 {dialogue.length} 轮</summary>
        {dialogue.map((turn,i) => <div key={i}><strong>{turn.question}</strong><p>{turn.answer || '已跳过'}</p></div>)}
      </details>}
      {reply && <div className="review-current" ref={panel}>
        <strong><Sparkles size={17} aria-hidden="true" />{final ? '核对整理结果' : `第 ${dialogue.length + 1} / 3 轮 · ${topics[dialogue.length]}`}</strong>
        <p>{reply.summary}</p>
        {reply.question && <label>{reply.question}
          <textarea ref={input} value={draft} disabled={!!busy} rows={3} maxLength={1800} placeholder="可以纠正、确认或补充"
            onChange={event => setDraft(event.target.value)} /></label>}
      </div>}
      {final && reply && <>
        <p>{reply.changes.length ? '勾选要写入画像的内容，保存前可以直接修改。' : '没有需要写入的改动。'}</p>
        {reply.changes.map((change,i) => {
          const record = change.record_id ? reply.record_previews?.[change.record_id] : undefined;
          const label = record ? record.name + ' · 本人贡献' : labels[change.field];
          const old = previous(change, student, record);
          return <div className="review-change" key={i}>
            <label className="review-check"><input type="checkbox" checked={chosen.includes(i)} disabled={!!busy}
              onChange={e => setChosen(e.target.checked ? [...chosen, i] : chosen.filter(j => j !== i))} />{label}</label>
            <p>{old ? '原内容 · ' + old : record ? '原贡献未填写' : '新增'}</p>
            <textarea aria-label={label + '的新内容'} disabled={!!busy} rows={2} maxLength={1200} value={change.value}
              onChange={e => setReply({ ...reply, changes: reply.changes.map((item, j) => j === i ? { ...item, value: e.target.value } : item) })} />
          </div>;
        })}
      </>}
      {error && <p role="alert">{error}</p>}
      {busy && <span role="status"><LoaderCircle size={18} aria-hidden="true" />{busy === 'saving' ? '正在保存…' : '正在整理…'}</span>}
      <div className="review-actions">
        {final ? <>
          <button type="button" className="text-link" disabled={!!busy} onClick={() => {
            setReply(undefined); setDialogue([]); setChosen([]); setError('');
          }}><ChevronLeft size={16} aria-hidden="true" />重新整理</button>
          <button type="button" className="button button--primary" onClick={() => save(selection)}
            disabled={!!busy || !selection.length || selection.some(c => !c.value.trim())}>
            <Check size={18} aria-hidden="true" />确认保存{selection.length > 0 && `（${selection.length}）`}</button>
        </> : <>
          {reply && <button type="button" disabled={!!busy} className="text-link" onClick={() => ask(true)}>跳过本轮</button>}
          <button type="button" className="button button--primary" onClick={() => ask()}
            disabled={!!busy || !consent || (!!(editing || reply) && !draft.trim())}>
            {editing ? '查看修改建议' : reply ? '发送回答' : '开始核对'}{reply ? <Send size={16} /> : <ArrowRight size={16} />}</button>
        </>}
      </div>
      {questionnaire && <button type="button" disabled={!!busy} className="text-link review-direct" onClick={() => save([])}>
        {reply ? '仅保存原问卷' : '跳过对话，直接保存问卷'}</button>}
    </div>
  </Dialog>;
}
