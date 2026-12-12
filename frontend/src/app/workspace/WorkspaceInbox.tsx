import { useId, useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Bell, CalendarClock, Check, ClipboardCheck, Inbox, Undo2 } from "lucide-react";
import { Link } from "react-router";
import * as api from "../../modules/applications/api";
import { Skeleton } from "../../shared/Skeleton";
import { countdown } from "../journey";
import { dueTime, inboxMessages, type InboxMessage } from "./inbox";

const filters = ["全部", "截止", "待办", "提醒"] as const;
const groupIcons = { 截止: CalendarClock, 待办: ClipboardCheck, 提醒: Bell };
const batch = 6;

async function readPages<T>(signal: AbortSignal, read: (offset: number) => Promise<{ items: T[]; total: number }>) {
  const rows: T[] = [];
  for (;;) {
    signal.throwIfAborted();
    const page = await read(rows.length);
    rows.push(...page.items);
    if (!page.items.length || rows.length >= page.total) return rows;
  }
}

async function toggleMessage(row: InboxMessage) {
  const { action, done } = row;
  if (action.kind === "reminder") return api.dismiss(action.reminder.id, done);
  if (action.kind === "task") {
    await api.saveTask({ ...action.task.data, state: done ? "open" : "done" }, crypto.randomUUID(), action.task);
    return;
  }
  const { project, item } = action;
  await api.edit(project.id, {
    expected_revision: project.revision,
    request_id: crypto.randomUUID(),
    data: {
      ...project.data,
      checklist: project.data.checklist!.map(other => other.id === item.id ? { ...other, done: !done } : other),
    },
  });
}

const monthFormat = new Intl.DateTimeFormat("zh-CN", { month: "long", timeZone: "Asia/Shanghai" });
const dayFormat = new Intl.DateTimeFormat("en", { day: "2-digit", timeZone: "Asia/Shanghai" });
const clockFormat = new Intl.DateTimeFormat("zh-CN", { hour: "2-digit", minute: "2-digit", hour12: false, timeZone: "Asia/Shanghai" });

function MessageRow({ row, firstDue, disabled, onToggle }: {
  row: InboxMessage; firstDue: boolean; disabled: boolean; onToggle: () => void;
}) {
  const Icon = groupIcons[row.group];
  const metaId = useId();
  const label = row.action.kind === "reminder" ? api.reminderKinds[row.action.reminder.kind] : "";
  const time = row.when ? dueTime(row.when) : undefined;
  const dated = time !== undefined && Number.isFinite(time);
  const relative = dated ? countdown(new Date(time).toISOString()) : null;
  return <li className="workspace-message" data-completed={row.done || undefined} data-first-due={firstDue || undefined}>
    {dated && row.when ? <time className="workspace-message-date" dateTime={row.when} aria-label={api.date(new Date(time).toISOString())}>
      <span>{monthFormat.format(time)}</span><b>{dayFormat.format(time)}</b>
    </time> : <span className="workspace-message-icon"><Icon size={20} aria-hidden="true" /></span>}
    <div className="workspace-message-copy">
      <Link to={row.href} aria-describedby={metaId}>{row.title}</Link>
      <div id={metaId} className="workspace-message-meta">
        <span>{label || row.source}</span>
        {dated && row.when?.length !== 10 && <span>{clockFormat.format(time)}</span>}
        {row.done ? <span>已完成</span> : relative && <strong className={time! < Date.now() ? "workspace-overdue" : undefined}>{relative}</strong>}
      </div>
    </div>
    <button className="workspace-message-action" type="button" disabled={disabled} aria-describedby={metaId}
      aria-label={`${row.done ? "恢复" : "完成"}${row.title}${label}`} onClick={onToggle}>
      {row.done ? <Undo2 size={14} aria-hidden="true" /> : <Check size={14} aria-hidden="true" />}
      {row.done ? "恢复" : "完成"}
    </button>
  </li>;
}

