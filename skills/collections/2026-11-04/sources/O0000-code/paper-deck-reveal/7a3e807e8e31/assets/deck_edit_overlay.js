/* ============================================================================
 * deck_edit_overlay.js  —  在 reveal.js 成片上注入的「页内批注」薄层（P0 · A 层心脏）
 *
 * WHAT  : 一个自包含、零依赖、Shadow DOM 隔离的注入式审阅工具。它让审阅者在放映成片上
 *         「指一个地方、说一句话」——点元素 / 选文字 → 写诉求 → 落编号 pin → 跨页攒成队列
 *         → 总览清单（跳转 / 删 / 改） → 一键复制结构化 markdown 交给你的 coding agent 落地。
 *         外观、交互、实现契约三者各有构建期真源——一份功能版 UI 原型 + 两份设计/实现
 *         规范（内部记录·未随发布）。本文件是它们的唯一现行载体：要改，以本文件为准。
 * INPUT : 无。在 reveal.js + Reveal.initialize(...) 之后引入（与 reveal_focus_patch.js 同族）。
 *         可批注元素需在生成期由 inject_edit_ids.py 打上 data-edit-id；deck 根打 data-deck-id。
 * OUTPUT: 默认完全隐身；快捷键 `e` 进 / 出审阅态；`a` 唤出 / 收起总览；ESC 逐层逃生回「看」态。
 *         所有叠加态（hover 框 / 选区 / pin / 撰写器 / 总览）只活在 Shadow DOM，绝不写进成片 DOM。
 *         localStorage 按 deckId 命名空间持久化，刷新 / 翻页不丢。
 * WHY   : 闭合「看片 → 批注 → 批量交给 Agent 改」主回路；离线、跨浏览器、稳。是一件
 *         「近隐形的辅助工具」——服务成片、绝不喧宾夺主：唯一持久 chrome = 顶部一条极淡发丝
 *         + 已落编号 pin + 光标变化。三层定位（data-edit-id ▸ CSS 选择器 ▸ 幻灯+文本锚）
 *         让 Agent 秒级落地，且导出绝不含整段敏感正文（内容安全硬边界）。
 * ============================================================================ */
