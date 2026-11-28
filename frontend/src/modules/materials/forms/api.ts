import { ApiError, request } from '../../../shared/http';
import { materialError, type Material, type SourceFile } from '../api';
import type { components } from '../api.generated';

export type FormContent = components['schemas']['FormContent'];
export type FormField = components['schemas']['FormField'];
export type SaveInput = components['schemas']['FormSave'];

export const templates = (application: string, owner: string) => request<SourceFile[]>(`/materials/forms/templates${application ? `?application_id=${application}` : ''}`, { expectedUser: owner });
export const analyze = (body: components['schemas']['AnalyzeWrite'], owner: string) => request<Material>('/materials/forms/analyze', { method: 'POST', body: JSON.stringify(body), expectedUser: owner });
export const save = (id: string, body: SaveInput, owner: string) => request<Material>(`/materials/forms/${id}`, { method: 'PUT', body: JSON.stringify(body), expectedUser: owner });
export function upload(file: File, requestId: string, owner: string) {
  const body = new FormData(); body.append('file', file); body.append('request_id', requestId);
  return request<SourceFile>('/materials/forms/upload', { method: 'POST', body, expectedUser: owner });
}

export function formError(error: unknown) {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = {
      FORM_LONG_FIELD_REQUIRED: '请选择可以修改的长文本格子。',
      FORM_DOC_UNSUPPORTED: '请在 Word 里另存为 .docx 后上传',
      FORM_FORMAT_UNSUPPORTED: '请上传 .docx 或可填写的 PDF。',
      FORM_PDF_NO_FIELDS: '不支持扫描版或没有表单域的 PDF，请上传可填写的 PDF 或 .docx。',
      FORM_NO_FIELDS: '没有找到待填写的格子，请换一份空白报名表。',
      FORM_PARSE_FAILED: '报名表无法读取，请检查文件是否损坏或加密。',
      FORM_TOO_COMPLEX: '报名表过于复杂，请拆分后上传。',
      FORM_FIELD_INVALID: '请检查填写内容的格式、字数和选项。日期请用 YYYY-MM-DD，本科时间请用 YYYY-MM。',
      FORM_DUPLICATE_FIELD_CONFLICT: '同一个资料字段填了不同内容，请核对后保存。',
      FORM_RATE_LIMITED: '操作较频繁，请稍后再试。',
      FORM_OUTPUT_FAILED: '未能填好这份表格，请检查模板后重试。',
      FORM_FIELD_OVERFLOW: '填写内容放不进原表格的格子，请缩短后再保存。',
      FORM_SAVE_REQUIRED: '请先保存并生成文件。',
      MODEL_DAILY_LIMIT: '今天的 AI 使用次数已用完，请明天再试。',
      MODEL_REQUEST_RUNNING: '表格仍在识别，请稍后再试。',
      PROFILE_REVISION_CONFLICT: '个人画像同时有更新。当前填写仍保留，请核对后再次保存。',
      APPLICATION_REVISION_CONFLICT: '表格已保存，申请清单同时有更新，请再次保存完成关联。',
    };
    if (messages[error.code]) return messages[error.code];
  }
  return materialError(error);
}
