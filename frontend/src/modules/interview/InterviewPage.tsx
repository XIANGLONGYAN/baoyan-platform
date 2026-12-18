import { FormFeedback } from '../accounts/FormFeedback';
import { useEffect, useRef, useState, type FormEvent } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Mic, Play, Send, Square } from 'lucide-react';
import { getIntake } from '../profile-intake/api';
import { materials, versions as materialVersions } from '../materials/api';
import { useAuth } from '../accounts/AuthProvider';
import { formatDate } from '../../shared/format';
import { Dialog } from '../../shared/Dialog';
import * as api from './api';
import { PageHead } from '../../shared/PageHead';
import { Card } from '../../shared/Card';
import { Skeleton } from '../../shared/Skeleton';
import { Loading } from '../../shared/Loading';
import './interview.css';
import PracticeStart from './PracticeStart';
import VideoInterview from './VideoInterview';
import QuestionBank, { SaveHistoryQuestion } from './QuestionBank';
import { localChineseSpeech } from './localChineseSpeech';
import type { Recognition } from './speechInput';
import { ANSWER_LIMIT, ANSWER_OVER_LIMIT, joinVoiceAnswer } from './speechTranscript';

function RoundView({ round, session, onPractice, editing, edit }: { editing:boolean; edit:()=>void; round: api.Round; session: api.Session; onPractice: (round: api.Round) => void }) {
  const cache=useQueryClient();
  const [second,setSecond]=useState('');
  const field=useRef<HTMLTextAreaElement>(null);
  useEffect(()=>{if(editing) field.current?.focus();},[editing]);
  const redo=useMutation({mutationFn:()=>api.saveReanswer(session.id,round.number,second.trim()),onSuccess:saved=>{
    cache.setQueryData(['interview-session',saved.id],saved); setSecond('');
  }});
  return <details id={'review-round-'+round.number} className="interview-round" open={editing || round.number === session.rounds.length}><summary>第 {round.number} 题{round.stage ? ` · ${round.stage}` : ''} · {round.question.prompt}</summary><div className="interview-round-content"><SaveHistoryQuestion session={session.id} number={round.number} /><p className="interview-purpose">练习目的：{round.question.purpose}</p>
    {round.question.evidence_ids.length > 0 && <details className="interview-evidence"><summary>提问参考的本人资料</summary><ul>{round.question.evidence_ids.map(id => { const fact = session.evidence.find(f => f.id === id); return fact ? <li key={id}><strong>{fact.source}</strong><p>{fact.text}</p></li> : null; })}</ul></details>}
    {round.answer !== null && !round.second_answer && <><h3>你的回答</h3><p className="interview-answer">{round.answer}</p></>}
    {round.feedback && <section className="interview-feedback"><h3>这一题的反馈</h3><div className="interview-criteria">{round.feedback.criteria.map((criterion, index) => <article key={index}><header><strong>{criterion.name}</strong><span>{criterion.score} / 5</span></header><p>{criterion.comment}</p><blockquote>“{criterion.quote}”</blockquote></article>)}</div><h4>做得好的部分</h4><ul>{round.feedback.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul><h4>下一次可以这样改</h4><ul>{round.feedback.improvements.map((s, i) => <li key={i}>{s}</li>)}</ul><h4>回答结构提示</h4><p>{round.feedback.answer_outline}</p>{session.status==='completed' && <div className="practice-redo">{round.feedback.retry_prompt && <p><strong>重答时想一想：</strong>{round.feedback.retry_prompt}</p>}{round.second_answer ? <div className="practice-compare">
      <article><strong>第一次回答</strong><p>{round.answer}</p></article><article><strong>第二次回答</strong><p>{round.second_answer}</p></article></div> :
      editing ? <><label>重新回答第 {round.number} 题<textarea ref={field} value={second} rows={4} maxLength={8000} onChange={e=>setSecond(e.target.value)}/></label>
      <button className="button button--primary" disabled={redo.isPending || !second.trim()} onClick={()=>redo.mutate()}>保存并对照</button>
      {redo.isError && <p role="alert">{api.message(redo.error)}</p>}</> :
      <button className="button button--secondary" onClick={edit}>重答这题</button>}</div>}
      <button type="button" className="text-link" onClick={() => onPractice(round)}>用这道题开始新练习</button></section>}
  </div></details>;
}

function AnswerForm({ session, onSaved, halted }: { session: api.Session; onSaved: (session: api.Session) => void; halted: boolean }) {
  const auth = useAuth();
  const round = session.rounds[session.rounds.length - 1];
  const draftKey = `baoyan.interview-answer.${auth.user?.id}.${session.id}.${round.number}`;
  const [text, setText] = useState(() => { try { return sessionStorage.getItem(draftKey) || ''; } catch { return ''; } });
  const [listening, setListening] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [voiceNote, setVoiceNote] = useState('');
  const recognition = useRef<Recognition | null>(null);
  const textRef = useRef(text);
  const finishSubmit = useRef<((value: string | null) => void) | null>(null);
  // Set only when the recognizer delivers its flushed final result for the current submission.
  const finalReceived = useRef(false);
  const updateText = (value: string) => { textRef.current = value; setText(value); if (value.length <= ANSWER_LIMIT) setVoiceNote(note => note === ANSWER_OVER_LIMIT ? '' : note); };
  function detach(abort: boolean) {
    const rec = recognition.current;
    recognition.current = null;
    if (!rec) return;
    rec.onresult = rec.onerror = rec.onend = null;
    try { if (abort) rec.abort(); else rec.stop(); } catch { /* The recognizer already ended. */ }
  }
  useEffect(() => () => { finishSubmit.current = null; detach(true); }, []);
  // Pausing stops the microphone and any pending voice submission; the draft text stays.
  useEffect(() => {
    if (!halted || (!recognition.current && !finishSubmit.current)) return;
    const pendingSubmit = finishSubmit.current;
    finishSubmit.current = null;
    detach(true);
    setListening(false); setFinalizing(false);
    pendingSubmit?.(null);
    setVoiceNote('练习已暂停，语音输入已停止，已转写的文字保留在回答框中。');
  }, [halted]);
  const mutation = useMutation({ mutationFn: (value: string) => {
    if (pending.current?.text !== value || pending.current.revision !== session.revision) pending.current = { text: value, id: crypto.randomUUID(), revision: session.revision };
    return api.answer(session.id, { request_id: pending.current.id, expected_revision: session.revision, question_number: round.number, text: value });
  }, retry: false, onSuccess: saved => { try { sessionStorage.removeItem(draftKey); } catch { /* Already saved on the server. */ } onSaved(saved); } });
  const pending = useRef<{ text: string; id: string; revision: number } | null>(null);
  useEffect(() => { try { if (text) sessionStorage.setItem(draftKey, text); else sessionStorage.removeItem(draftKey); } catch { /* The controlled form still retains its input. */ } }, [draftKey, text]);
  function stopVoice() {
    const rec = recognition.current;
    if (!rec) { setListening(false); return; }
    setListening(false); setFinalizing(true);
    let done = false;
    const complete = () => {
      if (done) return; done = true;
      if (recognition.current === rec) recognition.current = null;
      setFinalizing(false);
    };
    rec.onerror = event => {
      if (recognition.current !== rec) return;
      setVoiceNote(event.error === 'not-allowed' ? '麦克风未授权，可以直接输入回答。' : '语音转写暂停，可以重试或编辑已有文字。');
    };
    rec.onend = () => { if (recognition.current === rec) complete(); };
    try { rec.stop(); } catch { complete(); }
  }
  function toggleVoice() {
    if (finalizing || mutation.isPending) return;
    if (listening) { stopVoice(); return; }
    if (halted) return;
    if (session.request.track === 'english') {
      setVoiceNote('英文暂不支持本地语音转写，请直接输入回答或使用系统听写。');
      return;
    }
    const rec = localChineseSpeech(setVoiceNote);
    rec.lang = 'zh-CN'; rec.continuous = true; rec.interimResults = true;
    const prefix = textRef.current.trim();
    rec.onresult = event => {
      if (recognition.current !== rec) return;
      if (Array.from(event.results).some(result => result.isFinal)) finalReceived.current = true;
      const words = Array.from(event.results, result => result[0].transcript).join(' ');
      const merged = joinVoiceAnswer(prefix, words);
      updateText(merged.text);
      if (merged.overflow) setVoiceNote(ANSWER_OVER_LIMIT);
    };
    rec.onerror = event => {
      if (recognition.current !== rec) return;
      setVoiceNote(event.error === 'not-allowed' ? '麦克风未授权，可以直接输入回答。' : '语音转写暂停，可以重试或编辑已有文字。');
      setListening(false);
    };
    rec.onend = () => { if (recognition.current === rec) { recognition.current = null; setListening(false); } };
    recognition.current = rec; setVoiceNote('中文音频只在本地转写，请开始回答。');
    try { rec.start(); setListening(true); } catch { recognition.current = null; setVoiceNote('收音未启动，可以直接输入回答。'); }
  }
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (mutation.isPending || finalizing) return;
    const rec = recognition.current;
    if (textRef.current.length > ANSWER_LIMIT) {
      if (rec) stopVoice();
      setVoiceNote(ANSWER_OVER_LIMIT);
      return;
    }
    if (!rec) { if (textRef.current.trim()) mutation.mutate(textRef.current); return; }
    // Keep listening until the recognizer flushes its final words, then submit the latest text.
    // Errors, timeouts or an end without a final result keep the draft for the user to check.
    setListening(false); setFinalizing(true);
    finalReceived.current = false;
    let done = false, failed = false;
    const unfinished = () => setVoiceNote('语音转写未完成，已保留现有文字，请核对后再提交。');
    const complete = (value: string | null) => {
      if (done) return; done = true;
      if (finishSubmit.current === complete) finishSubmit.current = null;
      if (recognition.current === rec) recognition.current = null;
      setFinalizing(false);
      if (value !== null && value.trim()) {
        if (value.length > ANSWER_LIMIT) { setVoiceNote(ANSWER_OVER_LIMIT); return; }
        mutation.mutate(value);
      }
    };
    finishSubmit.current = complete;
    rec.onerror = event => {
      if (recognition.current !== rec) return;
      failed = true;
      if (event.error === 'not-allowed') setVoiceNote('麦克风未授权，已保留现有文字，请核对后再提交。');
      else unfinished();
    };
    rec.onend = () => {
      if (recognition.current !== rec) return;
      if (finalReceived.current && !failed) { complete(textRef.current); return; }
      complete(null);
      if (!failed) unfinished();
    };
    try { rec.stop(); } catch { complete(null); unfinished(); }
  }
  function edit(value: string) {
    if (recognition.current || finishSubmit.current) {
      const pendingSubmit = finishSubmit.current;
      finishSubmit.current = null;
      detach(true);
      setListening(false); setFinalizing(false);
      pendingSubmit?.(null);
      setVoiceNote('已切换为手动输入，语音转写已停止。');
    }
    updateText(value);
  }
  return <form className="interview-answer-form" onSubmit={submit}>
    <h2>{round.question.prompt}</h2>
    <label htmlFor="practice-answer">你的回答
      <textarea aria-invalid={mutation.isError || undefined} aria-describedby={mutation.isError ? "practice-answer-error" : undefined}
        id="practice-answer" name="practice-answer" autoComplete="off" value={text} maxLength={ANSWER_LIMIT} rows={9}
        onChange={event => edit(event.target.value)} placeholder="先说清楚研究问题、本人负责什么，再说明方法、结果依据与局限…" required disabled={mutation.isPending} />
    </label>
    <div className="interview-answer-tools">
      <button type="button" className="button button--secondary" onClick={toggleVoice} disabled={mutation.isPending || finalizing || (halted && !listening)} aria-pressed={listening}>
        {listening ? <Square size={15} aria-hidden="true" /> : <Mic size={15} aria-hidden="true" />}
        {listening ? "停止语音输入" : "语音输入"}
      </button>
      <span className="interview-muted">可以直接输入，也可以点语音输入把中文回答在本机转成文字</span>
    </div>
    {voiceNote && <p className="interview-muted" role="status">{voiceNote}</p>}
    <div className="interview-submit">
      <span className="interview-muted">{finalizing ? "正在完成语音转写…" : `${text.length} / ${ANSWER_LIMIT}`}</span>
      <button className="button button--primary" disabled={mutation.isPending || finalizing || !text.trim() || text.length > ANSWER_LIMIT} type="submit">
        <Send size={15} aria-hidden="true" />{mutation.isPending ? "正在保存回答…" : session.status === "paused" ? "继续并提交回答" : "提交回答，继续练习"}
      </button>
    </div>
    {mutation.isError && <p id="practice-answer-error" role="alert" className="interview-error">{api.message(mutation.error)}</p>}
  </form>;
}

