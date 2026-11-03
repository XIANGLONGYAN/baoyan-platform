// Editorial explanations are general field guidance, never alumni placement evidence.
const catalogs = {
  'https://cs.nju.edu.cn/zhouzh/': {
    photo: 'https://cs.nju.edu.cn/zhouzh/zhouzh.files/zhouzh-nju-260302.jpg',
    directions: [
      ['open', '开放环境机器学习', 'Open-environment machine learning', '研究当数据、任务或环境发生变化时，学习系统如何继续工作。例如训练时与实际使用时的数据不一样，模型怎样发现变化并作出调整。', '模型评测、可靠性分析、分布变化实验', ['机器学习算法研发', '模型评测与可靠性研发']],
      ['logic', '机器学习与逻辑推理', 'Machine learning + logic reasoning', '探索从数据学习与利用知识、规则进行推理的结合。既关注学出规律，也关注推理过程如何利用已有知识。', '机器学习基础、逻辑表示、推理算法实验', ['知识推理算法研发', '智能系统研发']],
      ['learnware', '学件', 'Learnware', '探索如何描述、组织和复用已有模型，让新的任务更容易找到可用模型，而不必每次从头训练。具体实现路线需结合论文进一步了解。', '模型描述与检索、复用评测、系统实现', ['模型平台研发', '机器学习系统与模型复用研究']]
    ],
    history: { quote: 'During the past decades I have been working on the following topics: Ensemble learning Evolutionary learning Weakly supervised learning', text: '主页还列出集成学习、演化学习、弱监督学习等长期研究积累；页面同时说明部分历史主题已淡出，不能全部视为当前课题。' },
    facts: [
      ['职称', '教授', 'Professor, Computer Science and Artificial Intelligence'],
      ['任职', '南京大学副校长（主页所列）', 'Vice President, Nanjing University'],
      ['学术荣誉', '中国科学院院士；ACM、AAAI、AAAS、IEEE 等学会 Fellow（主页所列）', 'Member of the Chinese Academy of Sciences, Fellow of the ACM, AAAI, AAAS, IEEE et al.']
    ],
    strengths: [
      ['系统性的学术积累', '主页列有机器学习教材及集成学习等专著，体现了系统梳理理论与方法的积累。对希望理解机器学习基础的学生，是值得重点了解的学术资源。', 'Ensemble Methods: Foundations and Algorithms, 2nd edition'],
      ['较突出的学术认可', '院士与多个学会 Fellow 身份，是已有学术贡献获得广泛认可的积极信号。个人匹配仍需结合具体方向与指导安排。', 'Member of the Chinese Academy of Sciences, Fellow of the ACM, AAAI, AAAS, IEEE et al.'],
      ['持续拓展的研究议题', '主页在长期积累之外列出开放环境学习、学习与推理结合及学件，呈现出围绕学习系统适应性与复用的持续探索。后续发展值得结合最新论文跟踪。', 'Open-environment machine learning Machine learning + logic reasoning Learnware']
    ]
  },
  'https://www.lamda.nju.edu.cn/qianc/': {
    photo: 'https://www.lamda.nju.edu.cn/qianc/img/ChaoQian3.jpg',
    directions: [
      ['evolution', '演化学习与算法理论', 'Theoretical analysis of evolutionary algorithms', '利用迭代、选择与变异等机制寻找更好的解，并研究算法何时有效、需要多少计算，以及能否给出质量保证。', '概率与算法分析、优化建模、实验设计', ['优化算法研发', '算法理论研究']],
      ['bbo', '黑盒优化与算法配置', 'high-dimensional Bayesian optimization, offline optimization, and dynamic algorithm configuration', '当目标函数难以写出或一次试验代价很高时，研究如何用较少尝试找到更好的参数或方案。具体包括高维贝叶斯优化、离线优化与动态算法配置。', '代理模型、试验预算分配、配置搜索', ['AutoML 与调参工具研发', '工业优化算法研发']],
      ['agentic', '智能体优化与算法自演化', 'Designing universal BBO algorithms via agentic BBO Designing algorithms automatically via self-evolution', '探索由智能体组织优化步骤，以及让算法通过迭代反馈改进自身。关键是验证这些机制是否真的提升搜索质量与效率。', '智能体工作流、算法搜索、基准评测', ['优化智能体研发', '自动算法设计研究']],
      ['eda', '人工智能与电子设计自动化', 'Applications for solving complex real-world optimization problems in industry (e.g., electronic design automation)', '把优化方法用于芯片设计等复杂工程问题，例如在空间、性能或资源约束下寻找更好的布局方案。需要同时理解算法与工程约束。', '组合优化、工程约束建模、EDA 基础', ['EDA 算法与软件研发', '芯片设计优化工具研发']],
      ['science', '人工智能与科学计算', 'science (e.g., geoscience)', '把学习与优化方法用于科学数据和复杂模型，帮助研究者比较解释或寻找参数。具体问题需要与地学等领域知识结合。', '科学数据分析、优化方法、跨学科协作', ['科研软件与科学计算研发', '相关领域的交叉研究']]
    ],
    facts: [
      ['职称', '教授、博士生导师（主页所列）', '教授，博导，院长助理'],
      ['任职', '南京大学人工智能学院；院长助理（主页所列）', '教授，博导，院长助理 Professor School of Artificial Intelligence Nanjing University'],
      ['研究经历', '2024 年晋升教授（主页自述）', 'In 2024, I became a full professor.']
    ],
    strengths: [
      ['理论与应用相互衔接', '主页同时列出算法理论、黑盒优化与工业、科学场景，显示出从方法研究延伸至应用问题的路径，适合进一步了解算法如何落地。', 'Applications for solving complex real-world optimization problems in industry (e.g., electronic design automation) and science (e.g., geoscience)'],
      ['已有具体成果认可', '主页记载芯片布局工作获得 Humies 铜奖与 DATE 2025 最佳论文奖，提供了该应用方向已有成果的积极线索。奖项属于相应工作，不能推广为所有课题的效果。', 'Our works on chip placement have won 21st Annual Humies (Human Competitive Results) Bronze Award (presented at ACM GECCO 2024 , Melbourne, Australia), and a Best Paper Award of DATE 2025 (Lyon, France)'],
      ['可持续观察的拓展方向', '智能体黑盒优化与算法自演化是主页明确列出的研究议题，与既有优化工作形成衔接。发展空间值得通过后续成果持续观察，不据此预测未来排名。', 'Designing universal BBO algorithms via agentic BBO Designing algorithms automatically via self-evolution']
    ]
  }
};

