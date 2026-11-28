import { request } from '../../../shared/http';
import type { components } from '../api.generated';
import type { Material } from '../api';
import type { Content, TemplateId } from './model';

type Schemas = components['schemas'];
export type Template = Schemas['TemplateRead'];
export type Rendered = Schemas['RenderRead'];
export type Extracted = Schemas['ExtractRead'];

const post = <T>(path: string, body: unknown, signal?: AbortSignal) =>
  request<T>(`/materials/${path}`, { method: 'POST', body: JSON.stringify(body), signal });

export const templates = () => request<Template[]>('/materials/templates');
/** PNG of the fictional sample; needs the workspace header, so it is fetched as a blob, never via <img src>. */
export const templatePreview = (id: TemplateId, signal?: AbortSignal) => request<Blob>(`/materials/templates/${id}/preview`, { responseType: 'blob', signal });
export const render = (content: Content, template: TemplateId, page: number, width: number, signal?: AbortSignal) =>
  post<Rendered>('resume/render', { content, template, page, width }, signal);
export const create = (body: { request_id: string; title?: string; template: TemplateId; content?: Content; source_file_id?: string }) => post<Material>('resume', body);
export const fromProfile = (body: { request_id: string; template: TemplateId }) => post<Material>('resume/from-profile', body);
export const extract = (body: { request_id: string; file_id: string }) => post<Extracted>('resume/extract', body);
export const save = async (id: string, body: { expected_revision: number; title: string; template: TemplateId; content: Content; reviewed: boolean }) => {
  const saved = await request<Material>(`/materials/resume/${id}`, { method: 'PUT', body: JSON.stringify(body) });
  window.dispatchEvent(new Event('yanlu:material-saved'));
  return saved;
};