export default function InterviewPage() {
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const [redoTarget,setRedoTarget]=useState('');
  const selected = params.get('session') || '';
  const [track, setTrack] = useState<api.Track>('comprehensive');
  const [material, setMaterial] = useState('');
  const [materialRevision, setMaterialRevision] = useState(0);
  const [mode, setMode] = useState<'quick' | 'structured'>('quick');
  const [medium, setMedium] = useState<'text' | 'voice'>('text');
  const [mentorContext, setMentorContext] = useState('');
  const [contextNote, setContextNote] = useState('');
  const [historyOffset, setHistoryOffset] = useState(0);
  const seedId = params.get('practice') || '';
  const parentId = params.get('from') || '';
  const seed = useQuery({ queryKey: ['interview-bank-question-version', seedId, params.get('practice_revision')], queryFn: () => api.bankVersion(seedId, Number(params.get('practice_revision'))), enabled: !!seedId, retry: false });
  const parent = useQuery({ queryKey: ['interview-session', parentId], queryFn: () => api.session(parentId), enabled: !!parentId, retry: false });
  const materialHistory = useQuery({ queryKey: ['interview-material-versions', material], queryFn: () => materialVersions(material), enabled: !!material });
  const related = useQuery({ queryKey: ['interview-practice-links', selected], queryFn: () => api.practiceLinks(selected), enabled: !!selected });
  const [target, setTarget] = useState('');
  const [maxQuestions, setMaxQuestions] = useState(5);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const actionPending = useRef<{ signature: string; id: string } | null>(null);
  const profiles = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal) });
  const documents = useQuery({ queryKey: ['materials'], queryFn: materials });
  const capabilities = useQuery({ queryKey: ['interview-capabilities'], queryFn: api.capabilities });
  const history = useQuery({ queryKey: ['interview-sessions', historyOffset], queryFn: () => api.sessions(historyOffset) });
  const current = useQuery({ queryKey: ['interview-session', selected], queryFn: () => api.session(selected), enabled: !!selected, retry: false, refetchInterval: query => api.active(query.state.data) ? 2500 : false });
  function saved(item: api.Session) { cache.setQueryData(['interview-session', item.id], item); void cache.invalidateQueries({ queryKey: ['interview-sessions'] }); }
  const start = useMutation({ mutationFn: api.startPrepared, retry: false, onSuccess: item => { pending.current = null; saved(item); setParams({ session: item.id }); } });
  const action = useMutation({ mutationFn: (name: 'pause' | 'resume' | 'retry' | 'cancel' | 'finish') => {
    const record = current.data!;
    const signature = `${record.id}:${record.revision}:${name}`;
    if (actionPending.current?.signature !== signature) actionPending.current = { signature, id: crypto.randomUUID() };
    return api.action(record.id, name, { request_id: actionPending.current.id, expected_revision: record.revision });
  }, retry: false, onSuccess: item => { actionPending.current = null; setConfirmCancel(false); saved(item); } });
  useEffect(() => { if (current.data && !api.active(current.data)) void cache.invalidateQueries({ queryKey: ['interview-sessions'] }); }, [current.data?.status, current.data?.id, cache]);
  const begin = () => {
    const body = { profile_revision: profiles.data?.latest?.profile_revision || 0, track, max_questions: maxQuestions, target: target.trim(), medium, mentor_context: mentorContext.trim(), context_note: contextNote.trim(), material_id: material || null,
      material_revision: material ? materialRevision || null : null, mode,
      question_id: seedId || null, question_revision: seedId ? Number(params.get('practice_revision')) : null,
      previous_session_id: parentId || null, previous_question_number: parentId && params.has('round') ? Number(params.get('round')) : null,
      review_step_index: parentId && params.has('step') ? Number(params.get('step')) : null };
    const signature = JSON.stringify(body);
    if (pending.current?.signature !== signature) pending.current = { signature, id: crypto.randomUUID() };
    start.mutate({ ...body, request_id: pending.current.id });
  };
  const record = current.data;
  const last = record?.rounds[record.rounds.length - 1];
  const answered = record?.rounds.filter(r => r.answer !== null).length || 0;
  useEffect(() => { if (seed.data) { setTrack(seed.data.track || 'comprehensive'); setMaxQuestions(2); setMode('quick'); } }, [seed.data?.id]);
  useEffect(() => { if (parent.data) { setTrack(parent.data.request.track || 'comprehensive'); setMaterial(parent.data.material?.id || ''); setMaterialRevision(parent.data.material?.revision || 0); setMaxQuestions(2); setMode('quick');
    const step = Number(params.get('step')); setTarget(params.has('step') ? parent.data.report?.next_steps[step] || '' : '围绕原题再次练习，说明本人依据、方法与局限。'); } }, [parent.data?.id, params.get('step'), params.get('round')]);
  const practice = (round: api.Round) => { setParams({ from: record!.id, round: String(round.number) }); window.scrollTo({ top: 0, behavior: 'instant' }); };
  const clearSelection = () => { setParams(selected ? { session: selected } : {}); };
  if (params.get('view') === 'preparation') return <FormFeedback><div className="interview-page"><QuestionBank tabs={<InterviewTabs preparation />} /></div></FormFeedback>;
  const application = params.get('application');
  if (application && !selected && !parentId && !seedId) {
    return <FormFeedback><div className="interview-page"><PracticeStart key={application} application={application} /></div></FormFeedback>;
  }
  const guidedVideo = !!record && sessionMedium(record) === 'voice' && !['completed', 'cancelled'].includes(record.status);
  return <FormFeedback><div className="interview-page">{!selected ? <div className="interview-dashboard layout-grid"><InterviewTabs /><PageHead title="模拟面试" description="按你的个人画像出题，逐题追问，结束后给复盘。" /><form className="interview-setup" onSubmit={event => { event.preventDefault(); begin(); }}>
    {(seedId || parentId) && <div className="interview-selection"><strong>{seedId ? '选题练习' : '关联重练'}</strong>{seed.isPending && seedId || parent.isPending && parentId ? <p role="status">正在读取练习依据…</p> : null}{seed.isError || parent.isError ? <p role="alert">练习依据读取失败，请取消选择后重试。</p> : null}{seed.data && <p>{seed.data.prompt}</p>}{parent.data && <p>原练习：{formatDate(parent.data.created_at)}{params.has('round') ? ` · 第${params.get('round')}题` : ' · 复盘项'}</p>}<button className="text-link" type="button" onClick={clearSelection}>取消选择</button></div>}
    <fieldset className="practice-directions"><legend>选择练习方向</legend>
      {Object.entries(api.tracks).map(([value, label]) => <label key={value}>
        <input type="radio" name="track" value={value} checked={track === value} onChange={() => setTrack(value as api.Track)} />
        <span>{label}</span>
      </label>)}
    </fieldset>
    {profiles.isPending ? <p role="status">正在读取个人画像…</p> : profiles.isError ? <p role="alert">个人画像读取失败。<button className="text-link" type="button" onClick={() => profiles.refetch()}>重试</button></p> : !profiles.data.latest && <p>先完善<Link to="/profile">个人画像</Link>。</p>}
    <div className="interview-fields">
      <label>练习模式<select value={mode} disabled={!!seedId || params.has('round')} onChange={e => { const next = e.target.value as 'quick' | 'structured'; setMode(next); setMaxQuestions(next === 'structured' ? 6 : 5); }}><option value="quick">快速专项练习</option><option value="structured">完整环节面试</option></select></label>
      <label>预计题数<select name="question-count" value={maxQuestions} onChange={e => setMaxQuestions(Number(e.target.value))}>{(mode === 'structured' ? [6, 8, 10] : [2, 3, 5, 8, 10]).map(n => <option key={n} value={n}>{n} 题</option>)}</select></label>
      <label>准备联系的老师（可选）<input value={mentorContext} maxLength={300} onChange={e => setMentorContext(e.target.value)} placeholder="例如：林老师 · 出行行为与低碳交通" /></label>
      <label>结合已有材料（可选）<select name="material" value={material} onChange={e => { setMaterial(e.target.value); setMaterialRevision(0); }}><option value="">仅使用个人画像</option>{documents.data?.map(item => <option key={item.id} value={item.id}>{item.title} · v{item.revision}</option>)}</select></label>
      {material && <label>材料版本<select value={materialRevision} disabled={materialHistory.isPending || materialHistory.isError} onChange={e => setMaterialRevision(Number(e.target.value))}><option value={0}>开始时的最新版</option>{materialHistory.data?.map(item => <option key={item.revision} value={item.revision}>v{item.revision} · {formatDate(item.updated_at)}</option>)}</select>{materialHistory.isError && <span role="alert">版本读取失败。<button type="button" onClick={() => materialHistory.refetch()}>重试</button></span>}</label>}
    </div>{documents.isError && <p className="interview-muted">材料列表暂时无法读取。仍可仅按个人画像练习。<button type="button" className="text-link" onClick={() => documents.refetch()}>重试</button></p>}
    <label htmlFor="interview-target">这次想练什么类的问题<textarea id="interview-target" name="interview-target" autoComplete="off" rows={2} value={target} maxLength={2000} onChange={e => setTarget(e.target.value)} placeholder="例如：说明自己的研究贡献，应对方法选择与局限的追问…" /></label>
    <label htmlFor="interview-context-note">补充说明（可选）<textarea id="interview-context-note" rows={2} value={contextNote} maxLength={2000} onChange={e => setContextNote(e.target.value)} placeholder="例如：重点练习缺失值处理，回答要更简洁。" /></label>
    <fieldset className="practice-medium" key={seedId || parentId || 'general'}><legend>面试方式</legend>
      <label><input type="radio" name="medium" value="text" checked={medium === 'text'} onChange={() => setMedium('text')} /><span><strong>文字面试</strong><small>直接输入回答，也可以点语音输入转成文字。</small></span></label>
      <label><input type="radio" name="medium" value="voice" checked={medium === 'voice'} onChange={() => setMedium('voice')} /><span><strong>语音面试</strong><small>虚拟老师视频提问。中文回答用麦克风在本机转成文字，英文请直接输入，再进入下一题。</small></span></label>
    </fieldset>
    <div className="practice-launch"><div className="interview-start-row"><button type="submit" className="button button--primary" disabled={start.isPending || !profiles.data?.latest || !capabilities.data?.ready || (!!seedId && !seed.data) || (!!parentId && !parent.data) || (!!material && (materialHistory.isPending || materialHistory.isError))}><Play size={16} aria-hidden="true" />{start.isPending ? '正在创建练习…' : '开始练习'}</button></div>
      <span>{mode === 'structured' ? '完整环节面试' : '快速专项练习'} · {maxQuestions} 题 · {medium === 'voice' ? '语音面试' : '文字面试'}</span>
    </div>
    <Loading active={start.isPending} label="正在创建练习…" />
    {capabilities.isError && <p role="alert">服务状态读取失败。<button className="text-link" type="button" onClick={() => capabilities.refetch()}>重试</button></p>}{capabilities.data?.ready === false && <p className="interview-muted">陪练模型尚未配置，请联系管理员。</p>}{start.isError && <p role="alert" className="interview-error">{api.bankMessage(start.error)}</p>}
    </form><Card className="interview-history page-section"><div className="page-section-head"><h2>练习记录</h2><button type="button" className="text-link" onClick={() => history.refetch()}>刷新</button></div>{history.isPending ? <div role="status"><span className="sr-only">正在读取…</span><Skeleton height="var(--space-16)" /></div> : history.isError ? <p role="alert">{api.message(history.error)}</p> : history.data.length ? <ul>{history.data.map(item => <li key={item.id}><Link to={`?session=${item.id}`} aria-current={selected === item.id ? 'page' : undefined}><strong>{api.tracks[item.request.track || 'comprehensive']}</strong><span>{selected === item.id && record ? api.states[record.status] : api.states[item.status as api.Session['status']] || item.status}</span><time>{formatDate(item.created_at)}</time></Link></li>)}</ul> : <p className="interview-muted">还没有练习记录。</p>}{(historyOffset > 0 || (history.data?.length || 0) >= 50) && <div className="bank-pagination"><button type="button" disabled={!historyOffset} onClick={() => setHistoryOffset(Math.max(0, historyOffset - 50))}>较新记录</button><button type="button" disabled={!history.data || history.data.length < 50} onClick={() => setHistoryOffset(historyOffset + 50)}>更早记录</button></div>}</Card></div> : <div className="interview-session"><InterviewTabs /><Link className="back-link" to="/interview">← 全部练习</Link>
    <section className="interview-workspace" aria-label="面试练习">{current.isPending ? <div role="status"><span className="sr-only">正在读取练习…</span><Skeleton height="var(--space-16)" /></div> : current.isError ? <div role="alert"><p>{api.message(current.error)}</p><button className="button button--secondary" type="button" onClick={() => current.refetch()}>重新读取</button></div> : record && <>
      <PageHead title={api.tracks[record.request.track || 'comprehensive']} />
      <div className="interview-status" role="status"><strong>{api.states[record.status]}</strong><span>已回答 {answered} / {record.request.max_questions || 5} 题</span>{record.cancel_requested && api.active(record) && <p>正在停止…</p>}</div>
      <div className="interview-actions">{record.status === 'ready' && <button type="button" className="button button--secondary" disabled={action.isPending} onClick={() => action.mutate('pause')}>暂停练习</button>}{record.status === 'paused' && <button type="button" className="button button--secondary" disabled={action.isPending} onClick={() => action.mutate('resume')}>继续练习</button>}{(record.status === 'ready' || record.status === 'paused') && answered > 0 && <button type="button" className="button button--secondary" disabled={action.isPending} onClick={() => action.mutate('finish')}>结束并生成复盘</button>}{record.can_retry && <button className="button button--primary" type="button" disabled={action.isPending} onClick={() => action.mutate('retry')}>重试这一步</button>}{!['completed', 'cancelled'].includes(record.status) && <button type="button" className="text-link" disabled={action.isPending || record.cancel_requested} onClick={() => setConfirmCancel(true)}>停止本轮</button>}</div>
      {record.status === 'error' && !record.can_retry && <p className="interview-muted">已达到重试上限。</p>}{record.error && <p role="alert" className="interview-error">{api.message(record.error)}</p>}{action.isError && <p role="alert" className="interview-error">{api.message(action.error)}</p>}
      {guidedVideo && <VideoInterview key={record.id} guided={record} onSaved={saved} />}
      {!guidedVideo && last && last.answer === null && (record.status === 'ready' || record.status === 'paused') && <AnswerForm key={`${record.id}:${last.number}`} session={record} onSaved={saved} halted={record.status === 'paused' || (action.isPending && action.variables === 'pause')} />}
      <Loading active={api.active(record)} label="正在准备反馈与问题" /><div className="interview-context">
      {record.report && <section className="interview-report" id="interview-report"><h2>这一轮的复盘</h2><p>{record.report.summary}</p>
      <div className="interview-report-score" aria-label={`本轮表达练习综合分 ${record.report.score ?? '待评估'} / 5`}>
        <strong>{record.report.score != null ? `${record.report.score.toFixed(1)} / 5` : '暂不评分'}</strong>
        <span>仅评价本轮表达，不代表录取判断</span>
      </div><ul className="practice-review-list">{record.rounds.filter(r=>r.feedback).map(r=><li key={r.number}>
      <strong>第 {r.number} 题</strong><blockquote>“{r.feedback!.criteria[0].quote}”</blockquote>
      <p>{r.feedback!.criteria[0].comment}</p>{r.feedback!.retry_prompt && <p>{r.feedback!.retry_prompt}</p>}
      <a href={'#review-round-'+r.number} onClick={()=>setRedoTarget(record.id+':'+r.number)}>{r.second_answer ? '查看两次回答' : '重答这题'}</a>
    </li>)}</ul><h3>已经做到</h3><ul>{record.report.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul><h3>接下来练什么</h3><ol>{record.report.next_steps.map((s, i) => <li key={i}>{s} <Link className="text-link" to={`?from=${record.id}&step=${i}`}>按此项开始重练</Link></li>)}</ol><h3>建议重练的主题</h3><ul>{record.report.practice_topics.map((s, i) => <li key={i}>{s}</li>)}</ul></section>}
      {record.preparation && <PreparationSummary session={record} />}
      {related.isError && <p role="alert">关联重练读取失败。<button type="button" onClick={() => related.refetch()}>重试</button></p>}
      {!!related.data?.length && <section><h3>后续重练</h3><ul>{related.data.map(item => <li key={item.id}><Link to={`?session=${item.id}`}>{formatDate(item.created_at)} · {api.states[item.status as api.Session['status']] || item.status}</Link></li>)}</ul></section>}
      <div className="interview-rounds">{record.rounds.map(round => <RoundView key={`${record.id}:${round.number}`} round={round} session={record} onPractice={practice} editing={redoTarget === record.id + ':' + round.number} edit={() => setRedoTarget(record.id + ':' + round.number)} />)}</div>{record.report && <a className="interview-report-link" href="#interview-report">查看本轮复盘</a>}

      </div>
    </>}</section></div>}<Dialog open={confirmCancel} onClose={() => setConfirmCancel(false)} title="停止这轮练习？"><p>已保存的问答会保留，当前生成结束后不再继续。你可以从记录回看，或另开一轮练习。</p><div className="interview-actions"><button className="button button--secondary" type="button" onClick={() => setConfirmCancel(false)}>继续练习</button><button className="button button--primary" type="button" disabled={action.isPending} onClick={() => action.mutate('cancel')}>停止本轮</button></div></Dialog>
  </div></FormFeedback>;
}

