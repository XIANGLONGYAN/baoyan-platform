import { Link } from 'react-router';
import { ArrowRight, ArrowUpRight, BookOpen, Check, Clock3, FileSearch, FileText, Layers3, RefreshCw, Search } from 'lucide-react';
import { statusLabels, taskTitle, useCapabilities, useTasks } from '../modules/xiaohongshu/api';
import { formatDate } from '../shared/format';
import { errorMessage } from '../shared/http';
import '../modules/profile-intake/intake.css';

function ResearchIllustration() {
  return <svg className="research-illustration" viewBox="0 0 300 260" fill="none" aria-hidden="true">
    <path d="M53 194C75 226 134 233 192 211C250 189 262 139 232 101" stroke="#CDDFE7" strokeDasharray="4 7" />
    <g transform="rotate(-12 140 132)"><rect x="63" y="44" width="140" height="172" rx="10" fill="#DDEBF0" stroke="#C6DCE5" />
      <path d="M83 71h43M83 86h84M83 99h68" stroke="#A1BFCD" strokeWidth="5" strokeLinecap="round" /></g>
    <g transform="rotate(7 169 127)"><rect x="103" y="35" width="139" height="178" rx="10" fill="white" stroke="#BCD2DE" strokeWidth="1.5" />
      <rect x="120" y="54" width="27" height="6" rx="3" fill="#6A9CAC" /><path d="M120 80h94M120 93h81M120 106h94M120 119h60" stroke="#DFE9ED" strokeWidth="5" strokeLinecap="round" />
      <rect x="120" y="140" width="103" height="37" rx="5" fill="#F0F6F8" /><path d="m130 158 5 5 10-12" stroke="#3E7C59" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" /><path d="M154 158h52" stroke="#9BBCC8" strokeWidth="4" strokeLinecap="round" />
    </g>
    <circle cx="219" cy="193" r="33" fill="#176B87" /><circle cx="215" cy="189" r="11" stroke="white" strokeWidth="2.8" /><path d="m223 197 9 9" stroke="white" strokeWidth="3.5" strokeLinecap="round" />
    <circle cx="64" cy="106" r="14" fill="white" stroke="#C2D8E0" /><path d="m59 106 3 3 6-7" stroke="#4C8769" strokeWidth="1.7" strokeLinecap="round" />
    <path d="M240 43h8M244 39v8" stroke="#A1C4D2" strokeWidth="2" strokeLinecap="round" /><circle cx="49" cy="158" r="3" fill="#A1C4D2" />
  </svg>;
}

