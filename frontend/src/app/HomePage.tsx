import { useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  ArrowRight,
  Check,
  FileText,
  Search,
  Sprout,
  TreeDeciduous,
} from "lucide-react";
import * as applications from "../modules/applications/api";
import { materials, kinds } from "../modules/materials/api";
import { statusLabels, taskTitle, useTasks } from "../modules/xiaohongshu/api";
import { formatDate } from "../shared/format";
import {
  countdown,
  daysUntil,
  journeyStages,
  milestones,
  nextEvent,
  stageIndex,
} from "./journey";
import "./home.css";
import DailyCheckinCard from '../modules/daily-checkin/DailyCheckinCard';

async function allProjects() {
  const result: applications.Project[] = [];
  let page;
  do {
    page = await applications.projects("active", "", result.length);
    result.push(...page.items);
  } while (page.items.length > 0 && result.length < page.total);
  return result;
}
function ReadError({ title, retry }: { title: string; retry: () => unknown }) {
  return (
    <div className="home-empty" role="alert">
      <p>{title}暂时无法读取。</p>
      <button className="text-button" onClick={() => void retry()}>
        重新读取
      </button>
    </div>
  );
}
export default function HomePage() {
  const navigate = useNavigate();
  const cache = useQueryClient();
  const [query, setQuery] = useState("");
  const [source, setSource] = useState("research/unified");
  const [params, setParams] = useSearchParams();
  const selected = params.get("project") || "";
  const [notice, setNotice] = useState("");
  const [now, setNow] = useState(Date.now());
  useEffect(() => {
    const timer = setInterval(() => setNow(Date.now()), 60000);
    return () => clearInterval(timer);
  }, []);
  const recent = useTasks(10);
  const documents = useQuery({
    queryKey: ["home", "materials"],
    queryFn: materials,
    retry: false,
  });
  const projects = useQuery({
    queryKey: ["applications", "home"],
    queryFn: allProjects,
    retry: false,
    refetchInterval: 60000,
  });
  const upcoming = useQuery({
    queryKey: ["application-reminders", 365, true],
    queryFn: () => applications.reminders(365, true),
    retry: false,
    refetchInterval: 60000,
  });
  const rows = projects.data || [];
  const current =
    rows.find((row) => row.id === selected) ||
    rows.find((row) => stageIndex(row.data) >= 0) ||
    rows[0];
  const index = current ? stageIndex(current.data) : -1;
  const event = current && nextEvent(current, now);
  const dates = current ? milestones(current.data) : [];
  const mark = useMutation({
    mutationFn: (item: applications.Reminder) =>
      applications.dismiss(item.id, item.dismissed),
    onSuccess: async (_, item) => {
      setNotice(item.dismissed ? "事项已恢复为待处理" : "提醒事项已完成");
      await cache.invalidateQueries({ queryKey: ["application-reminders"] });
    },
  });
  const checklist = useMutation({
    mutationFn: async (item: applications.Item) => {
      if (!current) throw new Error("未选择申请项目");
      return applications.edit(current.id, {
        request_id: crypto.randomUUID(),
        expected_revision: current.revision,
        data: {
          ...current.data,
          checklist: (current.data.checklist || []).map((row) =>
            row.id === item.id ? { ...row, done: !row.done } : row,
          ),
        },
      });
    },
    onSuccess: async () => {
      setNotice("材料事项已保存");
      await Promise.all([
        cache.invalidateQueries({ queryKey: ["applications"] }),
        cache.invalidateQueries({ queryKey: ["application"] }),
        cache.invalidateQueries({ queryKey: ["application-versions"] }),
      ]);
    },
    onError: () => {
      void cache.invalidateQueries({ queryKey: ["applications"] });
    },
  });
  function search(event: FormEvent) {
    event.preventDefault();
    if (query.trim())
      navigate(`/${source}?${new URLSearchParams({ q: query.trim() })}`);
  }
  const reminders = [...(upcoming.data?.items || [])].sort(
    (a, b) =>
      Number(a.dismissed) - Number(b.dismissed) ||
      a.due_at.localeCompare(b.due_at),
  );
  return (
    <div className="home-page home-refresh">
      <header className="welcome-heading">
        <h1>工作台</h1>
        <time className="today-label">
          {new Intl.DateTimeFormat("zh-CN", {
            month: "long",
            day: "numeric",
            weekday: "long",
            timeZone: "Asia/Shanghai",
          }).format(now)}
        </time>
      </header>
      <section className="journey" aria-labelledby="journey-title">
        <div className="journey-heading">
          <div>
            <h2 id="journey-title">我的申请进度</h2>
            {current && (
              <p>
                {index < 0
                  ? applications.stages[current.data.stage || "planning"]
                  : `当前在${journeyStages[index]}`}
                {event && (
                  <>
                    {" "}
                    · {event.title}
                    <strong> {countdown(event.at, now)}</strong>
                  </>
                )}
              </p>
            )}
          </div>
          {rows.length > 0 && (
            <label className="journey-select">
              <span className="sr-only">查看申请目标</span>
              <select
                value={current?.id || ""}
                onChange={(e) => {
                  setParams({ project: e.target.value }, { replace: true });
                  checklist.reset();
                }}
              >
                {rows.map((row) => (
                  <option key={row.id} value={row.id}>
                    {row.data.school}
                    {row.data.program && ` · ${row.data.program}`}
                  </option>
                ))}
              </select>
            </label>
          )}
        </div>
        {projects.isPending ? (
          <p role="status">正在读取申请进度…</p>
        ) : projects.isError ? (
          <ReadError title="申请进度" retry={projects.refetch} />
        ) : (
          <>
            <ol className="journey-track" aria-label="申请阶段">
              {journeyStages.map((title, step) => {
                const complete =
                  index >= 0 &&
                  (step < index ||
                    (step === 5 &&
                      current?.data.offer?.decision === "accepted"));
                const active = step === index;
                const near = dates[step] && daysUntil(dates[step]!, now) <= 14;
                const Tree =
                  complete || active || near ? TreeDeciduous : Sprout;
                return (
                  <li
                    key={title}
                    className={
                      complete ? "is-complete" : active ? "is-current" : ""
                    }
                    aria-current={active ? "step" : undefined}
                  >
                    <span className="journey-tree">
                      <Tree
                        size={complete ? 43 : active ? 35 : near ? 28 : 21}
                        strokeWidth={1.5}
                        aria-hidden="true"
                      />
                      {complete && (
                        <Check
                          size={13}
                          className="tree-check"
                          aria-hidden="true"
                        />
                      )}
                    </span>
                    <strong>{title}</strong>
                    <span>
                      {complete
                        ? "已到达"
                        : active
                          ? "当前阶段"
                          : dates[step]
                            ? countdown(dates[step]!, now)
                            : "待安排"}
                    </span>
                  </li>
                );
              })}
            </ol>
            <div className="journey-footer">
              {current ? (
                <>
                  <span>
                    {event
                      ? formatDate(event.at)
                      : "添加时间后可查看下一项倒计时"}
                  </span>
                  <Link
                    className="text-link"
                    to={`/applications?project=${current.id}`}
                  >
                    更新进度 <ArrowRight size={14} />
                  </Link>
                </>
              ) : (
                <>
                  <span>添加申请目标，开始记录你的准备进度。</span>
                  <Link className="text-link" to="/applications?project=new">
                    添加申请 <ArrowRight size={14} />
                  </Link>
                </>
              )}
            </div>
          </>
        )}
      </section>
      <div className="home-workspace">
        <div className="home-primary">
          <section className="home-search" aria-labelledby="search-title">
            <h2 id="search-title">今天想了解什么？</h2>
            <form onSubmit={search}>
              <div
                className="search-sources"
                role="group"
                aria-label="搜索范围"
              >
                <button
                  type="button"
                  aria-pressed={source === "research/unified"}
                  onClick={() => setSource("research/unified")}
                >
                  经验与信息
                </button>
                <button
                  type="button"
                  aria-pressed={source === "notices"}
                  onClick={() => setSource("notices")}
                >
                  院校公告
                </button>
              </div>
              <div className="home-search-field">
                <Search size={21} aria-hidden="true" />
                <label className="sr-only" htmlFor="home-search">
                  搜索内容
                </label>
                <input
                  id="home-search"
                  required
                  maxLength={160}
                  value={query}
                  onChange={(e) => setQuery(e.target.value)}
                  placeholder="搜索院校、导师、夏令营或面试经验"
                />
                <button
                  className="button"
                  type="submit"
                  disabled={!query.trim()}
                >
                  搜索 <ArrowRight size={16} />
                </button>
              </div>
            </form>
          </section>
          <section className="home-research">
            <div className="section-heading">
              <h2>最近调研</h2>
              <Link className="text-link" to="/research">
                全部记录 <ArrowRight size={14} />
              </Link>
            </div>
            {recent.isPending ? (
              <p role="status">正在读取调研记录…</p>
            ) : recent.isError ? (
              <ReadError title="调研记录" retry={recent.refetch} />
            ) : recent.data?.length ? (
              <ul className="recent-list">
                {recent.data.slice(0, 4).map((task) => (
                  <li key={task.id}>
                    <Link to={`/research/${task.id}`}>
                      <FileText size={19} aria-hidden="true" />
                      <span className="recent-info">
                        <strong>{taskTitle(task)}</strong>
                        <span>{formatDate(task.created_at)}</span>
                      </span>
                      <span className="status-badge" data-status={task.status}>
                        {statusLabels[task.status]}
                      </span>
                      <ArrowRight size={15} aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="home-empty">搜索后，你的调研记录会保存在这里。</p>
            )}
          </section>
          <section className="home-recent">
            <div className="section-heading">
              <h2>最近材料</h2>
              <Link className="text-link" to="/materials">
                全部材料 <ArrowRight size={14} />
              </Link>
            </div>
            {documents.isPending ? (
              <p role="status">正在读取材料…</p>
            ) : documents.isError ? (
              <ReadError title="材料" retry={documents.refetch} />
            ) : documents.data?.length ? (
              <ul className="home-document-list">
                {[...documents.data]
                  .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
                  .slice(0, 3)
                  .map((doc) => (
                    <li key={doc.id}>
                      <Link to={`/materials?document=${doc.id}`}>
                        <FileText size={20} aria-hidden="true" />
                        <span>
                          <strong>{doc.title}</strong>
                          <small>
                            {kinds[doc.kind]} · 第 {doc.revision} 版
                          </small>
                        </span>
                        <ArrowRight size={15} aria-hidden="true" />
                      </Link>
                    </li>
                  ))}
              </ul>
            ) : (
              <div className="home-empty">
                <p>暂无材料</p>
                <Link className="text-link" to="/materials">
                  制作或上传材料 <ArrowRight size={14} />
                </Link>
              </div>
            )}
          </section>
        </div>
        <div className="home-side">
        <DailyCheckinCard />
        <aside className="home-todos" aria-labelledby="todos-title">
          <div className="section-heading">
            <h2 id="todos-title">重要事项</h2>
            <Link className="text-link" to="/applications">
              管理
            </Link>
          </div>
          <p className="todo-feedback" role="status">
            {notice || "完成一项，勾选记录下来。"}
          </p>
          {(mark.isError || checklist.isError) && (
            <p role="alert" className="todo-error">
              {applications.message(mark.error || checklist.error)}
            </p>
          )}
          {upcoming.isPending ? (
            <p role="status">正在读取事项…</p>
          ) : upcoming.isError ? (
            <ReadError title="提醒事项" retry={upcoming.refetch} />
          ) : (
            <ul className="todo-list">
              {reminders.map((item) => (
                <li key={item.id} className={item.dismissed ? "is-done" : ""}>
                  <input
                    type="checkbox"
                    aria-label={`${item.title} ${applications.reminderKinds[item.kind]}提醒已完成`}
                    checked={item.dismissed}
                    disabled={mark.isPending}
                    onChange={() => mark.mutate(item)}
                  />
                  <div>
                    <Link to={`/applications?project=${item.project_id}`}>
                      {item.title} · {applications.reminderKinds[item.kind]}
                    </Link>
                    <span>
                      {item.dismissed ? "已完成" : countdown(item.due_at, now)}{" "}
                      · {formatDate(item.due_at)}
                    </span>
                  </div>
                </li>
              ))}
            </ul>
          )}
          {current && (current.data.checklist || []).length > 0 && (
            <>
              <h3 className="todo-subtitle">
                {current.data.school} · 材料准备
              </h3>
              <ul className="todo-list">
                {current.data.checklist!.map((item) => (
                  <li key={item.id} className={item.done ? "is-done" : ""}>
                    <input
                      type="checkbox"
                      aria-label={`${item.title}已完成`}
                      checked={item.done}
                      disabled={checklist.isPending}
                      onChange={() => checklist.mutate(item)}
                    />
                    <div>
                      <span className="todo-title">{item.title}</span>
                      <span>{item.done ? "已完成" : "待准备"}</span>
                    </div>
                  </li>
                ))}
              </ul>
            </>
          )}
          {!upcoming.isPending &&
            !upcoming.isError &&
            !reminders.length &&
            !current?.data.checklist?.length && (
              <p className="home-empty">
                暂无待办。可以在申请管理中添加时间和材料清单。
              </p>
            )}
        </aside>
        </div>
      </div>
    </div>
  );
}
