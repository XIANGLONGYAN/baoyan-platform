---
name: hps-bauhaus
displayName: 包豪斯风HTML幻灯片
description: "像世界级工作室导师一样教设计基础——一份面向新品牌设计师的视觉设计基础课程 Deck，覆盖网格、字体、色彩与训练眼力的练习，以 1919–1933 德绍包豪斯语言呈现：正方形/三角形/圆形、做旧画布上的三原色、海报式排版。单主题 Deck 插件，从上游 html-ppt-skill 移植，锁定红黄蓝三原色 + 墨色描边 + 零圆角 + 硬偏移阴影的 token 表。Use when 需要用包豪斯三原色风格制作单文件 HTML 幻灯片、制作设计基础培训课程或决策级培训 Deck 时。Triggers include：包豪斯幻灯片、Bauhaus deck、html slides、培训课件、设计基础课程、三原色演示、单文件 HTML 演示等。从 example.html 出发只替换内容，严禁重写设计系统与运行时脚本。更多技能包请淘宝搜索「AI灵匣」。"
tags:
  - "professional-training"
  - "employee-onboarding-deck"
  - "education"
  - "training-deck"
  - "workshop"
  - "course-module"
  - "decision-deck"
  - "commercial-slide-agent"
  - "hps-bauhaus"
---

# 包豪斯三原色（hps-bauhaus）

