import { FormFeedback } from '../accounts/FormFeedback';
import NoticeImport from "./NoticeImport";
import { useEffect, useRef, useState, type ReactNode } from 'react';
import { Link, useSearchParams } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Bell, Plus, CircleCheck, CircleDashed, Clock, ListFilter, Search } from 'lucide-react';
import { ProjectOverview } from './ProjectOverview';
import { safeExternalUrl } from '../../shared/format';
import { useAuth } from '../accounts/AuthProvider';
import { materials } from '../materials/api';
import * as api from './api';
import ReadinessPanel from './ReadinessPanel';
import { EventsPanel, PersonalExport, PreferencePanel, TasksPanel } from './ProgressPanels';
import { PageHead } from '../../shared/PageHead';
import { Card } from '../../shared/Card';
import { EmptyState } from '../../shared/EmptyState';
import { ErrorState } from '../../shared/ErrorState';
import { Skeleton } from '../../shared/Skeleton';
import './applications.css';

function ApplicationSkeleton({ label }: { label: string }) {
  return <div className="application-skeleton" role="status"><span className="sr-only">{label}</span>{[0, 1, 2].map(i => <div key={i}><Skeleton width="65%" height="var(--space-6)" /><Skeleton width="85%" height="var(--space-4)" /></div>)}</div>;
}

function StageIcon({ stage }: { stage?: api.Data['stage'] }) {
  const Icon = stage === 'offer' ? CircleCheck : stage === 'planning' ? CircleDashed : Clock;
  return <Icon size={16} aria-hidden="true" />;
}

function TimeInput({ label, value, onChange }: { label: string; value?: string | null; onChange: (value: string | null) => void }) {
  return <label>{label}<input name={label} type="datetime-local" value={api.localDate(value)} onChange={event => onChange(event.target.value ? event.target.value + '+08:00' : null)} /></label>;
}

function nearestMilestone(data: api.Data, now: number) {
  if (data.archived || data.stage === 'withdrawn' || data.stage === 'rejected') return;
  const milestones = [
    { title: '申请截止', at: ['planning', 'preparing'].includes(data.stage || 'planning') ? data.deadline : null },
    { title: '面试', at: data.interview_at },
    { title: '联系跟进', at: data.follow_up_at },
    { title: 'Offer 确认', at: data.offer?.decision === 'pending' ? data.offer.confirm_by : null },
  ];
  return milestones.filter((event): event is {title:string; at:string} => !!event.at && Date.parse(event.at) >= now)
    .sort((a, b) => Date.parse(a.at) - Date.parse(b.at))[0];
}

function ReminderList() {
  const [expanded, setExpanded] = useState(false);
  const [days, setDays] = useState(14), [showDismissed, setShowDismissed] = useState(false);
  const cache = useQueryClient();
  const query = useQuery({ queryKey: ['application-reminders', days, showDismissed], queryFn: () => api.reminders(days, showDismissed), refetchInterval: 60000 });
  const mutation = useMutation({ mutationFn: (item: api.Reminder) => api.dismiss(item.id, item.dismissed), onSuccess: () => { void cache.invalidateQueries({ queryKey: ['application-reminders'] }); } });
  const items = query.data?.items || [];
  const visible = expanded ? items : items.slice(0, 1);
  return <Card className="application-reminders">
    <div className="application-section-heading"><h2><Bell size={17} aria-hidden="true"/>近期提醒</h2>
      <button type="button" className="text-link" aria-expanded={expanded} aria-controls="application-reminder-items" onClick={() => setExpanded(!expanded)}>{expanded ? '收起' : '查看全部提醒'}</button></div>
    {expanded && <div className="application-inline"><label>提醒范围<select name="horizon" value={days} onChange={e => setDays(Number(e.target.value))}>{[7, 14, 30, 90].map(n => <option key={n} value={n}>未来{n}天及逾期</option>)}</select></label><label className="application-check"><input type="checkbox" checked={showDismissed} onChange={e => setShowDismissed(e.target.checked)} />显示已知晓</label></div>}
    {query.isPending ? <ApplicationSkeleton label="正在读取提醒…" /> : query.isError ? <ErrorState title="近期提醒" description={api.message(query.error)} action={<button className="text-link" onClick={() => query.refetch()}>重新读取</button>} /> : visible.length ? <ul id="application-reminder-items">{visible.map(item => <li key={item.id} data-level={item.level} data-dismissed={item.dismissed}><div><Link to={`?project=${item.project_id}`}>{item.title}</Link><span>{api.reminderKinds[item.kind]} · {api.date(item.due_at)}</span></div><span className="application-due">{item.level === 'overdue' ? '已逾期' : item.level === 'today' ? '今天' : '即将到来'}</span><button className="text-link" type="button" disabled={mutation.isPending} onClick={() => mutation.mutate(item)}>{item.dismissed ? '恢复提醒' : '知道了'}</button></li>)}</ul> : <p className="application-muted">暂无近期提醒</p>}
    {mutation.isError && <p role="alert">{api.message(mutation.error)}</p>}
  </Card>;
}

