export const labels = {school:'学校', department:'院系', program:'项目', cycle:'申请轮次', deadline:'申请截止时间', interview_at:'面试时间'} as const;
export type Field = keyof typeof labels;
export type Candidate = {field: Field; value: string; evidence: string};
export const isTime = (field: Field) => field === 'deadline' || field === 'interview_at';

function dateValue(clause: string) {
  const dates = [...clause.matchAll(/(?:(20\d{2})[年./-]\s*)?(\d{1,2})[月./-]\s*(\d{1,2})(?:日|号)?/g)];
  // Ranges and alternatives need human interpretation.
  if (dates.length !== 1 || !dates[0][1] || /另行|待定|取消|原定|推迟|延期|日至|日到/.test(clause)) return '';
  const [matched,y,m,d] = dates[0];
  const check = new Date(Date.UTC(+y,+m-1,+d));
  if (check.getUTCMonth() !== +m-1 || check.getUTCDate() !== +d) return '';
  const day = [y,m.padStart(2,'0'),d.padStart(2,'0')].join('-');
  const tail = clause.slice(dates[0].index! + matched.length);
  const time = tail.match(/^\s*(?:[（(]周[一二三四五六日天][）)]\s*)?(上午|下午|晚上|中午|凌晨)?\s*(\d{1,2})(?:[:：](\d{2})|[时点](?:(\d{1,2})分|半)?)/);
  if (!time || /(?:至|到|[-~～])\s*\d/.test(tail) || /UTC|GMT|美东|美西|当地时间/i.test(clause)) return day;
  let hour = Number(time[2]);
  const minute = Number(time[3] ?? time[4] ?? (time[0].endsWith('半') ? 30 : 0));
  if ((/下午|晚上/.test(time[1] || '') || (time[1] === '中午' && hour <= 3)) && hour < 12) hour += 12;
  if (time[1] === '凌晨' && hour === 12) hour = 0;
  return hour < 24 && minute < 60 ? day+'T'+String(hour).padStart(2,'0')+':'+String(minute).padStart(2,'0') : day;
}

export function extractFields(text: string): Candidate[] {
  const found: Candidate[] = [];
  function add(field: Field, value: string, evidence: string) {
    if (value && !found.some(c => c.field === field && c.value === value)) found.push({field,value,evidence});
  }
  let pending: Field | undefined;
  for (const raw of text.split(/[\n。；;]/)) {
    const line = raw.trim();
    if (!line) continue;
    const school = line.match(/(?:^|[：:\s【])([\u4e00-\u9fff]{2,14}?(?:大学|理工学院|科学院))/);
    if (school) add('school',school[1],line);
    const department = line.match(/(?:大学|院系[：:]\s*)([\u4e00-\u9fff]{2,18}学院)/);
    if (department) add('department',department[1],line);
    const program = line.match(/^(?:项目名称|项目|专业方向)[：:]\s*(.{1,160})$/);
    if (program) add('program',program[1],line);
    const cycle = line.match(/预推免|夏令营|九月推免/);
    if (cycle) add('cycle',cycle[0],line);
    let context: Field | undefined = pending;
    pending = undefined;
    for (const clause of line.split(/[，,]/)) {
      const deadline = /截止|截至|报名期限/.test(clause);
      const interview = /面试|复试/.test(clause);
      if (deadline && interview) { context = undefined; continue; }
      if (deadline) context = 'deadline';
      else if (interview) context = 'interview_at';
      else if (!/^\s*20\d{2}/.test(clause)) context = undefined;
      if (context) {
        add(context,dateValue(clause),line);
        if (/^(?:申请截止时间|报名截止时间|面试时间|复试时间)[：:]?$/.test(clause.trim())) pending = context;
      }
    }
  }
  return found;
}
