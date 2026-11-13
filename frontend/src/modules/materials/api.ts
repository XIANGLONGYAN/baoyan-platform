import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';

export type Material = components['schemas']['DocumentRead'];
export type MaterialSummary = components['schemas']['DocumentSummary'];
export type SourceFile = components['schemas']['FileRead'];
export type Kind = components['schemas']['DocumentWrite']['kind'];
export type GenerateInput = components['schemas']['GenerateWrite'];
export const kinds: Record<Kind, string> = { resume: '学术简历', statement: '个人陈述', introduction: '自我介绍', research_plan: '研究计划', outreach: '套磁邮件', recommender_brief: '推荐人事实提纲', presentation: '介绍与答辩提纲' };
export const capabilities = () => request<components['schemas']['Capabilities']>('/materials/capabilities');
export const files = () => request<SourceFile[]>('/materials/files');
export const materials = () => request<MaterialSummary[]>('/materials/documents');
export const material = (id: string) => request<Material>(`/materials/documents/${id}`);
export const versions = (id: string) => request<MaterialSummary[]>(`/materials/documents/${id}/versions`);
export const version = (id: string, revision: number) => request<Material>(`/materials/documents/${id}/versions/${revision}`);
export const generate = (payload: GenerateInput) => request<Material>('/materials/generate', { method: 'POST', body: JSON.stringify(payload) });
export const create = (kind: Kind) => request<Material>('/materials/documents', { method: 'POST', body: JSON.stringify({ kind, title: kinds[kind], body: '' }) });
export const edit = async (id: string, payload: components['schemas']['EditWrite']) => {
  const saved = await request<Material>(`/materials/documents/${id}`, { method: 'PATCH', body: JSON.stringify(payload) });
  window.dispatchEvent(new Event('yanlu:material-saved'));
  return saved;
};
export const remove = (id: string) => request<void>(`/materials/documents/${id}`, { method: 'DELETE' });
export const removeFile = (id: string) => request<void>(`/materials/files/${id}`, { method: 'DELETE' });
export const upload = (file: File) => { const body = new FormData(); body.append('file', file); return request<SourceFile>('/materials/files', { method: 'POST', body }); };

export async function download(path: string, name: string) {
  const blob = await request<Blob>(`/materials/${path}`, { responseType: 'blob' });
  const url = URL.createObjectURL(blob);
  const anchor = document.createElement('a');
  anchor.href = url; anchor.download = name; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 3000);
}

export function materialError(error: unknown) {
  if (error instanceof ApiError) {
    const messages: Record<string, string> = {
      MODEL_NOT_CONFIGURED: '智能生成尚未配置。你可以先上传文件或手动新建材料。',
      MODEL_UNAVAILABLE: '模型暂时无法完成生成，可以先手动编辑或稍后重试。',
      MODEL_QUOTA: '模型额度或请求频率受限，请联系管理员检查。',
      MODEL_UNSUPPORTED_CAPABILITY: '草稿把方法意向写成了已有能力，修正后仍未通过检查，未保存。请核对画像或手动编辑。',
      MODEL_INVALID_RESULT: '本次模型输出未通过格式或事实编号检查，没有保存为材料。请重试。',
      PROFILE_NOT_FOUND: '请先到研究画像确认一版资料，再使用智能生成。',
      DOCUMENT_REVISION_CONFLICT: '这份材料已在其他页面更新。当前编辑仍保留，请先复制备份，再重新读取最新版本。',
      MATERIAL_REQUEST_CONFLICT: '本次请求编号已用于其他内容，请重新发起生成。',
      GENERATION_IN_PROGRESS: '你的材料仍在生成，请稍后刷新材料列表，避免重复提交。',
      GENERATION_INTERRUPTED: '上一次生成已中断，请重新发起生成。',
      GENERATION_NOT_REPLAYABLE: '原生成结果已删除，请重新生成一份。',
      FILE_TEXT_UNAVAILABLE: '选中附件未读取到文字。请先取消该附件或补充可读文本；可先从“按页图读取”生成识别稿，再选择该文本。',
      FILE_PARSE_FAILED: '文件无法读取。请使用未加密的PDF、DOCX、PPTX或UTF-8文本，并控制在80页以内。',
      FILE_TOO_LARGE: '文件超过5MB，请压缩后再上传。',
      PDF_GLYPH_UNSUPPORTED: '正文含当前PDF字体未覆盖的字符。可先导出DOCX，或替换特殊符号后再导出PDF。',
      FILE_LIMIT_REACHED: '文件库已达到100份，请先删除不再使用的原文件。',
      MATERIAL_CONTEXT_TOO_LARGE: '资料文字过多，请减少附件或简化画像中的长文本。',
    };
    if (messages[error.code]) return messages[error.code];
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 404) return '材料或原文件不存在，可能已删除。请刷新列表。';
    if (error.status === 413) return '内容超过单次保存上限，请减少文本后重试。';
    if (error.status === 422) return '请检查文件格式、标题和正文长度。';
  }
  return '暂时连接不上工作台。当前编辑仍保留，重新连接后可继续保存。';
}
