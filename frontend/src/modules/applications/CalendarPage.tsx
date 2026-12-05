import { FormFeedback } from '../accounts/FormFeedback';
import CalendarSubscription from "./CalendarSubscription";
import { useRef, useState } from 'react';
import { Link } from 'react-router';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ChevronLeft, ChevronRight, Plus } from 'lucide-react';
import { Dialog } from '../../shared/Dialog';
import { ApiError } from '../../shared/http';
import * as api from './api';
import { PageHead } from '../../shared/PageHead';
import { Card } from '../../shared/Card';
import { Skeleton } from '../../shared/Skeleton';
import './calendar.css';

const dayKey = (year: number, month: number, day: number) => `${year}-${String(month).padStart(2,'0')}-${String(day).padStart(2,'0')}`;
const today = () => api.localDate(new Date().toISOString()).slice(0,10);
const colors = { sage: '草绿', amber: '琥珀', blue: '湖蓝', rose: '玫红' };
const emptyMark = (day: string): api.MarkWrite => ({ day, title: '', note: '', color: 'sage', done: false });
// Deadlines (application, offer confirmation) are drawn in fawn; everything else stays neutral.
const deadline = (kind: string) => kind === 'application' || kind === 'offer' || undefined;

export default function CalendarPage() {
  const initial = today(), cache = useQueryClient();
  const [month, setMonth] = useState(initial.slice(0,7)), [selected, setSelected] = useState(initial);
  const [edit, setEdit] = useState<api.CalendarMark | null>(null), [form, setForm] = useState<api.MarkWrite | null>(null);
  const [dayOpen, setDayOpen] = useState(false);
  const pending = useRef<{ signature: string; id: string } | null>(null);
  const [year, monthNumber] = month.split('-').map(Number);
  const data = useQuery({ queryKey: ['application-calendar', month], queryFn: () => api.calendarMonth(year, monthNumber), refetchInterval: 60000 });
  const refresh = () => cache.invalidateQueries({ queryKey: ['application-calendar'] });
  const save = useMutation({ mutationFn: () => {
    if (!form) throw new Error('missing form');
    if (edit) return api.editMark(edit.id, { ...form, expected_revision: edit.revision });
    const signature = JSON.stringify(form);
    if (pending.current?.signature !== signature) pending.current = { signature, id: crypto.randomUUID() };
    return api.createMark({ ...form, request_id: pending.current.id });
  }, onSuccess: mark => { pending.current = null; setSelected(mark.day); setMonth(mark.day.slice(0,7)); setForm(dayOpen ? emptyMark(mark.day) : null); setEdit(null); void refresh(); } });
  const remove = useMutation({ mutationFn: (mark: api.CalendarMark) => api.deleteMark(mark.id, mark.revision), onSuccess: refresh });
  const failure = (error: unknown) => error instanceof ApiError && error.status === 409 ? '标记已在其他页面更新，请关闭编辑并刷新后重试。' : api.message(error);
  function move(delta: number) {
    const date = new Date(year, monthNumber - 1 + delta, 1);
    if (date.getFullYear()<2000 || date.getFullYear()>2100) return;
    const next = dayKey(date.getFullYear(), date.getMonth()+1, 1);
    setMonth(next.slice(0,7)); setSelected(next);
  }
  function open(mark?: api.CalendarMark) { save.reset(); pending.current = null; setEdit(mark || null); setForm(mark ? { day: mark.day, title: mark.title, note: mark.note, color: mark.color, done: mark.done } : emptyMark(selected)); }
  const days = new Date(year,monthNumber,0).getDate(), leading = (new Date(year,monthNumber-1,1).getDay()+6)%7, trailing = (7-(leading+days)%7)%7;
  const events = data.data?.events || [], marks = data.data?.marks || [], tasks = data.data?.tasks || [];
  const selectedEvents = events.filter(e => e.day === selected), selectedMarks = marks.filter(m => m.day === selected), selectedTasks = tasks.filter(t => t.data.due_day === selected);
  const chooseDay = (key: string) => {
    setSelected(key);
    setDayOpen(true); save.reset(); remove.reset(); pending.current = null; setEdit(null); setForm(emptyMark(key));
  };
  const agendaItems = <ul className="calendar-agenda-list">{selectedEvents.map(e=><li key={e.id}><span className="calendar-event-label" data-deadline={deadline(e.kind)}>{api.reminderKinds[e.kind as keyof typeof api.reminderKinds]}</span><div><Link to={`/applications?project=${e.project_id}`}>{e.title}</Link><p>{api.date(e.at)} · {api.stages[e.stage as keyof typeof api.stages]}</p></div><Link to={`/applications?project=${e.project_id}`} className="text-link">查看申请</Link></li>)}{selectedMarks.map(m=><li className={`calendar-mark--${m.color}`} key={m.id}><span className="calendar-event-label">{m.done?'已完成':'手动标记'}</span><div><strong className={m.done?'calendar-done':''}>{m.title}</strong>{m.note&&<p className="calendar-note">{m.note}</p>}</div><div className="calendar-row-actions"><button className="text-link" onClick={()=>open(m)}>编辑标记</button><button className="text-link" disabled={remove.isPending} onClick={()=>{if(window.confirm(`删除标记“${m.title}”？`))remove.mutate(m);}}>删除标记</button></div></li>)}{selectedTasks.map(task => <li key={task.id}><span className="calendar-event-label">{api.taskStates[task.data.state || "open"]}</span><div><Link className={task.data.state === "done" ? "calendar-done" : ""} to={`/applications?view=tasks&task=${task.id}`}>{task.data.title}</Link><p>{api.priorities[task.data.priority || "normal"]} · {task.data.note}</p></div></li>)}</ul>;
  const markForm = form && <form className="calendar-form" onSubmit={e=>{e.preventDefault();save.mutate();}}><fieldset disabled={save.isPending}><label>日期<input type="date" min="2000-01-01" max="2100-12-31" required value={form.day} onChange={e=>setForm({...form,day:e.target.value})}/></label><label>标记标题<input required maxLength={160} value={form.title} onChange={e=>setForm({...form,title:e.target.value})}/></label><label>备注<textarea rows={3} maxLength={3000} value={form.note||''} onChange={e=>setForm({...form,note:e.target.value})}/></label><label>标记颜色<select aria-label="标记颜色" value={form.color} onChange={e=>setForm({...form,color:e.target.value as api.MarkWrite['color']})}>{Object.entries(colors).map(([value,label])=><option key={value} value={value}>{label}</option>)}</select></label><label className="calendar-check"><input type="checkbox" checked={form.done} onChange={e=>setForm({...form,done:e.target.checked})}/>已完成</label><div className="calendar-row-actions"><button className="button button--primary" disabled={!form.title.trim()}>{save.isPending?'正在保存…':edit?'保存修改':'保存标记'}</button>{edit&&<button type="button" className="button button--secondary" onClick={()=>open()}>取消编辑</button>}</div></fieldset>{save.isError&&<p role="alert">{failure(save.error)}</p>}</form>;
  return <FormFeedback><div className="calendar-page"><PageHead title="申请日历" description="查看申请节点、待办和个人标记。" actions={<Link className="button button--secondary" to="/applications">管理申请项目</Link>} />
    <div className="calendar-layout layout-grid">
    <Card className="calendar-month"><div className="calendar-toolbar"><div className="calendar-month-controls"><button className="icon-button" aria-label="上个月" onClick={()=>move(-1)}><ChevronLeft size={20} aria-hidden="true"/></button><h2>{year}年{monthNumber}月</h2><button className="icon-button" aria-label="下个月" onClick={()=>move(1)}><ChevronRight size={20} aria-hidden="true"/></button></div><div className="calendar-month-actions"><label><span>选择月份</span><input type="month" min="2000-01" max="2100-12" value={month} onChange={e=>{if(/^\d{4}-\d{2}$/.test(e.target.value)){setMonth(e.target.value);setSelected(e.target.value+'-01');}}}/></label><button className="button button--secondary" onClick={()=>{setMonth(today().slice(0,7));setSelected(today());}}>今天</button><button className="text-link" onClick={()=>data.refetch()}>刷新日历</button></div></div>
      {data.isError && <p role="alert">{failure(data.error)}<button className="text-link" onClick={()=>data.refetch()}>重试</button></p>}
      {data.isPending && <div role="status"><span className="sr-only">正在读取日历…</span><Skeleton height="var(--space-6)" /></div>}
      <div className="calendar-grid" aria-label={`${year}年${monthNumber}月申请日历`}>
        {['一','二','三','四','五','六','日'].map(d=><div className="calendar-weekday" key={d}>周{d}</div>)}
        {Array.from({length:leading},(_,i)=><div className="calendar-padding" key={`blank-${i}`} aria-hidden="true"/>)}
        {Array.from({length:days},(_,i)=>{const key=dayKey(year,monthNumber,i+1), dayEvents=events.filter(e=>e.day===key), dayMarks=marks.filter(m=>m.day===key), dayTasks=tasks.filter(t=>t.data.due_day===key),count=dayEvents.length+dayMarks.length+dayTasks.length,shown=Math.min(dayEvents.length,2)+Math.min(dayMarks.length,2)+Math.min(dayTasks.length,2);return <button key={key} type="button" className={`calendar-day${key===selected?' is-selected':''}${key===initial?' is-today':''}`} aria-label={`${key}，${dayEvents.length}个申请节点，${dayMarks.length}个手动标记，${dayTasks.length}个待办`} aria-pressed={key===selected} onClick={()=>chooseDay(key)}><span className="calendar-date"><span>{i+1}</span>{key===initial&&<small>今天</small>}</span><span className="calendar-chips">{dayEvents.slice(0,2).map(e=><span className="calendar-chip calendar-chip--event" data-deadline={deadline(e.kind)} key={e.id}>{api.reminderKinds[e.kind as keyof typeof api.reminderKinds]} · {e.title}</span>)}{dayMarks.slice(0,2).map(m=><span className={`calendar-chip calendar-chip--${m.color}${m.done?' is-done':''}`} key={m.id}>{m.done && <span>已完成 · </span>}{m.title}</span>)}{dayTasks.slice(0,2).map(task => <span className={`calendar-chip calendar-chip--event${task.data.state === 'done' ? ' is-done' : ''}`} key={task.id}>{api.taskStates[task.data.state || 'open']} · {task.data.title}</span>)}</span>{count>0&&<span className={`calendar-count${count===shown?' is-covered':''}`}>{count} 项</span>}</button>;})}
        {Array.from({length:trailing},(_,i)=><div className="calendar-padding" key={`tail-${i}`} aria-hidden="true"/>)}
      </div>
    </Card>
    <aside className="calendar-sidebar"><Card className="page-section calendar-agenda" id="calendar-day-detail" aria-labelledby="selected-day"><div className="page-section-head"><h2 id="selected-day">{selected}</h2><button className="button button--primary" disabled={!data.data || data.isError} onClick={()=>open()}><Plus size={16} aria-hidden="true"/>在此日期添加标记</button></div>
      {!data.isPending&&!data.isError&&!selectedEvents.length&&!selectedMarks.length&&!selectedTasks.length&&<p className="calendar-muted">这一天还没有安排。</p>}
      {!dayOpen&&agendaItems}{remove.isError&&<p role="alert">{failure(remove.error)}</p>}
    </Card>
    <CalendarSubscription/></aside></div>
    {dayOpen&&<Dialog open className="calendar-day-dialog" title={`${selected} · 详细日程`} onClose={()=>{setDayOpen(false);setForm(null);setEdit(null);}}><h3>当天日程</h3>{data.isPending?<p role="status">正在读取日程…</p>:data.isError?<p role="alert">{failure(data.error)}</p>:!selectedEvents.length&&!selectedMarks.length&&!selectedTasks.length?<p className="calendar-muted">这一天还没有安排。</p>:agendaItems}{remove.isError&&<p role="alert">{failure(remove.error)}</p>}<h3>{edit?'编辑标记':'添加当天标记'}</h3>{!data.isError&&data.data&&markForm}</Dialog>}
    {form&&!dayOpen&&<Dialog open title={edit?'编辑日历标记':'添加日历标记'} onClose={()=>setForm(null)}>{markForm}</Dialog>}
  </div></FormFeedback>;
}
