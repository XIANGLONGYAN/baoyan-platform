# HTML 输出与所见即所得编辑模式

本文件规定 HTML 交付路线的实现规范。目标是产出**单个自包含 HTML 文件**，同时具备「查看/放映」与「在页面上直接编辑」两种模式，且编辑结果能存回同一份数据模型，与 SVG、PPTX 输出共用同一个 `deck.json`。

## 与 nyblnet/bento 的关系（借鉴，不套用）

`nyblnet/bento` 是一个「文件即软件」的 PowerPoint 替代品：把查看器、演示器、编辑器打包进单个 `.bento.html`（约 560KB），用 TypeScript + reveal.js + Moveable + Selecto 构建，自研动画/图表/协作 CRDT，自定义 `.bento.html` 格式。它的名字取自「便当 = 一个盒子装下整套件」，**不是 Bento Grid 网格布局**。

本 Skill **借鉴其思想，但不引入其代码和构建链**，原因是三条设计底线不能破：

| 底线 | bento 的做法 | 本 Skill 的做法 |
|---|---|---|
| 宿主无关 | 需 Node 20+ / npm / TS 构建 | 只产出纯 HTML，零构建、零 npm |
| 自包含可分发 | 560KB 运行时 + 自定义格式 | 单文件内联，CSS/JS/图片全嵌入 |
| 产物可静态校验 | 自定义 CRDT 文档 | 内联 `deck` JSON，可被 `validate_svg.py` / `build_pptx.py` 复用 |

**借鉴的具体思想：**

1. **文件即软件**——查看器和编辑器内联进同一个 HTML，双击即用，不需要任何外部程序。
2. **JSON 驱动文档模型**——可视化编辑改的是数据模型，不是直接改 DOM 结构；这样能存回、能重渲染、能跨格式派生。
3. **双态切换**——present 模式和 edit 模式一键切换。
4. **自存回**——File System Access API 存回同一文件，不支持时降级下载。
5. **共享 id 的 morph 过渡**（可选增强）——跨页相同 id 的元素平滑过渡。

**不借鉴的：** reveal.js/Moveable/Selecto 外链依赖、TS 构建、自定义文件格式、CRDT 实时协作、签名自更新。这些要么破坏自包含，要么远超单份 PPT 的需求。

## 一、自包含单文件硬规范

生成的 HTML 必须满足：

- **单文件**：一个 `.html` 承载全部页面、样式、脚本和数据。
- **全内联**：CSS 写在 `<style>`，JS 写在 `<script>`，图片转 base64 `data:` URI 内嵌（或在同目录 `assets/` 并说明随文件一起分发）。
- **无外链**：禁止 CDN、外链字体、外链脚本、外链样式、`fetch`/`XMLHttpRequest` 远程请求。字体用系统字体栈或 base64 内嵌的 woff2。
- **离线可用**：断网双击可完整查看和编辑。
- **画布基准**：每页逻辑画布 `1280×720`（16:9），用 CSS `transform: scale()` 适配不同屏幕，逻辑坐标与 SVG/PPTX 完全一致。
- **数据内嵌**：`deck` JSON 以 `<script type="application/json" id="deck-data">` 内嵌，是页面的唯一数据源，渲染与编辑都读写它。

## 二、共用 deck.json 数据模型

HTML 与 `build_pptx.py` 读同一份 `deck.json`（schema 见 `pptx-output.md` 第二节，取样例用 `python3 scripts/build_pptx.py --emit-sample`）。核心结构：

