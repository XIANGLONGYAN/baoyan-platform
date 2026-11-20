import './workspace-layout.mjs';
import { paperHTML, exploreHTML, bindExplorers } from './direction-explore.mjs';
import { createConsultationView } from './consultation-view.mjs';
import { dimensions, evidenceState } from './match-view.mjs';
const $ = selector => document.querySelector(selector);
const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
let config, credentials, run, importContext, importRequestId, tab = new URLSearchParams(location.hash.slice(1)).get('view') === 'map' ? 'map' : 'report', pollTimer, busy = false;
window.addEventListener('hashchange', () => location.reload());
const PAGE_SIZE = 6, COMPARE_LIMIT = 3;
let candidateRunId, candidatePage = 0, activeCandidateId, comparedIds = new Set(), candidateNodes = new Map();
let chatRunId, chatTimer, chatRequest, chatBusy = false, chatData = { messages: [], total_tokens: 0 };
const empty = `<div class="empty-state"><svg class="empty-art" viewBox="0 0 370 164" fill="none" aria-hidden="true"><path d="M48 84H135M235 84H322" stroke="#cfdcc2" stroke-dasharray="4 5"/><circle cx="185" cy="84" r="72" stroke="#e5ecd9"/><circle cx="185" cy="84" r="55" stroke="#e5ecd9" stroke-dasharray="3 7"/><rect x="140" y="40" width="90" height="90" rx="23" fill="#eef3e5" stroke="#cfddc0"/><path d="M166 68H194M166 79H204M166 90H184" stroke="#97ad83" stroke-width="2" stroke-linecap="round"/><circle cx="200" cy="101" r="11" fill="#fffef8" stroke="#9cb58a"/><path d="m195 101 3 3 7-7" stroke="#83a16e" stroke-width="1.5" stroke-linecap="round"/><rect x="16" y="59" width="51" height="51" rx="14" fill="#fffefa" stroke="#dfe7d5"/><circle cx="42" cy="77" r="6" stroke="#adc09a" stroke-width="1.5"/><path d="M31 96c0-13 22-13 22 0" stroke="#adc09a" stroke-width="1.5"/><rect x="303" y="59" width="51" height="51" rx="14" fill="#fffefa" stroke="#dfe7d5"/><path d="M318 74h21v23h-21zM324 80h10M324 86h10M324 92h6" stroke="#adc09a" stroke-width="1.5"/><circle cx="257" cy="28" r="4" fill="#e2ebd7"/><circle cx="112" cy="133" r="3" fill="#e2ebd7"/></svg><p class="eyebrow">YOUR GOAL → RESEARCH → EVIDENCE</p><h3>研究契合与证据</h3><p>从研究档案一键进入后自动生成推荐。你将看到具体研究方向、职业路径和学术特点，以及支撑介绍的官网原文。</p><div class="empty-chips"><span>目标与经历分开理解</span><span>每条判断可追溯</span><span>未知项明确保留</span></div></div>`;

