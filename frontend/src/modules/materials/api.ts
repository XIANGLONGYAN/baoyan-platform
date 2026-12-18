import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';

export type Material = components['schemas']['DocumentRead'];
export type MaterialSummary = components['schemas']['DocumentSummary'];
export type SourceFile = components['schemas']['FileRead'];
export type Kind = components['schemas']['DocumentWrite']['kind'];
export type GenerateInput = components['schemas']['GenerateWrite'];
export const kinds: Record<Kind, string> = { resume: '简历', statement: '个人陈述', introduction: '自我介绍', research_plan: '研究计划', outreach: '套磁邮件', recommender_brief: '推荐人事实提纲', presentation: 'PPT', custom: '其他', application_form: '申请表', submission_package: '提交文件包' };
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
export type CopyInput = components['schemas']['CopyWrite'];
export type PackageInput = components['schemas']['PackageWrite'];
export type PackageItem = components['schemas']['PackageItem'];
export type MaterialPackage = components['schemas']['PackageRead'];
export const copyMaterial = (id: string, payload: CopyInput) => request<Material>(`/materials/documents/${id}/copies`, { method: 'POST', body: JSON.stringify(payload) });
export const pdfPreview = (id: string, revision: number, page: number) => request<components['schemas']['PdfPreview']>(`/materials/documents/${id}/preview?revision=${revision}&page=${page}`);
export const packages = () => request<MaterialPackage[]>('/materials/packages');
export const createPackage = (payload: PackageInput) => request<MaterialPackage>('/materials/packages', { method: 'POST', body: JSON.stringify(payload) });
export const removePackage = (id: string) => request<void>(`/materials/packages/${id}`, { method: 'DELETE' });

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
      SMART_UNSUPPORTED_FACT: '生成内容含资料里没有的事实，请补充履历或手动编辑。',
      SUBMISSION_SIZE_LIMIT: '压缩后仍超过学校的大小限制，请调整选取内容后重新生成。',
      SUBMISSION_FILE_REQUIRES_ZIP: '所选文件无法合并为 PDF，请使用 ZIP 导出。',
      SUBMISSION_INVALID_PLAN: '提交计划含不可用的材料，没有制作文件，请重新生成。',
      SUBMISSION_IN_PROGRESS: '本次处理仍在进行，请稍后重试。',
      SUBMISSION_EMPTY: '还没有可导出的材料。',
      SUBMISSION_BUILD_FAILED: '提交文件制作失败，请调整选取内容后重试。',
      APPLICATION_REVISION_CONFLICT: '申请已在其他页面更新，请刷新后重试。',
      MODEL_NOT_CONFIGURED: '智能生成暂不可用，请稍后重试。',
      MODEL_UNAVAILABLE: '模型暂时无法完成生成，可以先手动编辑或稍后重试。',
      MODEL_QUOTA: '模型额度或请求频率受限，请联系管理员检查。',
      MODEL_UNSUPPORTED_CAPABILITY: '草稿把方法意向写成了已有能力，修正后仍未通过检查，未保存。请核对个人画像或手动编辑。',
      MODEL_INVALID_RESULT: '本次模型输出未通过格式或事实编号检查，没有保存为材料。请重试。',
      PROFILE_NOT_FOUND: '先完善个人画像。',
      DOCUMENT_REVISION_CONFLICT: '这份材料已在其他页面更新。当前编辑仍保留，请先复制备份，再重新读取最新版本。',
      MATERIAL_REQUEST_CONFLICT: '本次请求编号已用于其他内容，请重新发起生成。',
      GENERATION_IN_PROGRESS: '你的材料仍在生成，请稍后刷新材料列表，避免重复提交。',
      GENERATION_INTERRUPTED: '上一次生成已中断，请重新发起生成。',
      GENERATION_NOT_REPLAYABLE: '原生成结果已删除，请重新生成一份。',
      FILE_TEXT_UNAVAILABLE: '选中附件未读取到文字。请取消该附件或补充可读文本。',
      FILE_PARSE_FAILED: '文件无法读取。请使用未加密的PDF、DOCX、PPTX或UTF-8文本，并控制在80页以内。',
      FILE_TOO_LARGE: '文件超过5MB，请压缩后再上传。',
      FILE_STORAGE_LIMIT: '本次上传会使文件库超过100MB，请删除不再使用的原文件后再试。',
      RENDER_RATE_LIMITED: '预览刷新太频繁，请稍后再试。',
      OFFICE_BUSY: '预览正在排队，请稍后重试。',
      OFFICE_UNAVAILABLE: '文件转换暂不可用，请下载原格式文件。',
      OFFICE_CONVERSION_FAILED: '文件转换失败，请稍后重试或下载原格式文件。',
      RENDER_BUSY: '预览暂时繁忙，请稍后再试。',
      RENDER_FAILED: '暂时无法生成预览。',
      RESUME_LAYOUT_FAILED: '暂时无法排版这份简历，请稍后再试。',
      TEMPLATE_NOT_FOUND: '模板不存在，请重新选择。',
      EXTRACTION_IN_PROGRESS: '简历正在读取，请稍候。',
      EXTRACTION_INTERRUPTED: '上次读取已中断，请重试。',
      EXTRACTION_NOT_REPLAYABLE: '上次读取没有完成，请重试。',
      RESUME_SOURCE_TOO_LARGE: '这份简历文字过多，无法读取。请换一份较短的文件。',
      RESUME_KIND_REQUIRED: '这份材料不是简历。',
      RESUME_CONTENT_TOO_LARGE: '内容过多，无法生成简历。',
      ASSIST_IN_PROGRESS: '上一次 AI 请求还在进行，请稍后再试。',
      ASSIST_LIMIT_REACHED: '今天的 AI 修改次数已用完，请明天再试。',
      ASSIST_BUSY: 'AI 暂时繁忙，请稍后再试。',
      ASSIST_INTERRUPTED: '上次 AI 请求已中断，请重新发送。',
      RESUME_LIMIT_REACHED: '采用后分节或条目会超出上限，请先采用删除的部分或撤销这一处。',
      ASSIST_SECTION_NOT_FOUND: '所选分节已不存在，请重新选择范围。',
      APPLICATION_NOT_FOUND: '关联的申请项目不存在，可能已删除。',
      PDF_GLYPH_UNSUPPORTED: '正文含当前PDF字体未覆盖的字符。可先导出DOCX，或替换特殊符号后再导出PDF。',
      FILE_LIMIT_REACHED: '文件库已达到100份，请先删除不再使用的原文件。',
      MATERIAL_CONTEXT_TOO_LARGE: '资料文字过多，请减少附件或简化个人画像中的长文本。',
      REVISION_COMMIT_REMOVED: '原保存结果已删除，同一请求不会重新创建。请重新开始另存操作。',
      PACKAGE_REMOVED: '原材料包已删除，同一请求不会重新创建。请修改清单后重新确认制作。',
      PACKAGE_SOURCE_CHANGED: '原文件的校验值已变化，请移除该附件、刷新文件库后重新选择。',
      PACKAGE_LIMIT_REACHED: '材料包已达到20份或100MB的保存上限，请先删除不再需要的材料包。',
      PACKAGE_TOO_LARGE: '材料包超过20MB，请减少所选文件或改用较小的导出格式。',
      PREVIEW_TOO_MANY_PAGES: 'PDF超过80页，暂不提供逐页预览，请导出后查看。',
      PREVIEW_PAGE_RANGE: '预览页码已超出范围，请返回第一页或重新选择版本。',
      PREVIEW_UNAVAILABLE: '暂时无法生成版式预览，请导出DOCX或PDF查看。',
      PACKAGE_BUILD_FAILED: '本次材料包未能生成，原件和材料仍保留。请减少条目或更换导出格式后重试。',
    };
    if (messages[error.code]) return messages[error.code];
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 404) return '材料或原文件不存在，可能已删除。请刷新列表。';
    if (error.status === 413) return '内容超过单次保存上限，请减少文本后重试。';
    if (error.status === 422) return '请检查文件格式、标题和正文长度。';
  }
  return '暂时连接不上工作台。当前编辑仍保留，重新连接后可继续保存。';
}
