import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  ArrowRight,
  Check,
  ClipboardPlus,
  FileText,
  Files,
  MessagesSquare,
  Search,
  UsersRound,
} from "lucide-react";
import * as applications from "../modules/applications/api";
import { materials } from "../modules/materials/api";
import { statusLabels, taskTitle, useTasks } from "../modules/xiaohongshu/api";
import { useAuth } from "../modules/accounts/AuthProvider";
import { formatDate } from "../shared/format";
import {
  countdown,
  daysUntil,
  journeyStages,
  milestones,
  stageIndex,
} from "./journey";
import "./home.css";
import { useReducedMotion } from "motion/react";
import { HomeIntro } from "../shared/HomeIntro";
import { Skeleton } from "../shared/Skeleton";
import { HomeCard } from "./HomeCards";
import DailyCheckinCard from '../modules/daily-checkin/DailyCheckinCard';

const shortcuts = [
  { to: "/mentor-library", title: "发现导师", icon: UsersRound },
  { to: "/materials", title: "材料制作", icon: Files },
  { to: "/interview", title: "练习面试", icon: MessagesSquare },
  { to: "/applications?project=new", title: "添加申请", icon: ClipboardPlus },
];

function greeting(now: number) {
  const hour = Number(new Intl.DateTimeFormat("en-US", { hour: "numeric", hourCycle: "h23", timeZone: "Asia/Shanghai" }).format(now));
  return hour < 5 ? "夜深了" : hour < 11 ? "早上好" : hour < 13 ? "中午好" : hour < 18 ? "下午好" : "晚上好";
}

