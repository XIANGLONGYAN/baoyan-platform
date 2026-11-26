import { useRef, useState, type FormEvent } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { ArrowUp } from 'lucide-react';
import { useAuth } from '../../accounts/AuthProvider';
import * as applications from '../../applications/api';
import { ApiError } from '../../../shared/http';
import { materialError } from '../api';
import * as api from './assist';
import { sectionTitle, type Content } from './model';

type Props = {
  documentId: string; content: Content; applicationId: string | null; assist: api.Assist | null;
  onResult: (assist: api.Assist) => void; onDecide: (ids: string[], decision: api.Decision) => void; onBusy: (busy: boolean) => void;
};

// Keep the request id when the answer may still arrive: a proxy timeout or an unreadable error replays the stored result.
const retryable = (error: unknown) => !(error instanceof ApiError) || ['ASSIST_IN_PROGRESS', 'INTERNAL_ERROR', 'REQUEST_FAILED'].includes(error.code);

function Diff({ change }: { change: api.Change }) {
  return <ul className="resume-diff">{change.lines.map((line, index) => <li key={index} className={line.kind === 'added' ? 'resume-diff-add' : 'resume-diff-del'}>
    <span className="sr-only">{line.kind === 'added' ? '新：' : '原：'}</span>{line.text}
  </li>)}</ul>;
}

function Decide({ change, decision, onDecide }: { change: api.Change; decision?: api.Decision; onDecide: Props['onDecide'] }) {
  if (decision) return <span className="resume-change-state">{decision === 'adopted' ? '已采用' : '已撤销'}</span>;
  return <span className="resume-change-actions">
    <button type="button" className="text-button" aria-label={`采用：${change.label}`} onClick={() => onDecide([change.id], 'adopted')}>采用</button>
    <button type="button" className="text-button resume-undo" aria-label={`撤销：${change.label}`} onClick={() => onDecide([change.id], 'rejected')}>撤销</button>
  </span>;
}

