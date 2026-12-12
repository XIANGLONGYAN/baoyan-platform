import { useState, type FormEvent } from "react";
import { ArrowRight, ClipboardPlus, FileText, MessagesSquare, PanelsTopLeft, Search, UsersRound } from "lucide-react";
import { Link, useNavigate } from "react-router";
import DailyCheckinCard from "../modules/daily-checkin/DailyCheckinCard";
import WorkspaceInbox from "./workspace/WorkspaceInbox";
import "./home.css";

const shortcuts = [
  { to: "/mentor-library", title: "发现导师", icon: UsersRound },
  { to: "/materials", title: "材料制作", icon: FileText },
  { to: "/interview", title: "练习面试", icon: MessagesSquare },
  { to: "/applications?project=new", title: "添加申请", icon: ClipboardPlus },
];
const sources = [
  { path: "research", label: "经验与信息", placeholder: "搜索院校、导师、夏令营或面试经验" },
  { path: "notices", label: "院校公告", placeholder: "输入院校或学科，查找招生公告" },
];

export default function HomePage() {
  const navigate = useNavigate();
  const [source, setSource] = useState(sources[0]);
  const [query, setQuery] = useState("");
  function search(event: FormEvent) {
    event.preventDefault();
    if (query.trim()) navigate(`/${source.path}?${new URLSearchParams({ q: query.trim() })}`);
  }
  return <div className="workspace">
    <header className="workspace-head">
      <div className="workspace-intro">
        <p className="workspace-name"><PanelsTopLeft size={17} aria-hidden="true" />我的工作台</p>
        <h1>今天，把眼前的一件事做好。</h1>
      </div>
      <form onSubmit={search} role="search" aria-label="搜索保研信息" className="workspace-search">
        <div className="workspace-sources" role="group" aria-label="搜索范围">
          {sources.map(item => <button key={item.path} type="button" aria-pressed={item.path === source.path}
            onClick={() => setSource(item)}>{item.label}</button>)}
        </div>
        <div className="workspace-search-field">
          <Search size={21} aria-hidden="true" />
          <label className="sr-only" htmlFor="home-search">搜索内容</label>
          <input id="home-search" type="search" autoComplete="off" required pattern={".*\\S.*"} title="请输入搜索内容" maxLength={160}
            value={query} onChange={event => setQuery(event.target.value)} placeholder={source.placeholder} />
          <button className="button button--primary" type="submit">搜索</button>
        </div>
      </form>
    </header>
    <div className="workspace-columns">
      <WorkspaceInbox />
      <div className="workspace-side">
        <DailyCheckinCard />
        <section className="workspace-shortcuts" aria-labelledby="workspace-shortcuts-title">
          <h2 id="workspace-shortcuts-title">常用功能</h2>
          <nav aria-label="常用功能">{shortcuts.map(({ to, title, icon: Icon }) =>
            <Link to={to} key={to}><Icon size={17} aria-hidden="true" />{title}<ArrowRight size={14} aria-hidden="true" /></Link>
          )}</nav>
        </section>
      </div>
    </div>
  </div>;
}
