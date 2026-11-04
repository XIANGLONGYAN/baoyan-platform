export const dimensions = ['研究问题', '研究方法', '能力准备'];
export function evidenceState(claim) {
  if (!claim || claim.validation?.excerpt_presence !== 'passed') return { tone: 'unknown', label: '依据待补充' };
  const states = {
    model_supported: { tone: 'supported', label: '模型复核支持' },
    model_partial: { tone: 'partial', label: '部分支持' },
    model_unsupported: { tone: 'unknown', label: '复核不支持' },
    model_insufficient: { tone: 'unknown', label: '证据不足' }
  };
  return states[claim.validation.semantic_support] || { tone: 'unchecked', label: '含义待复核' };
}
