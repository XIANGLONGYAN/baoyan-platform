import { request } from '../../../shared/http';
import type { components } from '../api.generated';
import { normalize, type Content } from './model';
import type { Assist } from './changes';

export * from './changes';
type Schemas = components['schemas'];

const post = (path: string, body: unknown) => request<Schemas['AssistRead']>(`/materials/resume/${path}`, { method: 'POST', body: JSON.stringify(body) });
export const revise = (body: { request_id: string; document_id: string; content: Content; instruction: string; section_id?: string | null }) => post('revise', body);
export const review = (body: { request_id: string; document_id: string; content: Content; application_id?: string | null }) => post('review', body);

export function fromResult(kind: Assist['kind'], ask: string, base: Content, result: Schemas['AssistRead']): Assist {
  return { kind, ask, base, proposal: normalize(result.content), changes: result.changes, summary: result.summary ?? '',
    dropped: result.dropped ?? [], issues: result.issues ?? [], decisions: {} };
}