(function () {
  "use strict";

  /* ── §1 守卫：双屏预览 iframe（self!==top）内不启，避免在「即将播放」预览里误操作；
        单实例守卫，重复引入只生效一次。 ── */
  if (window.self !== window.top) return;
  if (window.__deckEditOverlayLoaded) return;
  window.__deckEditOverlayLoaded = true;

  /* ============================================================
     0) 配置 / 常量
     ============================================================ */
  var ACTIVATE_KEY = "e"; // 进 / 出审阅态
  var EDIT_KEY = "t"; // 进 / 出「直接编辑」态（就地改字 + 安全写回源文件，与 e 互斥）
  var PANEL_KEY = "a"; // 唤出 / 收起总览（reveal 不占 a；避开 o/esc 的 overview）
  var ANCHOR_MAX = 16; // 文本锚截断长度（内容安全：只留可定位短片段，不导整段正文）
  var SUMMARY_MAX = 90; // 诉求摘要兜底截断

  var deckRoot = document.querySelector("[data-deck-id]") || document.querySelector(".reveal");
  var deckId = (deckRoot && deckRoot.getAttribute("data-deck-id")) || "deck";
  var STORAGE_KEY = "deck-annot::" + deckId;

  /* 目标文件相对路径（markdown 头部用）：取 pathname 末两段，如「my_paper_deck/index.html」 */
  function deckFilePath() {
    try {
      var parts = decodeURIComponent(location.pathname).split("/").filter(Boolean);
      if (parts.length >= 2) return parts.slice(-2).join("/");
      return parts.join("/") || "index.html";
    } catch (e) {
      return "index.html";
    }
  }
  var DECK_FILE = deckFilePath();

  /* ============================================================
     1) 内联 CSS 选择器生成器（MIT 思路，~1KB；@medv/finder 同理念，净室自实现）
        作为三层定位的第 2 层（独立于 data-edit-id 的结构选择器，给 Agent 冗余兜底）。
     ============================================================ */
  function cssEsc(s) {
    if (window.CSS && CSS.escape) return CSS.escape(s);
    return String(s).replace(/[^a-zA-Z0-9_-]/g, function (c) {
      return "\\" + c;
    });
  }
  function uniqueSelector(el) {
    if (!el || el.nodeType !== 1) return "";
    if (el.id) return "#" + cssEsc(el.id);
    var parts = [];
    var node = el;
    while (node && node.nodeType === 1 && node !== document.documentElement) {
      var sel = node.nodeName.toLowerCase();
      // 取至多两个 class，跳过 reveal 的状态类（present/past/future/visible/stack…）避免选择器漂移
      var cls = (node.getAttribute("class") || "")
        .split(/\s+/)
        .filter(function (c) {
          return c && !/^(present|past|future|visible|stack|deck-edit|fragment)/.test(c);
        })
        .slice(0, 2);
      if (cls.length) sel += "." + cls.map(cssEsc).join(".");
      var parent = node.parentNode;
      if (parent && parent.children) {
        var same = [];
        for (var i = 0; i < parent.children.length; i++) {
          if (parent.children[i].nodeName === node.nodeName) same.push(parent.children[i]);
        }
        if (same.length > 1) sel += ":nth-of-type(" + (same.indexOf(node) + 1) + ")";
      }
      parts.unshift(sel);
      try {
        if (document.querySelectorAll(parts.join(" > ")).length === 1) break;
      } catch (e) {
        break;
      }
      node = node.parentElement;
    }
    return parts.join(" > ");
  }

  /* ============================================================
     2) 小工具
     ============================================================ */
  function slidesEl() {
    return document.querySelector(".reveal .slides");
  }
  function sections() {
    var sl = slidesEl();
    if (!sl) return [];
    return Array.prototype.filter.call(sl.children, function (n) {
      return n.tagName === "SECTION";
    });
  }
  function currentSlideIndex() {
    var secs = sections();
    if (typeof Reveal !== "undefined" && Reveal.getCurrentSlide) {
      var cur = Reveal.getCurrentSlide();
      var i = secs.indexOf(cur);
      if (i >= 0) return i + 1;
    }
    for (var j = 0; j < secs.length; j++) {
      if (secs[j].classList.contains("present")) return j + 1;
    }
    return 1;
  }
  function slideIndexOf(el) {
    var sec = el && el.closest ? el.closest("section") : null;
    var secs = sections();
    var i = secs.indexOf(sec);
    return i >= 0 ? i + 1 : currentSlideIndex();
  }
  function slideTitleOf(el) {
    var sec = el && el.closest ? el.closest("section") : null;
    if (!sec) return "";
    var h = sec.querySelector("h1, h2, h3");
    return h ? squish(h.textContent) : "";
  }
  function squish(s) {
    return (s || "").replace(/\s+/g, " ").trim();
  }
  function truncate(s, n) {
    s = squish(s);
    return s.length > n ? s.slice(0, n) + "…" : s;
  }
  function isVisible(el) {
    if (!el) return false;
    var r = el.getBoundingClientRect();
    if (r.width <= 0 && r.height <= 0) return false;
    // fragment 未显示 / display:none → offsetParent 为空（fixed 例外，这里都是普通流）
    if (el.offsetParent === null && getComputedStyle(el).position !== "fixed") return false;
    var cs = getComputedStyle(el);
    if (cs.visibility === "hidden" || cs.display === "none" || parseFloat(cs.opacity) === 0) return false;
    return true;
  }
  /* 元素友好名（markdown / 摘要用） */
  function elName(tag, classList, kind) {
    if (kind === "text") return "文本";
    if (/^h[1-4]$/.test(tag)) return "标题";
    if (tag === "p") return "正文";
    if (tag === "li") return "列表项";
    if (tag === "td" || tag === "th") return "单元格";
    if (tag === "table") return "表格";
    if (tag === "img") return "图片";
    if (tag === "blockquote") return "引文";
    if (tag === "section") return "整页";
    if (classList && classList.some(function (c) { return /card/i.test(c); })) return "卡片";
    if (classList && classList.some(function (c) { return /(callout|claim|note|foot|def|panel|band)/i.test(c); })) return "说明块";
    return tag;
  }
  function nearestEditable(node) {
    if (!node) return null;
    var el = node.nodeType === 1 ? node : node.parentElement;
    if (!el || !el.closest) return null;
    var hit = el.closest("[data-edit-id]");
    // 只认当前页内的目标
    if (hit && hit.closest("section") === document.querySelector(".reveal .slides > section.present")) return hit;
    if (hit) {
      var curSec = sections()[currentSlideIndex() - 1];
      if (hit.closest("section") === curSec) return hit;
    }
    return hit || null;
  }
  function inSlides(node) {
    // 文本节点没有 .closest，先归一到元素（选区 anchorNode 常是文本节点）
    var el = node && node.nodeType === 1 ? node : node && node.parentElement;
    return !!(el && el.closest && el.closest(".reveal .slides"));
  }

  /* ============================================================
     2.5) 「直接编辑」纯函数写回内核（外科式 · 严格中止）
        replaceInnerById(source, editId, newInner, expectedOldInner)
          → {ok:true, text}  写回成功，仅目标 inner 被换，其余字节原样保留
          → {ok:false, reason} 任一不安全条件成立即中止，绝不动文件
        纯函数：不读 DOM、不写文件、无副作用，可被 node 单测与浏览器共用。
     ============================================================ */
  // 折叠空白 + trim：一致性闸用，吸收源码缩进 / 浏览器序列化的空白差异
  function norm(s) {
    return String(s == null ? "" : s).replace(/\s+/g, " ").trim();
  }
  // 仅转义元素内容里的 & < >（属性引号在文本内容中无需转义，保持字节最小变动）
  function escapeText(s) {
    return String(s == null ? "" : s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  }
  // 从 '<' 处（lt）向右找闭合本开始标签的 '>'，正确跳过引号内的 '>'；找不到→-1
  function startTagEnd(source, lt) {
    var inq = null;
    for (var i = lt + 1; i < source.length; i++) {
      var c = source.charAt(i);
      if (inq) { if (c === inq) inq = null; }
      else if (c === '"' || c === "'") inq = c;
      else if (c === ">") return i;
    }
    return -1;
  }
  // 判断 source 在位置 pos（应为 '<'）处是否为 tag（小写）的开/闭标签，带名字边界校验
  function matchTagAt(source, pos, tag) {
    if (source.charAt(pos) !== "<") return null;
    var i = pos + 1, close = false;
    if (source.charAt(i) === "/") { close = true; i++; }
    for (var j = 0; j < tag.length; j++) {
      var c = source.charAt(i + j);
      if (!c || c.toLowerCase() !== tag.charAt(j)) return null;
    }
    var after = source.charAt(i + tag.length); // 边界：名字后须是 > / 空白 或 末尾，避免 <p 命中 <pre
    if (after === "") return close ? "close" : null; // 文件末尾的开标签视为不完整
    if (!(after === ">" || after === "/" || /\s/.test(after))) return null;
    return close ? "close" : "open";
  }
  function replaceInnerById(source, editId, newInner, expectedOldInner) {
    if (typeof source !== "string") return { ok: false, reason: "bad-source" };
    if (!editId) return { ok: false, reason: "no-edit-id" };
    var needle = 'data-edit-id="' + editId + '"';
    // 1) 属性值精确匹配，出现次数必须恰为 1
    var count = 0, scan = 0, hit;
    while ((hit = source.indexOf(needle, scan)) >= 0) { count++; scan = hit + needle.length; if (count > 1) break; }
    if (count !== 1) return { ok: false, reason: "id-not-unique" };
    var idAttrPos = source.indexOf(needle);
    // 2) 向左定位本开始标签的 '<'，解析标签名；向右（跳引号）定位开始标签的 '>'
    var lt = source.lastIndexOf("<", idAttrPos);
    if (lt < 0) return { ok: false, reason: "no-open" };
    var tnStart = lt + 1, tnEnd = tnStart;
    while (tnEnd < source.length && /[A-Za-z0-9]/.test(source.charAt(tnEnd))) tnEnd++;
    var tag = source.slice(tnStart, tnEnd).toLowerCase();
    if (!tag) return { ok: false, reason: "no-tag" };
    var gt = startTagEnd(source, lt);
    if (gt < 0 || gt < idAttrPos) return { ok: false, reason: "no-tag-close" };
    if (source.charAt(gt - 1) === "/") return { ok: false, reason: "self-closing" };
    var innerStart = gt + 1;
    // 3) 从 innerStart 深度匹配配对 </tag>；跳过开标签内部（含属性里的 '<'）
    var depth = 1, innerEnd = -1;
    for (var p = innerStart; p < source.length; p++) {
      if (source.charAt(p) !== "<") continue;
      var m = matchTagAt(source, p, tag);
      if (m === "open") {
        var ge = startTagEnd(source, p);
        if (ge < 0) return { ok: false, reason: "no-close" };
        if (source.charAt(ge - 1) !== "/") depth++; // 自闭合同名标签不入栈
        p = ge;
      } else if (m === "close") {
        depth--;
        if (depth === 0) { innerEnd = p; break; }
        var ce = source.indexOf(">", p);
        if (ce >= 0) p = ce;
      }
    }
    if (innerEnd < 0) return { ok: false, reason: "no-close" };
    // 4) 一致性闸：源内文与编辑前快照（折叠空白后）必须相等，否则绝不写
    if (norm(source.slice(innerStart, innerEnd)) !== norm(expectedOldInner)) return { ok: false, reason: "mismatch" };
    // 5) 外科式替换：只换 inner，其余字节原样
    return { ok: true, text: source.slice(0, innerStart) + newInner + source.slice(innerEnd) };
  }

  // 可就地改字的「文本叶子块」：有 data-edit-id + 有可见文字 + 内部不含别的 data-edit-id 子块（改容器会毁子结构）+ 非媒体/交互件。
  // 默认保存走 localStorage（不对源 HTML 做手术），故无需限制标签或嵌套——div / 含行内 strong·span 的块都可改；
  // FS opt-in 写回另有 replaceInnerById 的深度匹配 + 一致性闸自保，故放宽这里不影响写回安全。
  var NON_EDITABLE_TAGS = { IFRAME: 1, IMG: 1, SVG: 1, CANVAS: 1, VIDEO: 1, AUDIO: 1, SCRIPT: 1, STYLE: 1, BUTTON: 1, INPUT: 1, SELECT: 1, TEXTAREA: 1, HR: 1, BR: 1 };
  function isSimpleTextBlock(el) {
    if (!el || el.nodeType !== 1) return false;
    if (!el.getAttribute || !el.getAttribute("data-edit-id")) return false;
    if (NON_EDITABLE_TAGS[el.tagName]) return false;
    if (el.querySelector && el.querySelector("[data-edit-id]")) return false; // 容器（内含子块）→ 去改子块、不改容器
    if (!(el.textContent || "").replace(/\s+/g, "").length) return false;      // 无可见文字不编辑
    return true;
  }
  // 编辑后产出写回用 newInner：纯文本块走 textContent 重组；含行内子元素则保 innerHTML 并清洗 contenteditable 杂质
  function cleanInner(el, oldInner) {
    var hadTags = /<[a-zA-Z]/.test(oldInner || "");
    if (!hadTags) {
      var t = (el.textContent || "").replace(/\u00a0/g, " ").replace(/\s+/g, " ").trim();
      return escapeText(t);
    }
    var html = el.innerHTML;
    html = html.replace(/<div[^>]*>/gi, " ").replace(/<\/div>/gi, ""); // contenteditable 换行常插 <div>
    html = html.replace(/<br\s*\/?>(?=\s*$)/i, ""); // 去单个尾随 <br>
    html = html.replace(/\u00a0/g, " ");
    return html.trim();
  }

  /* ============================================================
     3) 持久化（localStorage，按 deckId 命名空间；不可用→内存 + 顶部提示）
     ============================================================ */
  var storageOK = true;
  (function probe() {
    try {
      var k = "__deck_probe__";
      localStorage.setItem(k, "1");
      localStorage.removeItem(k);
    } catch (e) {
      storageOK = false;
    }
  })();
  var annotations = [];
  function load() {
    if (!storageOK) return;
    try {
      var raw = localStorage.getItem(STORAGE_KEY);
      annotations = raw ? JSON.parse(raw) : [];
      if (!Array.isArray(annotations)) annotations = [];
    } catch (e) {
      annotations = [];
    }
  }
  function save() {
    if (!storageOK) return;
    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify(annotations));
    } catch (e) {
      storageOK = false;
      showNotice();
    }
  }
  // —— 「直接编辑」就地改字：localStorage 持久（按 deckId）+ 加载时自动套回 —— 零弹窗、不改 .html 本身 ——
  var EDITS_KEY = "deck-edits::" + deckId;
  var edits = {};
  (function loadEdits() {
    if (!storageOK) return;
    try { var raw = localStorage.getItem(EDITS_KEY); var o = raw ? JSON.parse(raw) : {}; if (o && typeof o === "object") edits = o; } catch (e) { edits = {}; }
  })();
  function saveEdits() {
    if (!storageOK) return;
    try { localStorage.setItem(EDITS_KEY, JSON.stringify(edits)); } catch (e) { storageOK = false; showNotice(); }
  }
  function applyStoredEdits() {
    Object.keys(edits || {}).forEach(function (id) {
      var rec = edits[id]; if (!rec || rec.html == null) return;
      var el = document.querySelector('[data-edit-id="' + id.replace(/"/g, '\\"') + '"]');
      if (el && el.innerHTML !== rec.html) el.innerHTML = rec.html;
    });
  }
  load();

  /* ============================================================
     4) Shadow DOM 宿主 + 样式（搬用 mockup 工具 CSS，颜色走 token + 兜底）
        host 挂 body、避开 reveal transform；:host{all:initial} 切断字体继承污染
        （custom properties 不被 all 重置 → var(--accent) 等仍穿透）。
     ============================================================ */
  var host = document.createElement("div");
  host.id = "deck-edit-overlay-host";
  document.body.appendChild(host);
  var root = host.attachShadow({ mode: "open" });

  var STYLE = [
    ":host{ all: initial; }",
    ":host{ position: fixed; inset: 0; z-index: 2147483000; display: block; pointer-events: none;",
    "  --_accent: var(--accent,#8B0012); --_accent-deep: var(--accent-deep,#6E000E); --_accent-tint: var(--accent-tint,#FBF0F1);",
    "  --_bg: var(--bg,#fff); --_surface: var(--surface,#FAFAF9); --_ink: var(--ink,#1A1A1A);",
    "  --_ink-2: var(--ink-2,#5C5C5C); --_ink-3: var(--ink-3,#9A9A9A); --_line: var(--line,#ECECEC); --_line-2: var(--line-2,#DCDCDC);",
    "  --_font-text: var(--font-text,\"Inter\",\"PingFang SC\",\"Microsoft YaHei\",\"Noto Sans CJK SC\",sans-serif); --_font-latin: var(--font-latin,\"Inter\",sans-serif);",
    "  --_line-accent: color-mix(in srgb, var(--_accent) 24%, transparent); }",
    ".tool{ position:absolute; inset:0; pointer-events:none; font-family:var(--_font-text); color:var(--_ink); }",
    /* :host{all:initial} 把 box-sizing 重置成 content-box；mockup 全局用 border-box，必须重建以逐像素吻合 */
    ".tool, .tool *{ box-sizing:border-box; }",

    /* 顶部极淡 accent 发丝（唯一持久「审阅中」信号，两端柔化，非告警条） */
    ".mode-band{ position:absolute; top:0; left:0; right:0; height:2px;",
    "  background:linear-gradient(90deg, transparent, var(--_accent) 16%, var(--_accent) 84%, transparent); opacity:.42; }",

    /* 选区两态分明 + 高可见度（学 agentation 的清晰选框）：文字态 = 2px accent 下划线 + 淡 tint；
       元素态 = 2px accent 实框 + 淡 tint + accent 光晕环；hover 候选 = 1.5px 弱 accent 框 + 极淡晕 */
    ".sel-run{ position:absolute; border-radius:3px; pointer-events:none;",
    "  background:color-mix(in srgb, var(--_accent) 8%, transparent); box-shadow:inset 0 -2px 0 var(--_accent); }",
    ".sel-el{ position:absolute; border:2px solid var(--_accent); border-radius:10px; pointer-events:none;",
    "  background:color-mix(in srgb, var(--_accent) 6%, transparent);",
    "  box-shadow:0 0 0 2px color-mix(in srgb, var(--_accent) 16%, transparent), 0 3px 12px -1px color-mix(in srgb, var(--_accent) 22%, transparent); }",  /* 两层柔光环（学 agentation 选中态） */

    /* hover 候选预览：清晰可见的 1.5px 弱 accent 框（候选=弱、已选=实+光晕，一眼分层） */
    ".sel-hover{ position:absolute; border:1.5px dashed color-mix(in srgb, var(--_accent) 55%, var(--_line-2)); border-radius:10px; pointer-events:none; display:none;",
    "  background:color-mix(in srgb, var(--_accent) 3.5%, transparent); }",  /* 候选=虚线弱 accent（学 agentation：dashed=候选 / solid+光晕=已选，一眼分层） */

    /* 编号 pin（描边环 · 非实心 · 锚定被批注元素） */
    ".pin{ position:absolute; width:18px; height:18px; border-radius:999px;",
    "  background:color-mix(in srgb, var(--_accent) 8%, #fff); border:1px solid var(--_accent); color:var(--_accent-deep);",
    "  font-family:var(--_font-latin); font-variant-numeric:tabular-nums; font-size:10.5px; font-weight:600;",
    "  line-height:1; display:flex; align-items:center; justify-content:center;",
    "  box-shadow:0 0 0 2px var(--_bg), 0 1px 4px -1px rgba(26,22,22,.16); pointer-events:auto; cursor:pointer;",
    "  transition:transform .12s cubic-bezier(.22,1,.36,1); }",
    ".pin:hover{ z-index:5; transform:scale(1.12); }",  /* hover 微放大（学 agentation marker） */
    ".pin-tip{ position:absolute; max-width:240px; background:var(--_ink); color:#fff; font-size:11px; line-height:1.5;",
    "  padding:6px 9px; border-radius:7px; pointer-events:none; box-shadow:0 6px 18px rgba(0,0,0,.18); display:none; z-index:6;",
    "  white-space:normal; }",

    /* 撰写器（按 mockup：自成一框输入 + 取消/确定；灰聚焦、无红圈、无 ↵；进出场 fade+scale 动效） */
    ".composer{ position:absolute; width:322px; background:var(--_bg);",
    "  border:1px solid var(--_line); border-radius:14px;",
    "  box-shadow:0 14px 36px -12px rgba(0,0,0,.18), 0 3px 10px rgba(0,0,0,.05);",
    "  padding:14px; pointer-events:auto; display:none;",
    "  opacity:0; transform:translateY(4px) scale(.96); transform-origin:top left;",
    "  transition:opacity .14s ease-in, transform .14s ease-in; }",                       /* 退场：快、加速 */
    ".composer.cp-show{ opacity:1; transform:none;",
    "  transition:opacity .2s ease, transform .2s cubic-bezier(.34,1.5,.64,1); }",        /* 进场：慢、轻回弹（学 agentation 参数，略收敛保持克制） */
    ".cp-input{ font-size:13px; line-height:1.6; color:var(--_ink); letter-spacing:.005em; outline:none;",
    "  border:1px solid var(--_line-2); border-radius:9px; padding:10px 12px; min-height:62px; max-height:180px; overflow:auto;",
    "  white-space:pre-wrap; word-break:break-word; transition:border-color .14s ease; cursor:text; }",
    ".cp-input:focus{ border-color:var(--_ink-3); }",
    ".cp-input:empty:before{ content:attr(data-ph); color:var(--_ink-3); }",
    ".cp-acts{ margin-top:11px; display:flex; align-items:center; justify-content:flex-end; gap:8px; }",
    ".cp-btn{ font:inherit; font-size:12px; font-weight:500; cursor:pointer; border-radius:7px;",
    "  padding:6px 13px; letter-spacing:.01em; border:1px solid transparent; background:transparent;",
    "  color:var(--_ink-2); transition:background .14s ease, color .14s ease; }",
    ".cp-btn:hover{ background:var(--_surface); color:var(--_ink); }",
    ".cp-btn.primary{ font-weight:600; color:var(--_accent-deep); background:var(--_accent-tint); border-color:var(--_line-accent); }",
    ".cp-btn.primary:hover{ background:color-mix(in srgb, var(--_accent) 10%, var(--_bg)); }",

    /* 总览：临时浮出的安静编号清单（无压暗蒙层，只一层极柔阴影） */
    ".panel{ position:absolute; left:50%; top:50%; width:516px; max-height:78vh;",
    "  background:var(--_bg); border:1px solid var(--_line-2); border-radius:14px;",
    "  box-shadow:0 8px 32px rgba(0,0,0,.08); display:flex; flex-direction:column; overflow:hidden; pointer-events:none;",
    "  opacity:0; transform:translate(-50%,-50%) scale(.975);",
    "  transition:opacity .18s ease, transform .2s cubic-bezier(.32,.72,0,1); }",  /* 面板淡入+轻缩放（学 agentation 面板展开） */
    ".panel.is-open{ opacity:1; pointer-events:auto; transform:translate(-50%,-50%) scale(1); }",
    ".panel-head{ display:flex; align-items:center; padding:16px 20px 11px; }",
    ".panel-head .t{ font-size:11px; font-weight:600; color:var(--_ink-3); letter-spacing:.14em; }",
    ".plist{ padding:2px 8px 6px; overflow:auto; }",
    ".empty{ padding:30px 16px 34px; text-align:center; font-size:12px; color:var(--_ink-3); line-height:1.7; }",
    ".prow{ display:flex; align-items:flex-start; gap:13px; padding:9px 10px; border-radius:9px; cursor:pointer; transition:background .14s ease; }",
    ".prow .n{ flex:0 0 auto; width:14px; text-align:center; font-family:var(--_font-latin); font-variant-numeric:tabular-nums;",
    "  font-size:11.5px; font-weight:500; color:var(--_ink-3); padding-top:1px; }",
    ".prow .q{ flex:1; min-width:0; font-size:12.5px; color:var(--_ink); line-height:1.46; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }",
    ".prow .gutter{ flex:0 0 auto; width:50px; height:18px; position:relative; }",
    ".prow .pg{ position:absolute; right:0; top:0; font-family:var(--_font-latin); font-variant-numeric:tabular-nums;",
    "  font-size:10.5px; color:var(--_ink-3); letter-spacing:.03em; transition:opacity .12s ease; }",
    ".prow .acts{ position:absolute; right:-5px; top:-3px; display:flex; align-items:center; gap:1px; opacity:0; transition:opacity .12s ease; }",
    ".prow:hover, .prow.is-hover{ background:var(--_surface); }",
    ".prow:hover .q, .prow.is-hover .q{ white-space:normal; }",
    ".prow:hover .pg, .prow.is-hover .pg{ opacity:0; }",
    ".prow:hover .acts, .prow.is-hover .acts{ opacity:1; }",
    ".prow.is-focus{ background:color-mix(in srgb, var(--_accent) 6%, var(--_bg)); }",
    ".iconbtn{ width:23px; height:23px; border-radius:6px; display:flex; align-items:center; justify-content:center;",
    "  color:var(--_ink-3); background:transparent; border:0; cursor:pointer; transition:background .12s, color .12s; }",
    ".iconbtn:hover{ background:var(--_bg); color:var(--_ink); }",
    ".iconbtn .ico{ width:13px; height:13px; display:block; stroke:currentColor; stroke-width:1.6; fill:none; stroke-linecap:round; stroke-linejoin:round; }",
    ".panel-foot{ display:flex; align-items:center; justify-content:flex-end; padding:10px 16px 13px; border-top:1px solid var(--_line); }",
    ".copy{ display:inline-flex; align-items:center; gap:7px; font:inherit; font-size:12px; font-weight:600; cursor:pointer;",
    "  color:var(--_accent-deep); background:var(--_accent-tint); border:1px solid var(--_line-accent);",
    "  border-radius:8px; padding:7px 14px; letter-spacing:.01em; transition:background .14s ease; }",
    ".copy:hover{ background:color-mix(in srgb, var(--_accent) 10%, var(--_bg)); }",
    ".copy .ico{ width:13px; height:13px; display:block; stroke:currentColor; stroke-width:1.7; fill:none; stroke-linecap:round; stroke-linejoin:round; }",
    ".copy .lbl-copy{ display:inline-flex; align-items:center; gap:6px; white-space:nowrap; }",
    ".copy .lbl-done{ display:none; align-items:center; gap:6px; white-space:nowrap; }",
    ".copy.done .lbl-copy{ display:none; }",
    ".copy.done .lbl-done{ display:inline-flex; }",

    /* 降级提示（localStorage 不可用） */
    ".notice{ position:absolute; left:50%; top:14px; transform:translateX(-50%); background:var(--_ink); color:#fff;",
    "  font-size:11.5px; line-height:1.5; padding:7px 13px; border-radius:8px; box-shadow:0 6px 18px rgba(0,0,0,.18);",
    "  pointer-events:none; display:none; max-width:520px; }",

    /* ── 直接编辑态：与审阅态可区分的「虚线」发丝 + 右上角极小模式标签 ── */
    ".mode-edit .mode-band{ background:repeating-linear-gradient(90deg, var(--_accent) 0 7px, transparent 7px 15px); opacity:.5; }",
    ".mode-tag{ position:absolute; top:8px; right:14px; display:none; align-items:center; gap:5px;",
    "  font-family:var(--_font-text); font-size:10.5px; font-weight:600; letter-spacing:.06em; line-height:1;",
    "  color:var(--_accent-deep); background:var(--_accent-tint); border:1px solid var(--_line-accent);",
    "  border-radius:999px; padding:4px 9px 4px 8px; pointer-events:none; }",
    ".mode-tag .dot{ width:5px; height:5px; border-radius:999px; background:var(--_accent); }",
    ".mode-edit .mode-tag{ display:inline-flex; }",

    /* 编辑目标焦点环（柔光，区别于审阅的实选框；随输入重定位） */
    ".edit-frame{ position:absolute; display:none; border:1.5px solid var(--_accent); border-radius:10px; pointer-events:none;",
    "  background:color-mix(in srgb, var(--_accent) 4%, transparent);",
    "  box-shadow:0 0 0 3px color-mix(in srgb, var(--_accent) 12%, transparent); }",

    /* 浮动「取消 / 保存」条（复用撰写器按钮风格：取消 ghost、保存 soft-primary） */
    ".edit-bar{ position:absolute; display:none; align-items:center; gap:8px; padding:7px 8px;",
    "  background:var(--_bg); border:1px solid var(--_line); border-radius:11px;",
    "  box-shadow:0 10px 28px -10px rgba(0,0,0,.18), 0 2px 8px rgba(0,0,0,.05); pointer-events:auto;",
    "  opacity:0; transform:translateY(3px) scale(.97); transform-origin:top left;",
    "  transition:opacity .12s ease-in, transform .12s ease-in; }",
    ".edit-bar.eb-show{ opacity:1; transform:none; transition:opacity .18s ease, transform .18s cubic-bezier(.34,1.4,.64,1); }"
  ].join("\n");

  var styleEl = document.createElement("style");
  styleEl.textContent = STYLE;
  root.appendChild(styleEl);

  /* —— 工具 DOM 骨架 —— */
  var tool = document.createElement("div");
  tool.className = "tool";
  tool.style.display = "none"; // 默认隐身
  tool.innerHTML = [
    '<div class="mode-band"></div>',
    '<div class="mode-tag"><span class="dot"></span>直接编辑</div>',
    '<div class="sel-hover"></div>',
    '<div class="edit-frame"></div>',
    '<div class="sel-el" style="display:none"></div>',
    '<div class="sel-runs"></div>',
    '<div class="pins"></div>',
    '<div class="pin-tip"></div>',
    '<div class="composer">',
    '  <div class="cp-input" contenteditable="true" data-ph="说一句要怎么改…"></div>',
    '  <div class="cp-acts">',
    '    <button class="cp-btn" type="button" data-act="cancel">取消</button>',
    '    <button class="cp-btn primary" type="button" data-act="confirm">确定</button>',
    "  </div>",
    "</div>",
    '<div class="edit-bar">',
    '  <button class="cp-btn" type="button" data-eact="cancel">取消</button>',
    '  <button class="cp-btn primary" type="button" data-eact="save">保存</button>',
    "</div>",
    '<div class="panel">',
    '  <div class="panel-head"><span class="t">批注</span></div>',
    '  <div class="plist"></div>',
    '  <div class="panel-foot">',
    '    <button class="copy" type="button">',
    '      <span class="lbl-copy"><svg class="ico" viewBox="0 0 24 24"><rect x="8.5" y="8.5" width="11" height="11" rx="2.5"/><path d="M15.5 8.5V6a2 2 0 0 0-2-2H6a2 2 0 0 0-2 2v7.5a2 2 0 0 0 2 2h2.5"/></svg>复制</span>',
    '      <span class="lbl-done"><svg class="ico" viewBox="0 0 24 24"><path d="M5 12.5 10 17 19 7"/></svg>已复制 · 已清空</span>',
    "    </button>",
    "  </div>",
    "</div>",
    '<div class="notice"></div>'
  ].join("");
  root.appendChild(tool);

  /* 极小光 DOM 样式：就地编辑的目标元素必在成片 DOM 内（无法从 shadow 给它上样式）。
     仅压掉浏览器默认焦点框 + 给品牌色光标，可见焦点环交给 shadow 的 .edit-frame。
     仅作用于带 .deck-edit-target 的元素，编辑结束即移除该类，不残留任何成片样式。 */
  var lightStyle = document.createElement("style");
  lightStyle.setAttribute("data-deck-edit", "light");
  lightStyle.textContent = ".deck-edit-target{ outline:none !important; caret-color:var(--accent,#8B0012); }";
  (document.head || document.documentElement).appendChild(lightStyle);

  /* —— DOM 引用 —— */
  var elModeBand = tool.querySelector(".mode-band");
  var elModeTag = tool.querySelector(".mode-tag");
  var elEditFrame = tool.querySelector(".edit-frame");
  var elEditBar = tool.querySelector(".edit-bar");
  var elHover = tool.querySelector(".sel-hover");
  var elSelEl = tool.querySelector(".sel-el");
  var elSelRuns = tool.querySelector(".sel-runs");
  var elPins = tool.querySelector(".pins");
  var elPinTip = tool.querySelector(".pin-tip");
  var elComposer = tool.querySelector(".composer");
  var elInput = tool.querySelector(".cp-input");
  var elPanel = tool.querySelector(".panel");
  var elPlist = tool.querySelector(".plist");
  var elCopy = tool.querySelector(".copy");
  var elNotice = tool.querySelector(".notice");

  /* ============================================================
     5) 运行态
     ============================================================ */
  var active = false; // 审阅态开关
  var pending = null; // 待提交目标 { kind, el, editId, selector, tag, classList, anchor, slideIndex, slideTitle, range }
  var editingId = null; // 非空 = 在改某条已存在批注
  var panelOpen = false;
  var rafPending = false;

  /* —— 「直接编辑」态运行变量（与审阅态 active 互斥） —— */
  var tmode = false; // 直接编辑态开关
  var editEl = null; // 正在就地编辑的成片元素（contenteditable）；null = 未在编辑
  var preEditInnerHTML = null; // 进入编辑时的 innerHTML 快照（写回一致性闸 + 取消还原）
  var preEditText = null; // 进入编辑时的 textContent 快照（降级批注摘要用）
  var deckFileHandle = null; // FileSystemFileHandle（本会话缓存；另存 IndexedDB 跨刷新）

  function svgIcons() {
    return {
      jump: '<svg class="ico" viewBox="0 0 24 24"><path d="M7 17 17 7"/><path d="M9 7h8v8"/></svg>',
      del: '<svg class="ico" viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg>'
    };
  }

  /* ============================================================
     6) 定位 / 重算（一律 getBoundingClientRect → 已含 transform；host fixed inset:0 →
        其 absolute 子元素坐标即视口坐标，不自乘 scale）
     ============================================================ */
  function place(node, rect, pad) {
    pad = pad || 0;
    node.style.left = rect.left - pad + "px";
    node.style.top = rect.top - pad + "px";
    node.style.width = rect.width + pad * 2 + "px";
    node.style.height = rect.height + pad * 2 + "px";
  }
  function resolveTargetEl(a) {
    // 由 editId / selector 复原元素（限当前页）
    var el = null;
    if (a.editId) el = document.querySelector('[data-edit-id="' + a.editId.replace(/"/g, '\\"') + '"]');
    if (!el && a.selector) {
      try { el = document.querySelector(a.selector); } catch (e) {}
    }
    return el;
  }
  function renderPins() {
    elPins.innerHTML = "";
    if (!active) return;
    var cur = currentSlideIndex();
    annotations.forEach(function (a, idx) {
      if (a.slideIndex !== cur) return;
      var el = resolveTargetEl(a);
      if (!el || !isVisible(el)) return;
      var r = el.getBoundingClientRect();
      var pin = document.createElement("div");
      pin.className = "pin";
      pin.textContent = String(idx + 1);
      pin.style.left = r.left - 9 + "px";
      pin.style.top = r.top - 9 + "px";
      pin.dataset.aid = a.id;
      pin.addEventListener("mouseenter", function () { showPinTip(a, r); });
      pin.addEventListener("mouseleave", hidePinTip);
      pin.addEventListener("click", function (ev) {
        ev.stopPropagation();
        openPanel();
        focusRow(a.id);
      });
      elPins.appendChild(pin);
    });
  }
  function showPinTip(a, r) {
    elPinTip.textContent = a.request || a.anchor || "";
    elPinTip.style.display = "block";
    var left = r.left + 12;
    var top = r.top - 8;
    if (left + 250 > window.innerWidth) left = window.innerWidth - 250;
    elPinTip.style.left = Math.max(8, left) + "px";
    elPinTip.style.top = Math.max(8, top) + "px";
  }
  function hidePinTip() {
    elPinTip.style.display = "none";
  }
  function repositionTransient() {
    // 元素选区框
    if (pending && pending.kind === "element" && pending.el && isVisible(pending.el)) {
      place(elSelEl, pending.el.getBoundingClientRect(), 3);
    }
    // 文字选区下划线
    if (pending && pending.kind === "text" && pending.range) {
      drawRuns(pending.range);
    }
    // 撰写器
    if (elComposer.style.display === "block") positionComposer();
    // 直接编辑：焦点环 + 浮动条随元素 / 输入重定位
    if (tmode && editEl && isVisible(editEl)) {
      place(elEditFrame, editEl.getBoundingClientRect(), 4);
      if (elEditBar.style.display !== "none") positionEditBar(editEl);
    }
  }
  function reposition() {
    if (!active && !tmode) return;
    if (active) renderPins();
    repositionTransient();
  }
  function scheduleReposition() {
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(function () {
      rafPending = false;
      reposition();
    });
  }

  /* ============================================================
     7) hover 候选预览
     ============================================================ */
  function onMouseMove(e) {
    if (!active && !tmode) return;
    var path = e.composedPath ? e.composedPath() : [];
    if (path.indexOf(host) >= 0) { elHover.style.display = "none"; return; }
    if (active) {
      if (panelOpen || elComposer.style.display === "block") { elHover.style.display = "none"; return; }
      if (!inSlides(e.target)) { elHover.style.display = "none"; return; }
      var el = nearestEditable(e.target);
      if (!el || !isVisible(el)) { elHover.style.display = "none"; return; }
      elHover.style.display = "block";
      place(elHover, el.getBoundingClientRect(), 4);
      return;
    }
    // 直接编辑态：编辑进行中不预览；仅对「可就地改字的简单文本块」高亮候选
    if (editEl) { elHover.style.display = "none"; return; }
    if (!inSlides(e.target)) { elHover.style.display = "none"; return; }
    var el2 = nearestEditable(e.target);
    if (!el2 || !isVisible(el2) || !isSimpleTextBlock(el2)) { elHover.style.display = "none"; return; }
    elHover.style.display = "block";
    place(elHover, el2.getBoundingClientRect(), 4);
  }

  /* ============================================================
     8) 选择 + 目标推断（mouseup：有非折叠选区→文字态；否则→元素态。Alt 向上选父块）
     ============================================================ */
  function onMouseUp(e) {
    if (!active) return;
    var path = e.composedPath ? e.composedPath() : [];
    if (path.indexOf(host) >= 0) return; // 工具内部交互交给 shadow 自己处理
    // 撰写器开着时：忽略画面交互，逼用户走 取消/确定/Esc（防误丢已输入文本）
    if (elComposer.style.display === "block") return;
    // 总览开着时：点画面 = 关总览（无蒙层的去模态收起），不进入选择
    if (panelOpen) { closePanel(); return; }
    if (!inSlides(e.target)) return;

    var sel = window.getSelection();
    var hasText = sel && !sel.isCollapsed && squish(sel.toString()).length > 0 && inSlides(sel.anchorNode);
    if (hasText) {
      beginTextTarget(sel);
    } else {
      beginElementTarget(e.target, e.altKey);
    }
  }
  // 拦截 click：两态下 slides 内的点击都不触发成片导航 / fragment / 链接
  function onClickCapture(e) {
    if (!active && !tmode) return;
    var path = e.composedPath ? e.composedPath() : [];
    if (path.indexOf(host) >= 0) return; // 工具自身（含浮动条）交给 shadow 处理
    if (tmode) {
      // 正在编辑某块：块内点击放行（让 contenteditable 定位光标）；块外点击吞掉，逼走 保存/取消/Enter/Esc
      if (editEl) {
        if (editEl.contains(e.target)) return;
        e.preventDefault();
        e.stopPropagation();
        return;
      }
      if (!inSlides(e.target)) return; // slides 外的 reveal 控件放行
      e.preventDefault();
      e.stopPropagation();
      var el = nearestEditable(e.target);
      if (!el || !isVisible(el)) return;
      if (!isSimpleTextBlock(el)) { toast("这块不能直接改字（图 / 容器 / 交互件）——点其中具体的文字块，或按 e 批注", 3000); return; }
      beginInlineEdit(el);
      return;
    }
    // 审阅态
    if (!inSlides(e.target)) return; // reveal 控件 / 进度条在 slides 外 → 放行，可鼠标翻页
    e.preventDefault();
    e.stopPropagation();
  }

  function beginElementTarget(target, alt) {
    var el = nearestEditable(target);
    if (!el) return;
    if (alt) {
      var up = el.parentElement && el.parentElement.closest ? el.parentElement.closest("[data-edit-id]") : null;
      if (up) el = up;
    }
    clearSelectionVisuals();
    var rect = el.getBoundingClientRect();
    place(elSelEl, rect, 3);
    elSelEl.style.display = "block";
    var classList = (el.getAttribute("class") || "").split(/\s+/).filter(Boolean);
    pending = {
      kind: "element",
      el: el,
      editId: el.getAttribute("data-edit-id") || "",
      selector: uniqueSelector(el),
      tag: el.tagName.toLowerCase(),
      classList: classList,
      anchor: truncate(el.textContent, ANCHOR_MAX),
      slideIndex: slideIndexOf(el),
      slideTitle: slideTitleOf(el),
      range: null
    };
    openComposer("");
  }
  function beginTextTarget(sel) {
    var range = sel.getRangeAt(0).cloneRange();
    var container = range.commonAncestorContainer;
    var el = container.nodeType === 1 ? container : container.parentElement;
    var holder = el && el.closest ? el.closest("[data-edit-id]") : null;
    clearSelectionVisuals();
    drawRuns(range);
    var classList = holder ? (holder.getAttribute("class") || "").split(/\s+/).filter(Boolean) : [];
    pending = {
      kind: "text",
      el: holder || el,
      editId: holder ? holder.getAttribute("data-edit-id") || "" : "",
      selector: uniqueSelector(holder || el),
      tag: holder ? holder.tagName.toLowerCase() : (el ? el.tagName.toLowerCase() : ""),
      classList: classList,
      anchor: truncate(sel.toString(), ANCHOR_MAX),
      slideIndex: slideIndexOf(holder || el),
      slideTitle: slideTitleOf(holder || el),
      range: range
    };
    openComposer("");
  }
  function drawRuns(range) {
    elSelRuns.innerHTML = "";
    var rects = range.getClientRects();
    for (var i = 0; i < rects.length; i++) {
      var r = rects[i];
      if (r.width < 1 && r.height < 1) continue;
      var run = document.createElement("div");
      run.className = "sel-run";
      run.style.left = r.left - 2 + "px";
      run.style.top = r.top + "px";
      run.style.width = r.width + 4 + "px";
      run.style.height = r.height + "px";
      elSelRuns.appendChild(run);
    }
  }
  function clearSelectionVisuals() {
    elSelEl.style.display = "none";
    elSelRuns.innerHTML = "";
    elHover.style.display = "none";
  }

  /* ============================================================
     9) 撰写器
     ============================================================ */
  function openComposer(text) {
    clearTimeout(elComposer.__closeTimer);
    elComposer.classList.remove("cp-show");
    elInput.innerText = text || "";
    elComposer.style.display = "block";
    positionComposer();
    // 进场动效：下一帧加 cp-show，触发 fade + scale-in
    requestAnimationFrame(function () { requestAnimationFrame(function () { elComposer.classList.add("cp-show"); }); });
    // 聚焦 + 光标置末
    setTimeout(function () {
      elInput.focus();
      try {
        var rng = document.createRange();
        rng.selectNodeContents(elInput);
        rng.collapse(false);
        var s = root.getSelection ? root.getSelection() : window.getSelection();
        s.removeAllRanges();
        s.addRange(rng);
      } catch (e) {}
    }, 0);
  }
  function positionComposer() {
    if (!pending) return;
    var anchorRect;
    if (pending.kind === "text" && pending.range) {
      var rects = pending.range.getClientRects();
      anchorRect = rects.length ? rects[rects.length - 1] : pending.el.getBoundingClientRect();
    } else {
      anchorRect = pending.el.getBoundingClientRect();
    }
    var cw = elComposer.offsetWidth || 322;
    var vw = window.innerWidth, vh = window.innerHeight;
    var cl = anchorRect.left - 6;
    var ct = anchorRect.bottom + 11;
    if (cl + cw > vw - 16) cl = vw - 16 - cw;
    if (cl < 16) cl = 16;
    elComposer.style.left = cl + "px";
    elComposer.style.top = ct + "px";
    var ch = elComposer.offsetHeight;
    if (ct + ch > vh - 16) {
      var up = anchorRect.top - 11 - ch;
      elComposer.style.top = Math.max(16, up) + "px";
    }
  }
  function commitComposer() {
    var text = squish(elInput.innerText);
    if (!text) { cancelComposer(); return; }
    if (editingId) {
      var a = annotations.filter(function (x) { return x.id === editingId; })[0];
      if (a) a.request = text;
    } else if (pending) {
      annotations.push({
        id: "a" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
        kind: pending.kind,
        slideIndex: pending.slideIndex,
        slideTitle: pending.slideTitle,
        editId: pending.editId,
        selector: pending.selector,
        tag: pending.tag,
        elName: elName(pending.tag, pending.classList, pending.kind),
        anchor: pending.anchor,
        request: text,
        ts: Date.now()
      });
    }
    save();
    closeComposer();
    renderPins();
    if (panelOpen) renderList();
  }
  function cancelComposer() {
    closeComposer();
  }
  function closeComposer() {
    // 退场动效：先去 cp-show 触发 fade + scale-out，过渡结束再真正隐藏并清空文本
    elComposer.classList.remove("cp-show");
    editingId = null;
    pending = null;
    clearSelectionVisuals();
    try {
      var s = window.getSelection();
      if (s) s.removeAllRanges();
    } catch (e) {}
    clearTimeout(elComposer.__closeTimer);
    elComposer.__closeTimer = setTimeout(function () {
      elComposer.style.display = "none";
      elInput.innerText = "";
    }, 180);
  }
  // 撰写器键位：Enter 存 / Shift+Enter 换行 / Esc 取消；并阻断冒泡防止触发全局快捷键
  elInput.addEventListener("keydown", function (e) {
    e.stopPropagation();
    if (e.key === "Enter" && !e.shiftKey) {
      e.preventDefault();
      commitComposer();
    } else if (e.key === "Escape") {
      e.preventDefault();
      cancelComposer();
    }
  });
  elComposer.addEventListener("click", function (e) {
    var b = e.target.closest("[data-act]");
    if (!b) return;
    if (b.getAttribute("data-act") === "confirm") commitComposer();
    else cancelComposer();
  });
  // 浮动「取消 / 保存」条（直接编辑态）
  elEditBar.addEventListener("click", function (e) {
    var b = e.target.closest("[data-eact]");
    if (!b) return;
    e.stopPropagation();
    if (b.getAttribute("data-eact") === "save") saveEdit();
    else cancelEdit();
  });

  /* ============================================================
     10) 总览面板
     ============================================================ */
  function openPanel() {
    if (!active) return;
    panelOpen = true;
    elPanel.classList.add("is-open");
    renderList();
  }
  function closePanel() {
    panelOpen = false;
    elPanel.classList.remove("is-open");
  }
  function togglePanel() {
    if (panelOpen) closePanel();
    else openPanel();
  }
  function renderList() {
    var icons = svgIcons();
    if (!annotations.length) {
      elPlist.innerHTML = '<div class="empty">还没有批注　·　点一个元素或选一段文字，说一句要怎么改</div>';
      return;
    }
    var html = "";
    annotations.forEach(function (a, idx) {
      html +=
        '<div class="prow" data-aid="' + a.id + '">' +
        '<span class="n">' + (idx + 1) + "</span>" +
        '<span class="q">' + escapeHtml(a.request) + "</span>" +
        '<span class="gutter"><span class="pg">P' + a.slideIndex + "</span><span class=\"acts\">" +
        '<button class="iconbtn" data-rowact="jump" aria-label="跳到该处">' + icons.jump + "</button>" +
        '<button class="iconbtn" data-rowact="del" aria-label="删除">' + icons.del + "</button>" +
        "</span></span>" +
        "</div>";
    });
    elPlist.innerHTML = html;
  }
  function escapeHtml(s) {
    return (s || "").replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function focusRow(aid) {
    Array.prototype.forEach.call(elPlist.querySelectorAll(".prow"), function (r) {
      r.classList.toggle("is-focus", r.dataset.aid === aid);
    });
    var row = elPlist.querySelector('.prow[data-aid="' + aid + '"]');
    if (row && row.scrollIntoView) row.scrollIntoView({ block: "nearest" });
  }
  elPlist.addEventListener("click", function (e) {
    var row = e.target.closest(".prow");
    if (!row) return;
    var aid = row.dataset.aid;
    var actBtn = e.target.closest("[data-rowact]");
    if (actBtn) {
      e.stopPropagation();
      var act = actBtn.getAttribute("data-rowact");
      if (act === "jump") jumpTo(aid);
      else if (act === "del") deleteAnnotation(aid);
      return;
    }
    // 行点击 = 重新编辑
    reedit(aid);
  });

  function annoById(aid) {
    return annotations.filter(function (x) { return x.id === aid; })[0];
  }
  function deleteAnnotation(aid) {
    annotations = annotations.filter(function (x) { return x.id !== aid; });
    save();
    renderList();
    renderPins();
  }
  function jumpTo(aid) {
    var a = annoById(aid);
    if (!a) return;
    closePanel();
    gotoSlide(a.slideIndex, function () {
      var el = resolveTargetEl(a);
      if (el && isVisible(el)) {
        place(elSelEl, el.getBoundingClientRect(), 3);
        elSelEl.style.display = "block";
        setTimeout(function () { elSelEl.style.display = "none"; }, 1400);
      }
    });
  }
  function reedit(aid) {
    var a = annoById(aid);
    if (!a) return;
    closePanel();
    gotoSlide(a.slideIndex, function () {
      var el = resolveTargetEl(a);
      if (!el) return;
      clearSelectionVisuals();
      place(elSelEl, el.getBoundingClientRect(), 3);
      elSelEl.style.display = "block";
      var classList = (el.getAttribute("class") || "").split(/\s+/).filter(Boolean);
      pending = {
        kind: a.kind, el: el, editId: a.editId, selector: a.selector,
        tag: a.tag, classList: classList, anchor: a.anchor,
        slideIndex: a.slideIndex, slideTitle: a.slideTitle, range: null
      };
      editingId = aid;
      openComposer(a.request);
    });
  }
  function gotoSlide(idx1, cb) {
    var h = idx1 - 1;
    if (typeof Reveal !== "undefined" && Reveal.slide) {
      var cur = currentSlideIndex();
      if (cur === idx1) { if (cb) requestAnimationFrame(cb); return; }
      var once = function () {
        Reveal.off("slidechanged", once);
        requestAnimationFrame(function () { renderPins(); if (cb) cb(); });
      };
      Reveal.on("slidechanged", once);
      Reveal.slide(h);
    } else {
      if (cb) requestAnimationFrame(cb);
    }
  }

  /* ============================================================
     11) 导出 markdown（三层定位 · 内容安全：只 id/选择器/锚(截断)/诉求/页/类型）
     ============================================================ */
  function buildMarkdown() {
    var n = annotations.length;
    var lines = [];
    lines.push("# Deck 批注批次 · 共 " + n + " 条");
    lines.push("> 目标文件: " + DECK_FILE + "  ·  deckId: " + deckId);
    lines.push("> 逐条按 data-edit-id 定位修改；类型由你判断。");
    lines.push("");
    annotations.forEach(function (a, idx) {
      var nm = a.elName || elName(a.tag, [], a.kind);
      lines.push("## 批注 " + (idx + 1) + " · P" + a.slideIndex + " " + nm + (a.slideTitle ? "（" + a.slideTitle + "）" : ""));
      var loc = '- 定位: data-edit-id="' + (a.editId || "—") + '"';
      if (a.selector) loc += " ▸ 选择器 " + a.selector;
      if (a.anchor) loc += " ▸ 文本锚「" + a.anchor + "」";
      lines.push(loc);
      lines.push("- 诉求: 「" + squish(a.request) + "」");
      lines.push("");
    });
    return lines.join("\n").replace(/\n+$/, "\n");
  }
  function copyMarkdown() {
    if (!annotations.length) return; // 空队列不复制
    var md = buildMarkdown();
    window.__deckEditLastExport = md; // 测试 / 调试钩子 + 清空后的回取兜底
    function done() {
      elCopy.classList.add("done");
      clearTimeout(elCopy.__t);
      elCopy.__t = setTimeout(function () { elCopy.classList.remove("done"); }, 2000);
      // 复制即清空：已交付给 Agent → 自动清掉全部批注，免去逐条手删。
      // 导出内容仍在剪贴板 + window.__deckEditLastExport，可回取。
      annotations = [];
      save();
      renderPins();
      renderList(); // 面板回到空状态，作为「已清空」的可见确认
    }
    if (navigator.clipboard && navigator.clipboard.writeText) {
      navigator.clipboard.writeText(md).then(done, function () { fallbackCopy(md); done(); });
    } else {
      fallbackCopy(md);
      done();
    }
  }
  function fallbackCopy(text) {
    try {
      var ta = document.createElement("textarea");
      ta.value = text;
      ta.style.position = "fixed";
      ta.style.left = "-9999px";
      document.body.appendChild(ta);
      ta.select();
      document.execCommand("copy");
      document.body.removeChild(ta);
    } catch (e) {}
  }
  elCopy.addEventListener("click", function (e) {
    e.stopPropagation();
    copyMarkdown();
  });

  /* ============================================================
     12) 降级提示
     ============================================================ */
  function toast(msg, ms) {
    elNotice.textContent = msg;
    elNotice.style.display = "block";
    clearTimeout(elNotice.__t);
    elNotice.__t = setTimeout(function () { elNotice.style.display = "none"; }, ms || 2600);
  }
  function showNotice() {
    toast("localStorage 不可用：批注本会话有效、刷新会丢，建议尽快导出。", 4200);
  }

  /* ============================================================
     13) 激活 / 退出 + reveal 键位协同
     ============================================================ */
  function activate() {
    if (active) return;
    if (tmode) exitDirectEdit(); // 与直接编辑互斥：进审阅先退直接编辑
    active = true;
    tool.style.display = "block";
    document.documentElement.classList.add("deck-edit-active");
    window.__deckEditActive = true;
    revealKeyboard(false);
    if (!storageOK) showNotice();
    renderPins();
  }
  function deactivate() {
    if (!active) return;
    active = false;
    closeComposer();
    closePanel();
    hidePinTip();
    clearSelectionVisuals();
    elPins.innerHTML = "";
    tool.style.display = "none";
    document.documentElement.classList.remove("deck-edit-active");
    window.__deckEditActive = false;
    revealKeyboard(true);
  }
  function revealKeyboard(on) {
    if (typeof Reveal !== "undefined" && Reveal.configure) {
      try { Reveal.configure({ keyboard: on }); } catch (e) {}
    }
  }

  /* ============================================================
     13b) 「直接编辑」态：进出 / 就地编辑 / 保存还原 / 安全写回
     ============================================================ */
  function enterDirectEdit() {
    if (tmode) return;
    if (active) deactivate(); // 与审阅互斥
    tmode = true;
    tool.classList.add("mode-edit");
    tool.style.display = "block";
    document.documentElement.classList.add("deck-edit-active");
    window.__deckEditActive = true;
    revealKeyboard(false);
  }
  function exitDirectEdit() {
    if (!tmode) return;
    if (editEl) cancelEdit(); // 退出前还原任何进行中的编辑
    tmode = false;
    hideEditButtons();
    hideEditFrame();
    elHover.style.display = "none";
    tool.classList.remove("mode-edit");
    tool.style.display = "none";
    document.documentElement.classList.remove("deck-edit-active");
    window.__deckEditActive = false;
    revealKeyboard(true);
  }

  function placeCaretEnd(el) {
    try {
      var r = document.createRange();
      r.selectNodeContents(el);
      r.collapse(false);
      var s = window.getSelection();
      s.removeAllRanges();
      s.addRange(r);
    } catch (e) {}
  }
  function showEditFrame(el) {
    if (isVisible(el)) { place(elEditFrame, el.getBoundingClientRect(), 4); elEditFrame.style.display = "block"; }
  }
  function hideEditFrame() { elEditFrame.style.display = "none"; }
  function positionEditBar(el) {
    var r = el.getBoundingClientRect();
    var bw = elEditBar.offsetWidth || 132;
    var bh = elEditBar.offsetHeight || 38;
    var vw = window.innerWidth, vh = window.innerHeight;
    var l = r.left;
    var t = r.bottom + 9;
    if (l + bw > vw - 12) l = vw - 12 - bw;
    if (l < 12) l = 12;
    if (t + bh > vh - 8) t = Math.max(8, r.top - 9 - bh); // 下方放不下→翻到上方
    elEditBar.style.left = l + "px";
    elEditBar.style.top = t + "px";
  }
  function showEditButtons(el) {
    elEditBar.style.display = "flex";
    positionEditBar(el);
    elEditBar.classList.remove("eb-show");
    requestAnimationFrame(function () { requestAnimationFrame(function () { elEditBar.classList.add("eb-show"); }); });
  }
  function hideEditButtons() { elEditBar.style.display = "none"; elEditBar.classList.remove("eb-show"); }

  function beginInlineEdit(el) {
    if (editEl) return;
    if (!isSimpleTextBlock(el)) { toast("这块不能直接改字（图 / 容器 / 交互件）——点其中具体的文字块，或按 e 批注", 3000); return; }
    editEl = el;
    preEditInnerHTML = el.innerHTML;
    preEditText = el.textContent;
    el.setAttribute("contenteditable", "true");
    el.classList.add("deck-edit-target");
    try { el.spellcheck = false; } catch (e) {}
    clearSelectionVisuals();
    elHover.style.display = "none";
    showEditFrame(el);
    el.focus();
    placeCaretEnd(el);
    showEditButtons(el);
  }
  function cancelEdit() {
    if (!editEl) return;
    var el = editEl;
    el.innerHTML = preEditInnerHTML; // 还原到编辑前
    el.removeAttribute("contenteditable");
    el.classList.remove("deck-edit-target");
    editEl = null; preEditInnerHTML = null; preEditText = null;
    hideEditButtons();
    hideEditFrame();
    elHover.style.display = "none";
    scheduleReposition();
  }
  function saveEdit() {
    if (!editEl) return;
    var theEl = editEl;
    var oldInner = preEditInnerHTML;
    var preText = preEditText;
    var editId = theEl.getAttribute("data-edit-id");
    var newInner = cleanInner(theEl, oldInner);
    // 先定稿 DOM（清洗后），退出编辑态
    theEl.innerHTML = newInner;
    theEl.removeAttribute("contenteditable");
    theEl.classList.remove("deck-edit-target");
    var newText = theEl.textContent;
    editEl = null; preEditInnerHTML = null; preEditText = null;
    hideEditButtons();
    hideEditFrame();
    elHover.style.display = "none";
    scheduleReposition();
    // 无实质改动（折叠空白后相等）→ 不持久
    if (norm(newInner) === norm(oldInner)) { toast("未改动", 1600); return; }
    // 无感持久：存进 localStorage（按 deckId），加载时自动套回 —— 零弹窗、不改 .html 文件本身。
    // （要把改动真正烧进 .html 见 commitEdit 的可选「写入源文件」能力。）
    if (editId) {
      edits[editId] = { html: newInner, ts: Date.now() };
      saveEdits();
      toast("已就地保存 · 刷新仍在（本机浏览器）", 2400);
    } else {
      toast("该块无 data-edit-id，无法持久（已临时改动，刷新会还原）", 3200);
    }
  }

  /* —— 可选「写入源文件」能力（FS Access · Chromium）。默认 saveEdit 不走此路：
       首存要手动选 index.html 对"改几个字"太重，已改用上面的 localStorage 无感持久。
       此段保留作 opt-in（未来加个"写入源文件"按钮触发）：成功则外科式改源文件，任何不安全→降级批注。 —— */
  function supportsFS() {
    return !window.__deckEditForceFallback && typeof window.showOpenFilePicker === "function";
  }
  var FS_PICK_OPTS = {
    multiple: false,
    excludeAcceptAllOption: false,
    types: [{ description: "Deck HTML", accept: { "text/html": [".html", ".htm"] } }]
  };
  function idbOpen() {
    return new Promise(function (res, rej) {
      if (!window.indexedDB) { rej(new Error("no-idb")); return; }
      var r = indexedDB.open("deck-edit-fs", 1);
      r.onupgradeneeded = function () { r.result.createObjectStore("handles"); };
      r.onsuccess = function () { res(r.result); };
      r.onerror = function () { rej(r.error); };
    });
  }
  function idbGet(key) {
    return idbOpen().then(function (db) {
      return new Promise(function (res, rej) {
        var tx = db.transaction("handles", "readonly");
        var rq = tx.objectStore("handles").get(key);
        rq.onsuccess = function () { res(rq.result || null); };
        rq.onerror = function () { rej(rq.error); };
      });
    });
  }
  function idbSet(key, val) {
    return idbOpen().then(function (db) {
      return new Promise(function (res, rej) {
        var tx = db.transaction("handles", "readwrite");
        tx.objectStore("handles").put(val, key);
        tx.oncomplete = function () { res(true); };
        tx.onerror = function () { rej(tx.error); };
      });
    });
  }
  function ensurePermission(handle, mode) {
    var opts = { mode: mode || "readwrite" };
    return Promise.resolve()
      .then(function () { return handle.queryPermission ? handle.queryPermission(opts) : "granted"; })
      .then(function (st) {
        if (st === "granted") return true;
        return handle.requestPermission ? handle.requestPermission(opts).then(function (s) { return s === "granted"; }) : false;
      })
      .catch(function () { return false; });
  }
  function fallbackToAnnotation(theEl, editId, preText, newText, msg) {
    var classList = (theEl.getAttribute("class") || "").split(/\s+/).filter(Boolean);
    annotations.push({
      id: "a" + Date.now().toString(36) + Math.random().toString(36).slice(2, 6),
      kind: "edit",
      slideIndex: slideIndexOf(theEl),
      slideTitle: slideTitleOf(theEl),
      editId: editId || "",
      selector: uniqueSelector(theEl),
      tag: theEl.tagName.toLowerCase(),
      elName: elName(theEl.tagName.toLowerCase(), classList, "text"),
      anchor: truncate(preText, ANCHOR_MAX),
      request: "把「" + truncate(preText, 42) + "」改成「" + truncate(newText, 42) + "」",
      ts: Date.now()
    });
    save();
    toast(msg || "此环境无法直接写文件，已转为批注：按 e 审阅 → a 查看 / 复制给 Agent（刷新会还原显示）", 5200);
  }
  function commitEdit(theEl, editId, oldInner, newInner, preText, newText) {
    if (!supportsFS()) { fallbackToAnnotation(theEl, editId, preText, newText); return; }
    // 缓存句柄（本会话内 / 启动时已从 IndexedDB 预取）→ 直接用；否则在「保存」点击的用户手势内
    // 同步唤起文件选择器（绝不在 picker 前 await，避免手势被消耗导致选择器无法弹出）。
    var chain = deckFileHandle
      ? Promise.resolve(deckFileHandle)
      : window.showOpenFilePicker(FS_PICK_OPTS).then(function (arr) { return arr[0]; });
    chain
      .then(function (handle) {
        deckFileHandle = handle;
        return ensurePermission(handle, "readwrite").then(function (ok) {
          if (!ok) { fallbackToAnnotation(theEl, editId, preText, newText, "未获文件写入权限，已转为批注（按 e → a 查看）"); return; }
          return handle.getFile()
            .then(function (f) { return f.text(); })
            .then(function (src) {
              var res = replaceInnerById(src, editId, newInner, oldInner);
              if (!res.ok) {
                fallbackToAnnotation(theEl, editId, preText, newText, "写回校验未通过（" + res.reason + "），已安全转为批注，未改动文件");
                return;
              }
              return handle.createWritable()
                .then(function (w) { return w.write(res.text).then(function () { return w.close(); }); })
                .then(function () { return idbSet(deckId, handle).catch(function () {}); })
                .then(function () { toast("已写回源文件", 2600); });
            });
        });
      })
      .catch(function (err) {
        if (err && err.name === "AbortError") {
          // 用户取消选文件：还原 DOM，什么都不记
          theEl.innerHTML = oldInner;
          toast("已取消，未保存", 2200);
          scheduleReposition();
          return;
        }
        fallbackToAnnotation(theEl, editId, preText, newText, "写文件失败（" + ((err && err.name) || "error") + "），已转为批注");
      });
  }

  // 全局键位（capture）。撰写器内的键已 stopPropagation，不会到这。
  window.addEventListener(
    "keydown",
    function (e) {
      var k = (e.key || "").toLowerCase();
      // 撰写器打开时：除 Esc 外，所有键都交给输入框打字。全局是 capture 阶段、早于输入框的 bubble，
      // 必须在此显式让行，否则 a/e 等字符会被当快捷键 → 打字冲突；reveal 键位已在 activate 时禁用，s/f 不会触发。
      if (active && elComposer.style.display === "block") {
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancelComposer(); }
        return;
      }
      // 直接编辑：某块正在就地编辑 → 字符键全交给 contenteditable；仅接管 Enter(保存) / Esc(取消还原)。
      // Shift+Enter 落到 contenteditable 自然换行；e/a/t 等字符也打进去，不当快捷键。
      if (tmode && editEl) {
        if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); cancelEdit(); return; }
        if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); e.stopPropagation(); saveEdit(); return; }
        return;
      }
      // Escape：逐层逃生。审阅：撰写器(上面已处理) → 总览 → 退工具；直接编辑：编辑块(上面已处理) → 退模式。最终回「看」态。
      if (e.key === "Escape") {
        if (active) {
          if (panelOpen) { e.preventDefault(); closePanel(); return; }
          e.preventDefault(); deactivate(); return;
        }
        if (tmode) { e.preventDefault(); exitDirectEdit(); return; }
        return;
      }
      if (k === ACTIVATE_KEY) {
        // e：切换审阅态（与直接编辑互斥；activate 内部会先退直接编辑）
        e.preventDefault();
        if (active) deactivate();
        else activate();
        return;
      }
      if (k === EDIT_KEY) {
        // t：切换直接编辑态（与审阅互斥；enterDirectEdit 内部会先退审阅）
        e.preventDefault();
        if (tmode) exitDirectEdit();
        else enterDirectEdit();
        return;
      }
      if (active && k === PANEL_KEY) {
        e.preventDefault();
        togglePanel();
        return;
      }
    },
    true
  );

  /* ============================================================
     14) 事件绑定（选择 / 重算 / reveal 生命周期）
     ============================================================ */
  document.addEventListener("mousemove", onMouseMove, true);
  document.addEventListener("mouseup", onMouseUp, true);
  document.addEventListener("click", onClickCapture, true);
  // 就地编辑打字时元素高度可能变化 → 焦点环 / 浮动条跟随
  document.addEventListener("input", function () {
    if (tmode && editEl) { positionEditBar(editEl); scheduleReposition(); }
  }, true);

  window.addEventListener("resize", scheduleReposition);
  window.addEventListener("scroll", scheduleReposition, true);

  if (typeof Reveal !== "undefined" && Reveal.on) {
    Reveal.on("slidechanged", function () {
      // 翻页：取消进行中的选择 / 撰写 / 就地编辑（目标已离屏），重渲染当前页 pin
      if (elComposer.style.display === "block") closeComposer();
      if (tmode && editEl) cancelEdit();
      clearSelectionVisuals();
      hidePinTip();
      scheduleReposition();
    });
    Reveal.on("resize", scheduleReposition);
    Reveal.on("ready", scheduleReposition);
    Reveal.on("overviewshown", function () { tool.style.visibility = "hidden"; });
    Reveal.on("overviewhidden", function () { tool.style.visibility = "visible"; scheduleReposition(); });
  }

  // 成片局部尺寸变化（图片加载 / 字体就绪）→ 重算
  if (window.ResizeObserver) {
    try {
      var ro = new ResizeObserver(scheduleReposition);
      var sl = slidesEl();
      if (sl) ro.observe(sl);
      ro.observe(document.documentElement);
    } catch (e) {}
  }
  if (document.fonts && document.fonts.ready) {
    document.fonts.ready.then(scheduleReposition);
  }

  // 加载即套回已保存的就地改字（零弹窗、与工具是否激活无关；reveal 不重建 section 内容，套一次即可，ready 再补一次）
  applyStoredEdits();
  if (typeof Reveal !== "undefined" && Reveal.on) { try { Reveal.on("ready", applyStoredEdits); } catch (e) {} }

  // 启动时预取上次授权的源文件句柄（按 deckId）→ 命中则保存时无需再弹选择器；
  // 未命中则首存时在用户手势内同步唤起选择器（见 commitEdit）。纯静默，失败无副作用。
  if (typeof window.showOpenFilePicker === "function") {
    idbGet(deckId).then(function (h) { if (h && !deckFileHandle) deckFileHandle = h; }).catch(function () {});
  }

  /* ============================================================
     15) 调试 / 测试钩子（不影响真实交互；供 Playwright 断言用）
     ============================================================ */
  window.__deckEdit = {
    activate: activate,
    deactivate: deactivate,
    isActive: function () { return active; },
    openPanel: openPanel,
    closePanel: closePanel,
    togglePanel: togglePanel,
    getAnnotations: function () { return annotations.slice(); },
    exportMarkdown: buildMarkdown,
    copy: copyMarkdown,
    deckId: deckId,
    storageOK: function () { return storageOK; },
    // —— 直接编辑态（测试 / 调试钩子）——
    enterDirectEdit: enterDirectEdit,
    exitDirectEdit: exitDirectEdit,
    isDirectEdit: function () { return tmode; },
    isEditing: function () { return !!editEl; },
    beginInlineEdit: beginInlineEdit,
    saveEdit: saveEdit,
    cancelEdit: cancelEdit,
    isSimpleTextBlock: isSimpleTextBlock
  };
  // 纯函数写回内核：导出供 node 单测与外部校验（不依赖 DOM）
  window.__deckEditReplaceInnerById = replaceInnerById;
})();
