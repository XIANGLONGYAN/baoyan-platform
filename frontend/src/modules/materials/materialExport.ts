import { request } from '../../shared/http';
import type { Material } from './api';
import type { Draft } from './useMaterialSave';
import * as hub from './hubApi';

export const materialFormats = (draft: Draft): string[][] => draft.plan ? [['download', '下载']] : draft.form ? [[draft.form.format, '下载']] : draft.ppt_content ? [['pptx', '导出 PPTX'], ['pdf', '导出 PDF']] : [['pdf', '导出 PDF'], ['docx', '导出 Word']];

export async function downloadMaterial(record: Material, plan: hub.Plan | null, format: string, owner: string, active: () => boolean) {
  let path = `documents/${record.id}/export/${format}?revision=${record.revision}`, name = `${record.title}.${format}`;
  if (record.submission_plan_id && plan) {
    const built = await hub.build({ request_id: crypto.randomUUID(), plan_id: record.submission_plan_id, format: plan.format }, owner);
    path = `submission/exports/${built.id}/download`; name = built.filename;
  }
  const blob = await request<Blob>(`/materials/${path}`, { expectedUser: owner, responseType: 'blob' });
  if (!active()) return;
  const url = URL.createObjectURL(blob), anchor = document.createElement('a');
  anchor.href = url; anchor.download = name; anchor.click(); setTimeout(() => URL.revokeObjectURL(url), 3000);
}