```jsonc
{
  "title": "演示标题",
  "expected_pages": 8,
  "font_ea": "Microsoft YaHei",     // 中文字体
  "font_latin": "Arial",            // 西文字体
  "theme": { "background": "#FFFFFF", "text": "#111827", "muted": "#6B7280", "accent": "#2563EB" },
  "pages": [
    {
      "title": "结论型页面标题",
      "subtitle": "可选副标题",
      "cards": [
        {
          "id": "p1-c1",              // 编辑/morph 用的稳定 id
          "x": 60, "y": 200, "w": 380, "h": 300,   // 1280×720 坐标系
          "radius": 12, "fill": "#F6F7F9",
          "border_side": "",          // 默认无强调线；仅用户明确要求时填 left/top
          "border_width": 0, "border_color": "",
          "value": "56%", "title": "卡片标题",
          "body": ["要点一", "要点二"],
          "note": "来源：xxx"
        }
      ],
      "images": [
        { "id": "p1-img1", "x": 60, "y": 140, "w": 760, "h": 520,
          "src": "data:image/jpeg;base64,...", "fit": "fill",
          "ai_generated": false, "source_kind": "web", "disclosure_label": "" }
      ],
      "notes": "演讲者备注",
      "sources": ["来源清单"]
    }
  ]
}
```

**一份规划稿，四路派生：** 同一份 `deck.json` 可生成 SVG（逐页）、HTML（本文件）、PPTX（`build_pptx.py`），并被 `validate_svg.py` 校验。编辑模式导出的 `deck.json` 能直接回喂这些脚本，一致性最强。

## 三、查看/编辑双模式

顶部固定一个模式开关（Present / Edit），默认 **Present**：

- **Present 模式**：只读放映。方向键/空格翻页，`F` 全屏，缩略图导航，可选 morph 过渡。编辑 UI 全部隐藏，`contenteditable=false`。
- **Edit 模式**：显示编辑工具栏、元素选中手柄、页面缩略图侧栏、实时校验提示条。文字可原地改，元素可拖拽/缩放，可增删。

切换通过 URL hash（`#edit` / `#present`）或工具栏按钮，状态写入 `document.body.dataset.mode`，CSS 按属性选择器切换 UI 显隐。

## 四、全功能编辑能力

用户要求「全功能编辑」，需覆盖以下能力，全部**零外部依赖内联实现**：

### 4.1 文字原地编辑
- 标题、副标题、卡片标题、正文条目、数值、备注均可 `contenteditable`。
- `blur` 或 `input`（防抖）时把文本写回 `deck` 对应字段，不直接依赖 DOM 文本。
- 回车行为受控：正文条目回车 = 新增一条 `body`，Shift+回车 = 段内换行。

### 4.2 元素拖拽与缩放
- 手写 pointer 事件实现拖动和 8 向缩放手柄，不引 Moveable。
- 拖拽时按 `1280×720` 逻辑坐标计算（先除以当前 scale），实时更新 `x/y/w/h`。
- 支持对齐吸附：靠近其他元素边缘或页面中线时吸附并显示参考线。
- 图片缩放保持宽高比（可按住 Alt 自由缩放），`fit: fill` 时用 `object-fit: cover` 等效 aspect-fill。

### 4.3 多选与批量操作
- 点击选中，Shift/Cmd 加选，空白处拖拽框选（手写矩形相交检测，不引 Selecto）。
- 多选后可整体拖动、对齐（左/右/顶/底/水平居中/垂直居中）、等距分布。

### 4.4 层级（z-order）
- 选中元素可「置顶/置底/上移一层/下移一层」，映射为 `deck` 内数组顺序。
- 渲染按数组顺序绘制，后者在上。

### 4.5 增删元素
- 工具栏「+卡片 / +文本 / +图片」在当前页新增元素，分配稳定 `id`（`p{页}-{类型}{序号}`）。
- 新增图片支持本地文件选择，读为 base64 `data:` URI 内嵌（保持自包含）。
- `Delete` 删除选中元素；`Cmd/Ctrl+Z` 撤销、`Cmd/Ctrl+Shift+Z` 重做（维护操作栈，快照 `deck` 页片段）。

### 4.6 页面级操作
- 缩略图侧栏支持新增页、复制页、删除页、拖拽重排页序。

## 五、编辑态实时约束校验（关键，不可省）

所见即所得的自由拖拽会轻易破坏本 Skill 的几何门禁。**编辑模式必须实时跑与 `validate_svg.py` 同一套阈值**，把「能编辑」约束成「不能改坏」。

内联一个轻量校验器 `liveValidate(page)`，在每次拖拽结束、缩放结束、增删元素、切页时运行，结果显示在顶部提示条（红=ERROR，黄=WARN）：

