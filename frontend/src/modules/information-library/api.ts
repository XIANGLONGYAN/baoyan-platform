import { useQuery } from '@tanstack/react-query';
import { ApiError, request } from '../../shared/http';
import type { components } from './api.generated';

export type Capture = components['schemas']['Capture'];
export type Entry = components['schemas']['Entry'];
export type Item = components['schemas']['Item'];
export type Page = components['schemas']['Page'];
export type SourcePage = components['schemas']['SourcePage'];
export type Summary = components['schemas']['Summary'];
export type Summarize = components['schemas']['Summarize'];
export const key = ['information-library'] as const;
export const sourceKey = (source: Capture) =>
  source.kind === 'xhs'
    ? `xhs:${source.note_id}`
    : `notice:${source.notice_id}:v${source.source_revision}`;
export const savedKey = (source: Capture) => [
  ...key,
  'saved',
  sourceKey(source),
];
export const useSaved = (source: Capture) =>
  useQuery({
    queryKey: savedKey(source),
    queryFn: ({ signal }) =>
      request<Entry | null>(
        `/information-library/saved?${new URLSearchParams({ key: sourceKey(source) })}`,
        { signal },
      ),
  });
export const capture = (body: Capture, folder?: string | null) =>
  request<Item>('/information-library/items', {
    method: 'POST',
    body: JSON.stringify({ ...body, folder_id: folder }),
  });
export const edit = (
  entry: Entry,
  change: Partial<Pick<Entry, 'tags' | 'note' | 'active'>>,
) =>
  request<Item>(`/information-library/items/${entry.id}`, {
    method: 'PATCH',
    body: JSON.stringify({
      expected_revision: entry.revision,
      tags: entry.tags,
      note: entry.note,
      active: entry.active,
      ...change,
    }),
  });
export const item = (id: string, signal?: AbortSignal) =>
  request<Item>(`/information-library/items/${encodeURIComponent(id)}`, {
    signal,
  });
export function message(error: unknown) {
  if (typeof error === 'string') error = new ApiError(error, 409);
  if (error instanceof ApiError) {
    const messages: Record<string, string> = {
      TASK_LIMIT_REACHED: '当前采集任务较多，原链接已保存，请稍后重试。',
      XHS_WORKER_BUSY: '采集器暂时繁忙，原链接已保存，请稍后重试。',
      LOGIN_REQUIRED: '小红书需要登录授权，原链接已保留。',
      XHS_PERSONAL_SESSION_REQUIRED: '请先连接本人的小红书账号，原链接已保留。',
      CONNECTION_FAILED: '暂时无法连接个人采集器，原链接已保留。',
      VERIFICATION_REQUIRED: '小红书要求本人完成平台验证，原链接已保留。',
      UPSTREAM_RATE_LIMITED: '小红书访问过于频繁，请稍后重试。',
      UPSTREAM_TIMEOUT: '小红书读取超时，请稍后重试。',
      UPSTREAM_FAILURE: '暂时无法完成小红书读取，原链接已保留。',
      NOTE_UNREADABLE: '这篇笔记暂时没有可核验的正文，原链接已保留。',
      INVALID_UPSTREAM_RESPONSE: '平台返回的正文格式异常，原链接已保留。',
      NOTE_UNAVAILABLE: '平台暂时无法展示该笔记，具体原因尚未确认。',
      NOTE_NOT_FOUND: '平台提示该笔记已删除或不存在。',
      NOTE_NOT_VISIBLE: '当前账号无法查看这篇笔记。',
      NOTE_SHARE_EXPIRED: '平台提示分享链接已过期，可以提供新的分享链接。',
      NOTE_ID_MISMATCH: '返回的笔记与原链接不一致，未采用这份正文。',
      LIBRARY_REVISION_CONFLICT:
        '这条收藏已在其他页面修改。请重新载入最新版本，再保存你的修改。',
      LIBRARY_SOURCE_NOT_FOUND:
        '原来源不存在或不属于当前账号，请返回原调研记录核对。',
      LIBRARY_SOURCE_UNREAD: '这份资料还没有可收藏的正文，请先完成读取。',
      LIBRARY_PRIVATE_REFERENCE: '工作台消息保留受权限保护的链接。请取消勾选消息后整理公开资料。',
      LIBRARY_BODY_MISSING: '所选资料还有正文待补，请打开对应收藏补充正文，再重新勾选。',
      LIBRARY_LINK_UNSUPPORTED: '请使用微信、知乎、小红书或高校官网的 HTTPS 原文链接。',
      LIBRARY_FOLDER_NOT_FOUND: '找不到这个文件夹，请刷新后重选。',
      LIBRARY_FOLDER_CONFLICT: '收藏目标不一致，请重新选择。',
      LIBRARY_LIMIT_REACHED:
        '信息库已达2000条保存上限。现有收藏仍可查看和编辑。',
      LIBRARY_ITEM_NOT_FOUND: '当前账号没有这条收藏，请返回列表。',
      LIBRARY_SELECTION_CHANGED:
        '部分选择已取消收藏或正文版本已变，请重新选择。',
      LIBRARY_SUMMARY_INPUT_LIMIT:
        '所选正文合计超过40000字，请减少来源后再整理。',
      LIBRARY_REQUEST_CONFLICT:
        '这个请求编号对应其他整理内容，请返回整理记录核对。',
      LIBRARY_SUMMARY_LIMIT:
        '整理记录或进行中的整理已达上限，请先查看已有记录。',
      LIBRARY_INVALID_CITATION:
        '整理引用未能对应所选原文，结果没有发布。固定输入仍保留，可先核对来源。',
      LIBRARY_SUMMARY_INTERRUPTED:
        '整理请求已中断。原输入保留；重新提交同一请求不会重复调用模型。',
      LIBRARY_SUMMARY_FAILED:
        '整理未完成，原输入保留。请检查后再明确新建一次整理。',
      LIBRARY_EXPORT_REMOVED:
        '这份整理已导出过，但材料后来被删除，系统不会自动重建。',
      MODEL_NOT_CONFIGURED: '智能整理尚未配置。收藏与检索仍可使用。',
      MODEL_UNAVAILABLE: '模型暂时不可用，原输入保留；本次没有自动重试。',
      MODEL_QUOTA: '模型额度或频率受限，请联系管理员。',
      MODEL_INVALID_RESULT: '模型没有返回完整有效的整理，原输入保留。',
    };
    if (messages[error.code]) return messages[error.code];
    if (error.status === 401) return '登录已过期，请重新登录。';
    if (error.status === 422) return '请检查标签数量、文字长度和筛选条件。';
  }
  return '暂时无法完成操作，请重试。已有资料会保留。';
}
