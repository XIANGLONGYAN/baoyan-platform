/** Explain the first unmet condition without changing draft-generation eligibility. */
export function generationReason(state: {
  generating: boolean; preparing: boolean; targetConfirmed: boolean;
  authorsRequired: boolean; authorsConfirmed: boolean; papersComplete: boolean;
  readingRequired: boolean; profileRequired: boolean;
}): string {
  if (state.generating) return '正在生成并保存草稿，请等待本次操作完成';
  if (state.preparing) return '本次准备还在进行中，完成后可生成草稿';
  if (!state.targetConfirmed) return '先核对导师姓名、院校和公开身份';
  if (state.authorsRequired && !state.authorsConfirmed) return '先核对所选论文的作者归属与内容层级';
  if (!state.papersComplete) return '先重新选择当前准备记录中的论文';
  if (state.readingRequired) return '先为所选论文保存阅读体会或总结，并在上方选择使用';
  if (state.profileRequired) return '先完善个人画像，或取消勾选「使用个人画像生成草稿」';
  return '';
}
