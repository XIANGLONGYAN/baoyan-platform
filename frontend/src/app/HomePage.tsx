import bumiluImage from '../assets/bumilu.png';
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router";
import {
  ArrowRight,
  CalendarDays,
  FileText,
  FolderOpen,
  RefreshCw,
} from "lucide-react";
import { materials, kinds } from "../modules/materials/api";
import { reminders, reminderKinds } from "../modules/applications/api";
import { statusLabels, taskTitle, useTasks } from "../modules/xiaohongshu/api";
import { useAuth } from "../modules/accounts/AuthProvider";
import { formatDate } from "../shared/format";
import { navigationGroups } from "./navigation";

export default function HomePage() {
  const auth = useAuth();
  const recent = useTasks(10);
  const documents = useQuery({
    queryKey: ["home", "materials"],
    queryFn: materials,
    staleTime: 0,
    retry: false,
  });
  const upcoming = useQuery({
    queryKey: ["home", "reminders"],
    queryFn: () => reminders(7, false),
    staleTime: 0,
    retry: false,
  });
  const date = new Intl.DateTimeFormat("zh-CN", {
    month: "long",
    day: "numeric",
    weekday: "long",
    timeZone: "Asia/Shanghai",
  }).format(new Date());
  const name = auth.user?.display_name;
  return (
    <div className="home-page">
      <header className="welcome-heading">
        <div>
          <h1>{name ? `${name}，今天也向前一点。` : "今天，也向前一点。"}</h1>
          <p className="page-description">找到自己的节奏，认真走好每一步。</p>
        </div>
        <time className="today-label">{date}</time>
      </header>
      <section className="home-start" aria-label="常用操作">
        <article className="home-material-feature">
          <div>
            <h2>
              好好讲述，
              <br />
              属于你的经历。
            </h2>
            <p>从一份简历开始，把准备慢慢变成底气。</p>
            <Link className="button home-light-button" to="/resume-review">
              开始修改简历
              <ArrowRight size={17} aria-hidden="true" />
            </Link>
            <Link className="home-secondary-link" to="/materials">
              打开材料工作台
            </Link>
          </div>
          <img
            src={bumiluImage}
            alt="戴着绿色领巾的不迷鹿，坐在一旁陪伴"
            width="1280"
            height="1424"
          />
        </article>
        <div className="home-shortcuts">
          {[
            {
              path: "/mentor-discovery",
              title: "找到研究的同路人",
              text: "从兴趣出发，了解导师与方向。",
              group: 0,
              item: 2,
            },
            {
              path: "/interview",
              title: "把想法，说得更清楚",
              text: "开启一轮面试练习。",
              group: 2,
              item: 0,
            },
            {
              path: "/applications",
              title: "让申请，有条不紊",
              text: "查看项目、材料与下一个节点。",
              group: 2,
              item: 1,
            },
          ].map((item) => {
            const Icon = navigationGroups[item.group].items[item.item].icon;
            return (
              <Link key={item.path} to={item.path}>
                <Icon size={23} strokeWidth={1.5} aria-hidden="true" />
                <div>
                  <h3>{item.title}</h3>
                  <p>{item.text}</p>
                </div>
                <ArrowRight size={17} aria-hidden="true" />
              </Link>
            );
          })}
        </div>
      </section>
      <div className="home-activity-grid">
        <section className="home-recent">
          <div className="section-heading">
            <h2>接着上次的准备</h2>
            <Link to="/materials" className="text-link">
              全部材料
              <ArrowRight size={14} aria-hidden="true" />
            </Link>
          </div>
          {documents.isPending ? (
            <p className="home-empty" role="status">
              正在读取最近的材料…
            </p>
          ) : documents.isError ? (
            <div className="home-empty" role="alert">
              <p>最近的材料暂时无法读取。</p>
              <button
                className="text-button"
                onClick={() => void documents.refetch()}
              >
                <RefreshCw size={14} />
                重新读取
              </button>
            </div>
          ) : documents.data?.length ? (
            <ul className="home-document-list">
              {[...documents.data]
                .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
                .slice(0, 3)
                .map((doc) => (
                  <li key={doc.id}>
                    <Link
                      to={`/materials?document=${encodeURIComponent(doc.id)}`}
                    >
                      <FileText size={20} aria-hidden="true" />
                      <span>
                        <strong>{doc.title}</strong>
                        <small>
                          {kinds[doc.kind]} · 第 {doc.revision} 版
                        </small>
                      </span>
                      <time>{formatDate(doc.updated_at)}</time>
                      <ArrowRight size={15} aria-hidden="true" />
                    </Link>
                  </li>
                ))}
            </ul>
          ) : (
            <div className="home-empty">
              <FolderOpen size={26} strokeWidth={1.4} aria-hidden="true" />
              <p>你的第一份材料，可以从这里开始。</p>
              <Link to="/materials" className="text-link">
                新建或上传材料
                <ArrowRight size={14} />
              </Link>
            </div>
          )}
        </section>
        <section className="home-reminders">
          <div className="section-heading">
            <h2>这几天，记得留意</h2>
            <Link to="/applications" className="text-link">
              申请进度
              <ArrowRight size={14} />
            </Link>
          </div>
          {upcoming.isPending ? (
            <p className="home-empty" role="status">
              正在读取申请事项…
            </p>
          ) : upcoming.isError ? (
            <div className="home-empty" role="alert">
              <p>申请事项暂时无法读取。</p>
              <button
                className="text-button"
                onClick={() => void upcoming.refetch()}
              >
                重新读取
              </button>
            </div>
          ) : upcoming.data?.items.length ? (
            <ul className="home-reminder-list">
              {upcoming.data.items.slice(0, 3).map((item) => (
                <li key={item.id}>
                  <CalendarDays size={18} aria-hidden="true" />
                  <Link to={`/applications?project=${item.project_id}`}>
                    <strong>{item.title}</strong>
                    <small>
                      {reminderKinds[item.kind]} · {formatDate(item.due_at)}
                      {item.level === "overdue" ? " · 已过期" : ""}
                    </small>
                  </Link>
                </li>
              ))}
            </ul>
          ) : (
            <div className="home-empty">
              <CalendarDays size={26} strokeWidth={1.4} aria-hidden="true" />
              <p>暂时没有待处理的申请提醒。</p>
              <Link to="/applications" className="text-link">
                记录一个申请目标
                <ArrowRight size={14} />
              </Link>
            </div>
          )}
        </section>
      </div>
      <section className="home-tools">
        <div className="section-heading">
          <h2>准备路上的工具</h2>
        </div>
        <div className="home-tool-columns">
          {navigationGroups.slice(0, 3).map((group) => (
            <section key={group.title}>
              <h3>{group.title}</h3>
              <p>{group.description}</p>
              <ul>
                {group.items.map((item) => (
                  <li key={item.path}>
                    <Link to={item.path}>
                      <item.icon
                        size={18}
                        strokeWidth={1.6}
                        aria-hidden="true"
                      />
                      <span>{item.title}</span>
                      <ArrowRight size={14} aria-hidden="true" />
                    </Link>
                  </li>
                ))}
              </ul>
            </section>
          ))}
        </div>
      </section>
      <section className="recent-section">
        <div className="section-heading">
          <h2>最近的调研</h2>
          <Link to="/research" className="text-link">
            查看记录
            <ArrowRight size={14} />
          </Link>
        </div>
        {recent.isPending ? (
          <p className="home-empty">正在读取调研记录…</p>
        ) : recent.isError ? (
          <div className="home-empty" role="alert">
            <p>调研记录暂时无法读取。</p>
            <button
              className="text-button"
              onClick={() => void recent.refetch()}
            >
              重新读取
            </button>
          </div>
        ) : recent.data?.length ? (
          <ul className="recent-list">
            {recent.data.slice(0, 3).map((task) => (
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
          <div className="home-empty home-empty-inline">
            <p>开始一次调研，把有出处的信息留在手边。</p>
            <Link to="/research" className="text-link">
              查找保研经验
              <ArrowRight size={14} />
            </Link>
          </div>
        )}
      </section>
    </div>
  );
}
