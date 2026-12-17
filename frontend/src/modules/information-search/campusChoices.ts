// These common nicknames are unsafe to expand without a student's selection.
const campuses: Record<string, string[]> = {
  '河大': ['河北大学', '河南大学'],
  '海大': ['海南大学', '中国海洋大学', '上海海洋大学'],
  '东大': ['东南大学', '东北大学'],
};

export function campusChoices(text: string) {
  if (!/推免|保研|推荐免试|招生|夏令营/.test(text) || /对比|比较|或者|分别|以及|大学|https?:\/\//i.test(text)) return [];
  const match = text.match(/^(\s*(?:请问|帮我查一下|查一下|只查官网[，,]?|只看官网[，,]?)?\s*)(河大|海大|东大)(?=\s*(?:的|20\d\d|最新|推免|保研|接收|招收|夏令营|招生|推荐免试))/);
  if (!match) return [];
  const rest = text.slice(match[0].length);
  if (/海大|东大|河大/.test(rest)) return [];
  return campuses[match[2]].map(name => ({name, question:match[1] + name + rest}))
    .filter(c => c.question.length <= 1000);
}