| 实时检查项 | 阈值（与 validate_svg.py 对齐） | 级别 |
|---|---|---|
| 卡片数量 | ≤ 6 | ERROR |
| 卡片间距 | ≥ 20px，无重叠 | ERROR |
| 元素越界 | 不超出 1280×720（背景板除外） | ERROR |
| 四边粗边框 | 无 ≥2px 四边闭合描边 | ERROR |
| 圆角一致 | 8–16px | WARN |
| 单页正文字数 | ≤ 180 字（大图页 ≤ 90 字） | ERROR |
| 图片占比 | 一般页 40%–65%，大图页 ≥70% | WARN/ERROR |
| 图片最短边 | ≥ 360px（逻辑像素） | WARN |

- ERROR 状态下，导出/保存按钮给出明确警告（可强制保存但必须提示）。
- 拖拽实时显示间距数值和参考线，让用户主动维持 ≥20px。
- 阈值集中定义在脚本顶部常量区，与 Python 脚本保持同一份数值，改一处即可。

## 六、双保存（两者都要）

用户要求两种保存都支持，实现为工具栏两个按钮：

### 6.1 原地存回同一 HTML（File System Access API）
```js
// 优先：Chrome/Edge 支持 showSaveFilePicker / FileSystemFileHandle
async function saveInPlace() {
  const html = serializeSelfContainedHTML(deck);   // 把最新 deck 写回 #deck-data 并重建整份 HTML 字符串
  if (window.__fileHandle) {                        // 打开时通过 launchQueue 或用户授权拿到的句柄
    const w = await window.__fileHandle.createWritable();
    await w.write(html); await w.close();
    toast("已存回原文件");
  } else if (window.showSaveFilePicker) {
    const h = await showSaveFilePicker({ suggestedName: deck.title + ".html",
      types: [{ description: "HTML", accept: { "text/html": [".html"] } }] });
    window.__fileHandle = h;
    const w = await h.createWritable(); await w.write(html); await w.close();
  } else {
    downloadFallback(html, deck.title + ".html");   // 6.2 降级
  }
}
```
- 仅 Chromium 系（Chrome/Edge/Opera 等）支持 File System Access API；**不支持时自动降级为下载**，不报错、不假装成功。
- `serializeSelfContainedHTML` 必须产出与当前文件同构的完整自包含 HTML（含最新 `deck`、样式、脚本），保证存回的文件再次打开仍可编辑。

### 6.1.1 非 Chromium 浏览器必须页面提醒（不可静默降级）

用户要求：**当浏览器不支持原地存回时，页面必须弹出可见提醒并说明原因**，不能只在后台悄悄降级为下载。实现规范：

1. **进入编辑模式时即检测一次能力**，判据是 `typeof window.showSaveFilePicker === 'function'`（File System Access API 是否可用）。
2. **不支持时**，在编辑工具栏下方或顶部显示一条常驻的**信息横幅（notice banner）**，文案示例：

   > ⚠️ 当前浏览器（Safari / Firefox 等）不支持「原地存回」。你的修改将通过**下载新文件**的方式保存。若需保存回原文件，请改用 **Chrome 或 Edge** 打开本页面。

   - 横幅用中性/警示色（非错误红，避免和 `liveValidate` 的 ERROR 条混淆），可手动关闭，但每次进入编辑模式重新出现一次。
   - 同时把「存回原文件」按钮改为**禁用态并加 tooltip 说明**，或直接替换文案为「下载保存（当前浏览器不支持原地存回）」，让按钮行为与提醒一致，避免用户点击后困惑。
3. **首次点击保存**且不支持时，除执行下载兜底外，再用 `alert`/模态或 toast 明确告知「已下载新文件，原文件未被修改；如需原地存回请用 Chrome/Edge」。
4. **支持时**不显示该横幅，保持界面干净。
5. 检测结果也可在页面「关于/帮助」处说明浏览器兼容性，便于分发给他人时对方理解。