async function api(action, body, query = '', authToken = credentials?.token) {
  const response = await fetch('/api/mentor-agent/' + action + query, {
    method: body ? 'POST' : 'GET', headers: { ...(body ? { 'Content-Type': 'application/json' } : {}), ...(authToken ? { Authorization: 'Bearer ' + authToken } : {}) },
    ...(body ? { body: JSON.stringify(body) } : {})
  });
  const result = await response.json();
  if (!response.ok) throw Object.assign(Error(result.error || '本地服务暂不可用，请重试。'), { status: response.status });
  return result;
}
function setBusy(value) { busy = value; $('#run').disabled = value; $('#run span').textContent = value ? '正在执行…' : '生成导师推荐'; }
function setTab(value) {
  tab = value;
  $('#candidate-browser').hidden = !run?.report?.candidates.length || value === 'trace';
  for (const name of ['report', 'map', 'compare', 'trace']) {
    $('#view-' + name).hidden = name !== value;
    $('#tab-' + name).setAttribute('aria-selected', String(name === value));
  }
}
function modeUI() {
  $('#mode-title').textContent = run?.report?.mode === 'frozen_evidence_and_demo_rules' ? '样例规则报告' : '基于已确认画像';
  $('#mode-description').textContent = '研究方向 · 方向解读 · 学术画像';
}
function sourceLink(source) { return `<a href="${escape(source.url)}" target="_blank" rel="noopener noreferrer">${escape(source.title)} ↗ · 快照 ${escape(source.checked_at.slice(0, 10))}${source.observed_at ? ' · 本次读取 ' + escape(source.observed_at.slice(0, 10)) : ''}</a>`; }
function claimHTML(claim, candidate) {
  return `<section class="claim"><div class="claim-head"><h4>${escape(claim.dimension)}</h4><span class="level">${escape(claim?.level || '待了解')}</span></div><p>${escape(claim?.text || '尚无判断依据')}</p><details><summary>查看两端依据 · ${claim.validation.excerpt_presence === 'passed' ? '原文可定位' : '依据待补充'}</summary><div class="evidence-box"><b>学生确认字段</b>${claim.student_evidence.length ? claim.student_evidence.map(e => `<blockquote>${escape(e.quote)}</blockquote>`).join('') : '<p>尚未提供相关经历。</p>'}<b>导师官网原文</b>${claim.mentor_evidence.map(e => `<blockquote>${escape(e.quote)}</blockquote>${candidate.sources.filter(s => s.id === e.source_id).map(sourceLink).join('')}`).join('')}<div class="semantic-note">${claim.validation.semantic_support === 'not_checked' ? '程序仅检查摘录存在；结论含义未经独立复核。' : '已进行模型语义复核，非独立人工验收。' + escape(claim.validation.review_reason || '')}</div></div></details></section>`;
}
function briefFor(candidate) { return run.mentor_briefs?.[candidate.id] || candidate.brief; }
function briefEvidence(evidence, candidate) {
  if (!evidence) return '';
  return `<details class="brief-evidence"><summary>查看来源</summary><blockquote>${escape(evidence.quote)}</blockquote>${candidate.sources.filter(s => s.id === evidence.source_id).map(sourceLink).join('')}</details>`;
}
function briefHTML(candidate) {
  const brief = briefFor(candidate);
  if (!brief) return '<p class="report-note">这份历史报告尚未整理导师介绍，可先查看原始官网依据。</p>';
  return `<section class="brief-section"><h4><span>01</span>研究方向</h4><p class="brief-note">按报告引用的官网快照整理，具体在研课题以进一步沟通为准。</p><div class="direction-tags">${brief.directions.map(d => `<a href="#direction-${escape(candidate.id)}-${escape(d.id)}" data-direction="direction-${escape(candidate.id)}-${escape(d.id)}">${escape(d.name)} ↗</a>`).join('') || '<p>具体方向待补充资料。</p>'}</div>${brief.history ? `<p class="brief-note">${escape(brief.history.text)}</p>${briefEvidence(brief.history.evidence, candidate)}` : ''}</section>
  <section class="brief-section"><h4><span>02</span>方向解读</h4><p class="brief-note">${escape(brief.career_note)}</p>${brief.directions.map((d, i) => `<details class="direction-detail" id="direction-${escape(candidate.id)}-${escape(d.id)}" ${i === 0 ? 'open' : ''}><summary>${escape(d.name)}</summary><div class="direction-copy"><h5>研究什么</h5><p>${escape(d.explanation)}</p><h5>可发展的能力</h5><p>${escape(d.skills)}</p><h5>可能的职业路径</h5><div class="career-tags">${d.careers.map(c => `<span>${escape(c)}</span>`).join('')}</div>${paperHTML(d)}${exploreHTML(candidate, d)}${briefEvidence(d.evidence, candidate)}</div></details>`).join('')}</section>
  <section class="brief-section"><h4><span>03</span>学术画像</h4><dl class="academic-facts">${brief.facts.map(f => `<div><dt>${escape(f.label)}</dt><dd>${escape(f.text)}${briefEvidence(f.evidence, candidate)}</dd></div>`).join('') || '<p>职称与任职待核实。</p>'}</dl>${brief.strengths.map(s => `<div class="academic-strength"><h5>${escape(s.title)}</h5><p>${escape(s.text)}</p>${briefEvidence(s.evidence, candidate)}</div>`).join('')}<p class="brief-note">${escape(brief.outlook_note)}</p></section>`;
}
function candidateHTML(candidate) {
  const brief = briefFor(candidate), photo = brief?.photo;
  return `<article class="mentor-card" data-mentor="${escape(candidate.name)}"><div class="mentor-top"><div class="mentor-heading-copy"><span class="fit-badge ${candidate.fit_type}">${escape(candidate.fit)}</span><h3>${escape(candidate.name)}</h3><p>${escape(candidate.school)} · ${escape(brief?.facts.find(f => f.label === '职称')?.text || '职称待核实')}</p><a href="${escape(candidate.url)}" target="_blank" rel="noopener noreferrer">导师官网 ↗</a><div class="mentor-links">${window.__mentor && candidate.id && candidate.name && candidate.school ? `<button type="button" class="text-button" data-research-candidate="${escape(candidate.id)}">查找招生与评价</button>` : ''}${(brief?.external_links || []).map(link => `<a href="${escape(link.url)}" target="_blank" rel="noopener noreferrer">${escape(link.label)} ↗</a>`).join('')}</div></div><div class="mentor-photo"><span aria-hidden="true">${escape(candidate.name[0])}</span>${photo ? `<img src="${escape(photo.url)}" alt="${escape(candidate.name)}的官网照片" referrerpolicy="no-referrer"><small>官网照片</small>` : '<small>照片待补充</small>'}</div></div><div class="mentor-body">${briefHTML(candidate)}<details class="supporting-match"><summary>与你的契合 · 查看辅助分析</summary>${candidate.claims.map(c => claimHTML(c, candidate)).join('')}<h4>准备建议</h4><ol>${candidate.next_steps.map(s => `<li>${escape(s)}</li>`).join('')}</ol></details>${candidateFeedbackHTML(candidate)}</div><div class="mentor-bottom"><details class="identity"><summary>资料范围与待了解项</summary><p>${escape(candidate.identity_review.notes)}</p><p>${candidate.unknowns.map(escape).join('<br>')}</p></details></div></article>`;
}
function candidateFeedbackHTML(candidate) {
  const feedback = run.candidate_feedback?.find(f => f.candidate_id === candidate.id);
  return `<form class="candidate-feedback" data-candidate="${escape(candidate.id)}" data-revision="${feedback?.revision || 0}"><h4>你的反馈</h4><p>这条推荐对你有多大帮助？</p><fieldset class="rating"><legend class="sr-only">推荐帮助评分</legend>${[1, 2, 3, 4, 5].map(n => `<label><input type="radio" name="rating" value="${n}" required ${feedback?.rating === n ? 'checked' : ''}><span>${n}</span></label>`).join('')}</fieldset><div class="rating-scale"><span>帮助较小</span><span>帮助很大</span></div><fieldset class="reason-tags"><legend>相关方面 · 可多选</legend>${['研究方向', '研究方法', '能力准备', '信息不足', '推荐理由'].map(tag => `<label><input type="checkbox" name="reason" value="${tag}" ${feedback?.reasons.includes(tag) ? 'checked' : ''}><span>${tag}</span></label>`).join('')}</fieldset><textarea name="comment" aria-label="补充反馈" maxlength="2000" rows="2" placeholder="哪些地方符合期待，哪些需要调整？">${escape(feedback?.comment)}</textarea><p class="field-hint">记录你的个人偏好。当前仅保存反馈，尚未自动调整推荐或用于模型训练。</p><button type="submit" class="download">保存评价</button><p class="feedback-status" role="status">${feedback ? '已保存 · 可修改' : ''}</p></form>`;
}
let chatDirection;
function clearChatDirection() { chatRequest = null; chatDirection = null; $('#chat-context-note').hidden = true; }
function askAboutDirection({ candidateId, directionId, goal, question }) {
  $('#chat-mentor').value = candidateId; $('#chat-goal').value = goal;
  clearChatDirection();
  if (directionId) { chatDirection = { candidateId, directionId }; $('#chat-context-note').hidden = false; $('#chat-context-note span').textContent = '已关联该研究方向的招聘资料'; }
  $('#chat-question').value = question; chatRequest = null; renderChat(); $('#chat-question').focus();
  $('#chat-status').textContent = '问题已填入，可修改后发送。';
}
$('#chat-context-note button').onclick = clearChatDirection;
function bindBriefActions(root = document) {
  bindExplorers(root, { loadCareers: (candidateId, directionId) => api('careers', null, '?' + new URLSearchParams({ id: credentials.id, candidate_id: candidateId, direction_id: directionId })), ask: askAboutDirection });
  root.querySelectorAll('[data-direction]').forEach(link => { link.onclick = event => { event.preventDefault(); const detail = document.getElementById(link.dataset.direction); detail.open = true; detail.scrollIntoView({ behavior: 'smooth', block: 'center' }); }; });
  root.querySelectorAll('.mentor-photo img').forEach(img => { img.onerror = () => { img.hidden = true; img.parentElement.querySelector('small').textContent = '照片暂不可用'; }; });
}
const consultationView = createConsultationView($('#chat-messages'), sourceLink);
function renderChat() {
  const selected = $('#chat-mentor').value;
  renderChatPrompts();
  const messages = chatData.messages.filter(m => !selected || !m.candidate_id || m.candidate_id === selected);
  consultationView.render(messages, run.report.candidates, selected);
  $('#chat-usage').textContent = `已记录 ${chatData.total_tokens.toLocaleString()} Token · 试用阶段不扣费`;
  chatBusy = chatData.messages.some(m => m.status === 'running');
  $('#chat-send').disabled = chatBusy || !config.live_available;
  $('#chat-send').textContent = chatBusy ? '正在回答…' : '发送问题 ↗';
}
function renderChatPrompts() {
  const candidate = run?.report?.candidates.find(c => c.id === $('#chat-mentor').value);
  const who = candidate ? candidate.name + '老师' : '本次推荐的导师';
  const prompts = [
    ['具体研究什么？', `请用通俗语言介绍${who}的主要研究方向，并各举一个典型研究问题。请区分官网信息与一般举例。`],
    ['以后可以做什么？', `这些研究方向通常能培养哪些能力、对应哪些职业路径？我还需要补充什么？请不要把通用建议写成${who}学生的就业情况。`],
    ['我可以怎样准备？', `结合已确认画像和${who}的方向，给我一个可执行的入门建议。没有提供的经历请先问我，不要推断我不会。`],
    ['老师有哪些优势？', `依据报告，${who}有哪些值得关注的学术特点和已有成果？请说明依据，以及还需要进一步了解的信息。`]
  ];
  $('#chat-prompts').replaceChildren();
  for (const [label, question] of prompts) {
    const button = document.createElement('button'); button.type = 'button'; button.textContent = label; button.disabled = !run?.report; button.title = question;
    button.onclick = () => { $('#chat-question').value = question; chatRequest = null; $('#chat-question').focus(); $('#chat-status').textContent = '问题已填入，可以修改后发送。'; };
    $('#chat-prompts').append(button);
  }
}
async function loadChat() {
  clearTimeout(chatTimer);
  try {
    chatData = await api('chat', null, '?id=' + encodeURIComponent(credentials.id)); consultationView.setConnectionIssue(false); $('#chat-status').textContent = ''; renderChat();
    if (chatBusy) chatTimer = setTimeout(loadChat, 800);
  } catch (error) {
    if ([400, 401, 403, 404].includes(error.status)) {
      $('#chat-status').textContent = error.message;
      $('#chat-send').disabled = true; consultationView.setConnectionIssue(true); return;
    }
    $('#chat-status').textContent = '暂时无法获取回答状态，正在重新连接。';
    consultationView.setConnectionIssue(true);
    chatTimer = setTimeout(loadChat, 2500);
  }
}
function setupChat() {
  if (!run?.report || chatRunId === credentials.id) return;
  chatRunId = credentials.id; consultationView.reset();
  $('#chat-mentor').innerHTML = '<option value="">本次推荐</option>' + run.report.candidates.map(c => `<option value="${escape(c.id)}">${escape(c.name)}</option>`).join('');
  $('#chat-status').textContent = config.live_available ? '' : '咨询服务暂未启用。';
  void loadChat();
}
$('#chat-mentor').onchange = () => { chatRequest = null; clearChatDirection(); renderChat(); };
$('#chat-goal').onchange = () => { chatRequest = null; clearChatDirection(); };
$('#chat-question').oninput = () => { chatRequest = null; };
$('#chat-form').onsubmit = async event => {
  event.preventDefault(); if (chatBusy || !run?.report) return;
  chatBusy = true; $('#chat-send').disabled = true; $('#chat-send').textContent = '正在提交…'; $('#chat-status').textContent = '正在提交问题…';
  const text = $('#chat-question').value, candidateId = $('#chat-mentor').value;
  chatRequest ||= crypto.randomUUID();
  consultationView.expect(chatRequest);
  try {
    await api('chat', { id: credentials.id, request_id: chatRequest, candidate_id: candidateId, consultation_goal: $('#chat-goal').value, ...(chatDirection ? { direction_id: chatDirection.directionId } : {}), text });
    if ($('#chat-question').value === text) $('#chat-question').value = '';
    chatRequest = null; await loadChat();
  } catch (error) { chatBusy = false; $('#chat-send').disabled = false; $('#chat-send').textContent = '发送问题 ↗'; $('#chat-status').textContent = error.message; }
};
function bindCandidateFeedback(root = document) {
  root.querySelectorAll('.candidate-feedback').forEach(form => {
    let requestId;
    form.oninput = () => { requestId = null; };
    form.onsubmit = async event => {
      event.preventDefault();
      const button = form.querySelector('button'), status = form.querySelector('[role=status]');
      button.disabled = true;
      try {
        const data = new FormData(form); requestId ||= crypto.randomUUID();
        const result = await api('candidate-feedback', { id: credentials.id, candidate_id: form.dataset.candidate, request_id: requestId, revision: Number(form.dataset.revision), rating: Number(data.get('rating')), reasons: data.getAll('reason'), comment: data.get('comment') });
        run.candidate_feedback = [...(run.candidate_feedback || []).filter(f => f.candidate_id !== form.dataset.candidate), result.feedback];
        form.dataset.revision = result.feedback.revision; requestId = null;
        status.textContent = '已保存 · 可修改';
      } catch (error) { status.textContent = error.message; }
      finally { button.disabled = false; }
    };
  });
}
function comparisonCandidates() { return run.report.candidates.filter(c => comparedIds.has(c.id)); }
function renderMap() {
  const candidates = comparisonCandidates();
  if (!candidates.length && run.report.candidates.length) { $('#view-map').innerHTML = '<div class="no-results"><h3>选择比较导师</h3><p>在上方目录勾选 1–3 位导师，查看匹配图谱。</p></div>'; return; }
  if (!candidates.length) { $('#view-map').innerHTML = '<div class="no-results"><h3>尚无匹配图谱</h3><p>当前导师资料未覆盖该方向，暂不作匹配判断。</p></div>'; return; }
  $('#view-map').innerHTML = `<div class="map-intro"><p class="eyebrow">RESEARCH FIT MAP</p><h3>看见每一项契合</h3><p>同一份研究画像，逐项比较导师。点击卡片，查看你的经历与导师研究之间的依据。</p><div class="map-profile"><span>你的研究目标</span><strong>${escape(run.report.profile.target)}</strong></div></div><div class="fit-matrix"><table><caption class="sr-only">导师匹配判断与证据状态</caption><thead><tr><th scope="col">匹配维度</th>${candidates.map(c => `<th scope="col">${escape(c.name)}<small>${escape(c.school)}</small></th>`).join('')}</tr></thead><tbody>${dimensions.map((dimension, di) => `<tr><th scope="row"><span class="dimension-number">0${di + 1}</span>${dimension}</th>${candidates.map((candidate, ci) => { const claim = candidate.claims.find(c => c.dimension === dimension), state = evidenceState(claim); return `<td><button class="fit-cell ${state.tone}" data-map-candidate="${ci}" data-map-dimension="${di}" aria-pressed="false" aria-label="${escape(candidate.name)} · ${dimension} · 查看依据"><strong>${escape(claim?.level || '待了解')}</strong><span><i></i>${state.label}</span><small>查看依据 ↗</small></button></td>`; }).join('')}</tr>`).join('')}</tbody></table></div><p class="compare-caption">颜色仅表示证据状态，不表示匹配分数。资料缺失保留为待了解；模型复核仍需学科审核。</p><section class="map-detail" id="map-detail" aria-live="polite"><h3>选择一个维度</h3><p>这里会呈现判断理由、学生确认信息与导师官网原文。</p></section>`;
  $('#view-map').querySelectorAll('[data-map-candidate]').forEach(button => {
    button.onclick = () => {
      $('#view-map').querySelectorAll('[data-map-candidate]').forEach(b => b.setAttribute('aria-pressed', String(b === button)));
      const candidate = candidates[Number(button.dataset.mapCandidate)], dimension = dimensions[Number(button.dataset.mapDimension)], claim = candidate.claims.find(c => c.dimension === dimension);
      $('#map-detail').innerHTML = `<h3>${escape(candidate.name)} · ${dimension}</h3>` + (claim ? claimHTML(claim, candidate) : '<p>尚无足够依据，暂不判断。</p>');
      const details = $('#map-detail details'); if (details) details.open = true;
    };
  });
}
function showCandidate() {
  const container = $('#candidate-detail');
  if (!container) return;
  const candidate = run.report.candidates.find(c => c.id === activeCandidateId);
  if (!candidate) return;
  if (!candidateNodes.has(candidate.id)) {
    const wrapper = document.createElement('div'); wrapper.innerHTML = candidateHTML(candidate);
    bindCandidateFeedback(wrapper); bindBriefActions(wrapper);
    candidateNodes.set(candidate.id, wrapper.firstElementChild);
  }
  // Reuse the actual form node so unsaved edits and in-flight save state survive switching.
  container.replaceChildren(candidateNodes.get(candidate.id));
}
function renderCandidateBrowser() {
  const candidates = run.report.candidates, pages = Math.ceil(candidates.length / PAGE_SIZE);
  const browser = $('#candidate-browser'); browser.hidden = !candidates.length || tab === 'trace';
  if (!candidates.length) { browser.replaceChildren(); return; }
  const visible = candidates.slice(candidatePage * PAGE_SIZE, (candidatePage + 1) * PAGE_SIZE);
  browser.innerHTML = `<div class="candidate-browser-heading"><div><h3>候选导师 <span>${candidates.length} 位</span></h3><p>每页最多 6 位 · 逐位查看 · 比较最多 3 位</p></div><div class="candidate-pagination"><button class="download" data-page="-1" ${candidatePage === 0 ? 'disabled' : ''} aria-label="上一页候选">←</button><span aria-live="polite">${candidatePage + 1} / ${pages}</span><button class="download" data-page="1" ${candidatePage + 1 === pages ? 'disabled' : ''} aria-label="下一页候选">→</button></div></div><div class="candidate-options">${visible.map(c => `<div class="candidate-option ${c.id === activeCandidateId ? 'active' : ''}"><button type="button" data-select-candidate="${escape(c.id)}" aria-pressed="${c.id === activeCandidateId}" aria-controls="candidate-detail"><strong>${escape(c.name)}</strong><span>${escape(c.school)} · ${escape(c.fit)}</span></button><label><input type="checkbox" data-compare-candidate="${escape(c.id)}" ${comparedIds.has(c.id) ? 'checked' : ''} ${!comparedIds.has(c.id) && comparedIds.size >= COMPARE_LIMIT ? 'disabled' : ''}>比较<span class="sr-only">${escape(c.name)}</span></label></div>`).join('')}</div><div class="comparison-selection"><span>已选 ${comparedIds.size} / 3</span>${comparisonCandidates().map(c => `<button class="download" data-remove-comparison="${escape(c.id)}" aria-label="移除比较：${escape(c.name)}">${escape(c.name)} ×</button>`).join('')}<button class="text-button" data-tab="compare">查看比较 →</button></div>`;
  browser.querySelectorAll('[data-select-candidate]').forEach(button => { button.onclick = () => {
    activeCandidateId = button.dataset.selectCandidate; showCandidate(); setTab('report'); renderCandidateBrowser();
    browser.querySelector('[data-select-candidate][aria-pressed=true]').focus({ preventScroll: true });
  }; });
  browser.querySelectorAll('[data-page]').forEach(button => { button.onclick = () => {
    candidatePage = Math.max(0, Math.min(pages - 1, candidatePage + Number(button.dataset.page)));
    activeCandidateId = candidates[candidatePage * PAGE_SIZE].id;
    showCandidate(); renderCandidateBrowser();
    browser.querySelector('[data-select-candidate]').focus({ preventScroll: true });
  }; });
  browser.querySelectorAll('[data-compare-candidate]').forEach(input => { input.onchange = () => {
    if (input.checked && comparedIds.size < COMPARE_LIMIT) comparedIds.add(input.dataset.compareCandidate);
    else comparedIds.delete(input.dataset.compareCandidate);
    renderCandidateBrowser(); renderComparisons();
    browser.querySelector(`[data-compare-candidate="${CSS.escape(input.dataset.compareCandidate)}"]`).focus({ preventScroll: true });
  }; });
  browser.querySelectorAll('[data-remove-comparison]').forEach(button => { button.onclick = () => {
    comparedIds.delete(button.dataset.removeComparison); renderCandidateBrowser(); renderComparisons();
    browser.querySelector('.comparison-selection [data-tab]').focus({ preventScroll: true });
  }; });
}
function renderComparisons() {
  const candidates = comparisonCandidates();
  const comparisons = [
    ['研究方向', c => (briefFor(c)?.directions || []).map(d => d.name).join('、')],
    ['职业路径', c => [...new Set((briefFor(c)?.directions || []).flatMap(d => d.careers))].join('；')],
    ['职称与任职', c => (briefFor(c)?.facts || []).map(f => f.label + '：' + f.text).join('；')],
    ['学术特点', c => (briefFor(c)?.strengths || []).map(s => s.title + '：' + s.text).join('；')]
  ];
  $('#view-compare').innerHTML = candidates.length ? `<div class="compare-wrap"><table><thead><tr><th>比较维度</th>${candidates.map(c => `<th>${escape(c.name)}<br><span class="muted">${escape(c.school)}</span></th>`).join('')}</tr></thead><tbody>${comparisons.map(([label, content]) => `<tr><td>${label}</td>${candidates.map(c => `<td>${escape(content(c) || '资料待补充')}</td>`).join('')}</tr>`).join('')}</tbody></table></div><p class="compare-caption">职业路径为一般方向建议；学术特点基于公开资料，不是导师总排名。详细来源见匹配概览。</p>` : '<div class="no-results"><h3>当前没有可比较的候选</h3><p>在上方目录勾选 1–3 位导师。</p></div>';
  renderMap();
}
function renderReport() {
  if (!run?.report) { $('#view-map').innerHTML = '<div class="empty-state"><h3>匹配图谱</h3><p>生成推荐后，逐项查看研究契合与双方依据。</p></div>'; $('#view-report').innerHTML = empty; $('#view-compare').innerHTML = '<div class="empty-state"><h3>先完成一次推荐</h3><p>这里会并排展示研究方向、职业路径和学术特点。</p></div>'; return; }
  const report = run.report;
  if (candidateRunId !== credentials.id) {
    candidateRunId = credentials.id; candidatePage = 0;
    activeCandidateId = report.candidates[0]?.id;
    comparedIds = new Set(report.candidates.slice(0, COMPARE_LIMIT).map(c => c.id));
    candidateNodes = new Map();
  }
  const summary = `<div class="run-summary"><p>本次目标：<strong>${escape(report.profile.target)}</strong><br>画像版本 ${report.profile.revision} · ${report.candidates.length} 位候选 · ${report.mode === 'live_model_with_sample_library' ? 'DeepSeek 真实分析' : '样例规则分析'}</p><button class="download" id="download">下载报告 JSON ↓</button></div><div class="report-note">${escape(report.coverage)} ${report.mode === 'live_model_with_sample_library' ? '已调用真实模型分析与复核；未进行全网搜索，结果仍需学科审核。' : '未联网搜索、未调用大模型，引用含义仍待复核。'}${report.refresh?.some(r => r.status === 'retained_snapshot') ? ' 部分官网刷新失败，已保留历史快照。' : ''}</div>`;
  const feedback = `<section class="feedback-panel"><h3>结果反馈</h3><p>指出不清楚的推荐理由、缺少的信息或你希望增加的比较项。</p><div class="feedback-row"><textarea id="feedback" aria-label="Demo 反馈" maxlength="2000" rows="2" placeholder="例如：我希望更清楚地看到自己的项目能迁移到什么研究任务。"></textarea><button class="primary" id="save-feedback">保存反馈</button></div><p class="feedback-status" id="feedback-status" role="status">${run.feedback?.length ? `已保存 ${run.feedback.length} 条本地反馈。` : ''}</p></section>`;
  $('#view-report').innerHTML = summary + (report.candidates.length ? `<div class="candidate-grid" id="candidate-detail"></div>` : `<div class="no-results"><div class="zero">∅</div><h3>资料未覆盖，暂时不推荐。</h3><p>当前样本库未检索到足以支持该研究目标的导师证据。这表示资料覆盖不足，不表示没有合适导师，也不表示你的能力不足。</p><p>已完成一次有限的样本目录检查。下一步需要接入相关院系官网与论文资料。</p></div>`) + feedback;
  renderCandidateBrowser();
  showCandidate();
  renderComparisons();
  setupChat();
  $('#download').onclick = () => { const blob = new Blob([JSON.stringify({ ...report, mentor_briefs: run.mentor_briefs, trace: run.trace }, null, 2)], { type: 'application/json' }); const url = URL.createObjectURL(blob); const a = document.createElement('a'); a.href = url; a.download = '研路ai导师推荐Demo报告.json'; a.click(); setTimeout(() => URL.revokeObjectURL(url), 1000); };
  $('#save-feedback').onclick = async () => { const button = $('#save-feedback'); button.disabled = true; try { await api('feedback', { id: credentials.id, text: $('#feedback').value }); $('#feedback-status').textContent = '反馈已保存在本机，已关联本次画像与报告。'; $('#feedback').value = ''; } catch (e) { $('#feedback-status').textContent = e.message; } finally { button.disabled = false; } };
}
function render() {
  renderChatPrompts();
  const trace = run?.trace || [], completed = new Set(trace.map(t => t.step));
  $('#pipeline').innerHTML = config.steps.map(([id, label], i) => `<div class="step ${completed.has(id) ? 'done' : ''}"><span class="step-number">${completed.has(id) ? '✓' : String(i + 1).padStart(2, '0')}</span><span class="step-name">${escape(label)}</span></div>`).join('');
  $('#trace-count').textContent = trace.length;
  const statuses = { running: '执行中', awaiting_input: '等待你的补充', complete: '报告已生成', failed: '执行未完成', interrupted: '需要重新运行' };
  $('#run-state').textContent = statuses[run?.status] || '等待开始';
  $('#run-state').className = 'state-label ' + (run?.status || '');
  $('#result-heading').textContent = run?.report ? (run.report.candidates.length ? '匹配结果' : '证据覆盖') : '匹配概览';
  $('#status-message').textContent = run ? statuses[run.status] : '';
  $('#recovery').hidden = !run?.can_retry;
  $('#view-trace').innerHTML = `<p class="trace-intro">以下是本次真实执行的节点记录。LangGraph 负责流程与追问恢复。${run?.report?.mode === 'live_model_with_sample_library' || run?.trace.some(t => t.step === 'model_start') ? '本次使用真实模型，调用详情和 Token 用量记录在节点数据中。' : '规则模式没有大模型或搜索调用。'}</p>${run?.report ? `<div class="metrics"><div><strong>${trace.length}</strong><span>已执行步骤</span></div><div><strong>${run.report.usage.model_requests}</strong><span>模型调用</span></div><div><strong>${run.report.usage.model_requests ? run.report.usage.total_tokens.toLocaleString() : '¥0'}</strong><span>${run.report.usage.model_requests ? 'Token · 费用以账单为准' : 'API 费用'}</span></div><div><strong>${(run.elapsed_ms / 1000).toFixed(2)}s</strong><span>本地执行耗时</span></div></div>` : ''}<div class="trace-list">${trace.map(t => `<article class="trace-item"><div class="trace-meta"><h3>${escape(config.steps.find(([id]) => id === t.step)?.[1] || ({ refresh: '读取最新官网', model_start: '调用真实模型', review_start: '模型语义复核', supplement: '有限补查' }[t.step]) || t.step)}</h3><time>${escape(new Date(t.at).toLocaleTimeString('zh-CN', { hour12: false }))}</time></div><p>${escape(t.summary)}</p><details><summary>查看节点数据</summary><pre>${escape(JSON.stringify(t.detail, null, 2))}</pre></details></article>`).join('') || '<p class="trace-intro">开始运行后，这里会记录每一步的输入、产物与限制。</p>'}</div>`;
  $('#clarification').hidden = run?.status !== 'awaiting_input';
  if (run?.status === 'awaiting_input') {
    $('#clarification').innerHTML = '<h3>画像待完善</h3><p>请返回研究画像确认研究目标，再从新版本生成推荐。</p>';

  }
  if (run?.error) $('#form-error').textContent = run.error;
  modeUI(); renderReport(); setTab(tab);
}
async function poll() {
  try {
    const next = await api('run', null, '?id=' + encodeURIComponent(credentials.id)); const changed = !run || run.trace.length !== next.trace.length || run.status !== next.status; run = next; if (changed) render();
    if (run.status === 'running') pollTimer = setTimeout(poll, 250);
    else setBusy(false);
  } catch (error) { setBusy(false); $('#form-error').textContent = error.message; }
}
async function startImported() {
  if (busy || !importContext) return;
  $('#form-error').textContent = '';
  clearTimeout(pollTimer); setBusy(true);
  try {
    if (!importContext.preview.ready) throw Error(importContext.preview.clarification_reasons.join('；'));
    if (!config.live_available) throw Error('推荐分析服务暂未启用，请稍后重试。');
    // Stable per confirmed source version, including across tabs and reloads.
    importRequestId = importContext.submission_id;
    credentials = await api('start-from-profile', { confirmed: true, mode: 'live', refresh: true, submission_id: importContext.submission_id, profile_revision: importContext.profile_revision, request_id: importRequestId }, '', importContext.key);
    const fragment = new URLSearchParams({ id: credentials.id, token: credentials.token, submission_id: importContext.submission_id, profile_revision: importContext.profile_revision, profile_key: importContext.key });
    history.replaceState(null, '', '#' + fragment);
    $('#run').hidden = true;
    run = null; tab = 'report'; render(); await poll();
  } catch (error) { setBusy(false); $('#run').hidden = false; $('#form-error').textContent = error.message; }
}
document.addEventListener('click', event => {
  const button = event.target.closest('[data-tab]'); if (button) setTab(button.dataset.tab);
});
async function loadImport(ref) {
  const preview = await api('profile', null, '?' + new URLSearchParams({ submission_id: ref.submission_id, profile_revision: ref.profile_revision }), ref.key);
  importContext = { ...ref, preview };
  $('#profile-status').textContent = '已确认版本';
  $('#imported-target').textContent = preview.target || '研究目标待确认';
  $('#experience').textContent = preview.experience || '本版本尚未补充相关经历。';
  const profileURL = 'profile.html#' + new URLSearchParams({ id: ref.submission_id, key: ref.key, revision: ref.profile_revision });
  $('#profile-edit').hidden = ref.key.startsWith('r1.');
  $('#profile-edit').href = './#' + new URLSearchParams({ edit: '1', id: ref.submission_id, key: ref.key, return_to: 'mentor' });
  $('#nav-profile').href = $('#profile-edit').hidden ? profileURL : $('#profile-edit').href;
  $('#profile-back').href = profileURL; $('#profile-back').textContent = '查看研究画像 ↗';
  $('#import-summary').hidden = false;
  $('#import-summary').innerHTML = '<strong>已导入确认画像 · 版本 ' + escape(preview.source.profile_revision) + '</strong><p>来源：问卷 Agent。调整研究方向请返回原画像；地区等偏好已保留，当前候选库尚未逐项核验。</p><details><summary>查看确认依据</summary>' + [...preview.target_evidence, ...preview.preparation_evidence].map(r => '<p>' + escape(r.quote) + '</p>').join('') + '</details>';
}
$('#run').onclick = startImported;
$('#retry-run').onclick = async () => {
  if (!credentials || busy) return; setBusy(true); $('#form-error').textContent = '';
  try { await api('retry', { id: credentials.id }); await poll(); }
  catch (error) { setBusy(false); $('#form-error').textContent = error.message; }
};
try {
  config = await api('config'); render();
  const saved = new URLSearchParams(location.hash.slice(1));
  if (saved.get('id') && saved.get('token')) {
    credentials = { id: saved.get('id'), token: saved.get('token') }; await poll();
    if (run?.report) {
      $('#profile-status').textContent = run.report.source ? '报告绑定版本' : '历史样例';
      $('#imported-target').textContent = run.report.profile.target;
      $('#experience').textContent = run.report.profile.experience || '本版本未补充相关经历。';
    }
    if (saved.get('submission_id') && saved.get('profile_key')) await loadImport({ submission_id: saved.get('submission_id'), profile_revision: Number(saved.get('profile_revision')), key: saved.get('profile_key') });
  } else if (saved.get('submission_id') && saved.get('profile_key')) {
    await loadImport({ submission_id: saved.get('submission_id'), profile_revision: Number(saved.get('profile_revision')), key: saved.get('profile_key') });
    await startImported();
  }
} catch (error) { $('#form-error').textContent = '暂时无法读取服务或画像：' + error.message; }
