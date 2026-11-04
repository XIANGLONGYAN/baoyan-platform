/* 办公指令台 · 面板逻辑
 *
 * 界面完全由 /api/manifest 驱动 —— 命令清单、字段、类型、必填性都从
 * 命令行解析树生成。前端不硬编码任何一条命令，所以命令行加了参数，
 * 刷新页面就能用，不会出现「面板有、命令没有」的分叉。
 */

'use strict';

const $ = (id) => document.getElementById(id);

const MOD_EXT = {
  doc:   ['docx'],
  sheet: ['xlsx', 'xlsm', 'csv', 'tsv'],
  slide: ['pptx'],
};

const state = {
  commands: [],
  group: '文字',
  current: null,
  jobId: null,
  timer: null,
  values: {},      // dest -> 值
  files: [],       // 多文件字段的路径列表
  lastArgv: [],
};

/* ------------------------------------------------------------------ 工具 */

function el(tag, cls, text) {
  const n = document.createElement(tag);
  if (cls) n.className = cls;
  if (text != null) n.textContent = text;
  return n;
}

/* 字段说明的取法。
 * 标签本身已经是从 help 里截出来的，把整段 help 再显示一遍会变成
 * 「按这一列的取值拆」+「按这一列的取值拆（列名或列序号）」这种重读。
 * 这里剥掉标签前缀，只留补充信息；没有补充信息就不显示。 */
function noteFor(a, fallback) {
  const full = (a.help || '').trim();
  if (!full) return fallback || '';
  let h = full;
  if (a.label && h.startsWith(a.label)) h = h.slice(a.label.length).trim();
  h = h.replace(/^[（(]\s*/, '').replace(/\s*[）)]$/, '').trim();
  return h;
}

function addNote(wrap, a, fallback) {
  const n = noteFor(a, fallback);
  if (n) wrap.appendChild(el('div', 'note', n));
}

async function api(path, body) {
  const opt = body
    ? { method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(body) }
    : {};
  const r = await fetch(path, opt);
  const t = await r.text();
  let j;
  try { j = JSON.parse(t); } catch (e) { j = { ok: false, error: t }; }
  if (!r.ok || j.ok === false) throw new Error(j.error || ('HTTP ' + r.status));
  return j;
}

function baseName(p) {
  const s = String(p).replace(/\/+$/, '');
  const i = s.lastIndexOf('/');
  return i >= 0 ? s.slice(i + 1) : s;
}

/* ------------------------------------------------------------ 环境状态栏 */

async function loadStatus() {
  const box = $('status');
  box.innerHTML = '';
  try {
    const { status } = await api('/api/status');
    const add = (cls, label, val) => {
      const c = el('span', 'chip ' + cls);
      c.innerHTML = '<b>' + label + '</b>' + (val ? ' ' + val : '');
      box.appendChild(c);
    };
    add(status.missing.length ? 'err' : 'ok', 'Python', status.python);
    add(status.libreoffice ? 'ok' : 'warn', 'LibreOffice',
        status.libreoffice ? '已就绪' : '未装（PDF 走 Chrome）');
    add(status.chrome ? 'ok' : 'warn', 'Chrome',
        status.chrome ? '已就绪' : '未找到');
  } catch (e) {
    box.appendChild(el('span', 'chip err', '状态读取失败：' + e.message));
  }
}

/* -------------------------------------------------------------- 命令列表 */

async function loadManifest() {
  const { commands } = await api('/api/manifest');
  state.commands = commands;
  renderTabs();
  renderList();
}

function groups() {
  const seen = [];
  for (const c of state.commands) {
    if (!seen.includes(c.group)) seen.push(c.group);
  }
  return seen;
}

function renderTabs() {
  const box = $('tabs');
  box.innerHTML = '';
  for (const g of groups()) {
    const b = el('button', 'tab' + (g === state.group ? ' on' : ''), g);
    b.onclick = () => { state.group = g; renderTabs(); renderList(); };
    box.appendChild(b);
  }
}

function renderList() {
  const box = $('cmdlist');
  box.innerHTML = '';
  const items = state.commands.filter(c => c.group === state.group);
  for (const c of items) {
    const d = el('div', 'cmd' + (state.current === c ? ' on' : ''));
    d.appendChild(el('div', 't', c.action));
    d.appendChild(el('div', 'u', 'run.sh ' + (c.module ? c.module + ' ' : '') + c.action));
    d.onclick = () => select(c);
    box.appendChild(d);
  }
  $('cmd-count').textContent = items.length + ' 条命令';
}