export default function HomePage() {
  const recent = useTasks(5);
  const capabilities = useCapabilities();
  const collectionReady = capabilities.data?.collection_enabled === true;
  const capabilityStatus = capabilities.isPending ? '正在读取状态…' : capabilities.isError ? '状态暂不可用'
    : collectionReady ? '按功能页面查看实时状态' : '研究画像与材料编辑可使用 · 采集服务待启用';
  const date = new Intl.DateTimeFormat('zh-CN', { month: 'long', day: 'numeric', weekday: 'long', timeZone: 'Asia/Shanghai' }).format(new Date());
  return <div className="home-page">
    <div className="welcome-heading"><div><h1>今天，想推进哪件事？</h1><p className="page-description">选择一个功能，把眼前的问题先解决。</p></div><time className="today-label">{date}</time></div>
    <section className="tools-section" aria-labelledby="tools-title">
      <div className="section-heading"><h2 id="tools-title">已接入功能</h2><span>{capabilityStatus}</span></div>
      <div className="home-tool-grid">
        <article className="featured-tool">
          <div className="featured-copy"><div className="tool-identity"><span className="tool-symbol"><FileSearch size={25} strokeWidth={1.6} aria-hidden="true" /></span><span className="source-tag">小红书</span></div>
            <h3>信息调研</h3><p className="tool-description">找到有用的保研经验，<br />把每一条信息的出处留好。</p>
            <div className="tool-facts"><span><Search size={14} aria-hidden="true" />关键词搜索</span><span><BookOpen size={14} aria-hidden="true" />原文与出处</span><span><Layers3 size={14} aria-hidden="true" />历史记录</span></div>
            {capabilities.data?.collection_enabled === false && <p className="muted">功能页面可预览，搜索与采集尚未启用。</p>}
            <Link className="button button--primary enter-tool" to="/research">{collectionReady ? '进入信息调研' : '查看调研页面'}<ArrowRight size={17} aria-hidden="true" /></Link>
          </div>
          <ResearchIllustration />
        </article>
        <aside className="getting-started" aria-labelledby="start-title"><div className="aside-heading"><span className="small-book"><BookOpen size={17} aria-hidden="true" /></span><h3 id="start-title">一次调研，怎样开始</h3></div>
          <ol className="steps-list"><li><span className="step-number">1</span><div><h4>写下想了解的内容</h4><p>学校、专业、面经，<br />从具体的问题出发。</p></div></li><li><span className="step-number">2</span><div><h4>交给工具查找资料</h4><p>查询会在后台进行，<br />可以随时回来查看。</p></div></li><li><span className="step-number">3</span><div><h4>带着出处继续准备</h4><p>查看正文与来源，<br />把有用的信息留在手边。</p></div></li></ol>
          <p className="aside-footnote"><Check size={14} aria-hidden="true" />从一件小事开始就好</p>
        </aside>
      </div>
    </section>
    <article className="intake-home-entry"><div><h3>研究画像</h3><p>整理真实经历与未来目标，核对后保存为你的申请档案。</p></div><Link className="button button--primary" to="/application-profile">完善研究画像<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>联网找导师</h3><p>按研究目标搜索国内高校官网，查看研究依据、准备建议和查找记录。</p></div><Link className="button button--primary" to="/mentor-discovery">开始查找导师<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>导师匹配</h3><p>从已确认画像出发，查看研究契合、准备差距与双方依据。</p></div><Link className="button button--primary" to="/mentor-matching">进入导师匹配<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>图文与扫描件读取</h3><p>按页图识别图片和扫描PDF，核对修订后保存识别稿。</p></div><Link className="button button--primary" to="/reading">读取图片文字<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>官方公告雷达</h3><p>查找院校与学科通知，核对原文时间，保存订阅与版本变化。</p></div><Link className="button button--primary" to="/notices">查找官方公告<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>申请工作台</h3><p>记录申请项目、材料与截止时间，跟进联系，比较收到的Offer。</p></div><Link className="button button--primary" to="/applications">管理申请进度<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>面试练习</h3><p>围绕画像与简历练习回答、应对追问，保存逐题反馈与复盘。</p></div><Link className="button button--primary" to="/interview">开始面试练习<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <article className="intake-home-entry"><div><h3>材料工作台</h3><p>保存原文件，起草简历、文书与套磁邮件，核对后保存版本并导出。</p></div><Link className="button button--primary" to="/materials">准备申请材料<ArrowRight size={17} aria-hidden="true" /></Link></article>
    <section className="recent-section" aria-labelledby="recent-title"><div className="section-heading"><h2 id="recent-title">最近的调研</h2><Link to="/research" className="text-link">查看记录<ArrowUpRight size={14} aria-hidden="true" /></Link></div>
      {recent.isPending ? <div className="recent-empty" role="status"><Clock3 size={25} aria-hidden="true" /><p>正在读取调研记录…</p></div>
        : recent.isError ? <div className="recent-error" role="alert"><p>{errorMessage(recent.error)}</p><button type="button" className="button button--secondary" onClick={() => recent.refetch()}><RefreshCw size={15} aria-hidden="true" />重新连接</button></div>
          : recent.data?.length ? <ul className="recent-list">{recent.data.map(task => <li key={task.id}><Link to={`/research/${encodeURIComponent(task.id)}`}><span className="recent-icon"><FileText size={19} aria-hidden="true" /></span><span className="recent-info"><strong>{taskTitle(task)}</strong><span>{task.request.mode === 'research' ? '智能调研' : '关键词采集'}<time>{formatDate(task.created_at)}</time></span></span><span className="status-badge" data-status={task.status}>{statusLabels[task.status]}</span><ArrowUpRight className="recent-arrow" size={17} aria-hidden="true" /></Link></li>)}</ul>
            : <div className="recent-empty"><span className="empty-document"><FileText size={24} strokeWidth={1.5} aria-hidden="true" /></span><div><h3>还没有调研记录</h3><p>{collectionReady ? '开始一次资料查询，进度和结果会保留在这里。' : '接通采集服务后，进度和结果会保留在这里。'}</p></div><Link className="text-link" to="/research">{collectionReady ? '开始第一次调研' : '查看调研页面'}<ArrowRight size={15} aria-hidden="true" /></Link></div>}
    </section>
  </div>;
}
