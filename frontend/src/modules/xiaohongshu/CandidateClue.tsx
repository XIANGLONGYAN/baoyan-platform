import { useState } from 'react';

export const verifiedXhsTitleWarning = '小红书平台标题，正文未读取';

export function xhsCandidateTitle(value: string | null | undefined): string {
  const title = value?.trim() ?? '';
  return /^(?:未命名(?:笔记)?|无标题|暂无标题|小红书笔记|小红书原文)$/u.test(title) ||
    /^https?:\/\//i.test(title) ? '' : title;
}

export default function CandidateClue({ title: value, excerpt }: {
  title?: string | null;
  excerpt?: string | null;
}) {
  const title = xhsCandidateTitle(value);
  const sourceExcerpt = excerpt?.trim();
  const [copyStatus, setCopyStatus] = useState('');
  return <div className="xhs-candidate-clue">
    <p>正文未读取。{sourceExcerpt ? '以下为来源摘要。' : title ? '主题线索仅据平台标题。' : '暂无可核对的标题。'}</p>
    {sourceExcerpt && <p>{sourceExcerpt}</p>}
    {title && <button type="button" className="button button--secondary"
      onClick={async () => {
        try {
          await navigator.clipboard.writeText(title);
          setCopyStatus('已复制标题，可在小红书 App 搜索。');
        } catch {
          setCopyStatus('未能自动复制。可以手动选中标题，再到小红书 App 搜索。');
        }
      }}>复制标题</button>}
    {copyStatus && <p role="status">{copyStatus}</p>}
  </div>;
}
