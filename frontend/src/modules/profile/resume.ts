import { ApiError, request } from '../../shared/http';
import type { components } from '../materials/api.generated';
import { list, num, obj, rows, scaleMaximum, sec, str, type Profile, type Section } from './model';

export type ResumeFile = components['schemas']['FileRead'];
export const resumeKey = (owner: string | undefined) => ['materials', owner, 'current-resume'] as const;
export const getCurrentResume = (signal?: AbortSignal, expectedUser?: string) => request<ResumeFile | null>('/materials/current-resume', { signal, expectedUser });
export const markCurrentResume = (fileId: string, expectedUser: string) =>
  request<ResumeFile>('/materials/current-resume', { method: 'PUT', body: JSON.stringify({ file_id: fileId }), expectedUser });
export const resumeAccept = '.pdf,.docx,.txt';
const maxBytes = 5 * 1024 * 1024;

function checkResume(file: File) {
  if (file.size > maxBytes) throw new Error('简历需小于 5 MB。');
  if (!/\.(pdf|docx|txt)$/i.test(file.name)) throw new Error('请上传 PDF、Word 或 TXT 文件。');
}

/** Stores the file in the materials file store and marks it as the current resume of `expectedUser`. */
export function uploadResume(file: File, expectedUser: string) {
  checkResume(file);
  const body = new FormData();
  body.append('file', file);
  body.append('current_resume', 'true');
  return request<ResumeFile>('/materials/files', { method: 'POST', body, expectedUser });
}

/** Makes `file` the current resume of `user`, the account the operation started under. Every request names
 * that account, and nothing more is sent once `live()` turns false (page left or account changed).
 * Returns null when stopped. Choosing a file already stored (looked up by content, cached in `known` as
 * hash → file id) only moves the current mark instead of storing another copy. */
export async function keepCurrentResume(file: File, user: string, known: Map<string, string>, live: () => boolean) {
  checkResume(file);
  const hash = await fileHash(file);
  if (!live()) return null;
  const current = await getCurrentResume(undefined, user);
  if (current?.sha256 === hash) { known.set(hash, current.id); return current; }
  if (!known.has(hash)) {
    // Stored before this page was opened (another session or the 申请材料 page): find it by content.
    if (!live()) return null;
    const files = await request<ResumeFile[]>('/materials/files', { expectedUser: user });
    const match = files.find(item => item.sha256 === hash);
    if (match) known.set(hash, match.id);
  }
  const stored = known.get(hash);
  if (stored) {
    if (!live()) return null;
    try { return await markCurrentResume(stored, user); }
    catch (problem) { if (!(problem instanceof ApiError && problem.status === 404)) throw problem; known.delete(hash); }
  }
  if (!live()) return null;
  const record = await uploadResume(file, user);
  known.set(hash, record.id);
  return record;
}

export function uploadError(error: unknown) {
  if (error instanceof ApiError) {
    if (error.status === 413) return '简历需小于 5 MB。';
    if (error.code === 'FILE_LIMIT_REACHED') return '文件已达上限，请先在申请材料中删除旧文件。';
    if (error.status === 422) return '无法读取这个文件，请换成 PDF 或 Word。';
    if (error.status === 401) return '登录已过期，请重新登录。';
  }
  return error instanceof Error && !(error instanceof ApiError) ? error.message : '上传没有成功，请稍后重试。';
}

/** SHA-256 of a local file, to skip re-uploading the resume that is already current. */
export async function fileHash(file: File) {
  const digest = await crypto.subtle.digest('SHA-256', await file.arrayBuffer());
  return Array.from(new Uint8Array(digest), byte => byte.toString(16).padStart(2, '0')).join('');
}

/* ---------- 从简历补全: parse-resume facts → proposals the user confirms ---------- */

export type Facts = Record<string, unknown>;
export type FillSection = 'basic' | 'scores' | 'experience';
export type Proposal = { id: string; label: string; value: string; current: string; apply: (profile: Profile) => void };