/** AI 修改 and AI 审阅: the request, then each proposed change with 采用 / 撤销. Nothing is saved here. */
export function AssistPanel({ documentId, content, applicationId, assist, onResult, onDecide, onBusy }: Props) {
  const { user } = useAuth();
  const [ask, setAsk] = useState('');
  const [scope, setScope] = useState('');
  const [target, setTarget] = useState<string | null>(null);
  const [error, setError] = useState('');
  const requestId = useRef<{ fingerprint: string; id: string } | null>(null);
  const take = (fingerprint: string) => {
    if (requestId.current?.fingerprint !== fingerprint) requestId.current = { fingerprint, id: crypto.randomUUID() };
    return requestId.current.id;
  };
  const projects = useQuery({ queryKey: ['applications', 'active', '', 0, 'recent', user?.id], queryFn: () => applications.projects('active', '', 0) });
  const linked = projects.data?.items.find(p => p.id === applicationId) ?? projects.data?.items.find(p => p.material_refs.some(r => r.material_id === documentId));
  const chosenTarget = target ?? linked?.id ?? '';
  // A section removed since it was chosen falls back to the whole resume.
  const activeScope = content.sections.some(s => s.id === scope) ? scope : '';
  const pending = api.undecided(assist);
  const run = useMutation({
    mutationFn: async (kind: api.Assist['kind']) => {
      const sent = content;
      if (kind === 'revise') {
        const body = { document_id: documentId, content: sent, instruction: ask.trim(), section_id: activeScope || null };
        return api.fromResult(kind, body.instruction, sent, await api.revise({ ...body, request_id: take(JSON.stringify(['revise', body])) }));
      }
      const body = { document_id: documentId, content: sent, application_id: chosenTarget || null };
      return api.fromResult(kind, '', sent, await api.review({ ...body, request_id: take(JSON.stringify(['review', body])) }));
    },
    onMutate: () => { setError(''); onBusy(true); },
    onSuccess: (result) => { requestId.current = null; onResult(result); if (result.kind === 'revise') setAsk(''); },
    onError: value => { if (!retryable(value)) requestId.current = null; setError(materialError(value)); },
    onSettled: () => onBusy(false),
  });
  const blocked = run.isPending || pending.length > 0;
  const send = (event: FormEvent) => { event.preventDefault(); if (ask.trim() && !blocked) run.mutate('revise'); };
  const projectName = (p: applications.Project) => [p.data.school, p.data.department, p.data.program].filter(Boolean).join(' ');

  const card = assist && <div className="resume-change" aria-label={assist.kind === 'revise' ? '修改建议' : '审阅结果'}>
    {assist.kind === 'review' ? <>
      <p className="resume-change-sum">{assist.issues.length ? `发现 ${assist.issues.length} 个问题` : '没有发现明显问题。'}</p>
      {!!assist.issues.length && <ul className="resume-issues">{groupIssues(assist).map(({ change, issues }) => <li key={change?.id ?? issues[0].id}>
        {issues.map(issue => <p key={issue.id} className="resume-issue"><span className="resume-issue-where">{issue.label}</span>{issue.problem}</p>)}
        {change && <><Diff change={change} /><Decide change={change} decision={assist.decisions[change.id]} onDecide={onDecide} /></>}
      </li>)}</ul>}
    </> : <>
      <p className="resume-change-sum">{assist.changes.length ? `改了 ${assist.changes.length} 处` : '没有可采用的修改。'}{assist.summary && assist.changes.length ? <span>：{assist.summary}</span> : null}</p>
      {!!assist.changes.length && <ul className="resume-changes">{assist.changes.map(change => <li key={change.id}>
        <div className="resume-change-head"><span>{change.label}</span>{assist.changes.length > 1 && <Decide change={change} decision={assist.decisions[change.id]} onDecide={onDecide} />}</div>
        <Diff change={change} />
      </li>)}</ul>}
    </>}
    {!!assist.dropped.length && <div className="resume-dropped"><p>以下修改含有资料里没有的信息，没有采用：</p>
      <ul>{assist.dropped.map((item, index) => <li key={index}>{item.label}：{item.reason}</li>)}</ul></div>}
    {pending.length > 0 && <div className="resume-change-all">
      <button type="button" className="button button--primary" onClick={() => onDecide(pending.map(c => c.id), 'adopted')}>{pending.length > 1 ? '全部采用' : '采用'}</button>
      <button type="button" className="button button--secondary" onClick={() => onDecide(pending.map(c => c.id), 'rejected')}>{pending.length > 1 ? '全部撤销' : '撤销'}</button>
    </div>}
    {!pending.length && assist.changes.length > 0 && <p className="resume-change-done" role="status">{doneText(assist)}</p>}
  </div>;

  return <section className="resume-ai" aria-labelledby="resume-ai-title">
    <div className="page-section-head">
      <h2 id="resume-ai-title">AI 修改</h2>
      <div className="resume-ai-review">
        {!!projects.data?.items.length && <label><span className="sr-only">审阅目标</span><select value={chosenTarget} disabled={blocked} onChange={event => setTarget(event.target.value)}>
          <option value="">不针对申请项目</option>{projects.data.items.map(p => <option key={p.id} value={p.id}>{projectName(p)}</option>)}
        </select></label>}
        <button type="button" className="button button--secondary" disabled={blocked} onClick={() => run.mutate('review')}>{run.isPending && run.variables === 'review' ? '正在审阅…' : 'AI 审阅'}</button>
      </div>
    </div>
    {assist?.ask && <p className="resume-ask">{assist.ask}</p>}
    {run.isPending && run.variables === 'revise' && <p className="resume-ask">{ask.trim()}</p>}
    {run.isPending && <p className="resume-ai-wait" role="status">{run.variables === 'review' ? '正在审阅…' : '正在修改…'}</p>}
    {error && <p className="material-error" role="alert">{error}</p>}
    {!run.isPending && card}
    <form className="resume-composer" onSubmit={send}>
      <label className="sr-only" htmlFor="resume-ask-input">告诉 AI 怎么改</label>
      <textarea id="resume-ask-input" rows={2} maxLength={1000} value={ask} disabled={run.isPending} placeholder="说说想怎么改，比如：科研经历写得太空，突出我负责的部分"
        onChange={event => setAsk(event.target.value)}
        onKeyDown={event => { if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); if (ask.trim() && !blocked) run.mutate('revise'); } }} />
      <div className="resume-composer-bar">
        <label><span className="sr-only">修改范围</span><select value={activeScope} disabled={run.isPending} onChange={event => setScope(event.target.value)}>
          <option value="">全部内容</option>{content.sections.map(s => <option key={s.id} value={s.id}>{sectionTitle(s)}</option>)}
        </select></label>
        <button type="submit" className="button button--primary resume-send" aria-label="发送" disabled={!ask.trim() || blocked}><ArrowUp size={18} aria-hidden="true" /></button>
      </div>
    </form>
  </section>;
}

function groupIssues(assist: api.Assist) {
  const groups: { change: api.Change | null; issues: api.Issue[] }[] = [];
  for (const issue of assist.issues) {
    const change = assist.changes.find(c => c.id === issue.change_id) ?? null;
    const group = change && groups.find(g => g.change?.id === change.id);
    if (group) group.issues.push(issue); else groups.push({ change, issues: [issue] });
  }
  return groups;
}

function doneText(assist: api.Assist) {
  const adopted = assist.changes.filter(c => assist.decisions[c.id] === 'adopted').length;
  const rejected = assist.changes.length - adopted;
  if (!rejected) return adopted > 1 ? `已采用 ${adopted} 处。` : '已采用。';
  return adopted ? `已采用 ${adopted} 处，撤销 ${rejected} 处。` : '已撤销。';
}
