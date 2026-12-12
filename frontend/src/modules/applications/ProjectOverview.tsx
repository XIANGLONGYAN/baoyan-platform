import { CalendarDays, Check, Circle, FileText } from 'lucide-react';
import { Link } from 'react-router';
import { date, type Project } from './api';

export function ProjectOverview({ project }: { project: Project }) {
  const { data, id } = project;
  const items = data.checklist || [];
  const appointments = [
    ['申请截止', data.deadline], ['面试', data.interview_at],
    ['联系跟进', data.follow_up_at], ['Offer 确认', data.offer?.confirm_by],
  ].filter((entry): entry is [string, string] => Boolean(entry[1]))
    .sort(([, a], [, b]) => Date.parse(a) - Date.parse(b));
  const edit = `?project=${id}`;
  return <div className="project-overview">
    <section aria-label="材料准备">
      <header><h2><FileText size={18} aria-hidden="true" />材料准备</h2><span>{items.filter(item => item.done).length} / {items.length}</span></header>
      {items.length ? <ul>{items.map(item => <li key={item.id}>
        {item.done ? <Check size={17} aria-hidden="true" /> : <Circle size={15} aria-hidden="true" />}
        <span><span className="sr-only">{item.done ? '已准备：' : '待准备：'}</span>{item.title}</span>
      </li>)}</ul> : <p>还没有添加材料清单。</p>}
      <Link className="text-link" to={edit + '&section=materials'}>整理材料清单</Link>
    </section>
    <section aria-label="申请时间"><header><h2><CalendarDays size={18} aria-hidden="true" />申请时间</h2></header>
      {appointments.length ? <dl>{appointments.map(([label, at]) => <div key={label}><dt>{label}</dt><dd><time dateTime={at}>{date(at)}</time></dd></div>)}</dl> : <p>还没有记录日期。</p>}
      <Link className="text-link" to={edit}>编辑项目与日期</Link>
    </section>
  </div>;
}
