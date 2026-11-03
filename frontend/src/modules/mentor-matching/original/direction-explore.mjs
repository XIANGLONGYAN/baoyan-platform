const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
export function paperHTML(direction) {
  const paper = direction.reading;
  if (!paper) return '<p class="brief-note">近两年代表论文待核实。</p>';
  return `<aside class="direction-paper"><span class="paper-kicker">推荐阅读</span><div class="paper-content"><a class="paper-title" href="${escape(paper.url)}" target="_blank" rel="noopener noreferrer">${escape(paper.title)} ↗</a><p class="paper-meta">${escape(paper.year)} · ${escape(paper.venue)} · ${escape(paper.kind)}</p><details><summary>选文依据</summary><p>${escape(paper.selection_reason)}</p><p>${escape(paper.ranking_note)}</p><p>核查日期：${escape(paper.checked_at)}</p><a href="${escape(paper.source_url)}" target="_blank" rel="noopener noreferrer">导师 / 课题组论文目录 ↗</a>${paper.code_url ? `<a href="${escape(paper.code_url)}" target="_blank" rel="noopener noreferrer">论文代码 ↗</a>` : ''}</details></div></aside>`;
}
export function exploreHTML(candidate, direction) {
  const id = `explore-${candidate.id}-${direction.id}`;
  return `<details class="direction-explore" data-explore-candidate="${escape(candidate.id)}" data-explore-direction="${escape(direction.id)}" data-explore-name="${escape(direction.name)}"><summary>继续了解 <span>科研 · 就业</span></summary><div class="explore-content"><div class="explore-tabs" role="tablist" aria-label="${escape(direction.name)}的科研与就业"><button type="button" role="tab" id="${escape(id)}-research-tab" aria-controls="${escape(id)}-research" aria-selected="true" data-explore-tab="research">科研</button><button type="button" role="tab" id="${escape(id)}-career-tab" aria-controls="${escape(id)}-career" aria-selected="false" data-explore-tab="career">就业</button></div><div role="tabpanel" id="${escape(id)}-research" aria-labelledby="${escape(id)}-research-tab" data-explore-panel="research"><p>从具体研究问题、方法和论文入手，理解这个方向如何开展科研。</p><p class="brief-note">${escape(direction.reading?.reading_guide || '从综述、摘要与引言开始，再按兴趣阅读方法与实验。')}</p><button type="button" class="text-button" data-research-question="direction">了解研究问题 →</button><button type="button" class="text-button" data-research-question="prepare">讨论入门准备 →</button></div><div role="tabpanel" id="${escape(id)}-career" aria-labelledby="${escape(id)}-career-tab" data-explore-panel="career" hidden><div class="career-results" aria-live="polite"></div></div></div></details>`;
}
function jobHTML(job) {
  return `<article class="career-job"><div class="career-job-heading"><h6><a href="${escape(job.url)}" target="_blank" rel="noopener noreferrer">${escape(job.title)} ↗</a></h6><span>${escape(job.stage)}</span></div><p>${escape(job.company)} · ${escape(job.location)} · ${escape(job.experience)}</p><strong class="job-salary">${escape(job.salary_note)}</strong><details><summary>职责与要求</summary><p class="brief-note">关联关键词：${job.matched_terms.map(escape).join('、')} · ${escape(job.relation)}</p><h6>主要职责</h6><p class="job-original">${escape(job.responsibilities)}</p><h6>岗位要求</h6><p class="job-original">${escape(job.requirements)}</p>${job.preferred ? `<h6>加分项</h6><p class="job-original">${escape(job.preferred)}</p>` : ''}<p class="job-source">${escape(job.source)} · 发布日期未公开${job.updated_at ? ' · 更新：' + escape(job.updated_at) : ''}<br>读取：${escape(job.checked_at.replace('T', ' ').slice(0, 16))} UTC · ${escape(job.availability)}</p></details></article>`;
}
export function bindExplorers(root, { loadCareers, ask }) {
  root.querySelectorAll('.direction-explore').forEach(section => {
    let data, pending = false;
    const { exploreCandidate: candidateId, exploreDirection: directionId, exploreName: name } = section.dataset;
    const results = section.querySelector('.career-results');
    async function load() {
      if (data || pending) return;
      pending = true; results.innerHTML = '<p class="career-loading" role="status">正在读取企业招聘官网，核对岗位职责与要求…</p>';
      try {
        data = await loadCareers(candidateId, directionId);
        results.innerHTML = `<p class="brief-note">${escape(data.coverage)}</p>${data.warnings.map(w => `<p class="brief-note">${escape(w)}</p>`).join('')}<label class="career-filter">岗位类型<select aria-label="岗位类型"><option value="all">全部 · 包含长期能力参考</option><option value="校招">校招</option><option value="实习">实习</option><option value="社招">社招</option><option value="类型待确认">类型待确认</option></select></label><div class="career-job-list"></div><button type="button" class="text-button" data-career-reload>重新读取岗位 ↻</button><div class="career-source-links">${data.links.map(link => `<a href="${escape(link.url)}" target="_blank" rel="noopener noreferrer">${escape(link.label)} ↗</a>`).join('')}</div><details class="career-notes"><summary>方向衔接与资料说明</summary><p>${escape(data.bridge)}</p><p>${escape(data.salary_policy)}</p><p>${escape(data.guidance_note)}</p></details><button type="button" class="text-button" data-career-ask>结合我的画像讨论就业准备 →</button>`;
        results.querySelector('[data-career-reload]').onclick = () => { data = null; void load(); };
        const select = results.querySelector('select');
        const show = () => { const jobs = data.jobs.filter(job => select.value === 'all' || job.stage === select.value); results.querySelector('.career-job-list').innerHTML = jobs.map(jobHTML).join('') || `<p class="career-empty">${data.status === 'unavailable' ? '当前招聘来源暂不可用，可稍后重新进入或查看官方入口。' : '本次未找到已核对的此类岗位。这不代表该方向没有就业机会。'}</p>`; };
        select.onchange = show; show();
        results.querySelector('[data-career-ask]').onclick = () => ask({ candidateId, directionId, goal: 'career', question: `请结合我的确认画像与${name}方向的实际招聘资料，分析可以迁移的能力和下一步准备。区分校招、实习和社招，不把未公开薪资当作高薪。` });
      } catch (error) {
        results.innerHTML = `<p role="status">${escape(error.message)}</p><button type="button" class="download">重新读取岗位</button>`;
        results.querySelector('button').onclick = load;
      } finally { pending = false; }
    }
    section.querySelectorAll('[data-explore-tab]').forEach(button => {
      button.onclick = () => {
        section.querySelectorAll('[data-explore-tab]').forEach(b => b.setAttribute('aria-selected', String(b === button)));
        section.querySelectorAll('[data-explore-panel]').forEach(panel => { panel.hidden = panel.dataset.explorePanel !== button.dataset.exploreTab; });
        if (button.dataset.exploreTab === 'career') void load();
      };
      button.onkeydown = event => { if (['ArrowLeft', 'ArrowRight'].includes(event.key)) { event.preventDefault(); const other = [...section.querySelectorAll('[data-explore-tab]')].find(b => b !== button); other.focus(); other.click(); } };
    });
    section.querySelectorAll('[data-research-question]').forEach(button => { button.onclick = () => ask({ candidateId, goal: button.dataset.researchQuestion, question: button.dataset.researchQuestion === 'prepare' ? `围绕${name}，我可以怎样阅读入门论文、准备基础实验？请结合已确认画像，不推断未提供的经历。` : `请进一步解释${name}通常研究哪些问题、采用哪些方法。区分一般举例与导师的实际研究；没有论文全文时不要冒充已阅读全文。` }); });
  });
}