### 6.2 下载兜底
- 任何浏览器都能用：用 `Blob` + `URL.createObjectURL` 触发下载新 HTML。
- Safari/Firefox 及无授权场景走这条。

### 6.3 导出 deck.json（跨格式一致性）
```js
function exportDeckJSON() {
  const blob = new Blob([JSON.stringify(deck, null, 2)], { type: "application/json" });
  triggerDownload(blob, (deck.title || "deck") + ".json");
}
```
- 导出的 `deck.json` 可直接回喂 `build_pptx.py`（生成 PPTX）、逐页 SVG 生成、`validate_svg.py`。
- 这是「编辑后保持四路一致」的关键路径：用户在 HTML 里改完，导出 JSON，重新生成 PPTX/SVG，全格式同步更新。
- **也是两段式交付第二段的入口**：导出的 JSON 里图片是 `data:image/*;base64` 内嵌形态，`build_pptx.py` 会自动解码落盘到 `assets/extracted/` 并按魔术字节校验真实类型，无需手工转换。转换前务必先跑 `--check-only`（见 `pptx-output.md` 第 6.5 节）。

## 七、内联编辑器脚本骨架（零依赖）

> **实际生成请直接用 `references/html-template.html`**——那是一份完整可运行的模板，本节骨架仅用于说明数据流与结构，便于理解和局部改造。模板已实现双模式、拖拽缩放、多选、增删、实时校验、双保存与兼容提醒，并已在浏览器中实测通过；不要从零手写，也不要删减模板既有能力。

以下是简化骨架，说明数据流与结构：

