import type { components } from '../profile-intake/api.generated';

/** The confirmed StudentProfile, handled loosely: sections allow extra keys from the questionnaire,
 * and every edit spreads the stored section so keys this page does not edit are kept. */
export type Section = Record<string, unknown>;
export type Profile = Record<string, Section>;
export type ProfileRecord = components['schemas']['ProfileRead'];
export type ProfileStatus = components['schemas']['ProfileStatus'];
export type SectionKey = 'basic' | 'scores' | 'experience' | 'interests' | 'goals';

// Option strings are the questionnaire's own; validation compares against them.
const unknown = '尚不确定';
export const options = {
  qualification: ['已确认获得', '尚未确认，较有把握', '处于边缘，需要争取', '不了解规则', '暂不具备，提前规划'],
  progress: ['尚未开始', '正在了解学校和导师', '正在准备材料', '已联系导师', '已报名夏令营或预推免', '已参加面试', '已获得接收意向或录取结果'],
  rankBasis: ['专业成绩排名', '专业综合排名', '其他口径', '口径待核实'],
  gradeScale: ['100分制', '4分制', '4.3分制', '5分制'],
  languages: ['英语', '日语', '德语', '法语', '俄语', '其他外语', '暂无可补充信息'],
  exams: ['四级', '六级', '雅思', '托福', 'GRE', '其他考试'],
  experienceStatus: ['有相关经历或成果', '暂无相关经历或成果'],
  experienceTypes: ['科研与学术研究', '课程论文与专题学习', '调研、访谈与分析', '技术与工程成果', '创作、作品与展演', '专业实践与实习', '学科竞赛', '其他经历'],
  outcomeTypes: ['论文', '竞赛获奖', '专利', '软件著作权', '作品或展演', '其他成果'],
  skills: ['理论证明与论证', '文献、档案与文本研究', '语言与翻译', '访谈与田野调查', '统计与数据分析', '实验与仪器操作', '编程与计算建模', '工程设计', '创作与设计', '教学、临床或专业实践', '暂无其他补充'],
  materials: ['成绩单或排名证明', '课程论文或写作样本', '研究计划', '调查报告或案例分析', '作品集或展演材料', '科研与工程项目介绍', '专业实践说明', '暂不提供其他材料'],
  clarity: ['已有明确想法', '有大致方向，尚不具体', '还没有想法'],
  methods: ['实验研究', '理论分析', '计算模拟', 'AI与数据分析', '工程设计与系统开发', '调研与实证研究', '文献与文本研究', '艺术创作与实践', unknown],
  crossScope: ['本专业及相近领域', '想跨到其他学科', '还不确定，先看看'],
  attitude: ['希望延续已有方向，尽快发挥积累', '接受相近方向，愿意补充必要基础', '愿意跨到新领域，但希望保留已有技能优势', '只要方向合适，愿意系统学习新基础', '暂不确定，需要看具体课题'],
  paths: ['学术型硕士', '专业型硕士', '直接攻读博士', unknown],
  goals: ['哪些导师真正研究我感兴趣的问题', '我的经历和能力适合哪些导师', '导师怎样指导、团队怎样合作', '团队有哪些研究资源和发展机会', '哪些团队支持我的就业或深造目标', '我与目标导师之间还存在哪些差距', '尚不明确，希望了解选择范围'],
  career: ['企业就业', '高校或科研机构的研究工作', '公共部门就业', '尚未确定，希望保留选择'],
  priorities: ['学校与学科平台', '研究内容契合', '指导与团队相处', '研究资源与发展机会', '就业与后续深造支持', '培养安排与个人生活', unknown],
  locationMode: ['全国均可', '有地区偏好或限制', '暂不确定'],
  strategy: ['以挑战性目标为主', '挑战与较匹配目标兼顾', '以较匹配、机会相对稳妥的目标为主', '暂不确定，希望系统建议'],
  constraintsMode: ['有必须满足的条件', '暂无硬性条件'],
};
/** Answers that mean "none / not sure": choosing one clears the others. */
export const exclusive = [unknown, '暂无可补充信息', '暂无其他补充', '暂不提供其他材料', '尚未确定，希望保留选择', '尚不明确，希望了解选择范围', '尚未开始'];

export const str = (value: unknown) => typeof value === 'string' ? value.trim() : typeof value === 'number' && Number.isFinite(value) ? String(value) : '';
export const list = (value: unknown) => Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string' && !!item.trim()) : [];
export const obj = (value: unknown): Section => value && typeof value === 'object' && !Array.isArray(value) ? value as Section : {};
export const rows = (value: unknown) => Array.isArray(value) ? value.map(obj) : [];
export const num = (value: unknown) => typeof value === 'number' && Number.isFinite(value) ? value : null;
export const sec = (profile: Profile, key: string) => obj(profile[key]);
/** Stored primary choice; the questionnaire also writes a legacy key for some sections. */
export const primaryOf = (section: Section, legacy: string) => str(section.primary) || str(section[legacy]);

export function emptyProfile(): Profile { return {}; }

const blank = (value: unknown) => value === '' || value === null || value === undefined || (Array.isArray(value) && !value.length);
/** Write a value, but leave an already-empty key alone so an unchanged form creates no new revision. */
export function put(section: Section, key: string, value: unknown) {
  if (blank(value) && blank(section[key])) return;
  section[key] = value;
}