function CompareView({ ids }: { ids: string[] }) {
  const query = useQuery({ queryKey: ['application-compare', ids], queryFn: () => api.compare(ids), enabled: ids.length >= 2, retry: false });
  const rows: [string, (p: api.Project) => ReactNode][] = [
    ['院系与项目', p => [p.data.department, p.data.program].filter(Boolean).join(' · ')], ['申请阶段', p => api.stages[p.data.stage || 'planning']],
    ['培养类型', p => p.data.offer?.degree], ['导师', p => p.data.offer?.mentor], ['地区', p => p.data.offer?.location],
    ['资助与费用说明', p => p.data.offer?.funding], ['接收条件', p => p.data.offer?.conditions], ['确认期限（北京时间）', p => api.date(p.data.offer?.confirm_by)],
    ['个人决定记录', p => api.decisions[p.data.offer?.decision || 'pending']], ['取舍与备注', p => p.data.offer?.notes],
    ['来源', p => p.data.source_url ? <a href={p.data.source_url} target="_blank" rel="noopener noreferrer">核对原始页面</a> : '未填写'],
  ];
  if (ids.length < 2) return <EmptyState title="把Offer放在一起看" description="在申请列表里勾选 2 至 6 个有 Offer 的项目。" action={<Link to="/applications">返回列表</Link>} />;
  if (query.isPending) return <ApplicationSkeleton label="正在读取Offer…" />;
  if (query.isError) return <ErrorState title="Offer并列对比" description={api.message(query.error)} action={<button className="text-link" onClick={() => query.refetch()}>重新读取</button>} />;
  return <section className="application-comparison"><PageHead title="Offer并列对比" /><p className="application-muted">{query.data.note}</p><div className="application-table-scroll" tabIndex={0} role="region" aria-label="Offer对比表，可横向滚动"><table><caption>本人填写的Offer记录</caption><thead><tr><th scope="col">对比项目</th>{query.data.projects.map(p => <th scope="col" key={p.id}><Link to={`?project=${p.id}`}>{p.data.school}</Link></th>)}</tr></thead><tbody>{rows.map(([label, value]) => <tr key={label}><th scope="row">{label}</th>{query.data.projects.map(p => <td key={p.id}>{value(p) || '未提供'}</td>)}</tr>)}</tbody></table></div></section>;
}

type Section = 'basic' | 'materials' | 'contacts' | 'offer';