/* ------------------------------------------------------------------ 表单 */

function select(cmd) {
  state.current = cmd;
  state.values = {};
  state.files = [];
  if (cmd && cmd.module) {
    history.replaceState(null, '', '#' + cmd.module + '/' + cmd.action);
  }
  renderList();
  renderForm();
}

/* 支持深链：#sheet/split 直接定位到那条命令 */
function selectFromHash() {
  const h = (location.hash || '').replace(/^#/, '');
  if (!h) return false;
  const [mod, act] = h.split('/');
  const c = state.commands.find(x => x.module === mod && x.action === act);
  if (!c) return false;
  state.group = c.group;
  renderTabs();
  select(c);
  return true;
}

function renderForm() {
  const c = state.current;
  const form = $('form');
  form.innerHTML = '';
  const runBtn = $('btn-run');
  const clrBtn = $('btn-clear');
  const helpBtn = $('btn-help');

  if (!c) {
    $('form-title').textContent = '选一条命令';
    $('form-desc').textContent = '左侧点一条命令，这里会按它的参数自动生成表单。';
    $('form-usage').hidden = true;
    runBtn.disabled = clrBtn.disabled = helpBtn.disabled = true;
    return;
  }

  $('form-title').textContent = (c.module ? c.module + ' · ' : '') + c.action;
  $('form-desc').textContent = c.title;
  const u = $('form-usage');
  u.textContent = 'run.sh ' + (c.module ? c.module + ' ' : '') + c.action + '  （完整选项见「命令行用法」）';
  u.hidden = false;
  runBtn.disabled = clrBtn.disabled = helpBtn.disabled = false;

  if (c.raw) {
    const d = el('div', 'field wide');
    d.appendChild(el('label', null, '这是一条通用命令，点「运行」直接在终端输出里执行。'));
    form.appendChild(d);
    return;
  }

  for (const a of c.args) {
    form.appendChild(buildField(a, c));
  }
}

function buildField(a, cmd) {
  const wrap = el('div', 'field');
  const isList = a.kind === 'files';

  if (a.kind === 'files' || a.kind === 'file' || a.kind === 'out') wrap.classList.add('wide');
  if (a.kind === 'bool') wrap.classList.add('check');

  if (a.kind === 'bool') {
    const cb = el('input');
    cb.type = 'checkbox';
    cb.id = 'f-' + a.name;
    cb.checked = !!a.default_on;
    state.values[a.name] = cb.checked;
    cb.onchange = () => { state.values[a.name] = cb.checked; };
    const lab = el('label', null, a.label + (a.required ? ' *' : ''));
    lab.htmlFor = cb.id;
    wrap.appendChild(cb);
    wrap.appendChild(lab);
    addNote(wrap, a);
    return wrap;
  }

  const lab = el('label', null, a.label);
  if (a.required) lab.appendChild(el('span', 'req', '*'));
  lab.htmlFor = 'f-' + a.name;
  wrap.appendChild(lab);

  if (isList) {
    const picked = el('div', 'picked');
    picked.id = 'picked-' + a.name;
    const row = el('div', 'row');
    const inp = el('input');
    inp.type = 'text';
    inp.placeholder = '粘一个路径，或点右边选择；支持目录和通配符';
    const addBtn = el('button', 'btn ghost', '添加');
    addBtn.type = 'button';
    const pickBtn = el('button', 'btn ghost', '选择');
    pickBtn.type = 'button';

    const sync = () => {
      picked.innerHTML = '';
      state.files.forEach((p, i) => {
        const pill = el('span', 'pill');
        pill.appendChild(el('span', null, p));
        const x = el('b', null, '×');
        x.onclick = () => { state.files.splice(i, 1); sync(); };
        pill.appendChild(x);
        picked.appendChild(pill);
      });
      picked.style.display = state.files.length ? 'flex' : 'none';
    };

    const add = (v) => {
      const s = String(v || '').trim();
      if (s && !state.files.includes(s)) { state.files.push(s); sync(); }
      inp.value = '';
    };

    addBtn.onclick = () => add(inp.value);
    inp.onkeydown = (e) => { if (e.key === 'Enter') { e.preventDefault(); add(inp.value); } };
    pickBtn.onclick = async () => {
      try {
        const r = await api('/api/pick', {
          mode: 'file', prompt: '选择' + (cmd.group || '') + '文件',
          exts: MOD_EXT[cmd.module] || [],
        });
        (r.paths || []).forEach(add);
      } catch (e) { flash(e.message); }
    };

    row.appendChild(inp);
    row.appendChild(addBtn);
    row.appendChild(pickBtn);
    wrap.appendChild(picked);
    wrap.appendChild(row);
    addNote(wrap, a, '可多选；目录会被自动摊开成其中的文件');
    sync();
    return wrap;
  }

  if (a.kind === 'file' || a.kind === 'out') {
    const row = el('div', 'row');
    const inp = el('input');
    inp.type = 'text';
    inp.placeholder = a.kind === 'out' ? '留空 = 写到默认输出目录' : '点右边选择';
    inp.oninput = () => { state.values[a.name] = inp.value; };
    const pickBtn = el('button', 'btn ghost', a.kind === 'out' ? '选目录' : '选择');
    pickBtn.type = 'button';
    pickBtn.onclick = async () => {
      try {
        const r = await api('/api/pick', {
          mode: a.kind === 'out' ? 'dir' : 'file',
          prompt: a.kind === 'out' ? '选择输出位置' : '选择文件',
          exts: a.kind === 'out' ? [] : (MOD_EXT[cmd.module] || []),
        });
        if (r.paths && r.paths.length) {
          inp.value = r.paths[0];
          state.values[a.name] = inp.value;
        }
      } catch (e) { flash(e.message); }
    };
    row.appendChild(inp);
    row.appendChild(pickBtn);
    wrap.appendChild(row);
    // out 的占位文字已经说明了「留空 = 默认输出目录」，不用再补一行说明
    if (a.kind !== 'out') addNote(wrap, a);
    return wrap;
  }

  if (a.kind === 'choice') {
    const sel = el('select');
    const blank = el('option', null, '（默认）');
    blank.value = '';
    sel.appendChild(blank);
    for (const ch of a.choices) {
      const o = el('option', null, ch);
      o.value = ch;
      sel.appendChild(o);
    }
    sel.value = a.default != null ? String(a.default) : '';
    state.values[a.name] = sel.value;
    sel.onchange = () => { state.values[a.name] = sel.value; };
    wrap.appendChild(sel);
    addNote(wrap, a);
    return wrap;
  }

  const inp = el('input');
  inp.type = (a.kind === 'int' || a.kind === 'float') ? 'number' : 'text';
  if (a.kind === 'float') inp.step = 'any';
  inp.placeholder = a.default != null ? String(a.default) : '';
  if (a.default != null) { inp.value = String(a.default); state.values[a.name] = inp.value; }
  inp.oninput = () => { state.values[a.name] = inp.value; };
  wrap.appendChild(inp);
  addNote(wrap, a);
  return wrap;
}

function flash(msg) {
  $('run-hint').textContent = msg;
  setTimeout(() => { if ($('run-hint').textContent === msg) $('run-hint').textContent = ''; }, 4000);
}

/* -------------------------------------------------------------------- 运行 */

function buildArgv() {
  const c = state.current;
  const positional = [];
  const options = [];

  for (const a of c.args) {
    if (a.name === 'files') {
      positional.push(...state.files);
      continue;
    }
    const v = state.values[a.name];
    if (a.flag == null) {                       // 位置参数
      if (v != null && String(v).trim() !== '') positional.push(String(v).trim());
      continue;
    }
    if (a.kind === 'bool') {
      const on = !!v;
      // default_on=true 的选项是「反向开关」（如 --no-freeze），
      // 勾 = 保持默认、不传；取消勾 = 传上去
      if (a.default_on ? !on : on) options.push(a.flag);
      continue;
    }
    if (v == null || String(v).trim() === '') continue;
    options.push(a.flag, String(v).trim());
  }
  return { positional, options };
}

function checkRequired() {
  const c = state.current;
  if (!c || c.raw) return null;
  for (const a of c.args) {
    if (!a.required) continue;
    if (a.name === 'files') {
      if (!state.files.length) return '「' + a.label + '」至少要有一个文件';
      continue;
    }
    const v = state.values[a.name];
    if (v == null || String(v).trim() === '') return '「' + a.label + '」是必填的';
  }
  return null;
}

async function run() {
  const bad = checkRequired();
  if (bad) { flash(bad); return; }

  const { positional, options } = buildArgv();
  if (!positional.length && !options.length && !state.current.raw) {
    flash('还没有填任何参数');
    return;
  }

  setJobState('run', '运行中');
  $('log').textContent = '';
  $('results').innerHTML = '';
  $('btn-run').disabled = true;
  $('btn-cancel').disabled = false;

  try {
    const r = await api('/api/run', {
      module: state.current.module,
      action: state.current.action,
      positional, options,
      raw: !!state.current.raw,
    });
    state.jobId = r.id;
    state.lastArgv = r.argv || [];
    $('job-title').textContent = r.argv.join(' ');
    poll();
  } catch (e) {
    appendLog('✗ ' + e.message + '\n');
    setJobState('err', '启动失败');
    $('btn-run').disabled = false;
    $('btn-cancel').disabled = true;
  }
}

function poll() {
  clearInterval(state.timer);
  state.timer = setInterval(async () => {
    if (!state.jobId) return;
    let j;
    try {
      j = await api('/api/job?id=' + encodeURIComponent(state.jobId));
    } catch (e) { return; }
    renderLog(j.lines || []);
    if (j.status !== 'running') {
      clearInterval(state.timer);
      state.timer = null;
      $('btn-run').disabled = false;
      $('btn-cancel').disabled = true;
      if (j.status === 'done') setJobState('ok', '完成 ' + j.elapsed + 's');
      else if (j.status === 'canceled') setJobState('err', '已取消');
      else setJobState('err', '失败（退出码 ' + j.returncode + '）');
      renderResults(j.result, j.status);
    }
  }, 400);
}

function setJobState(kind, text) {
  $('job-dot').className = 'dot ' + kind;
  const s = $('job-state');
  s.className = 'state ' + kind;
  s.textContent = text;
}

function renderLog(lines) {
  const box = $('log');
  const atBottom = box.scrollTop + box.clientHeight >= box.scrollHeight - 24;
  box.innerHTML = '';
  for (const line of lines) {
    const s = el('span');
    if (/^\s*✗/.test(line)) s.className = 'l-err';
    else if (/^\s*✓/.test(line)) s.className = 'l-ok';
    else if (/^===/.test(line)) s.className = 'l-head';
    s.textContent = line + '\n';
    box.appendChild(s);
  }
  if (atBottom) box.scrollTop = box.scrollHeight;
}

function appendLog(text) {
  const box = $('log');
  box.textContent += text;
  box.scrollTop = box.scrollHeight;
}

function renderResults(result, status) {
  const box = $('results');
  box.innerHTML = '';
  if (status !== 'done' || !result) return;
  const outs = result.outputs || [];
  if (result.summary) box.appendChild(el('div', 'reshead', '✓ ' + result.summary));
  if (!outs.length) {
    if (!result.summary) box.appendChild(el('div', 'empty', '这条命令不产出文件。'));
    return;
  }
  const head = el('div', 'reshead', '产出文件（' + outs.length + ' 个）');
  box.appendChild(head);
  for (const p of outs) {
    const r = el('div', 'res');
    r.appendChild(el('span', 'path', p));
    const b = el('button', 'btn ghost small', '显示');
    b.onclick = () => api('/api/reveal', { path: p }).catch(() => {});
    r.appendChild(b);
    box.appendChild(r);
  }
}

/* -------------------------------------------------------------------- 绑定 */

$('btn-run').onclick = run;
$('btn-clear').onclick = () => { state.values = {}; state.files = []; renderForm(); };
$('btn-cancel').onclick = async () => {
  if (state.jobId) { try { await api('/api/cancel', { id: state.jobId }); } catch (e) {} }
};
$('btn-help').onclick = async () => {
  const c = state.current;
  if (!c) return;
  const box = $('log');
  box.textContent = '正在取帮助…';
  try {
    const r = await api('/api/help?module=' + c.module + '&action=' + c.action);
    box.textContent = r.text || '（没有帮助文本）';
  } catch (e) { box.textContent = e.message; }
};
$('btn-outdir').onclick = () => api('/api/open-outdir').catch(e => flash(e.message));
$('btn-doctor').onclick = async () => {
  state.current = { module: '', action: 'doctor', group: '通用', title: '环境体检', args: [], raw: true };
  renderList();
  renderForm();
  await api('/api/run', { module: '', action: 'doctor', positional: [], options: [], raw: true })
    .then(r => { state.jobId = r.id; state.lastArgv = r.argv; $('job-title').textContent = r.argv.join(' ');
                 setJobState('run', '体检中'); $('log').textContent = ''; poll(); })
    .catch(e => flash(e.message));
};

document.addEventListener('keydown', (e) => {
  if ((e.metaKey || e.ctrlKey) && e.key === 'Enter') { e.preventDefault(); run(); }
});

(async () => {
  await loadStatus();
  try {
    await loadManifest();
    selectFromHash();
  } catch (e) {
    $('cmdlist').innerHTML = '';
    $('cmdlist').appendChild(el('div', 'empty', '命令清单读取失败：' + e.message));
  }
})();
