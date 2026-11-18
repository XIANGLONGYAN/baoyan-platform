import type { Data, Project } from "../modules/applications/api";

export const journeyStages = [
  "确定目标",
  "准备材料",
  "提交申请",
  "面试准备",
  "等待结果",
  "确认去向",
];
export function stageIndex(data: Data): number {
  if (data.stage === "rejected" || data.stage === "withdrawn") return -1;
  return {
    planning: 0,
    preparing: 1,
    submitted: 2,
    interview: 3,
    waitlist: 4,
    offer: 5,
  }[data.stage || "planning"];
}
export function daysUntil(date: string, now = Date.now()): number {
  const day = (instant: number) =>
    Math.floor((instant + 8 * 3600000) / 86400000);
  return day(Date.parse(date)) - day(now);
}
export function countdown(date: string, now = Date.now()): string {
  const days = daysUntil(date, now);
  if (Date.parse(date) < now)
    return days < 0 ? `已过期 ${-days} 天` : "时间已过";
  return days === 0 ? "就在今天" : `还有 ${days} 天`;
}
export function milestones(data: Data) {
  return [
    null,
    null,
    data.deadline,
    data.interview_at,
    null,
    data.offer?.confirm_by,
  ];
}
export function nextEvent(record: Project, now = Date.now()) {
  const data = record.data;
  if (stageIndex(data) < 0) return undefined;
  const events = [
    ...(["planning", "preparing"].includes(data.stage || "") && data.deadline
      ? [{ title: "申请截止", at: data.deadline }]
      : []),
    ...(["submitted", "interview", "waitlist"].includes(data.stage || "") &&
    data.interview_at
      ? [{ title: "面试", at: data.interview_at }]
      : []),
    ...(data.offer?.decision === "pending" && data.offer.confirm_by
      ? [{ title: "Offer 确认截止", at: data.offer.confirm_by }]
      : []),
    ...(data.follow_up_at
      ? [{ title: "联系跟进", at: data.follow_up_at }]
      : []),
  ].sort((a, b) => Date.parse(a.at) - Date.parse(b.at));
  return events.find((event) => Date.parse(event.at) >= now) || events.at(-1);
}