async function allProjects() {
  const result: applications.Project[] = [];
  let page;
  do {
    page = await applications.projects("active", "", result.length);
    result.push(...page.items);
  } while (page.items.length > 0 && result.length < page.total);
  return result;
}
function HomeSkeleton({ label }: { label: string }) {
  return <div className="home-skeleton" role="status"><span className="sr-only">{label}</span><Skeleton height="var(--space-4)" /><Skeleton height="var(--space-4)" /><Skeleton height="var(--space-4)" /></div>;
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
  const reducedMotion = useReducedMotion();
  const [enterCards, setEnterCards] = useState(false);
  const completeIntro = useCallback(() => {
    const played = document.documentElement.dataset.homeIntro === 'played';
    delete document.documentElement.dataset.homeIntro;
    if (played && reducedMotion === false && !matchMedia('(prefers-reduced-motion: reduce)').matches) setEnterCards(true);
  }, [reducedMotion]);
  useEffect(() => {
    const media = matchMedia('(prefers-reduced-motion: reduce)');
    const cancelEntry = () => { if (media.matches) setEnterCards(false); };
    media.addEventListener('change', cancelEntry);
    return () => media.removeEventListener('change', cancelEntry);
  }, []);
  const navigate = useNavigate();
  const cache = useQueryClient();
  const auth = useAuth();
  const [query, setQuery] = useState("");
  const [resumeView, setResumeView] = useState("research");
  const [source, setSource] = useState("research");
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
  const name = auth.user?.display_name?.trim();
  const nearest = reminders.find((item) => !item.dismissed && daysUntil(item.due_at, now) >= 0);
  return (
    <div className={`home layout-grid${enterCards && reducedMotion === false ? " home--intro-enter" : ""}`} onAnimationEnd={event => {
      if (event.animationName === 'home-card-enter' && event.target instanceof HTMLElement && event.target.classList.contains('home-checkin')) setEnterCards(false);
    }}>
      <HomeIntro onComplete={completeIntro} />
      <HomeCard className="home-greeting">
      <section className="home-hero" aria-labelledby="home-title">
        <div className="home-hero-copy">
          <h1 id="home-title">
            <span className="home-greeting-word">{greeting(now)}</span>
            {name && `，${name}`}
            <span className="sub">
              {nearest ? (
                <>
                  {nearest.title}
                  {applications.reminderKinds[nearest.kind]}
                  <em data-near={daysUntil(nearest.due_at, now) <= 7 || undefined}>{countdown(nearest.due_at, now)}</em>
                </>
              ) : (
                "今天想先查点什么？"
              )}
            </span>
          </h1>
          <form className="home-search" onSubmit={search} role="search">
            <div className="home-search-label"><label htmlFor="home-search">搜索内容</label>{!query.trim() && <span id="home-search-help">输入后可搜索</span>}</div>
            <div className="home-search-field">
              <Search size={20} aria-hidden="true" />
              <input
                id="home-search"
                required
                maxLength={160}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={source === "notices" ? "输入院校或学科，查找招生公告" : "搜索院校、导师、夏令营或面试经验"}
              />
              <button className="button button--primary" type="submit" disabled={!query.trim()} aria-describedby={!query.trim() ? "home-search-help" : undefined}>
                搜索
              </button>
            </div>
            <div className="home-search-options">
              <div className="segmented" role="group" aria-label="搜索范围">
                <button type="button" aria-pressed={source === "research"} onClick={() => setSource("research")}>
                  经验与信息
                </button>
                <button type="button" aria-pressed={source === "notices"} onClick={() => setSource("notices")}>
                  院校公告
                </button>
              </div>

            </div>
          </form>
        </div>
      </section>
      </HomeCard>
      <HomeCard className="home-functions">
        <h2>常用功能</h2>
              <nav className="home-shortcuts" aria-label="常用功能">
                {shortcuts.map((item) => (
                  <Link key={item.to} to={item.to}>
                    <item.icon size={20} aria-hidden="true" />
                    {item.title}
                  </Link>
                ))}
              </nav>
      </HomeCard>

      <HomeCard className="home-journey">
      <section className="page-section" aria-labelledby="journey-title">
        <div className="page-section-head">
          <h2 id="journey-title">申请进度</h2>
          {rows.length > 0 && (
            <label className="home-project-select">
              <span>查看申请目标</span>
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
          {current && <Link className="text-link" to={`/applications?project=${current.id}`}>更新进度 <ArrowRight size={15} aria-hidden="true" /></Link>}
        </div>
        {projects.isPending ? (
          <HomeSkeleton label="正在读取申请进度…" />
        ) : projects.isError ? (
          <ReadError title="申请进度" retry={projects.refetch} />
        ) : current ? (
          <>
            <ol className="home-stepper" aria-label="申请阶段">
              {journeyStages.map((title, step) => {
                const complete =
                  index >= 0 &&
                  (step < index ||
                    (step === 5 &&
                      current.data.offer?.decision === "accepted"));
                const active = step === index;
                const near = !complete && !active && dates[step] && daysUntil(dates[step]!, now) <= 14;
                return (
                  <li
                    key={title}
                    className={complete ? "is-complete" : active ? "is-current" : near ? "is-near" : ""}
                    aria-current={active ? "step" : undefined}
                  >
                    <span className="step-dot" aria-hidden="true">
                      {complete ? <Check size={14} strokeWidth={2.5} /> : step + 1}
                    </span>
                    <strong>{title}</strong>
                    <span>
                      {complete
                        ? "已完成"
                        : active
                          ? "进行中"
                          : dates[step]
                            ? countdown(dates[step]!, now)
                            : ""}
                    </span>
                  </li>
                );
              })}
            </ol>

          </>
        ) : (
          <div className="home-empty home-empty-row">
            <p>还没有申请。</p>
            <Link className="button button--secondary" to="/applications?project=new">
              添加申请
            </Link>
          </div>
        )}
      </section>

      </HomeCard>
      <HomeCard className="home-deadlines">
        <section aria-labelledby="deadlines-title">
          <div className="page-section-head"><h2 id="deadlines-title">最近截止</h2><Link className="text-link" to="/applications">管理</Link></div>
          {upcoming.isPending ? <HomeSkeleton label="正在读取事项…" /> : upcoming.isError ? <ReadError title="提醒事项" retry={upcoming.refetch} /> : reminders.some(item => !item.dismissed) ? (
            <ul className="home-deadline-list">{reminders.filter(item => !item.dismissed).slice(0, 2).map(item => <li key={item.id}>
              <Link to={`/applications?project=${item.project_id}`} title={item.title}>{item.title}</Link>
              <span>{applications.reminderKinds[item.kind]} · <time>{formatDate(item.due_at)}</time></span>
              <strong data-near={daysUntil(item.due_at, now) <= 7 || undefined}>{countdown(item.due_at, now)}</strong>
            </li>)}</ul>
          ) : <div className="home-empty"><p>暂无待办。</p><Link className="text-link" to={current ? `/applications?project=${current.id}` : "/applications?project=new"}>{current ? "更新进度" : "添加申请"}</Link></div>}
        </section>
      </HomeCard>
      <HomeCard className="home-todos">
        <section className="page-section" aria-labelledby="todos-title">
          <div className="page-section-head">
            <h2 id="todos-title">待办与提醒</h2>
            <Link className="text-link" to="/applications">
              管理
            </Link>
          </div>
          <p className="todo-feedback" role="status">{mark.isPending || checklist.isPending ? "正在保存事项…" : notice}</p>
          {(mark.isError || checklist.isError) && (
            <p role="alert" className="todo-error">
              {applications.message(mark.error || checklist.error)}
            </p>
          )}
          <div className="home-card-scroll">
          {upcoming.isPending ? (
            <HomeSkeleton label="正在读取事项…" />
          ) : upcoming.isError ? (
            <ReadError title="提醒事项" retry={upcoming.refetch} />
          ) : (
            reminders.length > 0 && (
              <ul className="todo-list">
                {reminders.map((item) => (
                  <li key={item.id} className={item.dismissed ? "is-done" : ""}>
                    <label className="home-todo-check"><input
                      type="checkbox"
                      aria-label={`${item.title} ${applications.reminderKinds[item.kind]}提醒已完成`}
                      checked={item.dismissed}
                      disabled={mark.isPending}
                      onChange={() => mark.mutate(item)}
                    /></label>
                    <div>
                      <Link to={`/applications?project=${item.project_id}`}>
                        {item.title}
                      </Link>
                      <span data-near={!item.dismissed && daysUntil(item.due_at, now) <= 7 || undefined}>
                        {applications.reminderKinds[item.kind]} ·{" "}
                        {item.dismissed ? "已完成" : countdown(item.due_at, now)}
                      </span>
                    </div>
                  </li>
                ))}
              </ul>
            )
          )}
          {current && (current.data.checklist || []).length > 0 && (
            <>
              <h3 className="todo-subtitle">
                {current.data.school} · 材料
                <span>
                  {current.data.checklist!.filter((item) => item.done).length}/{current.data.checklist!.length}
                </span>
              </h3>
              <ul className="todo-list">
                {current.data.checklist!.map((item) => (
                  <li key={item.id} className={item.done ? "is-done" : ""}>
                    <label className="home-todo-check"><input
                      type="checkbox"
                      aria-label={`${item.title}已完成`}
                      checked={item.done}
                      disabled={checklist.isPending}
                      onChange={() => checklist.mutate(item)}
                    /></label>
                    <div>
                      <span className="todo-title">{item.title}</span>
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
              <div className="home-empty"><p>暂无待办。</p><Link className="text-link" to={current ? `/applications?project=${current.id}` : "/applications?project=new"}>{current ? "更新进度" : "添加申请"}</Link></div>
            )}
          </div>
        </section>
      </HomeCard>
      <HomeCard className="home-resume">
        <h2>继续上次</h2>
        <div className="segmented home-resume-switch" role="group" aria-label="继续上次">
          <button type="button" aria-pressed={resumeView === "research"} aria-controls="home-recent-research" onClick={() => setResumeView("research")}>最近调研</button>
          <button type="button" aria-pressed={resumeView === "materials"} aria-controls="home-recent-materials" onClick={() => setResumeView("materials")}>最近材料</button>
        </div>
        <section id="home-recent-research" className="page-section home-recent-panel" hidden={resumeView !== "research"} aria-labelledby="research-title">
          <div className="page-section-head">
            <h2 id="research-title">最近调研</h2>
            <Link className="text-link" to="/research">
              全部 <ArrowRight size={15} aria-hidden="true" />
            </Link>
          </div>
          {recent.isPending ? (
            <HomeSkeleton label="正在读取调研记录…" />
          ) : recent.isError ? (
            <ReadError title="调研记录" retry={recent.refetch} />
          ) : recent.data?.length ? (
            <ul className="row-list">
              {recent.data.slice(0, 3).map((task) => (
                <li key={task.id}>
                  <Link to={`/research/${task.id}`}>
                    <span className="home-row-text">
                      <strong>{taskTitle(task)}</strong>
                    </span>
                    <span className="status-badge" data-status={task.status}>
                      {statusLabels[task.status]}
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div className="home-empty"><p>还没有调研记录。</p><Link className="text-link" to="/research">开始调研 <ArrowRight size={15} aria-hidden="true" /></Link></div>
          )}
        </section>

        <section id="home-recent-materials" className="page-section home-recent-panel" hidden={resumeView !== "materials"} aria-labelledby="materials-title">
          <div className="page-section-head">
            <h2 id="materials-title">最近材料</h2>
            <Link className="text-link" to="/materials">
              全部 <ArrowRight size={15} aria-hidden="true" />
            </Link>
          </div>
          {documents.isPending ? (
            <HomeSkeleton label="正在读取材料…" />
          ) : documents.isError ? (
            <ReadError title="材料" retry={documents.refetch} />
          ) : documents.data?.length ? (
            <ul className="row-list">
              {[...documents.data]
                .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
                .slice(0, 3)
                .map((doc) => (
                  <li key={doc.id}>
                    <Link to={`/materials?document=${doc.id}`} title={doc.title}>
                      <FileText className="home-row-icon" size={18} aria-hidden="true" />
                      <span className="home-row-text">
                        <strong>{doc.title}</strong>
                      </span>
                      <span className="status-badge" data-status={doc.reviewed ? "succeeded" : undefined}>{doc.reviewed ? "已核对" : "待核对"}</span>
                      <time>{formatDate(doc.updated_at)}</time>
                    </Link>
                  </li>
                ))}
            </ul>
          ) : (
            <div className="home-empty">
              <p>还没有材料。</p>
              <Link className="text-link" to="/materials">
                制作或上传材料 <ArrowRight size={15} aria-hidden="true" />
              </Link>
            </div>
          )}
        </section>
      </HomeCard>
      <HomeCard className="home-checkin"><DailyCheckinCard /></HomeCard>
    </div>
  );
}