function Editor({ record, onSaved }: { record: api.Project | null; onSaved: (record: api.Project) => void }) {
  const auth = useAuth();
  const cache = useQueryClient();
  const key = `baoyan.application-draft.${auth.user?.id}.${record?.id || 'new'}`;
  const loaded = useRef<{ revision: number; data: api.Data; cached: boolean } | null>(null);
  if (!loaded.current) {
    let initial = { revision: record?.revision || 0, data: record?.data || { ...api.blank(), cycle: '' }, cached: false };
    try {
      const draft = JSON.parse(sessionStorage.getItem(key) || 'null');
      if (draft && typeof draft.revision === 'number' && typeof draft.data?.school === 'string' && Array.isArray(draft.data.checklist) && Array.isArray(draft.data.contacts)) initial = { ...draft, cached: true };
    } catch { /* Invalid browser-local draft does not replace the saved project. */ }
    loaded.current = initial;
  }
  const [data, setData] = useState<api.Data>(loaded.current.data), [dirty, setDirty] = useState(loaded.current.cached);
  const [entryMode, setEntryMode] = useState<'notice' | 'manual'>(loaded.current.cached ? 'manual' : 'notice');
  const [notice, setNotice] = useState(''), [before, setBefore] = useState<number>();
  const [editorParams] = useSearchParams();
  const [section, setSection] = useState<Section>(() => editorParams.get('section') === 'materials' ? 'materials' : 'basic');
  const formRef = useRef<HTMLFormElement>(null);
  // Only one section is shown; if saving finds an invalid field in a hidden section, open that section.
  useEffect(() => {
    const form = formRef.current;
    if (!form) return;
    let handled = false;
    const invalid = (event: Event) => {
      const box = (event.target as Element).closest<HTMLElement>('[data-section]');
      if (!box?.hidden || handled) return;
      handled = true;
      setSection(box.dataset.section as Section);
      requestAnimationFrame(() => { handled = false; (event.target as HTMLInputElement).reportValidity(); });
    };
    form.addEventListener('invalid', invalid, true);
    return () => form.removeEventListener('invalid', invalid, true);
  }, []);
  const baseRevision = loaded.current.revision;
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const documents = useQuery({ queryKey: ['materials'], queryFn: materials, enabled: !!record });
  const history = useQuery({ queryKey: ['application-versions', record?.id, before], queryFn: () => api.versions(record!.id, before), enabled: !!record });
  useEffect(() => { try { if (dirty) sessionStorage.setItem(key, JSON.stringify({ revision: baseRevision, data })); else sessionStorage.removeItem(key); } catch { /* In-memory editing still works. */ } }, [key, dirty, data, baseRevision]);
  const update = (patch: Partial<api.Data>) => { setData(old => ({ ...old, ...patch })); setDirty(true); setNotice(''); };
  const save = useMutation({ mutationFn: () => {
    const signature = JSON.stringify({ id: record?.id, baseRevision, data });
    if (pending.current?.signature !== signature) pending.current = { signature, id: crypto.randomUUID() };
    return record ? api.edit(record.id, { request_id: pending.current.id, expected_revision: baseRevision, data }) : api.create({ request_id: pending.current.id, data });
  }, retry: false, onSuccess: item => { try { sessionStorage.removeItem(key); } catch { /* Saved on the server. */ } setDirty(false); setNotice('已保存。'); onSaved(item); void cache.invalidateQueries({ queryKey: ['application-versions'] }); } });
  const restore = useMutation({ mutationFn: (revision: number) => api.version(record!.id, revision), onSuccess: old => { update(old.data); setNotice(`已载入第 ${old.revision} 版，保存后生效。`); } });
  const items = data.checklist || [], contacts = data.contacts || [];
  const setItem = (id: string, patch: Partial<api.Item>) => update({ checklist: items.map(item => item.id === id ? { ...item, ...patch } : item) });
  const setContact = (id: string, patch: Partial<api.Contact>) => update({ contacts: contacts.map(item => item.id === id ? { ...item, ...patch } : item) });
  const setOffer = (patch: Partial<api.Offer>) => update({ offer: { ...api.offerBlank(), ...data.offer, ...patch } });
  if (!record) return (
    <form className="application-editor application-create" autoComplete="off" onSubmit={e => { e.preventDefault(); save.mutate(); }}>
      <PageHead title="添加申请" />
      <fieldset data-entry-mode={entryMode} disabled={save.isPending}>
        <div className="entry-modes" role="group" aria-label="填写方式">
          <button type="button" aria-pressed={entryMode === 'notice'} onClick={() => setEntryMode('notice')}>从通知或邮件填写</button>
          <button type="button" aria-pressed={entryMode === 'manual'} onClick={() => setEntryMode('manual')}>手动填写</button>
        </div>
        <div className="application-create-source" hidden={entryMode !== 'notice'}>
          <NoticeImport inline data={data} apply={patch => { update(patch); setEntryMode('manual'); setNotice('已填入所选字段，请核对后保存。'); }} />
        </div>
        {notice && <p role="status" className="application-notice">{notice}</p>}
        <div className="application-create-fields"><div className="application-fields">
          <label>学校（必填）<input required name="school" maxLength={160} value={data.school} onChange={e => update({school:e.target.value})}/></label>
          <label>项目或方向<input name="program" maxLength={160} value={data.program || ''} onChange={e => update({program:e.target.value})}/></label>
          <TimeInput label="申请截止时间" value={data.deadline} onChange={deadline => update({deadline})}/>
          <TimeInput label="面试时间" value={data.interview_at} onChange={interview_at => update({interview_at})}/>
        </div>
        <details className="create-extra"><summary>院系与申请轮次{(data.department || data.cycle) && ` · ${[data.department,data.cycle].filter(Boolean).join(' · ')}`}</summary>
          <div className="application-fields">
            <label>院系<input name="department" maxLength={160} value={data.department || ''} onChange={e => update({department:e.target.value})}/></label>
            <label>申请轮次<select name="cycle" value={data.cycle || ''} onChange={e => update({cycle:e.target.value})}>
              {['', '夏令营', '预推免', '九月推免', '其他'].map(c => <option key={c} value={c}>{c || '暂未确定'}</option>)}
            </select></label>
          </div></details></div>
        
      </fieldset>
      {save.isError && <p role="alert" className="application-error">{api.message(save.error)}</p>}
      <div className="application-editor-footer"><button className="button button--primary" disabled={save.isPending}>{save.isPending ? '正在保存…' : '保存申请'}</button><Link to="/applications">返回列表</Link></div>
    </form>
  );
  return <form ref={formRef} autoComplete="off" className="application-editor" onSubmit={event => { event.preventDefault(); save.mutate(); }}><div className="application-editor-bar"><div className="segmented" role="group" aria-label="编辑内容">{([['basic', '基本信息', ''], ['materials', '材料清单', items.length ? `${items.filter(i => i.done).length}/${items.length}` : ''], ['contacts', '联系记录', contacts.length ? String(contacts.length) : ''], ['offer', 'Offer', data.offer ? '已记录' : '']] as [Section, string, string][]).map(([key, label, count]) => <button key={key} type="button" aria-pressed={section === key} onClick={() => setSection(key)}>{label}{count && <small>{count}</small>}</button>)}</div></div>
    {notice && <p className="application-notice" role="status">{notice}</p>}{baseRevision !== record?.revision && !!record && <p className="application-error">服务器版本已更新，当前草稿仍保留。请先备份，再重新读取最新记录。</p>}{save.isError && <p className="application-error" role="alert">{api.message(save.error)}</p>}
    <fieldset className="application-editor-section" data-section="basic" hidden={section !== 'basic'} disabled={save.isPending || restore.isPending}><legend>项目与进度</legend><NoticeImport data={data} apply={update}/><div className="application-fields"><label>学校<input name="school" value={data.school} maxLength={160} required autoComplete="off" onChange={e => update({ school: e.target.value })} placeholder="例如：某大学…" /></label><label>院系<input name="department" value={data.department || ''} maxLength={160} autoComplete="off" onChange={e => update({ department: e.target.value })} /></label><label>项目或方向<input name="program" value={data.program || ''} maxLength={160} autoComplete="off" onChange={e => update({ program: e.target.value })} /></label><label>申请轮次<select name="cycle" value={data.cycle || ''} onChange={e => update({ cycle: e.target.value })}>{['', '夏令营', '预推免', '九月推免', '其他'].map(n => <option key={n} value={n}>{n || '暂未确定'}</option>)}</select></label><label>当前进度<select name="stage" value={data.stage || 'planning'} onChange={e => update({ stage: e.target.value as api.Data['stage'] })}>{Object.entries(api.stages).map(([v, label]) => <option key={v} value={v}>{label}</option>)}</select></label></div></fieldset>
    <fieldset className="application-editor-section" data-section="basic" hidden={section !== 'basic'} disabled={save.isPending || restore.isPending}><legend>时间与来源</legend><div className="application-fields"><TimeInput label="申请截止时间" value={data.deadline} onChange={deadline => update({ deadline })} /><TimeInput label="面试时间" value={data.interview_at} onChange={interview_at => update({ interview_at })} /><TimeInput label="下次联系跟进" value={data.follow_up_at} onChange={follow_up_at => update({ follow_up_at })} /></div><label>官方通知或项目页面<input type="url" name="source" value={data.source_url || ''} maxLength={2083} autoComplete="off" placeholder="https://…" onChange={e => update({ source_url: e.target.value || null })} /></label>{data.source_url && safeExternalUrl(data.source_url) && <a href={safeExternalUrl(data.source_url)} target="_blank" rel="noopener noreferrer">核对来源页面</a>}<label>准备备注<textarea name="notes" value={data.notes || ''} rows={4} maxLength={6000} onChange={e => update({ notes: e.target.value })} /></label></fieldset>
    <fieldset data-section="materials" hidden={section !== 'materials'} disabled={save.isPending || restore.isPending}><legend className="sr-only">材料清单</legend>{items.map(item => <div className="application-checklist-row" key={item.id}><div className="application-item-title"><input type="checkbox" aria-label={`${item.title}已准备`} checked={!!item.done} onChange={e => setItem(item.id, { done: e.target.checked })} /><label className="application-item-label" htmlFor={`material-title-${item.id}`}>材料名称<input name={`item-${item.id}`} aria-label="材料名称" id={`material-title-${item.id}`} value={item.title} maxLength={160} required onChange={e => setItem(item.id, { title: e.target.value })} /></label></div><label>关联材料<select name={`material-${item.id}`} value={item.material_id || ''} onChange={e => setItem(item.id, { material_id: e.target.value || null, material_revision: null })}><option value="">暂不关联</option>{item.material_id && !documents.data?.some(d => d.id === item.material_id) && <option value={item.material_id}>{record?.material_refs.find(r => r.item_id === item.id)?.title || '已保存的材料'}（如已删除请解除）</option>}{documents.data?.map(d => <option key={d.id} value={d.id}>{d.title} · 最新v{d.revision}</option>)}</select>{item.material_id && item.material_revision && documents.data?.some(d => d.id === item.material_id && d.revision > item.material_revision!) && <button className="text-link" type="button" onClick={() => setItem(item.id, { material_revision: null })}>保存时改用最新版本</button>}</label><button className="text-link" type="button" onClick={() => update({ checklist: items.filter(i => i.id !== item.id) })}>移除</button></div>)}<button type="button" className="button button--secondary" disabled={items.length >= 40} onClick={() => update({ checklist: [...items, { id: crypto.randomUUID(), title: '新材料', done: false, material_id: null, material_revision: null }] })}>添加材料项</button><Link className="application-inline-link" to="/materials">前往材料工作台</Link>{documents.isError && <p className="application-error">材料列表读取失败，当前编辑保留。<button type="button" className="text-link" onClick={() => documents.refetch()}>重新读取</button></p>}</fieldset>
    <fieldset data-section="contacts" hidden={section !== 'contacts'} disabled={save.isPending || restore.isPending}><legend className="sr-only">联系记录</legend>{contacts.map(contact => <div key={contact.id} className="application-contact"><div className="application-fields"><label>联系对象<input name={`contact-person-${contact.id}`} aria-label="联系对象" value={contact.person || ''} maxLength={160} onChange={e => setContact(contact.id, { person: e.target.value })} /></label><label>记录类型<select name={`contact-kind-${contact.id}`} value={contact.kind || 'note'} onChange={e => setContact(contact.id, { kind: e.target.value as api.Contact['kind'] })}>{Object.entries(api.contactKinds).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label><TimeInput label="记录时间" value={contact.happened_at} onChange={happened_at => setContact(contact.id, { happened_at })} /></div><label>联系内容<textarea name={`contact-note-${contact.id}`} aria-label="联系内容" value={contact.note} maxLength={3000} rows={3} required onChange={e => setContact(contact.id, { note: e.target.value })} /></label><button className="text-link" type="button" onClick={() => update({ contacts: contacts.filter(c => c.id !== contact.id) })}>移除此条</button></div>)}<button type="button" className="button button--secondary" disabled={contacts.length >= 80} onClick={() => update({ contacts: [...contacts, { id: crypto.randomUUID(), person: '', kind: 'note', note: '', happened_at: null }] })}>添加联系记录</button></fieldset>
    <fieldset data-section="offer" hidden={section !== 'offer'} disabled={save.isPending || restore.isPending}><legend className="sr-only">Offer记录</legend><label className="application-check"><input type="checkbox" checked={!!data.offer} onChange={e => update({ offer: e.target.checked ? api.offerBlank() : null })} />记录这份项目的Offer</label>{data.offer && <><div className="application-fields"><label>培养类型<input name="offer-degree" value={data.offer.degree || ''} maxLength={160} onChange={e => setOffer({ degree: e.target.value })} /></label><label>导师<input name="offer-mentor" value={data.offer.mentor || ''} maxLength={160} onChange={e => setOffer({ mentor: e.target.value })} /></label><label>地区<input name="offer-location" value={data.offer.location || ''} maxLength={160} onChange={e => setOffer({ location: e.target.value })} /></label><TimeInput label="Offer确认期限" value={data.offer.confirm_by} onChange={confirm_by => setOffer({ confirm_by })} /><label>个人决定记录<select name="offer-decision" value={data.offer.decision || 'pending'} onChange={e => setOffer({ decision: e.target.value as api.Offer['decision'] })}>{Object.entries(api.decisions).map(([v, t]) => <option key={v} value={v}>{t}</option>)}</select></label></div><label>资助与费用说明<textarea name="offer-funding" value={data.offer.funding || ''} maxLength={1000} rows={2} onChange={e => setOffer({ funding: e.target.value })} /></label><label>接收条件<textarea name="offer-conditions" value={data.offer.conditions || ''} maxLength={3000} rows={3} onChange={e => setOffer({ conditions: e.target.value })} /></label><label>个人取舍与备注<textarea name="offer-notes" value={data.offer.notes || ''} maxLength={3000} rows={3} onChange={e => setOffer({ notes: e.target.value })} /></label></>}</fieldset>
    <div className="application-editor-footer"><div className="application-inline"><button className="button button--primary" type="submit" disabled={save.isPending || restore.isPending}>{save.isPending ? '正在保存…' : '保存项目'}</button></div>{record && <label className="application-check"><input type="checkbox" checked={!!data.archived} disabled={save.isPending || restore.isPending} onChange={e => update({ archived: e.target.checked })} />归档这份申请</label>}</div>
    {record && <details className="application-versions"><summary>查看保存历史</summary>{history.isPending ? <p role="status">正在读取历史…</p> : history.isError ? <p role="alert">{api.message(history.error)}</p> : <><ul>{history.data.map(v => <li key={v.revision}><span>v{v.revision} · {api.date(v.updated_at)} · {api.stages[v.stage]}</span><div className="application-inline"><Link to={`?project=${record.id}&view=check&revision=${v.revision}`}>检查这版</Link><button type="button" className="text-link" disabled={restore.isPending || save.isPending} onClick={() => restore.mutate(v.revision)}>载入这版核对</button></div></li>)}</ul>{history.data.length === 50 && <button type="button" className="text-link" onClick={() => setBefore(history.data![history.data!.length-1].revision)}>更早的50版</button>}{before && <button type="button" className="text-link" onClick={() => setBefore(undefined)}>回到最新历史</button>}</>}{restore.isError && <p className="application-error" role="alert">{api.message(restore.error)}</p>}</details>}
  </form>;
}

export default function ApplicationsPage() {
  const cache = useQueryClient();
  const [params, setParams] = useSearchParams();
  const selected = params.get('project') || '', compareMode = params.get('view') === 'compare';
  const ids = (params.get('offers') || '').split(',').filter(id => /^[a-f\d-]{36}$/i.test(id)).slice(0, 6);
  const [notice, setNotice] = useState('');
  const selectedRef = useRef(selected); selectedRef.current = selected;
  const mainRef = useRef<HTMLElement>(null);
  useEffect(() => { if (selected || compareMode) requestAnimationFrame(() => { mainRef.current?.focus({ preventScroll: true }); mainRef.current?.scrollIntoView({ block: 'start' }); }); }, [selected, compareMode]);
  const [scope, setScope] = useState('active'), [query, setQuery] = useState(''), [offset, setOffset] = useState(0);
  const order = params.get('order') || 'recent';
  const list = useQuery({ queryKey: ['applications', scope, query, offset, order], queryFn: () => api.projects(scope, query, offset, order) });
  const current = useQuery({ queryKey: ['application', selected], queryFn: () => api.project(selected), enabled: !!selected && selected !== 'new', retry: false });
  const choose = (id: string) => { setNotice(''); const next = new URLSearchParams(params); next.set('project', id); next.delete('view'); setParams(next); };
  const toggle = (id: string) => { const next = new URLSearchParams(params); next.set('offers', (ids.includes(id) ? ids.filter(x => x !== id) : [...ids, id].slice(0, 6)).join(',')); setParams(next); };
  const saved = (item: api.Project, source: string) => { cache.setQueryData(['application', item.id], item); if (selectedRef.current === source) choose(item.id); setNotice('已保存'); void cache.invalidateQueries({ queryKey: ['applications'] }); void cache.invalidateQueries({ queryKey: ['application-reminders'] }); void cache.invalidateQueries({ queryKey: ['application-compare'] }); };
  const now = Date.now();
  const page = list.data;
  // Keep selection available when other offers may be on another page or hidden by a filter.
  const showOfferSelection = ids.length > 0 || !!page && (page.total > page.items.length ||
    page.items.filter(item => item.data.offer).length >= 2 || !!query || scope === 'archived');
  const listOnly = !selected && !compareMode && params.get('view') !== 'tasks';
  if (selected === 'new') return <FormFeedback><div className="applications-page create-page"><Editor record={null} onSaved={item => saved(item, 'new')}/></div></FormFeedback>;
  return <FormFeedback><div className={`applications-page${listOnly ? '' : ' is-detail'}`}>
    {listOnly ? <PageHead title="我的申请" actions={<>
      <Link className="button button--secondary" to="?view=tasks">全部待办</Link><button type="button" className="button button--primary" onClick={() => choose('new')}><Plus size={16} aria-hidden="true"/>添加申请</button>
    </>} /> : <Link className="back-link" to={`/applications${ids.length ? `?offers=${ids.join(',')}` : ''}`}>← 我的申请</Link>}
    {notice && <p role="status" className="application-notice">{notice}</p>}
    {listOnly && <div className="application-overview layout-grid">
      <section className="application-library" aria-label="申请列表">
        <div className="project-collection-head"><h2>申请项目{list.data && <small>{list.data.total}</small>}</h2><label className="application-project-search"><span className="sr-only">查找项目</span><Search size={17} aria-hidden="true" /><input name="query" type="search" value={query} maxLength={160} autoComplete="off" placeholder="学校、院系或项目…" onChange={e => { setQuery(e.target.value); setOffset(0); }} /></label></div>
        <details className="project-collection-filters"><summary><ListFilter size={15} aria-hidden="true" />筛选与排序<span>{scope === 'active' ? '未归档' : scope === 'archived' ? '已归档' : '全部记录'} · {order === 'priority' ? '优先级在前' : order === 'manual' ? '自定顺序' : '最近添加'}</span></summary><div><label>项目排序<select value={order} onChange={e => { const next = new URLSearchParams(params); next.set("order", e.target.value); setParams(next); setOffset(0); }}><option value="recent">最近添加</option><option value="priority">优先级在前</option><option value="manual">自定顺序</option></select></label><label>范围<select name="scope" value={scope} onChange={e => { setScope(e.target.value); setOffset(0); }}><option value="active">未归档</option><option value="archived">已归档</option><option value="all">全部记录</option></select></label></div></details>
        {ids.length >= 2 && <Link className="button button--secondary" to={`?view=compare&offers=${ids.join(',')}`}>对比已选 Offer（{ids.length}）</Link>}
    {list.isPending ? <ApplicationSkeleton label="正在读取申请…" /> : list.isError ? <div role="alert"><p>{api.message(list.error)}</p><button className="text-link" type="button" onClick={() => list.refetch()}>重新读取</button></div> : <><ul>{list.data.items.map(item => { const node = nearestMilestone(item.data, now); return <li key={item.id}><Link to={`?project=${item.id}&view=overview&offers=${ids.join(',')}`} aria-current={selected === item.id && !compareMode ? 'page' : undefined}><div className="project-name"><strong>{item.data.school}</strong><span>{[item.data.department, item.data.program].filter(Boolean).join(" · ")}</span></div>
      <span className="application-stage"><StageIcon stage={item.data.stage} />{api.stages[item.data.stage || 'planning']}</span><span className={node && ['申请截止', 'Offer 确认'].includes(node.title) ? 'application-deadline' : undefined}>{node ? `${api.date(node.at)} · ${node.title}` : '时间待定'}{item.data.deadline && ['planning', 'preparing'].includes(item.data.stage || 'planning') && Date.parse(item.data.deadline) < now && <small className="application-overdue">已逾期 · {api.date(item.data.deadline)}</small>}</span>{!!item.data.checklist?.length && <small className="project-material-count">材料 {item.data.checklist.filter(entry => entry.done).length}/{item.data.checklist.length}</small>}</Link>{item.data.interview_at && !item.data.archived && <Link className="practice-entry" to={'/interview?application='+item.id}>练这场面试</Link>}{item.data.offer && showOfferSelection && <label className="application-check"><input type="checkbox" aria-label={`选择${item.data.school}进行对比`} checked={ids.includes(item.id)} disabled={!ids.includes(item.id) && ids.length >= 6} onChange={() => toggle(item.id)} />加入对比</label>}</li>; })}</ul>{!list.data.total && <EmptyState title={query || scope !== 'active' ? '没有匹配的申请。' : '还没有申请。'} description="添加申请" action={<button className="button button--primary" onClick={() => choose('new')}>添加申请</button>} />}{(list.data.total > 30 || offset > 0) && <div className="application-pagination"><button className="text-link" type="button" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - 30))}>上一页</button><span>{list.data.total} 份 · 第 {Math.floor(offset / 30) + 1} 页</span><button className="text-link" type="button" disabled={offset + 30 >= list.data.total} onClick={() => setOffset(offset + 30)}>下一页</button></div>}</>}
    </section><ReminderList /></div>}{!listOnly && <section className="application-main" ref={mainRef} tabIndex={-1} aria-label="申请详情">{compareMode ? <CompareView ids={ids} /> : !selected && params.get("view") === "tasks" ? <TasksPanel key="all-tasks" /> : current.isPending ? <ApplicationSkeleton label="正在读取项目…" /> : current.isError ? <div role="alert"><p>{api.message(current.error)}</p><button className="text-link" type="button" onClick={() => current.refetch()}>重新读取</button></div> : current.data && <><PageHead title={current.data.data.school} description={[current.data.data.department, current.data.data.program].filter(Boolean).join(' · ')} actions={<>{current.data.data.interview_at && !current.data.data.archived && <Link className="button button--secondary" to={'/interview?application='+current.data.id}>练这场面试</Link>}<span className="application-stage"><StageIcon stage={current.data.data.stage} />{api.stages[current.data.data.stage || 'planning']}</span></>} /><nav className="application-project-tabs" aria-label="项目功能"><Link to={`?project=${current.data.id}&view=overview`} aria-current={params.get("view") === "overview" ? "page" : undefined}>项目概览</Link><Link to={`?project=${current.data.id}`} aria-current={!params.get("view") ? "page" : undefined}>编辑项目</Link><Link to={`?project=${current.data.id}&view=check&revision=${current.data.revision}`} aria-current={params.get("view") === "check" ? "page" : undefined}>提交前检查</Link><Link to={`?project=${current.data.id}&view=organize`} aria-current={params.get("view") === "organize" ? "page" : undefined}>排序与理由</Link><Link to={`?project=${current.data.id}&view=tasks`} aria-current={params.get("view") === "tasks" ? "page" : undefined}>项目待办</Link><Link to={`?project=${current.data.id}&view=progress`} aria-current={params.get("view") === "progress" ? "page" : undefined}>联系依据与结果</Link></nav>{params.get("view") === "overview" ? <ProjectOverview project={current.data} /> : params.get("view") === "organize" ? <PreferencePanel key={current.data.id} record={current.data} /> : params.get("view") === "tasks" ? <TasksPanel key={current.data.id} projectId={current.data.id} /> : params.get("view") === "progress" ? <EventsPanel key={current.data.id} record={current.data} /> : params.get("view") === "check" ? <ReadinessPanel key={`${current.data.id}:${params.get("revision")}`} record={current.data} /> : <><Editor key={`${current.data.id}:${current.data.revision}`} record={current.data} onSaved={item => saved(item, current.data!.id)} /></>}</>}</section>}{listOnly && <PersonalExport/>}</div></FormFeedback>;
}
