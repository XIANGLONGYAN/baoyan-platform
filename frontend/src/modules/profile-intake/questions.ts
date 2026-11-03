import type { StudentProfile } from './api';

export type Key = keyof StudentProfile;
type Field = { key: string; label: string; kind: 'text' | 'textarea' | 'number' | 'select' | 'multi' | 'list'; options?: string[]; hint?: string; min?: number; max?: number };
export type Question = { key: Key; title: string; hint: string; optional?: boolean; fields: Field[] };
const multi = (key: string, label: string, options: string[]): Field => ({ key, label, kind: 'multi', options });
const select = (key: string, label: string, options: string[]): Field => ({ key, label, kind: 'select', options });
const notes = (label: string): Field => ({ key: 'notes', label, kind: 'textarea' });

export const questions: Question[] = [
  { key: 'application', title: '申请进展到哪一步了？', hint: '记录已经发生或正在进行的事情，不确定也可以如实保留。', fields: [multi('progress', '当前申请进展', ['提前了解与准备', '准备夏令营', '参加夏令营', '准备预推免', '参加预推免', '已联系导师', '已有接收意向', '尚不确定']), notes('联系记录或进展补充（选填）')] },
  { key: 'path', title: '你考虑哪些升学路径？', hint: '可以接受多种路径；尚未决定时不必强行选择。', fields: [multi('accepted_paths', '可接受的升学路径', ['学术硕士', '专业硕士', '直接攻博', '硕博连读', '尚不确定']), { key: 'primary', label: '目前首选（选填）', kind: 'text' }] },
  { key: 'goal', title: '你希望获得什么帮助？', hint: '选择这次服务需要重点回答的问题。', fields: [multi('goals', '希望获得的帮助', ['探索研究方向', '发现适合的导师', '了解导师研究', '比较候选导师', '分析能力准备与差距', '了解申请流程', '其他帮助']), { key: 'primary', label: '最想解决的问题（选填）', kind: 'text' }] },
  { key: 'background', title: '先了解你的学习背景', hint: '必填项是本科院校、专业、申请入学年份和推免资格状态。成绩与排名可以暂不提供。', fields: [
    { key: 'school', label: '本科院校', kind: 'text' }, { key: 'major', label: '本科专业', kind: 'text' }, { key: 'entry_year', label: '申请入学年份', kind: 'number', min: 2000, max: 2100 },
    select('qualification', '推免资格状态', ['已确认获得', '尚未确认，较有把握', '处于边缘，需要争取', '不了解规则', '暂不具备，提前规划']),
    { key: 'rank', label: '本人排名（选填）', kind: 'number', min: 1 }, { key: 'cohort', label: '排名总人数（选填）', kind: 'number', min: 1 },
    select('rank_basis', '排名口径（选填）', ['专业成绩排名', '专业综合排名', '其他口径', '口径待核实']),
    { key: 'grade_value', label: '成绩（选填）', kind: 'number', min: 0 }, { key: 'grade_scale', label: '计分制（与成绩同时填写）', kind: 'text', hint: '例如 4分制、5分制、100分制。' }] },
  { key: 'english', title: '你有哪些外语能力与考试记录？', hint: '成绩、计分制、日期和能力自评分别写清；成绩没出来也可以注明。', fields: [multi('languages', '外语信息', ['英语', '日语', '其他外语', '暂无可补充信息']), notes('考试记录与能力自评（选填）')] },
  { key: 'experience', title: '哪些经历最能代表你的能力？', hint: '课程论文、调查报告、作品和实践都可以。写清自己的贡献，不只罗列成果名称。', fields: [select('status', '代表经历状态', ['有相关经历或成果', '暂无相关经历', '稍后补充']), { key: 'manual_story', label: '做了什么、自己负责什么、有何结果', kind: 'textarea', hint: '有经历时至少写10个字；没有经历不会自动解释为能力不足。' }] },
  { key: 'skills', title: '还有哪些技能值得补充？', hint: '项目里已经说明的技能不用重复。', optional: true, fields: [notes('补充技能（选填）')] },
  { key: 'interests', title: '你希望研究什么？', hint: '未来想做的事与过去做过的事分别记录。不明确时可以保留探索状态。', fields: [select('clarity', '方向明确程度', ['有明确方向', '有大致兴趣', '还没有想法']), { key: 'custom_topic', label: '希望研究的问题或方向', kind: 'textarea' }, { key: 'accepted_topics', label: '其他可接受方向（每行一项，选填）', kind: 'list' }] },
  { key: 'methods', title: '你愿意长期从事哪些研究活动？', hint: '方法偏好不代表已经掌握；实际能力仍从经历中判断。', fields: [multi('accepted_methods', '可接受的研究方法', ['理论分析', '编程与算法', '数据分析', '实验研究', '文献研究', '访谈与田野调查', '设计与创作', '临床或专业实践', '尚不确定']), { key: 'primary', label: '最希望为主的方法（选填）', kind: 'text' }] },
  { key: 'transition', title: '你愿意转向新的研究领域吗？', hint: '跨专业意愿由你决定，不根据本科专业自动限定。', fields: [select('cross_scope', '跨专业意向', ['优先本专业相关方向', '接受相近或交叉领域', '想跨到其他学科', '尚不确定']), { key: 'target_name', label: '希望转向的学科或领域（跨学科时填写）', kind: 'text' }] },
  { key: 'career', title: '你更倾向怎样的长期发展？', hint: '现在的想法可以以后再调整，不作为导师事实或就业保证。', fields: [multi('routes', '长期发展意向', ['学术科研', '企业研发', '公共部门', '专业实践', '先读研再决定', '尚不确定']), notes('长期发展补充（选填）')] },
  { key: 'priorities', title: '选择学校和导师，你最看重什么？', hint: '这里记录偏好。只有后面明确确认的条件才作为硬性限制。', fields: [multi('selected', '关注因素', ['研究契合', '能力成长', '学校与平台', '指导与团队', '地区与生活', '发展与就业', '尚未分出主次']), { key: 'primary', label: '首要因素（选填）', kind: 'text' }] },
  { key: 'guidance', title: '你希望获得怎样的指导？', hint: '描述实际需求，不通过团队大小或职称猜测指导方式。', optional: true, fields: [notes('指导需求（选填）')] },
  { key: 'location', title: '哪些地区在你的考虑范围内？', hint: '优先地区与必须满足的限制分开。未选择不等于排斥。', fields: [select('mode', '地区偏好', ['地区不限', '有优先地区', '尚不确定']), { key: 'preferred_regions', label: '优先地区（每行一项，选填）', kind: 'list' }, notes('地区偏好补充（选填）')] },
  { key: 'strategy', title: '你希望如何安排申请难度？', hint: '记录申请倾向，不产生录取概率或接收承诺。', fields: [select('strategy', '申请策略', ['稳妥优先', '均衡安排', '愿意探索更高目标', '尚不确定'])] },
  { key: 'constraints', title: '有哪些条件必须满足？', hint: '只有这里明确确认的要求才是硬性限制。是否满足仍需后续有据核验。', fields: [select('mode', '硬性条件', ['暂无限制', '有必须满足的条件', '尚未确定']), { key: 'description', label: '具体必须满足的条件', kind: 'textarea' }] },
  { key: 'materials', title: '还有哪些材料可以帮助我们理解你？', hint: '本次接入先记录材料类型和待补信息，简历解析尚未迁移。无需在这里粘贴联系方式。', optional: true, fields: [notes('可补充材料（选填）')] },
  { key: 'supplement', title: '还有什么需要我们知道？', hint: '补充特殊情况或前面没有覆盖的需求。', optional: true, fields: [notes('其他补充（选填）')] },
];