export function scaleMaximum(scale: string) {
  const match = scale.match(/^\s*(\d+(?:\.\d+)?)\s*分制/);
  return match ? match[1] : '';
}

export function sectionEmpty(profile: Profile, key: SectionKey) {
  const b = sec(profile, 'background'), e = sec(profile, 'english'), x = sec(profile, 'experience'), i = sec(profile, 'interests');
  const filled = (section: string, ...keys: string[]) => keys.some(k => { const v = sec(profile, section)[k]; return Array.isArray(v) ? v.length > 0 : v && typeof v === 'object' ? Object.keys(v).length > 0 : !!str(v); });
  switch (key) {
    case 'basic': return !str(b.school) && !str(b.major) && num(b.entry_year) === null && !str(b.qualification) && !filled('application', 'progress', 'notes') && !filled('supplement', 'notes', 'text');
    case 'scores': return num(b.grade_value) === null && num(b.rank) === null && !list(e.languages).length && !Object.keys(obj(e.exams)).length && !str(e.notes);
    case 'experience': return !str(x.status) && !rows(x.projects).length && !rows(x.independent_outcomes).length && !str(x.manual_story) && !filled('skills', 'notes', 'additional_skills', 'details') && !filled('materials', 'notes', 'willing_to_provide');
    case 'interests': return !str(i.clarity) && !list(i.accepted_topics).length && !str(i.custom_topic) && !list(obj(i.future_goal).priority_domains).length && !filled('methods', 'accepted_methods') && !filled('transition', 'cross_scope', 'target_name');
    case 'goals': return !filled('path', 'accepted_paths') && !filled('goal', 'goals') && !filled('career', 'routes', 'notes') && !filled('priorities', 'selected', 'important_factors')
      && !filled('guidance', 'notes', 'style', 'pace', 'support', 'topic_choice', 'boundaries') && !filled('location', 'mode') && !filled('strategy', 'strategy') && !filled('constraints', 'mode', 'description');
  }
}

export type TimelineEntry = { key: string; kind: string; when: string; title: string; detail: string; outcomes: string[]; current: boolean };
const yearOf = (period: string) => period.match(/(?:19|20)\d{2}/g)?.at(-1) || '';

/** Projects and independent outcomes grouped by the latest year in their period text, newest first. */
export function timeline(experience: Section): { year: string; entries: TimelineEntry[] }[] {
  const entries: (TimelineEntry & { year: string })[] = [];
  rows(experience.projects).forEach((p, index) => {
    const period = str(p.period);
    entries.push({ key: `p${index}`, year: yearOf(period), kind: list(p.types)[0] || '经历', when: period,
      title: str(p.name) || str(p.topic) || '未命名经历', detail: [str(p.organization), str(p.role)].filter(Boolean).join(' · ') || str(p.contribution),
      outcomes: rows(p.outcomes).map(o => [str(o.name), str(o.award) || str(o.status)].filter(Boolean).join(' · ')).filter(Boolean), current: /至今|现在|进行中/.test(period) });
  });
  rows(experience.independent_outcomes).forEach((o, index) => {
    const date = str(o.date) || str(o.period);
    entries.push({ key: `o${index}`, year: yearOf(date), kind: str(o.type) || '成果', when: date, title: str(o.name) || '未命名成果',
      detail: [str(o.award) || str(o.level), str(o.status), str(o.authorship), str(o.venue)].filter(Boolean).join(' · ') || str(o.contribution), outcomes: [], current: false });
  });
  const years = [...new Set(entries.map(e => e.year))].sort((a, b) => (b || '0').localeCompare(a || '0'));
  return years.map(year => ({ year, entries: entries.filter(e => e.year === year) }));
}

export type Figure = { label: string; value: string; unit?: string };
/** Big numbers for 成绩与语言: grade, rank, then every exam with a released score. */
export function figures(profile: Profile): { figures: Figure[]; pending: string[] } {
  const b = sec(profile, 'background'), result: Figure[] = [], pending: string[] = [];
  const grade = num(b.grade_value), rank = num(b.rank), cohort = num(b.cohort), scale = str(b.grade_scale);
  if (grade !== null) result.push({ label: '成绩', value: String(grade), unit: scaleMaximum(scale) ? '/' + scaleMaximum(scale) : scale });
  if (rank !== null) result.push({ label: str(b.rank_basis) && str(b.rank_basis) !== '口径待核实' ? str(b.rank_basis).replace(/排名$/, '') + '排名' : '排名', value: String(rank), unit: cohort !== null ? '/' + cohort : '' });
  for (const [name, raw] of Object.entries(obj(sec(profile, 'english').exams))) {
    const exam = obj(raw), label = name === '其他考试' ? str(exam.name) || name : name;
    if (str(exam.status) && str(exam.status) !== '已出成绩') { pending.push(`${label} · ${str(exam.status)}`); continue; }
    if (name === 'GRE' && str(exam.verbal) && str(exam.quantitative)) {
      result.push({ label, value: String(Number(exam.verbal) + Number(exam.quantitative)), unit: str(exam.writing) ? ' AW ' + str(exam.writing) : '' });
    } else if (str(exam.score)) {
      const max = name === '托福' && str(exam.scale) === '6分制' ? '/6' : name === '其他考试' && str(exam.scale) ? ' ' + str(exam.scale) : '';
      result.push({ label, value: str(exam.score), unit: max });
    } else pending.push(`${label} · 成绩未填`);
  }
  return { figures: result, pending };
}
