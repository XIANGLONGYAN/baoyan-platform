import type { components } from '../profile-intake/api.generated';
import type { components as Materials } from '../materials/api.generated';
import { request } from '../../shared/http';
import { list, obj, str } from './model';

export type Basic = components['schemas']['Basic'];
export type ResumeRecord = components['schemas']['ResumeRecord'];
export type Recognition = Materials['schemas']['RecognitionRead'];
export type FileRecord = Materials['schemas']['FileRead'];
export type FileFolder = Materials['schemas']['FolderRead'];
export const foldersKey = (owner: string) => ['materials', owner, 'file-folders'] as const;
export const getFolders = (signal: AbortSignal, owner: string) => request<FileFolder[]>('/materials/files/folders', { signal, expectedUser: owner });
export const categories: Record<ResumeRecord['category'], string> = {
  education: '教育与成绩', language: '语言考试', research: '科研经历', project: '项目与实践', publication: '论文与成果',
  competition: '竞赛获奖', honor: '奖学金与荣誉', skill: '技能与证书', internship: '实习', student_work: '学生工作',
};
export const folders: Record<FileRecord['category'], string> = {
  award_certificate: '获奖证书', transcript: '成绩与排名', language_score: '语言成绩', resume: '简历', other: '其他',
};
export const emptyBasic: Basic = { name: '', phone: '', email: '', undergraduate_start: '', undergraduate_end: '', entry_year: null,
  qualification: '', application_progress: [], gender: '', birth_date: '', ethnicity: '', political_status: '', id_number: '' };
export const newRecord = (category: ResumeRecord['category']): ResumeRecord => ({ id: crypto.randomUUID(), category, name: '', role: '', organization: '',
  start_month: '', end_month: '', description: [], level: '', featured: false, featured_order: 0, file_ids: [], source_key: '', details: category === 'publication' ? { type: '论文' } : {} });
export const filesKey = (owner: string | undefined) => ['materials', owner, 'profile-files'] as const;
export const getFiles = (signal: AbortSignal, owner: string) => request<FileRecord[]>('/materials/files', { signal, expectedUser: owner });
export const saveBasic = (basic: Basic, revision: number, id: string, owner: string) => request<components['schemas']['ProfileRead']>('/profile-intake/basic', {
  method: 'PUT', body: JSON.stringify({ basic, expected_revision: revision, request_id: id }), expectedUser: owner,
});
export const saveRecord = (record: ResumeRecord, revision: number, id: string, owner: string) => request<components['schemas']['ProfileRead']>(`/profile-intake/records/${record.id}`, {
  method: 'PUT', body: JSON.stringify({ record, expected_revision: revision, request_id: id }), expectedUser: owner,
});
export const deleteRecord = (record: ResumeRecord, revision: number, id: string, owner: string) => request<components['schemas']['ProfileRead']>(`/profile-intake/records/${record.id}`, {
  method: 'DELETE', body: JSON.stringify({ expected_revision: revision, request_id: id }), expectedUser: owner,
});
export const period = (record: ResumeRecord) => {
  const raw = str(obj(record.details).period) || str(obj(record.details).date);
  return [record.start_month, record.end_month || (record.start_month && /至今|现在|进行中/.test(raw) ? '至今' : '')].filter(Boolean).join(' — ') || raw;
};
export const recordPoints = (record: ResumeRecord) => [...new Set([
  ...(record.description ?? []), ...list(obj(record.details).additional_skills), ...list(obj(record.details).languages),
].filter(Boolean))];