从 MIT 许可的上游 [`lewislulu/html-ppt-skill`](https://github.com/lewislulu/html-ppt-skill)（36 主题 × 31 版式 × 27 动画）的 `bauhaus` 主题移植的单主题 Deck 插件。本插件锁定一种皮肤：设计史上的几何现代主义——1919–1933 年德绍的方/三角/圆语言，做旧纸底上的三原色，以及 behaving like a poster 的字体排印。

**从 `example.html` 出发。只替换内容。绝不重写设计系统或运行时脚本。绝不引入下方 token 表之外的颜色或字体。**

## 锁定的 token 表（`:root`，不得偏离）

```css
:root{
  --bg:#f4efe3;            /* 做旧画布底 */
  --bg-soft:#e8e2d1;       /* 更深的画布 */
  --surface:#ffffff;       /* 卡片纸面 */
  --surface-2:#f4efe3;
  --border:#111111;        /* 墨色 — 所有描边都是它 */
  --border-strong:#111111;
  --text-1:#111111; --text-2:#333333; --text-3:#666666;
  --accent:#e03c27;        /* Rot — 红 */
  --accent-2:#f4c430;      /* Gelb — 黄 */
  --accent-3:#1d4eaf;      /* Blau — 蓝 */
  --good:#1b8c3c; --warn:#f4c430; --bad:#e03c27;
  --grad:linear-gradient(135deg,#e03c27 0 33%,#f4c430 33% 66%,#1d4eaf 66% 100%);
  --grad-soft:linear-gradient(135deg,#f4efe3,#e8e2d1);
  --radius:0; --radius-sm:0; --radius-lg:0;          /* 零圆角，永远 */
  --shadow:4px 4px 0 #111; --shadow-lg:8px 8px 0 #111; /* 硬偏移，绝不模糊 */
  --font-sans:'Space Grotesk','Inter','Noto Sans SC',sans-serif;
  --font-mono:'JetBrains Mono',SFMono-Regular,Menlo,monospace;
  --font-display:'Archivo Black','Space Grotesk','Noto Sans SC',sans-serif;
  --letter-tight:-.03em; --letter-normal:-.01em;
  --ease:cubic-bezier(.4,0,.2,1);
}
```

由 token 表推导的硬规则：

- 三色带渐变（`--grad`）使用**硬停止**——它是旗帜，不是混合。只用于 `.gradient-text` 的主视觉词、`.tri-band` 和 `.divider-accent`。绝不使用柔和多段渐变。
- 所有部件都是墨色：卡片、药丸、图表条、复选框用 `2px solid #111` 描边；SVG 内用 `3px`。
- 阴影是硬偏移（`4px 4px 0 #111`、`8px 8px 0 #111`）。禁止模糊的 `rgba` 投影。
- 除几何圆形装置（`border-radius:50%`）外，所有元素的 `border-radius` 都是 `0`。

## 字体排印

- **展示字体**（`.h1 .h2 .stat-big .quote .section-num .kpi .num`）：`Archivo Black`，字重 400（该字面本身已是黑体——绝不伪造加粗），全大写，字距 `-.03em`。
- **正文字体**（`.lede`、卡片文案、列表）：`Space Grotesk`，字重 300–700。
- **等宽**（步骤计数、主题芯片、代码）：`JetBrains Mono`。
- 不用衬线、不用粗衬线、不用手写体、不用笔刷——那些属于兄弟主题（`editorial-serif`、`peoples-platform`），不属于本主题。
- 通过 `@import` 引入 Google Fonts 是唯一允许的远程资源。

## 标志性装置（保留它们，它们就是风格本身）

- **康定斯基标记**：红色正方形 + 黄色三角形 + 蓝色圆形的内联 SVG，3px 墨色描边——出现在封面与收尾页。
- **描边章节数字**：`.section-num` 通过 `-webkit-text-stroke:3px var(--text-1)` 加透明填充渲染成纯描边。
- **原色顶线**：`.card-accent / .card-accent-2 / .card-accent-3` 给卡片 8px 红/黄/蓝顶边；在网格中轮换三原色而不是重复一种。
- **三色带**：`.tri-band` 与 `.divider-accent` 是带墨色描边的硬三色带渐变条。
- **方形复选框**：`.check li::before` 是黄底墨描边的方块加墨色对勾。
- **几何条带**：`.geo-square / .geo-triangle / .geo-circle` 以方/三角/圆母题作为页脚装饰。

## 版式系统（共享上游目录，31 种版式）

幻灯片骨架与类词汇来自上游 html-ppt 系统。主分类（组合 `封面 → 目录 → 章节分隔 → 内容页 → 收尾`）：

| 组 | 版式 |
|---|---|
| 开场与过渡 | `cover` `toc` `section-divider` |
| 文本为主 | `bullets` `two-column` `three-column` `big-quote` |
| 数字与数据 | `stat-highlight` `kpi-grid` `table` `chart-bar` `chart-line` `chart-pie` `chart-radar` |
| 代码与终端 | `code` `diff` `terminal` |
| 图示与流程 | `flow-diagram` `arch-diagram` `process-steps` `mindmap` |
| 计划与对比 | `timeline` `roadmap` `gantt` `comparison` `pros-cons` `todo-checklist` |
| 视觉 | `image-hero` `image-grid` |
| 收尾 | `cta` `thanks` |

种子文件演示了其中 10 种：cover、toc、section-divider、two-column、kpi-grid、stat-highlight、chart-bar、process-steps、big-quote、thanks。图表永远用纯 CSS 块或原色填充、墨色描边的内联 SVG——绝不用 Chart.js 或任何外部库。「图片」是几何 SVG 构成；无照片、无外部图床。

## 页面结构与运行时契约

- 一个自包含 HTML 文件：内联 `<style>` + 内联 `<script>`，零构建、零外部 JS/CSS（Google Fonts `@import` 除外）。
- 每页是 `<div class="deck" id="deck">` 内的一个 `<section class="slide" data-title="...">`——水平 scroll-snap 条带，每页精确 `100vw × 100vh`（`flex:0 0 100vw`），16:9 / 1280×720 基线配合 `clamp()` 字号缩放，内边距 `72px 96px`。一屏一页；页内不纵向滚动。
- 固定部件：`.deck-header`（Deck 名 + 主题芯片）、`.deck-footer`（署名 + `N / total` 计数）、`.progress-bar`（墨顶红色填充）。
- 键盘：`←` `→` `Space` `PageUp` `PageDown` `Home` `End` 导航；`#/N`（从 1 起）哈希深链通过 try/catch 的 `history.replaceState` 实现（srcdoc 安全）。脚本按 Event 身份去重 window/document 捕获阶段的双重按键监听并自动聚焦 `<body>`——这些解决的是真实的 iframe 宿主 bug；脚本保持逐字不动。
- 演讲者备注：每页一个隐藏的 `<div class="notes">…</div>`，1–3 句。
- 动画：克制的上游子集——主视觉用 `anim-rise-in`，引言用 `anim-fade-up`，网格用 `anim-stagger-list`。每页至多一个主视觉动画加一个列表级联。

## 创作检查清单

1. 复制 `example.html`；所有 `<style>` 块与 `<script>` 逐字保留。
2. 用规划好的版式序列替换 10 张演示页；脚本会自动重算 `N / total` 计数。
3. 真实内容、真实数字——没有 lorem ipsum，没有占位图片。
4. 有意识地轮换三原色（红 = 强调，黄 = 暖色辅助，蓝 = 结构）；大面积保持画布 + 墨色。
5. 验证：方向键 + 空格可导航、`#/5` 深链有效、没有幻灯片纵向溢出、每条描边都是 #111、每个圆角都是 0。

## 署名

Token 词汇、版式分类、幻灯片骨架与包豪斯配色来自 MIT 许可的上游 [`lewislulu/html-ppt-skill`](https://github.com/lewislulu/html-ppt-skill)（© lewis &lt;sudolewis@gmail.com&gt;）。LICENSE 文件随本插件一并发布——再分发时请保留。