// Imported structured fields are shown alongside editable fields, never silently discarded.
export function normalizeImport(value: unknown): StudentProfile {
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new Error('不是有效的画像文件。');
  const root = value as Record<string, unknown>;
  const data = root.data && typeof root.data === 'object' ? root.data as Record<string, unknown> : undefined;
  const envelope = data?.profile && typeof data.profile === 'object' ? data.profile as Record<string, unknown> : root;
  const student = envelope.student_profile;
  if (!student || typeof student !== 'object' || Array.isArray(student)) throw new Error('文件缺少 student_profile。请导入原问卷下载的画像 JSON。');
  const source = student as Record<string, unknown>;
  if (Object.keys(source).some(key => !questions.some(q => q.key === key))) throw new Error('画像包含未识别的章节，请检查文件版本。');
  const unconfirmed = new Set(['unconfirmed_ai_suggestions', 'catalog_ai', 'ai', 'direction_conversation', 'model_usage']);
  function confirmedFields(value: unknown): unknown {
    if (Array.isArray(value)) return value.map(confirmedFields);
    if (value && typeof value === 'object') return Object.fromEntries(Object.entries(value).filter(([key]) => !unconfirmed.has(key)).map(([key, v]) => [key, confirmedFields(v)]));
    return value;
  }
  const result = confirmedFields(Object.fromEntries(questions.map(q => [q.key, source[q.key] ?? {}]))) as StudentProfile;
  for (const section of Object.values(result)) if (!section || typeof section !== 'object' || Array.isArray(section)) throw new Error('画像章节格式不正确。');
  // Old exports use null for unknown text/objects. Normalize absence, never invent facts.
  for (const question of questions) {
    const section = result[question.key] as Record<string, unknown>;
    for (const field of question.fields) if (section[field.key] === null) section[field.key] = field.kind === 'number' ? null : ['multi', 'list'].includes(field.kind) ? [] : '';
  }
  for (const [key, field] of [['interests', 'future_goal'], ['transition', 'target_discipline'], ['constraints', 'hard_constraints']] as const) {
    const section = result[key] as Record<string, unknown>;
    if (section[field] === null) section[field] = {};
  }
  const experience = result.experience as Record<string, unknown>;
  for (const key of ['projects', 'independent_outcomes']) if (experience[key] === null) experience[key] = [];
  const background = result.background as Record<string, unknown>;
  for (const key of ['entry_year', 'rank', 'cohort', 'grade_value']) {
    const v = background[key];
    if (v === '' || v === null || v === undefined) background[key] = null;
    else if (typeof v === 'string') {
      if (!v.trim() || !Number.isFinite(Number(v))) throw new Error('背景数值格式不正确。');
      background[key] = Number(v);
    }
  }
  return result;
}