export function buildMentorBrief(candidate, sources) {
  const catalog = catalogs[candidate.url];
  const own = sources.filter(s => s.url === candidate.url && candidate.sources.some(ref => ref.id === s.id));
  const cite = quote => {
    const source = own.find(s => s.text.includes(quote));
    return source ? { source_id: source.id, quote, checked_at: source.checked_at } : null;
  };
  const brief = { version: 'mentor-brief.v1', origin: 'curated_explanation_with_snapshot_checks', directions: [], facts: [], strengths: [], photo: null,
    career_note: '职业去向为方向相关的一般路径，并非该导师学生的就业统计或就业承诺；岗位要求还取决于学位、技能与实际招聘。',
    outlook_note: '发展观察基于已公开研究与成果线索，不预测未来地位；职称与荣誉也不能替代对具体课题、指导方式的了解。' };
  if (!catalog || !own.length) return brief;
  // Known official homepage image, observed separately from the research text snapshot.
  brief.photo = { url: candidate.url.includes('/zhouzh/') ? 'assets/mentors/zhouzh.jpg' : 'assets/mentors/qianc.jpg', original_url: catalog.photo, source_url: candidate.url, observed_on: '2026-10-28', kind: 'official_homepage_image' };
  brief.directions = catalog.directions.flatMap(([id, name, quote, explanation, skills, careers]) => {
    const evidence = cite(quote);
    return evidence ? [{ id, name, explanation, skills, careers, evidence, explanation_kind: 'general_field_guidance' }] : [];
  });
  brief.facts = catalog.facts.flatMap(([label, text, quote]) => { const evidence = cite(quote); return evidence ? [{ label, text, evidence }] : []; });
  brief.strengths = catalog.strengths.flatMap(([title, text, quote]) => { const evidence = cite(quote); return evidence ? [{ title, text, evidence, kind: 'evidence_based_interpretation' }] : []; });
  if (catalog.history) { const evidence = cite(catalog.history.quote); if (evidence) brief.history = { text: catalog.history.text, evidence }; }
  return brief;
}
