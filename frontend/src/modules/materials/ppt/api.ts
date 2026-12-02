import { ApiError, request } from '../../../shared/http';
import type { components } from '../api.generated';
import type { Material } from '../api';
import { materialError } from '../api';

type Schemas = components['schemas'];
export type Slide = Schemas['Slide'] & { id: string };
export type Content = { slides: Slide[] };
export type TemplateId = Schemas['PptRender']['template'] & string;
export type Rendered = Schemas['PptRendered'];
export type Create = Schemas['PptCreate'];
export type Generate = Schemas['PptGenerate'];
export type Save = Schemas['PptSave'];
export { pptNames as names } from '../templateRegistry';
import { pptNames as names } from '../templateRegistry';
export const isTemplate = (value: unknown): value is TemplateId => typeof value === 'string' && Object.hasOwn(names, value);
const post = <T>(path: string, body: unknown, expectedUser: string, signal?: AbortSignal) =>
  request<T>(`/materials/ppt${path}`, { method: 'POST', body: JSON.stringify(body), expectedUser, signal });
export const create = (body: Create, owner: string) => post<Material>('', body, owner);
export const generate = (body: Generate, owner: string) => post<Material>('/from-profile', body, owner);
export const revise = (body: Schemas['PptRevise'], owner: string) => post<Schemas['PptAssisted']>('/revise', body, owner);
export const render = (body: Schemas['PptRender'], owner: string, signal: AbortSignal) => post<Rendered>('/render', body, owner, signal);
export const save = (id: string, body: Save, owner: string) => request<Material>(`/materials/ppt/${id}`, { method: 'PUT', body: JSON.stringify(body), expectedUser: owner });
export const preview = (id: TemplateId, signal: AbortSignal) => request<Blob>(`/materials/ppt/templates/${id}/preview`, { responseType: 'blob', signal });
export const blankSlide = (): Slide => ({ id: crypto.randomUUID(), layout: 'bullets', title: '', bullets: [], notes: '' });
export function normalize(content: Content): Content {
  return { slides: content.slides.map(slide => ({ ...slide, layout: slide.layout ?? 'bullets', title: slide.title ?? '', bullets: slide.bullets ?? [], notes: slide.notes ?? '' })) };
}
export function message(error: unknown): string {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = {
      PPT_UNSUPPORTED_FACT: '输出包含个人画像中没有的事实，请核对后重试。',
      PPT_LAYOUT_OVERFLOW: '这页内容排不下，请减少要点或拆成两页。',
      PPT_AI_IN_PROGRESS: 'PPT 正在生成或修改，请稍后查看。',
      PPT_AI_LIMIT_REACHED: '今天的 AI 请求次数已用完，请明天再试。',
      PPT_AI_BUSY: 'AI 暂时繁忙，请稍后重试。',
      PPT_AI_INTERRUPTED: '上次生成已中断，请重新发送。',
      PPT_KIND_REQUIRED: '这份材料不是结构化 PPT。',
      PPT_SLIDE_NOT_FOUND: '这页已不存在，请重新选择。',
      CHECKLIST_ITEM_NOT_FOUND: '关联的材料清单项已不存在，请返回申请检查。',
      PDF_GLYPH_UNSUPPORTED: '内容含字体未覆盖的字符，请替换特殊符号后重新导出。',
    };
    if (messages[error.code]) return messages[error.code];
  }
  return materialError(error);
}
