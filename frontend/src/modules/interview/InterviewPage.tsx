import { useEffect, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { MessageCircle, Play, Send } from 'lucide-react';
import { getIntake } from '../profile-intake/api';
import { materials } from '../materials/api';
import { useAuth } from '../accounts/AuthProvider';
import { formatDate } from '../../shared/format';
import { Dialog } from '../../shared/Dialog';
import * as api from './api';
import './interview.css';
import QuestionBank, { SaveHistoryQuestion } from './QuestionBank';

function RoundView({ round, session, onPractice }: { round: api.Round; session: api.Session; onPractice: (round: api.Round) => void }) {
  return <details className="interview-round" open={round.number === session.rounds.length}><summary>第 {round.number} 题 · {round.question.prompt}</summary><div className="interview-round-content"><SaveHistoryQuestion session={session.id} number={round.number} /><p className="interview-purpose">练习目的：{round.question.purpose}</p>
    {round.question.evidence_ids.length > 0 && <details className="interview-evidence"><summary>提问参考的本人资料</summary><ul>{round.question.evidence_ids.map(id => { const fact = session.evidence.find(f => f.id === id); return fact ? <li key={id}><strong>{fact.source}</strong><p>{fact.text}</p></li> : null; })}</ul></details>}
    {round.answer !== null && <><h3>你的回答</h3><p className="interview-answer">{round.answer}</p></>}
    {round.feedback && <section className="interview-feedback"><h3>这一题的反馈</h3><p className="interview-muted">评分是模型对本次表达的练习建议，知识判断仍需对照教材或原论文核实。</p><div className="interview-criteria">{round.feedback.criteria.map((criterion, index) => <article key={index}><header><strong>{criterion.name}</strong><span>{criterion.score} / 5</span></header><p>{criterion.comment}</p><blockquote>“{criterion.quote}”</blockquote></article>)}</div><h4>做得好的部分</h4><ul>{round.feedback.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul><h4>下一次可以这样改</h4><ul>{round.feedback.improvements.map((s, i) => <li key={i}>{s}</li>)}</ul><h4>回答结构提示</h4><p>{round.feedback.answer_outline}</p><button type="button" className="text-link" onClick={() => onPractice(round)}>用这道题开始新练习</button></section>}
  </div></details>;
}

function AnswerForm({ session, onSaved }: { session: api.Session; onSaved: (session: api.Session) => void }) {
  const auth = useAuth();
  const round = session.rounds[session.rounds.length - 1];
  const draftKey = `baoyan.interview-answer.${auth.user?.id}.${session.id}.${round.number}`;
  const [text, setText] = useState(() => { try { return sessionStorage.getItem(draftKey) || ''; } catch { return ''; } });
  const pending = useRef<{ text: string; id: string; revision: number } | null>(null);
  useEffect(() => { try { if (text) sessionStorage.setItem(draftKey, text); else sessionStorage.removeItem(draftKey); } catch { /* The controlled form still retains its input. */ } }, [draftKey, text]);
  const mutation = useMutation({ mutationFn: () => {
    if (pending.current?.text !== text || pending.current.revision !== session.revision) pending.current = { text, id: crypto.randomUUID(), revision: session.revision };
    return api.answer(session.id, { request_id: pending.current.id, expected_revision: session.revision, question_number: round.number, text });
  }, retry: false, onSuccess: saved => { try { sessionStorage.removeItem(draftKey); } catch { /* Already saved on the server. */ } onSaved(saved); } });
  return <form className="interview-answer-form" onSubmit={event => { event.preventDefault(); mutation.mutate(); }}><label htmlFor="practice-answer">你的回答<textarea id="practice-answer" name="practice-answer" autoComplete="off" value={text} maxLength={8000} rows={9} onChange={event => setText(event.target.value)} placeholder="先说清楚研究问题、本人负责什么，再说明方法、结果依据与局限…" required disabled={mutation.isPending} /></label><div className="interview-submit"><span className="interview-muted">{text.length} / 8000 字 · 未提交内容暂存在当前浏览器标签页</span><button className="button button--primary" disabled={mutation.isPending || !text.trim()} type="submit"><Send size={15} aria-hidden="true" />{mutation.isPending ? '正在保存回答…' : session.status === 'paused' ? '继续并提交回答' : '提交回答，继续练习'}</button></div>{mutation.isError && <p role="alert" className="interview-error">{api.message(mutation.error)}</p>}</form>;
}

export default function InterviewPage() {
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const selected = params.get('session') || '';
  const [track, setTrack] = useState<api.Track>('comprehensive');
  const [revision, setRevision] = useState(0);
  const [material, setMaterial] = useState('');
  const [target, setTarget] = useState('');
  const [maxQuestions, setMaxQuestions] = useState(5);
  const [confirmCancel, setConfirmCancel] = useState(false);
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const actionPending = useRef<{ signature: string; id: string } | null>(null);
  const profiles = useQuery({ queryKey: ['profile-intake'], queryFn: ({ signal }) => getIntake(signal) });
  const documents = useQuery({ queryKey: ['materials'], queryFn: materials });
  const capabilities = useQuery({ queryKey: ['interview-capabilities'], queryFn: api.capabilities });
  const history = useQuery({ queryKey: ['interview-sessions'], queryFn: api.sessions });
  const current = useQuery({ queryKey: ['interview-session', selected], queryFn: () => api.session(selected), enabled: !!selected, retry: false, refetchInterval: query => api.active(query.state.data) ? 2500 : false });
  function saved(item: api.Session) { cache.setQueryData(['interview-session', item.id], item); void cache.invalidateQueries({ queryKey: ['interview-sessions'] }); }
  const start = useMutation({ mutationFn: api.start, retry: false, onSuccess: item => { pending.current = null; saved(item); setParams({ session: item.id }); } });
  const action = useMutation({ mutationFn: (name: 'pause' | 'resume' | 'retry' | 'cancel' | 'finish') => {
    const record = current.data!;
    const signature = `${record.id}:${record.revision}:${name}`;
    if (actionPending.current?.signature !== signature) actionPending.current = { signature, id: crypto.randomUUID() };
    return api.action(record.id, name, { request_id: actionPending.current.id, expected_revision: record.revision });
  }, retry: false, onSuccess: item => { actionPending.current = null; setConfirmCancel(false); saved(item); } });
  useEffect(() => { if (current.data && !api.active(current.data)) void cache.invalidateQueries({ queryKey: ['interview-sessions'] }); }, [current.data?.status, current.data?.id, cache]);
  const begin = () => {
    const body = { profile_revision: revision || profiles.data?.latest?.profile_revision || 0, track, max_questions: maxQuestions, target: target.trim(), material_id: material || null };
    const signature = JSON.stringify(body);
    if (pending.current?.signature !== signature) pending.current = { signature, id: crypto.randomUUID() };
    start.mutate({ ...body, request_id: pending.current.id });
  };
  const record = current.data;
  const last = record?.rounds[record.rounds.length - 1];
  const answered = record?.rounds.filter(r => r.answer !== null).length || 0;
  const practice = (round: api.Round) => { setRevision(record!.request.profile_revision); setTrack(record!.request.track || 'comprehensive'); setTarget(`围绕以下练习题再次练习，可换角度追问：${round.question.prompt}`.slice(0, 2000)); setMaxQuestions(2); window.scrollTo({ top: 0, behavior: 'instant' }); document.getElementById('interview-target')?.focus(); };
  if (params.get('view') === 'preparation') return <div className="interview-page"><div className="welcome-heading"><h1>面试准备</h1></div><InterviewTabs preparation /><QuestionBank /></div>;
  return <div className="interview-page"><InterviewTabs /><div className="welcome-heading"><div><h1>把想法，说得更清楚</h1></div></div><div className="interview-layout"><aside className="interview-controls"><form className="interview-setup" onSubmit={event => { event.preventDefault(); begin(); }}><h2>开始一轮面试练习</h2>
    {profiles.isPending ? <p role="status">正在读取研究画像…</p> : profiles.isError ? <p role="alert">画像读取失败。<button className="text-link" type="button" onClick={() => profiles.refetch()}>重试</button></p> : !profiles.data.latest ? <p>先确认一版<Link to="/application-profile">研究画像</Link>，陪练会使用明确版本的本人资料。</p> : <label>研究画像<select name="profile-version" value={revision || profiles.data.latest.profile_revision} onChange={e => setRevision(Number(e.target.value))}>{profiles.data.revisions.map(item => <option value={item.profile_revision} key={item.profile_revision}>画像 v{item.profile_revision}</option>)}</select></label>}
    <label>练习方向<select name="track" value={track} onChange={e => setTrack(e.target.value as api.Track)}>{Object.entries(api.tracks).map(([key, name]) => <option key={key} value={key}>{name}</option>)}</select></label>
    <label>结合已有材料（可选）<select name="material" value={material} onChange={e => setMaterial(e.target.value)}><option value="">仅使用确认画像</option>{documents.data?.map(item => <option key={item.id} value={item.id}>{item.title} · v{item.revision}</option>)}</select></label>{documents.isError && <p className="interview-muted">材料列表暂时无法读取。仍可仅按画像练习。<button type="button" className="text-link" onClick={() => documents.refetch()}>重试</button></p>}
    <label>预计题数<select name="question-count" value={maxQuestions} onChange={e => setMaxQuestions(Number(e.target.value))}>{[2, 3, 5, 8, 10].map(n => <option key={n} value={n}>{n} 题</option>)}</select></label>
    <label htmlFor="interview-target">这次想重点练什么<textarea id="interview-target" name="interview-target" autoComplete="off" rows={4} value={target} maxLength={2000} onChange={e => setTarget(e.target.value)} placeholder="例如：说明自己的研究贡献，应对方法选择与局限的追问…" /></label>
    <button type="submit" className="button button--primary" disabled={start.isPending || !profiles.data?.latest || !capabilities.data?.ready}><Play size={16} aria-hidden="true" />{start.isPending ? '正在创建练习…' : '开始练习'}</button>
    {capabilities.isError && <p role="alert">服务状态读取失败。<button className="text-link" type="button" onClick={() => capabilities.refetch()}>重试</button></p>}{capabilities.data?.ready === false && <p className="interview-muted">陪练模型尚未配置，请联系管理员。</p>}{start.isError && <p role="alert" className="interview-error">{api.message(start.error)}</p>}<p className="interview-muted">AI生成练习题，非院校真题。开始后固定使用所选画像及材料版本。</p>
    </form><section className="interview-history"><div className="interview-section-heading"><h2>练习记录</h2><button type="button" className="text-link" onClick={() => history.refetch()}>刷新</button></div>{history.isPending ? <p role="status">正在读取…</p> : history.isError ? <p role="alert">{api.message(history.error)}</p> : history.data.length ? <ul>{history.data.map(item => <li key={item.id}><Link to={`?session=${item.id}`} aria-current={selected === item.id ? 'page' : undefined}><strong>{api.tracks[item.request.track || 'comprehensive']}</strong><span>{selected === item.id && record ? api.states[record.status] : api.states[item.status as api.Session['status']] || item.status} · 画像 v{item.request.profile_revision}</span><time>{formatDate(item.created_at)}</time></Link></li>)}</ul> : <p className="interview-muted">完成第一轮后，可以从这里回来重看。</p>}</section></aside>
    <section className="interview-workspace" aria-label="面试练习">{!selected ? <div className="interview-empty"><MessageCircle size={34} aria-hidden="true" /><h2>从你自己的经历开始</h2><p>先选择一个练习方向。陪练会根据回答继续追问，给出带原回答依据的建议；结束后生成一份复盘。</p></div> : current.isPending ? <p role="status">正在读取练习…</p> : current.isError ? <div role="alert"><p>{api.message(current.error)}</p><button className="button button--secondary" type="button" onClick={() => current.refetch()}>重新读取</button></div> : record && <>
      <div className="interview-section-heading"><div><h2>{api.tracks[record.request.track || 'comprehensive']}</h2><p className="interview-muted">画像 v{record.request.profile_revision}{record.material ? ` · ${record.material.title} v${record.material.revision}` : ''}</p></div><button type="button" className="text-link" onClick={() => current.refetch()}>读取最新进度</button></div>
      <div className="interview-status" role="status"><strong>{api.states[record.status]}</strong><span>已回答 {answered} / {record.request.max_questions || 5} 题 · 模型尝试 {record.model_requests} 次</span>{api.active(record) && <p>回答与进度保存在服务器，可离开页面。{record.cancel_requested ? '已请求停止，等待当前调用结束。' : '后台按顺序处理，繁忙时需要等待。'}</p>}</div>
      <div className="interview-actions">{record.status === 'ready' && <button type="button" className="button button--secondary" disabled={action.isPending} onClick={() => action.mutate('pause')}>暂停练习</button>}{record.status === 'paused' && <button type="button" className="button button--secondary" disabled={action.isPending} onClick={() => action.mutate('resume')}>继续练习</button>}{(record.status === 'ready' || record.status === 'paused') && answered > 0 && <button type="button" className="button button--secondary" disabled={action.isPending} onClick={() => action.mutate('finish')}>结束并生成复盘</button>}{record.can_retry && <button className="button button--primary" type="button" disabled={action.isPending} onClick={() => action.mutate('retry')}>重试这一步</button>}{!['completed', 'cancelled'].includes(record.status) && <button type="button" className="text-link" disabled={action.isPending || record.cancel_requested} onClick={() => setConfirmCancel(true)}>停止本轮</button>}</div>
      {record.can_retry && <p className="interview-muted">手动重试会重新调用模型，可能再次计费；本步最多尝试3次。</p>}{record.status === 'error' && !record.can_retry && <p className="interview-muted">本步已达到3次尝试上限。问答仍保留，可以回看记录后开始新练习。</p>}{record.error && <p role="alert" className="interview-error">{api.message(record.error)}</p>}{action.isError && <p role="alert" className="interview-error">{api.message(action.error)}</p>}
      {record.report && <section className="interview-report" id="interview-report"><h2>这一轮的复盘</h2><p>{record.report.summary}</p><h3>已经做到</h3><ul>{record.report.strengths.map((s, i) => <li key={i}>{s}</li>)}</ul><h3>接下来练什么</h3><ol>{record.report.next_steps.map((s, i) => <li key={i}>{s}</li>)}</ol><h3>建议重练的主题</h3><ul>{record.report.practice_topics.map((s, i) => <li key={i}>{s}</li>)}</ul><p className="interview-muted">参考回答：{record.report.answer_refs.map(n => `第${n}题`).join('、')}。复盘是练习建议，不作录取判断。</p></section>}
      <div className="interview-rounds">{record.rounds.map(round => <RoundView key={round.number} round={round} session={record} onPractice={practice} />)}</div>{record.report && <a className="interview-report-link" href="#interview-report">查看本轮复盘</a>}
      {last && last.answer === null && (record.status === 'ready' || record.status === 'paused') && <AnswerForm key={`${record.id}:${last.number}`} session={record} onSaved={saved} />}
    </>}</section></div><Dialog open={confirmCancel} onClose={() => setConfirmCancel(false)} title="停止这轮练习？"><p>已保存的问答会保留，当前生成结束后不再继续。你可以从记录回看，或另开一轮练习。</p><div className="interview-actions"><button className="button button--secondary" type="button" onClick={() => setConfirmCancel(false)}>继续练习</button><button className="button button--primary" type="button" disabled={action.isPending} onClick={() => action.mutate('cancel')}>停止本轮</button></div></Dialog>
  </div>;
}

function InterviewTabs({ preparation = false }: { preparation?: boolean }) {
  return <nav className="interview-tabs" aria-label="面试准备功能"><Link to="?view=preparation" aria-current={preparation ? 'page' : undefined}>备考资料与专项练习</Link><Link to="/interview" aria-current={!preparation ? 'page' : undefined}>模拟面试与复盘</Link></nav>;
}
