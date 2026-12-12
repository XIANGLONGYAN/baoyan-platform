import type { Item, ProgressTask, Project, Reminder } from "../../modules/applications/api";

type Action =
  | { kind: "reminder"; reminder: Reminder }
  | { kind: "checklist"; project: Project; item: Item }
  | { kind: "task"; task: ProgressTask };

export type InboxMessage = {
  key: string;
  group: "截止" | "待办" | "提醒";
  title: string;
  source: string;
  when?: string | null;
  done: boolean;
  href: string;
  action: Action;
};

const school = (project: Project) =>
  [project.data.school, project.data.department, project.data.program].filter(Boolean).join(" · ");

// A date-only task can be completed through the end of the Shanghai calendar day.
export function dueTime(when: string) {
  return Date.parse(when.length === 10 ? `${when}T23:59:59.999+08:00` : when);
}

export function inboxMessages(projects: Project[], reminders: Reminder[], tasks: ProgressTask[]): InboxMessage[] {
  const rows = new Map<string, InboxMessage>();
  const names = new Map(projects.map(project => [project.id, school(project)]));
  const add = (row: InboxMessage) => rows.set(row.key, row);
  for (const reminder of reminders) {
    add({
      key: `reminder:${reminder.id}`,
      group: reminder.kind === "application" || reminder.kind === "offer" ? "截止" : "提醒",
      title: names.get(reminder.project_id) || reminder.title,
      source: "申请进度",
      when: reminder.due_at,
      done: reminder.dismissed,
      href: `/applications?project=${reminder.project_id}&view=overview`,
      action: { kind: "reminder", reminder },
    });
  }
  for (const project of projects) {
    if (project.data.archived) continue;
    for (const item of project.data.checklist || []) {
      add({
        key: `checklist:${project.id}:${item.id}`, group: "待办", title: item.title,
        source: `材料清单 · ${school(project)}`, done: item.done,
        href: `/applications?project=${project.id}&section=materials`, action: { kind: "checklist", project, item },
      });
    }
  }
  for (const task of tasks) {
    if (task.data.archived || task.data.state === "cancelled") continue;
    const projectId = task.data.project_id;
    const params = new URLSearchParams({ view: "tasks", task: task.id });
    if (projectId) params.set("project", projectId);
    add({
      key: `task:${task.id}`, group: "待办", title: task.data.title,
      source: projectId ? ["项目待办", names.get(projectId)].filter(Boolean).join(" · ") : "独立待办",
      when: task.data.due_day, done: task.data.state === "done", href: `/applications?${params}`,
      action: { kind: "task", task },
    });
  }
  return [...rows.values()].sort((a, b) =>
    Number(a.done) - Number(b.done) ||
    (a.when ? dueTime(a.when) : Infinity) - (b.when ? dueTime(b.when) : Infinity),
  );
}
