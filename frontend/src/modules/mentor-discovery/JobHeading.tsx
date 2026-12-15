const limit = 32;

export function jobTitle(question = '') {
  const text = question.trim().replace(/\s+/g, ' ') || '按研究画像探索';
  if (Array.from(text).length <= limit) return text;
  const clauses = text.split(/[，,。！？!?；;]/).map(s => s.trim()).filter(Boolean);
  const focus = clauses.find(s => /寻找|查找|筛选|推荐|导师|课题组|研究方向|希望找|想找/.test(s));
  const topic = (focus || clauses[0] || text).replace(/^(?:请问|请|麻烦)?(?:帮我|给我)?(?:寻找|查找|筛选|推荐)(?:一下)?/, '').trim();
  const chars = Array.from(topic || text);
  return chars.length > limit ? chars.slice(0, limit - 1).join('') + '…' : chars.join('');
}

export function JobHeading({ question = '' }: { question?: string }) {
  const title = jobTitle(question);
  return <header className="discovery-job-title">
    <h2>{title}</h2>
    {question.trim() && title !== question.trim() && <details>
      <summary>查看完整提问</summary>
      <p>{question}</p>
    </details>}
  </header>;
}