```html
<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>演示标题</title>
<style>
  :root { --stage-w:1280; --stage-h:720; }
  * { box-sizing:border-box; margin:0; }
  body { font-family:"Microsoft YaHei","PingFang SC",system-ui,sans-serif; background:#111; overflow:hidden; }
  #stage-wrap { position:fixed; inset:0; display:grid; place-items:center; }
  #stage { width:1280px; height:720px; position:relative; background:#fff;
           transform-origin:center; box-shadow:0 8px 40px rgba(0,0,0,.4); }
  .el { position:absolute; }                     /* 卡片/图片/文本统一定位 */
  .card { border-radius:12px; }                  /* 无四边粗描边 */
  .toolbar,.thumbs,.handles,.guides { display:none; }
  body[data-mode="edit"] .toolbar,
  body[data-mode="edit"] .thumbs { display:flex; }
  body[data-mode="edit"] [contenteditable]{ outline:1px dashed rgba(37,99,235,.4); }
  #validbar { position:fixed; top:0; left:0; right:0; z-index:50; padding:6px 12px;
              font-size:13px; display:none; }
  #validbar.error{ background:#FEE2E2; color:#991B1B; display:block; }
  #validbar.warn { background:#FEF3C7; color:#92400E; display:block; }
  /* 非 Chromium 浏览器的原地存回提醒横幅：中性警示色，与 ERROR 红区分 */
  #save-notice { position:fixed; top:0; left:0; right:0; z-index:49; padding:8px 12px;
                 font-size:13px; background:#E0F2FE; color:#075985;
                 display:none; align-items:center; gap:12px; }
  body[data-mode="edit"] #save-notice.show { display:flex; }
  #save-notice button { margin-left:auto; }
</style>
</head>
<body data-mode="present">
  <div id="validbar"></div>
  <div id="save-notice">
    <span>⚠️ 当前浏览器不支持「原地存回」，修改将以<strong>下载新文件</strong>方式保存；如需存回原文件请用 Chrome / Edge 打开。</span>
    <button type="button" onclick="this.parentNode.classList.remove('show')">知道了</button>
  </div>
  <div class="toolbar"><!-- 模式切换 / +卡片 +文本 +图片 / 对齐 / 层级 / 存回 / 下载 / 导出JSON / 撤销重做 --></div>
  <aside class="thumbs"><!-- 页面缩略图，可拖拽重排 --></aside>
  <div id="stage-wrap"><div id="stage"></div></div>

  <script type="application/json" id="deck-data">
  { /* 完整 deck.json 内嵌于此，是唯一数据源 */ }
  </script>

  <script>
  const deck = JSON.parse(document.getElementById('deck-data').textContent);
  let pageIndex = 0, mode = 'present';

  // ---- 能力探测：File System Access API（原地存回）是否可用 ----
  const CAN_SAVE_IN_PLACE = (typeof window.showSaveFilePicker === 'function');

  // ---- 阈值常量：与 scripts/validate_svg.py 保持同一份数值 ----
  const LIMITS = { maxCards:6, minGap:20, canvasW:1280, canvasH:720,
                   maxBodyChars:180, maxBodyCharsHero:90, minImgSide:360,
                   radiusMin:8, radiusMax:16 };

  function render(){ /* 按 deck.pages[pageIndex] 的数组顺序绘制 cards/images/text 到 #stage */ }
  function fitStage(){ const s=Math.min(innerWidth/1280, innerHeight/720);
                       stage.style.transform=`scale(${s})`; }
  function setMode(m){ mode=m; document.body.dataset.mode=m;
                       if(m==='edit') updateSaveCapabilityUI(); render(); }

  // ---- 非 Chromium 浏览器：进入编辑模式即显示常驻提醒，并同步保存按钮文案 ----
  function updateSaveCapabilityUI(){
    const notice=document.getElementById('save-notice');
    if(!CAN_SAVE_IN_PLACE){
      notice.classList.add('show');
      const btn=document.getElementById('btn-save-inplace');
      if(btn){ btn.textContent='下载保存（不支持原地存回）'; btn.title='当前浏览器不支持 File System Access API，将下载新文件'; }
    } else {
      notice.classList.remove('show');
    }
  }

  // ---- 编辑：拖拽/缩放把逻辑坐标写回 deck，然后 liveValidate ----
  function commitGeometry(el, x,y,w,h){ Object.assign(el,{x,y,w,h}); liveValidate(); render(); }

  function liveValidate(){
    const p = deck.pages[pageIndex]; const errs=[], warns=[];
    const cards = p.cards||[];
    if(cards.length>LIMITS.maxCards) errs.push(`卡片 ${cards.length} 张，超过 ${LIMITS.maxCards}`);
    // 间距/重叠、越界、四边粗边框、圆角、正文字数、图片占比… 逐项按 LIMITS 判定
    const bar=document.getElementById('validbar');
    bar.className = errs.length?'error':warns.length?'warn':'';
    bar.textContent = errs.concat(warns).join(' ｜ ');
  }

  // ---- 保存三路：原地存回 / 下载 / 导出 deck.json ----
  function serializeSelfContainedHTML(){ /* 把最新 deck 写回 #deck-data，重建整份 HTML 字符串 */ }
  async function saveInPlace(){
    const html = serializeSelfContainedHTML();
    if(!CAN_SAVE_IN_PLACE){                    // 非 Chromium：明确告知后走下载兜底，不静默
      downloadFallback(html, (deck.title||'deck')+'.html');
      alert('当前浏览器不支持原地存回，已下载新文件；原文件未被修改。如需存回原文件请用 Chrome / Edge 打开。');
      return;
    }
    /* Chromium：showSaveFilePicker / FileSystemFileHandle 写回同一文件 */
  }
  function downloadFallback(html,name){ /* Blob + a[download] */ }
  function exportDeckJSON(){ /* Blob(JSON) 触发下载，可回喂 build_pptx.py */ }

  addEventListener('resize', fitStage);
  addEventListener('keydown', e=>{ if(mode!=='present')return;
    if(e.key==='ArrowRight'||e.key===' ') pageIndex=Math.min(pageIndex+1,deck.pages.length-1);
    if(e.key==='ArrowLeft') pageIndex=Math.max(pageIndex-1,0); render(); });
  fitStage(); render();
  </script>
</body>
</html>
```

## 七点五、两个实测踩过的坑（改模板时勿重蹈）

