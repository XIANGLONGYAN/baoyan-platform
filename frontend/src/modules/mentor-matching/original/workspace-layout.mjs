const workspace = document.querySelector('.workspace');
const handle = document.querySelector('#workspace-resizer');
const toggle = document.querySelector('#chat-width-toggle');
const desktop = matchMedia('(min-width: 981px)');
const storageKey = 'yanluai.consultation-width';
let preferred = 380, width = 380, dragging = false;
try {
  const saved = Number(localStorage.getItem(storageKey));
  if (Number.isFinite(saved) && saved >= 300) preferred = saved;
} catch { /* Layout still works when browser storage is unavailable. */ }
function bounds() {
  return { min: 300, max: Math.max(300, workspace.clientWidth - 320 - 18) };
}
function applyWidth(value, remember = false) {
  const { min, max } = bounds();
  width = Math.round(Math.max(min, Math.min(max, value)));
  workspace.style.setProperty('--consultation-width', width + 'px');
  workspace.classList.toggle('consultation-wide', width > workspace.clientWidth * .55);
  handle.setAttribute('aria-valuemin', min);
  handle.setAttribute('aria-valuemax', max);
  handle.setAttribute('aria-valuenow', width);
  handle.setAttribute('aria-valuetext', `研究咨询宽度 ${width} 像素`);
  toggle.textContent = width >= max - 1 ? '恢复宽度 ↔' : '展开咨询 ↔';
  toggle.setAttribute('aria-pressed', String(width >= max - 1));
  if (remember) {
    preferred = width;
    try { localStorage.setItem(storageKey, String(width)); } catch { /* Optional preference. */ }
  }
}
handle.addEventListener('pointerdown', event => {
  if (!desktop.matches || event.button !== 0) return;
  event.preventDefault(); handle.focus(); dragging = true;
  handle.setPointerCapture(event.pointerId); document.body.classList.add('resizing-workspace');
});
handle.addEventListener('pointermove', event => {
  if (dragging) applyWidth(event.clientX - workspace.getBoundingClientRect().left - 9);
});
function endDrag() {
  if (!dragging) return;
  dragging = false; document.body.classList.remove('resizing-workspace'); applyWidth(width, true);
}
handle.addEventListener('pointerup', endDrag);
handle.addEventListener('pointercancel', endDrag);
handle.addEventListener('lostpointercapture', endDrag);
handle.addEventListener('dblclick', () => applyWidth(380, true));
handle.addEventListener('keydown', event => {
  const { min, max } = bounds();
  const values = { ArrowLeft: width - 20, ArrowRight: width + 20, Home: min, End: max };
  if (!(event.key in values)) return;
  event.preventDefault(); applyWidth(values[event.key], true);
});
toggle.addEventListener('click', () => applyWidth(width >= bounds().max - 1 ? 380 : bounds().max, true));
let lastWorkspaceWidth = workspace.clientWidth;
new ResizeObserver(() => {
  if (workspace.clientWidth === lastWorkspaceWidth) return;
  lastWorkspaceWidth = workspace.clientWidth;
  applyWidth(preferred);
}).observe(workspace);
applyWidth(preferred);

const fullButton = document.querySelector('#chat-fullscreen');
const dialog = document.querySelector('#chat-fullscreen-dialog');
const panel = document.querySelector('#consultation-panel');
const anchor = document.createComment('consultation panel position');
panel.before(anchor);
let savedScroll = 0;
function enterFullscreen() {
  savedScroll = window.scrollY;
  dialog.append(panel);
  document.body.classList.add('consultation-fullscreen');
  fullButton.textContent = '退出全屏 ⤡'; fullButton.setAttribute('aria-pressed', 'true');
  dialog.showModal();
  fullButton.focus({ preventScroll: true });
}
function restorePanel() {
  anchor.after(panel);
  document.body.classList.remove('consultation-fullscreen');
  fullButton.textContent = '全屏咨询 ⤢'; fullButton.setAttribute('aria-pressed', 'false');
  window.scrollTo({ top: savedScroll, behavior: 'instant' });
  fullButton.focus({ preventScroll: true });
}
fullButton.addEventListener('click', () => dialog.open ? dialog.close() : enterFullscreen());
dialog.addEventListener('close', restorePanel);
