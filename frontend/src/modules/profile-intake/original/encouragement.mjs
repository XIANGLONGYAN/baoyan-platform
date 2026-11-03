// Original product copy. Research rationale and sources: docs/鼓励文案与来源.md.
const lines = [
  '一步一步，也是在认真向前。',
  '不必一次想清所有答案，先找到下一步。',
  '把目光放回自己，找到真正想探索的问题。',
  '你的价值，不只由一封录取通知定义。',
  '允许自己慢一点，把重要的选择想清楚。',
  '休息不是掉队，也是为下一程积蓄力量。',
  '今天多了解一点，明天就多一分从容。',
  '不确定的时候，也可以先迈出小小的一步。',
  '你不必独自面对所有问题，求助也是一种能力。',
  '选择适合自己的方向，也是一种坚定。',
  '那些认真积累的日子，都在慢慢拓宽你的路。',
  '把远方的期待，放进今天能做的一件小事。'
];
const root = document.querySelector('.encouragement');
if (root) {
  const line = root.querySelector('.encouragement-line'), button = root.querySelector('button');
  const pageIndex = { '/': 0, '/index.html': 0, '/profile.html': 2, '/agent-demo.html': 6, '/report.html': 9 }[location.pathname] ?? 0;
  let offset = 0;
  const render = () => { const step = Number(document.body.dataset.step); line.textContent = lines[(pageIndex + (Number.isFinite(step) ? Math.max(0, step) : 0) + offset) % lines.length]; };
  button.onclick = () => { offset++; render(); };
  new MutationObserver(() => { offset = 0; render(); }).observe(document.body, { attributes: true, attributeFilter: ['data-step'] });
  render();
}
