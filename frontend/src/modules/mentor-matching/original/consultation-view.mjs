const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));

// Progress is supplied by the server. Animation only reveals an already checked answer.
export function createConsultationView(container, sourceLink) {
  const entries = new Map();
  const expected = new Set();
  let selectedKey = '', connectionIssue = false;
  const nearBottom = () => container.scrollHeight - container.scrollTop - container.clientHeight < 64;
  const follow = enabled => { if (enabled) container.scrollTop = container.scrollHeight; };
  function showAnswer(entry, answer, animate) {
    const target = entry.node.querySelector('.chat-answer');
    const controls = entry.node.querySelector('.answer-reveal');
    const finish = () => {
      cancelAnimationFrame(entry.frame);
      const stick = nearBottom(); target.textContent = answer;
      target.setAttribute('aria-busy', 'false'); controls.hidden = true;
      entry.node.querySelector('.answer-announcement').textContent = '回答已完整呈现。';
      follow(stick);
    };
    if (!animate || matchMedia('(prefers-reduced-motion: reduce)').matches) { finish(); return; }
    controls.hidden = false; controls.querySelector('button').onclick = finish;
    target.setAttribute('aria-busy', 'true');
    const chars = Array.from(answer), start = performance.now(), duration = Math.min(6500, Math.max(1400, chars.length * 9));
    function frame(now) {
      if (!entry.node.isConnected) { finish(); return; }
      const count = Math.min(chars.length, Math.ceil(chars.length * (now - start) / duration));
      const stick = nearBottom(); target.textContent = chars.slice(0, count).join(''); follow(stick);
      if (count < chars.length) entry.frame = requestAnimationFrame(frame); else finish();
    }
    entry.frame = requestAnimationFrame(frame);
  }
  function refreshTimers() {
    for (const entry of entries.values()) {
      const timer = entry.node.querySelector('[data-chat-elapsed]');
      if (!timer || !entry.node.isConnected) continue;
      const elapsed = Math.max(0, Math.floor((Date.now() - Date.parse(entry.message.created_at)) / 1000));
      timer.textContent = connectionIssue ? '连接暂时中断，正在重新获取状态…' : `已等待 ${Number.isFinite(elapsed) ? elapsed : 0} 秒${elapsed >= 30 ? ' · 回答仍在处理中，可以先浏览已有资料。' : ''}`;
    }
  }
  setInterval(refreshTimers, 1000);
  return {
    expect(requestId) { expected.add(requestId); },
    setConnectionIssue(value) { connectionIssue = value; refreshTimers(); },
    reset() { for (const entry of entries.values()) cancelAnimationFrame(entry.frame); entries.clear(); expected.clear(); container.replaceChildren(); },
    render(messages, candidates, selection) {
      const sources = [...candidates.flatMap(c => c.sources), ...messages.flatMap(m => m.extra_sources || [])];
      const selectionChanged = selectedKey !== selection; selectedKey = selection;
      const stick = nearBottom() || selectionChanged;
      const visible = [];
      for (const message of messages) {
        let entry = entries.get(message.request_id);
        if (!entry) {
          entry = { node: document.createElement('article'), signature: '', frame: 0 };
          entry.node.className = 'chat-turn'; entries.set(message.request_id, entry);
        }
        const signature = JSON.stringify(message);
        if (signature !== entry.signature) {
          const animate = (entry.message?.status === 'running' || expected.has(message.request_id)) && message.status === 'complete';
          if (message.status !== 'running') expected.delete(message.request_id);
          const wasOpen = entry.node.querySelector('.chat-process')?.open;
          cancelAnimationFrame(entry.frame);
          const candidate = candidates.find(c => c.id === message.candidate_id);
          const progress = message.progress || [];
          const current = progress.at(-1);
          const running = message.status === 'running';
          const usedSources = sources.filter((s, i, list) => message.source_ids?.includes(s.id) && list.findIndex(other => other.id === s.id) === i);
          entry.node.dataset.status = message.status;
          entry.node.innerHTML = `<p class="chat-context">${escape(candidate?.name || '本次推荐')}</p><p class="chat-question-text">${escape(message.text)}</p>
            ${progress.length || running ? `<details class="chat-process" ${wasOpen === true || (wasOpen === undefined && running) ? 'open' : ''}><summary><span class="process-indicator ${running ? 'active' : message.status}"></span><span>${escape(current?.label || '正在处理问题')}</span>${running ? '<span class="waiting-dots" aria-hidden="true">•••</span>' : ''}</summary>${running ? '<p class="chat-elapsed" data-chat-elapsed aria-live="off"></p>' : ''}<ol>${progress.map((event, i) => `<li class="${i === progress.length - 1 && running ? 'process-current' : ''}" data-step="${escape(event.step)}"><span>${escape(event.label)}</span><p>${escape(event.detail)}</p></li>`).join('')}</ol>${usedSources.length ? `<details class="chat-used-sources"><summary>查看本次资料 · ${usedSources.length} 份</summary>${usedSources.map(sourceLink).join('')}</details>` : ''}</details>` : ''}
            <div class="answer-reveal" hidden><span>回答已核对，正在展开</span><button type="button" class="text-button">显示完整回答</button></div><div class="chat-answer" aria-live="off"></div><span class="answer-announcement sr-only" role="status"></span>
            ${message.citations?.length ? `<details class="brief-evidence"><summary>回答依据</summary>${message.citations.map(ref => `<blockquote>${escape(ref.quote)}</blockquote>${sources.filter(s => s.id === ref.source_id).slice(0, 1).map(sourceLink).join('')}`).join('')}</details>` : ''}
            ${message.status === 'complete' ? `<small>${message.skills?.length ? message.skills.map(s => escape(s.label)).join(' · ') + ' · ' : ''}${message.kind === 'general_guidance' ? '通用方向建议' : message.kind === 'career_facts' ? '基于公开招聘资料 · 以企业最新要求为准' : '基于报告资料 · 非独立事实复核'}</small>` : ''}`;
          entry.signature = signature; entry.message = message;
          if (message.status === 'complete') showAnswer(entry, message.answer, animate);
          if (message.status === 'failed') entry.node.querySelector('.chat-answer').textContent = message.error;
        }
        visible.push(entry.node);
      }
      // Keep existing nodes and open details intact during polling and fullscreen changes.
      for (const child of [...container.children]) if (!visible.includes(child)) child.remove();
      visible.forEach((node, i) => { if (container.children[i] !== node) container.insertBefore(node, container.children[i] || null); });
      if (!visible.length) container.innerHTML = '<p class="chat-empty">可以问：这个方向研究什么？需要哪些能力？这位老师有哪些值得关注的学术特点？</p>';
      refreshTimers(); follow(stick);
    }
  };
}