function sessionMedium(session: api.Session) {
  const preparation = session.preparation as { medium?: string } | null | undefined;
  return preparation?.medium === 'video' || session.request.medium === 'voice' ? 'voice' as const : 'text' as const;
}

function InterviewTabs({ preparation = false }: { preparation?: boolean }) {
  return <nav className="segmented interview-tabs" aria-label="面试准备功能"><Link to="/interview" aria-current={!preparation ? 'page' : undefined}>面试</Link><Link to="?view=preparation" aria-current={preparation ? 'page' : undefined}>题库</Link></nav>;
}

function PreparationSummary({ session }: { session: api.Session }) {
  const data = session.preparation as { mode?: string; question?: { id: string; revision: number; source_kind: api.BankQuestion['source_kind'] }; parent?: { session_id: string; question_number?: number }; review_step?: string };
  const application = session.preparation?.application as {school:string;department:string;program:string;interview_at:string|null}|undefined;
  return <section className="interview-selection"><h3>本轮练习依据</h3>{session.request.mentor_context && <p>老师上下文：{session.request.mentor_context}</p>}{session.request.context_note && <p>本次备注：{session.request.context_note}</p>}{application && <p>{[application.school,application.department,application.program].filter(Boolean).join(' · ')} {application.interview_at && new Intl.DateTimeFormat('zh-CN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Shanghai'}).format(new Date(application.interview_at))}</p>}{session.material && <p>{session.material.title} · v{session.material.revision}</p>}<p>{data.mode === 'structured' ? '完整环节面试' : '快速专项练习'} · {sessionMedium(session) === 'voice' ? '语音面试' : '文字面试'}</p>{data.question && <p>首题来自题库 v{data.question.revision} · {api.sourceKinds[data.question.source_kind]}。<Link to={`?view=preparation&question=${data.question.id}`}>查看题库</Link></p>}{data.parent && <p><Link to={`?session=${data.parent.session_id}`}>回看原练习{data.parent.question_number ? `第${data.parent.question_number}题` : '与复盘'}</Link></p>}{data.review_step && <p>本次改进项：{data.review_step}</p>}</section>;
}
