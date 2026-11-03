import { HttpError } from '../platform/profile.js';

// Public employer search terms only: never send student profiles to recruitment sites.
const topics = {
  open: { queries: ['机器学习', '模型评测'], terms: ['机器学习', '模型评测', '鲁棒', '泛化', '分布偏移'], bridge: '关注模型评测、泛化与可靠性任务，将研究实验转化为可复现的评测报告。' },
  logic: { queries: ['知识图谱', '推理'], terms: ['知识图谱', '推理', '逻辑', '知识表示'], bridge: '关注知识表示、推理与检索任务，准备一个能解释方法选择和错误案例的项目。' },
  learnware: { queries: ['模型平台', '机器学习平台'], terms: ['模型平台', '机器学习平台', '模型管理', '模型复用'], bridge: '关注模型管理、评测与平台开发，补充软件工程和部署实践。' },
  evolution: { queries: ['运筹优化', '优化算法'], terms: ['运筹优化', '组合优化', '进化算法', '演化', '优化算法'], bridge: '把算法分析与约束建模结合，展示求解质量、计算成本及基线对照。' },
  bbo: { queries: ['贝叶斯', '运筹优化'], terms: ['贝叶斯', '黑盒优化', '运筹优化', '超参数', 'AutoML'], bridge: '关注预算有限的实验设计和参数优化；贝叶斯统计岗位仅是相邻能力参考，不等同于黑盒优化研究。' },
  agentic: { queries: ['Agent', '智能体'], terms: ['Agent', '智能体', '自动算法'], bridge: '将智能体工作流与可量化评测结合，比较任务成功率、成本和工具调用可靠性。' },
  eda: { queries: ['EDA', '芯片设计'], terms: ['EDA', '芯片设计', '布局布线', '电子设计自动化'], bridge: '除优化方法外，还需理解芯片设计流程、工程约束与相关工具链。' },
  science: { queries: ['科学计算', '地学'], terms: ['科学计算', '地学', '地球科学', '数值模拟'], bridge: '围绕具体科学问题建立数据处理、数值实验和可复现分析能力。' }
};
const plain = value => String(value || '').replace(/<[^>]*>/g, ' ').replace(/&nbsp;/g, ' ').trim();
function includes(text, term) { return text.toLowerCase().includes(term.toLowerCase()); }
export function relevance(job, topic) {
  const text = `${job.title}\n${job.responsibilities}\n${job.requirements}`;
  const matched = topic.terms.filter(term => includes(text, term));
  return { matched, score: matched.reduce((n, term) => n + (includes(job.title, term) ? 3 : 1), 0) };
}
export async function recruitmentJSON(url) {
  const response = await fetch(url, { signal: AbortSignal.timeout(12000), redirect: 'error', headers: { Accept: 'application/json' } });
  if (!response.ok) throw Error('企业招聘来源暂不可用。');
  const reader = response.body.getReader(), chunks = []; let size = 0;
  try {
    while (true) { const { done, value } = await reader.read(); if (done) break; size += value.length; if (size > 2000000) throw Error('招聘来源返回内容过大。'); chunks.push(value); }
    return JSON.parse(Buffer.concat(chunks).toString('utf8'));
  } finally { await reader.cancel().catch(() => {}); }
}
const apiBase = 'https://careers.tencent.com/tencentcareer/api/post/';
export function normalizeTencent(detail, listing, checkedAt) {
  if (!/^\d{1,25}$/.test(String(detail.PostId)) || String(detail.PostId) !== String(listing.PostId)) throw Error('岗位编号不一致。');
  if (!detail.RecruitPostName || !detail.Responsibility || !detail.Requirement) throw Error('岗位详情不完整。');
  const title = plain(detail.RecruitPostName), requirements = plain(detail.Requirement), experience = plain(detail.RequireWorkYearsName);
  const stage = /实习/.test(title) ? '实习' : /校招|应届/.test(title) ? '校招' : /[一二两三四五六七八九十\d]+年/.test(experience) ? '社招' : '类型待确认';
  return { id: 'tencent:' + detail.PostId, company: '腾讯', title, location: plain(detail.LocationName) || '地点未公开', stage,
    experience: experience || '年限待确认', responsibilities: plain(detail.Responsibility), requirements,
    preferred: plain(detail.ImportantItem), salary: null, salary_note: '企业官网未公开薪资',
    published_at: null, updated_at: plain(detail.LastUpdateTime) || null, checked_at: checkedAt,
    source: '腾讯招聘官网', url: `https://careers.tencent.com/jobdesc.html?postId=${detail.PostId}`,
    source_api: `${apiBase}ByPostId?postId=${detail.PostId}&language=zh-cn`,
    availability: '读取时公开可访问；是否仍接受申请以官网为准' };
}
export async function searchTencent(topic, readJSON = recruitmentJSON) {
  const checkedAt = new Date().toISOString(), warnings = [];
  const searches = await Promise.allSettled(topic.queries.map(async keyword => {
    const data = await readJSON(apiBase + 'Query?' + new URLSearchParams({ keyword, pageIndex: '1', pageSize: '10', language: 'zh-cn' }));
    if (data.Code !== 200 || !Array.isArray(data.Data?.Posts)) throw Error('招聘查询返回格式变化。');
    return data.Data.Posts.filter(row => row.IsValid !== false && /^\d{1,25}$/.test(String(row.PostId)));
  }));
  const unique = new Map();
  for (const result of searches) {
    if (result.status === 'rejected') { warnings.push('部分企业查询暂不可用，结果可能不完整。'); continue; }
    for (const row of result.value) unique.set(String(row.PostId), row);
  }
  const listings = [...unique.values()].sort((a, b) => relevance({ title: b.RecruitPostName, responsibilities: b.Responsibility, requirements: '' }, topic).score - relevance({ title: a.RecruitPostName, responsibilities: a.Responsibility, requirements: '' }, topic).score).slice(0, 6);
  const details = await Promise.allSettled(listings.map(async listing => {
    const data = await readJSON(apiBase + 'ByPostId?' + new URLSearchParams({ postId: String(listing.PostId), language: 'zh-cn' }));
    if (data.Code !== 200 || !data.Data || data.Data.IsValid === false) throw Error('岗位已不可用。');
    const job = normalizeTencent(data.Data, listing, checkedAt), match = relevance(job, topic);
    return { ...job, matched_terms: match.matched, relevance: match.score, relation: '关键词关联，需结合具体职责判断' };
  }));
  const jobs = details.flatMap(result => {
    if (result.status === 'rejected') { warnings.push('部分岗位详情无法核对，已暂不展示。'); return []; }
    return result.value.relevance > 0 ? [result.value] : [];
  }).sort((a, b) => b.relevance - a.relevance || a.id.localeCompare(b.id));
  return { jobs, checked_at: checkedAt, warnings: [...new Set(warnings)], status: searches.every(r => r.status === 'rejected') ? 'unavailable' : warnings.length ? 'partial' : 'complete' };
}
export function createCareerService({ authorize, briefsFor, search = searchTencent }) {
  const cache = new Map(), active = new Map();
  return {
    async get(id, token, candidateId, directionId) {
      const run = await authorize(id, token);
      if (run.status !== 'complete') throw new HttpError(409, '请等待推荐报告完成。');
      const candidate = run.report.candidates.find(c => c.id === candidateId);
      if (!candidate) throw new HttpError(400, '请选择本报告中的导师。');
      const briefs = await briefsFor(run.report), direction = (candidate.brief || briefs[candidateId])?.directions.find(d => d.id === directionId);
      const topic = topics[directionId];
      if (!direction || !topic) throw new HttpError(400, '请选择本报告中的研究方向。');
      const saved = cache.get(directionId);
      let result = saved && saved.expires > Date.now() ? saved.result : null;
      if (!result) {
        if (!active.has(directionId)) active.set(directionId, search(topic).then(value => {
          cache.set(directionId, { expires: Date.now() + (value.status === 'complete' ? 15 * 60000 : 60000), result: value }); return value;
        }).finally(() => active.delete(directionId)));
        result = await active.get(directionId);
      }
      return { ...result, direction: direction.name, bridge: topic.bridge,
        coverage: '以下岗位来自腾讯招聘官网；当前覆盖有限，并非完整就业市场清单。',
        salary_policy: '优先关注知名企业与有公开薪资的机会。当前来源未公开薪资，暂不标注高薪或作薪资排名；不将社招薪资视为应届生预期。',
        links: [{ label: '在 BOSS 直聘查看岗位与薪资', url: 'https://www.zhipin.com/web/geek/job?' + new URLSearchParams({ query: topic.queries[0] }) }, { label: '腾讯招聘官网', url: 'https://careers.tencent.com/search.html?' + new URLSearchParams({ keyword: topic.queries[0] }) }],
        guidance_note: '能力衔接为一般建议；岗位不代表该导师的合作单位、学生去向或录用承诺。' };
    }
  };
}