export default function WorkspaceInbox() {
  const cache = useQueryClient();
  const [filter, setFilter] = useState<(typeof filters)[number]>("全部");
  const [visible, setVisible] = useState(batch);
  const [notice, setNotice] = useState("");
  const shared = { retry: false, refetchInterval: 60_000 } as const;
  const projects = useQuery({
    queryKey: ["applications", "workspace"], ...shared,
    queryFn: ({ signal }) => readPages(signal, offset => api.projects("active", "", offset)),
  });
  const reminders = useQuery({
    queryKey: ["application-reminders", 365, true], ...shared,
    queryFn: () => api.reminders(365, true),
  });
  const tasks = useQuery({
    queryKey: ["application-progress", "workspace-tasks"], ...shared,
    queryFn: ({ signal }) => readPages(signal, offset => api.progressTasks(undefined, "all", offset)),
  });
  const rows = useMemo(() => inboxMessages(projects.data || [], reminders.data?.items || [], tasks.data || []),
    [projects.data, reminders.data, tasks.data]);
  const filtered = filter === "全部" ? rows : rows.filter(row => row.group === filter);
  const sources = [
    { label: "申请截止和提醒", query: reminders },
    { label: "材料清单", query: projects },
    { label: "申请待办", query: tasks },
  ];
  const ready = sources.every(({ query }) => query.isSuccess);
  const loading = sources.some(({ query }) => query.isPending);

  const change = useMutation({
    mutationFn: toggleMessage,
    onMutate: () => setNotice(""),
    onSuccess: (_, row) => setNotice(row.done ? "事项已恢复为待处理" : "事项已完成"),
    onSettled: async (_, __, row) => {
      // Refresh after uncertain writes and revision conflicts before accepting another edit.
      const projectId = row.action.kind === "checklist" ? row.action.project.id : undefined;
      const keys = projectId ? [
        ["applications"], ["application", projectId], ["application-versions", projectId],
        ["application-readiness", projectId], ["application-compare"], ["application-calendar"],
      ] : row.action.kind === "task" ? [["application-progress"], ["application-calendar"]] : [["application-reminders"]];
      await Promise.all(keys.map(queryKey => cache.invalidateQueries({ queryKey })));
    },
  });
  return <section className="workspace-inbox" aria-labelledby="workspace-inbox-title">
    <div className="workspace-section-head">
      <h2 id="workspace-inbox-title">消息中心</h2>
      {ready && <span>{rows.filter(row => !row.done).length} 条待处理</span>}
    </div>
    <div className="workspace-filters" role="group" aria-label="消息筛选">
      {filters.map(value => <button key={value} type="button" aria-pressed={filter === value}
        onClick={() => { setFilter(value); setVisible(batch); }}>{value}</button>)}
    </div>
    {sources.map(({ label, query }) => query.isError && <div key={label} role="alert" className="workspace-read-error">
      <span>{label}暂时无法读取。</span><button type="button" className="text-button" onClick={() => void query.refetch()}>重新读取{label}</button>
    </div>)}
    {loading && <div className="workspace-loading" role="status"><span className="sr-only">正在读取消息…</span><Skeleton height="2rem" /></div>}
    {filtered.length > 0 ? <>
      <ul className="workspace-messages">{filtered.slice(0, visible).map((row, index) => <MessageRow
        key={row.key} row={row} firstDue={index === 0 && !row.done && Boolean(row.when)} disabled={change.isPending} onToggle={() => change.mutate(row)} />)}</ul>
      {filtered.length > visible && <button type="button" className="text-button workspace-load-more"
        onClick={() => setVisible(count => count + batch)}>显示更多（还有 {filtered.length - visible} 条）</button>}
    </> : ready && <div className="workspace-inbox-empty">
      <Inbox size={23} aria-hidden="true" />
      <div><p>{filter === "全部" ? "暂无消息" : `暂无${filter}`}</p><Link to={projects.data?.length ? "/applications" : "/applications?project=new"}>
        {projects.data?.length ? "查看我的申请" : "添加申请"}</Link></div>
    </div>}
    <p className="workspace-feedback" role="status">{change.isPending ? "正在保存事项…" : notice}</p>
    {change.isError && <p className="workspace-write-error" role="alert">{api.message(change.error)}</p>}
  </section>;
}