**1. `scale()` 不改变布局盒尺寸，不能靠 grid/flex 居中。**
`#stage` 固定 1280×720，`transform:scale(0.45)` 只做视觉缩放，父容器仍按 1280×720 计算布局，于是在窄视口下舞台会被推出视野右下方（实测 581px 宽视口下左边缘被推到 x=350、右侧溢出 350px）。正确做法是 `transform-origin:top left` + 自己算 `translate()` 居中，模板 `fit()` 已如此实现。

**2. 编辑态与放映态的可用区域不同，切换时必须重算。**
编辑态左侧有 120px 缩略图栏、顶部常驻 44px 工具栏、底部有校验条，可用区域比放映态小。`setMode()` 必须调用 `fit()`，否则切换后舞台位置错位。此外极瘦视口（竖屏）下纵向余量很大，垂直居中会让舞台孤零零悬在正中，模板对此做了「余量过大则贴上方」的处理。

**3. 存回文件前必须清掉运行时产物。**
`serialize()` 要移除 `.el`/`.handle` 节点、清空缩略图、隐藏兼容横幅与校验条，并**清掉 `#stage` 的内联 `transform`**——否则会把当次窗口尺寸算出的缩放值固化进文件，下次打开时布局错乱。

## 八、生成与交付要求

HTML 是**两段式交付的第一段**（见 SKILL.md 阶段十）：它是给用户预览、协商、直接修改的载体，用户确认后才进入第二段导出 PPTX。因此第一段只产出 HTML，不要同时生成 PPTX。

- 生成 HTML 前先产出并锁定 `deck.json`（阶段七策划稿的结构化落地），再由它渲染 HTML，不要手写散装 DOM。
- **默认产出带编辑模式的单文件**，不需要询问用户是否需要编辑能力——编辑能力是本 Skill HTML 交付的标准形态，因为第一段交付的目的就是让用户直接在页面上改。只有用户**明确要求**「只要放映 / 不要编辑 / 要最小体积」时，才产出精简版（去掉编辑脚本与工具栏）。
- 以 `references/html-template.html` 为起点生成，不要从零手写。把 `__DECK__` 占位替换为实际 deck 数据、按需扩展渲染分支即可，其余骨架（双模式、拖拽、实时校验、双保存、兼容提醒）已在模板中实现，不要重写或删减。
- 图片一律内联为 base64，保证单文件自包含；大图较多导致体积过大时，提示用户改用 `assets/` 同目录分发并随文件一起交付。
- 交付说明中注明：编辑模式的原地保存仅 Chrome/Edge 支持，其他浏览器走下载；跨格式同步请用「导出 deck.json → 重新生成」。
- **必须实现非 Chromium 浏览器的页面内提醒**（见 6.1.1）：进入编辑模式即检测 `window.showSaveFilePicker`，不支持时显示常驻信息横幅、改写保存按钮文案，并在首次保存时用 alert/toast 明确说明「已下载新文件、原文件未改、请用 Chrome/Edge 原地存回」。不得静默降级。
- **交付时主动告知下一步**：可以直接在页面上改；改完若需要 PowerPoint 文件，说一声"导出 PPTX"即可，并顺带说明 PPTX 会丢失哪些 HTML 特性（动画只剩静态首帧、交互与滚动区域丢失、字体可能被替换），让用户在确认阶段就知道最终形态。降级映射表见 `pptx-output.md` 第 6.5.4 节。
- **改动必须先回写 `deck.json`**：用户在 HTML 里改过之后要转 PPTX，须先点「导出 deck.json」，用那份 JSON 转换。不得反向解析渲染后的 DOM（会带进工具栏、提示横幅等运行时产物，且 `scale()` 后的坐标不是逻辑坐标）。

## 九、与质量校验的衔接

- HTML 本身的自包含、越界、密度问题，可先把内嵌 `deck` 导出为 `deck.json`，用 `python3 scripts/build_pptx.py deck.json --check-only` 借用同一套门禁做静态校验（几何、卡片、字数、图片指标通用）。
- 编辑态的 `liveValidate` 是这套门禁的浏览器内实时版，二者阈值必须一致。
- 详细验收项见 `quality-checklist.md` 第 6 组「HTML 输出」与第 6.5 组「HTML 编辑模式」。