const examKey = (type: string) =>
  /六级|CET-?6/i.test(type) ? '六级' : /四级|CET-?4/i.test(type) ? '四级' : /雅思|IELTS/i.test(type) ? '雅思'
    : /托福|TOEFL/i.test(type) ? '托福' : /GRE/i.test(type) ? 'GRE' : type.trim();
const positive = (value: unknown) => { const n = Number(str(value)); return str(value) && Number.isInteger(n) && n >= 1 ? n : null; };
const edit = (profile: Profile, key: string, change: (section: Section) => void) => { const next = { ...sec(profile, key) }; change(next); profile[key] = next; };

/** Values the resume can fill for one section. Mirrors the questionnaire's own 确认并填入 mapping. */
export function proposals(facts: Facts, profile: Profile, section: FillSection): Proposal[] {
  const b = sec(profile, 'background'), result: Proposal[] = [];
  if (section === 'basic') {
    for (const [key, label] of [['school', '本科院校'], ['major', '本科专业']] as const)
      if (str(facts[key])) result.push({ id: key, label, value: str(facts[key]), current: str(b[key]), apply: p => edit(p, 'background', s => { s[key] = str(facts[key]); }) });
  }
  if (section === 'scores') {
    const grade = Number(str(facts.grade_value)), scale = str(facts.grade_scale), maximum = scaleMaximum(scale);
    if (str(facts.grade_value) && scale && Number.isFinite(grade) && grade >= 0 && (!maximum || grade <= Number(maximum)))
      result.push({ id: 'grade', label: '成绩', value: `${grade}（${scale}）`, current: num(b.grade_value) === null ? '' : `${b.grade_value}（${str(b.grade_scale)}）`,
        apply: p => edit(p, 'background', s => { s.grade_value = grade; s.grade_scale = scale; }) });
    const rank = positive(facts.rank), cohort = positive(facts.cohort);
    if (rank !== null && cohort !== null && rank <= cohort)
      result.push({ id: 'rank', label: '排名', value: `${rank} / ${cohort}${str(facts.rank_basis) ? '（' + str(facts.rank_basis) + '）' : ''}`,
        current: num(b.rank) === null ? '' : `${b.rank} / ${b.cohort}`,
        apply: p => edit(p, 'background', s => { s.rank = rank; s.cohort = cohort; s.rank_basis = str(facts.rank_basis) || '口径待核实'; }) });
    const exams = obj(sec(profile, 'english').exams);
    rows(facts.english).forEach((v, index) => {
      const type = str(v.type); if (!type) return;
      const key = examKey(type), current = obj(exams[key]);
      result.push({ id: `english:${index}`, label: key, value: [str(v.score) || '分数未提供', str(v.scale)].filter(Boolean).join(' '), current: str(current.score),
        apply: p => edit(p, 'english', s => {
          s.exams = { ...obj(s.exams), [key]: { ...v, type: key, status: str(v.score) ? '已出成绩' : '成绩待出' } };
          const language = str(v.language) || '英语';
          s.languages = [...new Set([...list(s.languages).filter(l => l !== '暂无可补充信息'), language])];
        }) });
    });
  }
  if (section === 'experience') {
    const names = new Set(rows(sec(profile, 'experience').projects).map(p => str(p.name)));
    rows(facts.experiences).forEach((v, index) => {
      if (!str(v.name)) return;
      result.push({ id: `experience:${index}`, label: '经历', value: [str(v.name), str(v.role), str(v.period)].filter(Boolean).join(' · '), current: names.has(str(v.name)) ? '已有同名经历' : '',
        apply: p => edit(p, 'experience', s => {
          const projects = rows(s.projects);
          if (!projects.some(x => str(x.name) === str(v.name)))
            s.projects = [...projects, { ...v, id: crypto.randomUUID(), outcome_status: rows(v.outcomes).length ? '有，补充成果' : '暂不补充' }];
          s.status = '有相关经历或成果';
        }) });
    });
  }
  return result;
}
