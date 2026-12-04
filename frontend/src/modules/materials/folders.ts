import { ApiError, request } from '../../shared/http';
import type { MaterialSummary, SourceFile } from './api';
import type { FileFolder } from '../profile/portfolio';

// Integration contract from BRIEF-common. Replace these additive types with generated
// schemas when the backend change lands; never edit api.generated.ts by hand.
export type MaterialFolder = Omit<FileFolder, 'system_key' | 'file_count' | 'item_count'> & { system_key?: string | null; item_count?: number };
export type FolderItem = { kind: 'document' | 'file'; id: string; title: string; material_kind?: MaterialSummary['kind']; filename?: string; media_type?: string; bytes?: number; revision?: number; reviewed?: boolean; updated_at: string };
export const materialFoldersKey = (owner: string) => ['materials', owner, 'folders'] as const;
export const folderItemsKey = (owner: string, id: string) => ['materials', owner, 'folder-items', id] as const;
export async function readFolders(owner: string, signal: AbortSignal) {
  try { return { folders: await request<MaterialFolder[]>('/materials/folders', { expectedUser: owner, signal }), legacy: false }; }
  catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error;
    const folders = await request<FileFolder[]>('/materials/files/folders', { expectedUser: owner, signal });
    // A display-only grouping of existing documents while the new service is unavailable.
    return { folders: [{ id: '', name: '做好的材料', kind: 'system' as const, system_key: 'documents', sort_order: -1, created_at: '' }, ...folders], legacy: true };
  }
}
export async function readItems(owner: string, folder: MaterialFolder, legacy: boolean, signal: AbortSignal): Promise<FolderItem[]> {
  if (!legacy) return request(`/materials/folders/${folder.id}/items`, { expectedUser: owner, signal });
  if (folder.system_key === 'documents') {
    const docs = await request<MaterialSummary[]>('/materials/documents', { expectedUser: owner, signal });
    return docs.map(d => ({ kind: 'document', id: d.id, title: d.title, material_kind: d.kind, revision: d.revision, reviewed: d.reviewed, updated_at: d.updated_at }));
  }
  const files = await request<SourceFile[]>('/materials/files', { expectedUser: owner, signal });
  return files.filter(f => f.folder_id === folder.id).map(f => ({ kind: 'file', id: f.id, title: f.filename, filename: f.filename, media_type: f.media_type, bytes: f.bytes, updated_at: (f as SourceFile & { updated_at?: string; created_at?: string }).updated_at || (f as SourceFile & { created_at?: string }).created_at || '' }));
}
export function folderError(error: unknown) {
  if (error instanceof ApiError && error.status === 404) return '文件夹服务尚未更新，请稍后重试。';
  if (error instanceof ApiError && error.code === 'FOLDER_NAME_EXISTS') return '已有同名文件夹，请换一个名称。';
  return '操作没有成功，请稍后重试。';
}
