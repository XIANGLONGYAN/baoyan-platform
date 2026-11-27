---
name: 研路 AI
description: 白底、顶部导航、一屏一事的保研准备工作台
colors:
  bg: "#ffffff"
  surface: "#ffffff"
  surface-sunken: "#f5f7f6"
  ink: "#151b18"
  ink-2: "#414a46"
  muted: "#5b6561"
  subtle: "#7b8580"
  line: "#e5e9e7"
  line-strong: "#dce1de"
  accent: "#1b6a4f"
  accent-hover: "#145640"
  accent-soft: "#eef6f2"
  focus: "#24805f61"
  brand-50: "#eef6f2"
  brand-100: "#d8ebe2"
  brand-200: "#b0d6c4"
  brand-500: "#24805f"
  brand-600: "#1b6a4f"
  brand-700: "#145640"
  brand-800: "#0f4433"
  fawn-50: "#fbf3ea"
  fawn-100: "#f3e1cb"
  fawn-600: "#a65f28"
  fawn-700: "#874c1f"
  danger-50: "#fdf1ef"
  danger-600: "#b3372a"
  gray-0: "#ffffff"
  gray-25: "#fbfbfa"
  gray-50: "#f5f7f6"
  gray-100: "#eef1ef"
  gray-150: "#e5e9e7"
  gray-200: "#dce1de"
  gray-300: "#c7cec9"
  gray-400: "#a2aba6"
  gray-500: "#7b8580"
  gray-600: "#5b6561"
  gray-700: "#414a46"
  gray-800: "#29312d"
  gray-900: "#151b18"
typography:
  headline:
    fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", Roboto, sans-serif'
    fontSize: "32px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.02em"
  display:
    fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", Roboto, sans-serif'
    fontSize: "38px"
    fontWeight: 650
    lineHeight: 1.3
    letterSpacing: "-0.025em"
  title:
    fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", Roboto, sans-serif'
    fontSize: "18px"
    fontWeight: 600
    letterSpacing: "-0.01em"
  body:
    fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", Roboto, sans-serif'
    fontSize: "15px"
    fontWeight: 400
    lineHeight: 1.7
  label:
    fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", Roboto, sans-serif'
    fontSize: "15px"
    fontWeight: 500
    lineHeight: 1.4
  small:
    fontFamily: '-apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Noto Sans CJK SC", "Source Han Sans SC", "Segoe UI", Roboto, sans-serif'
    fontSize: "14px"
    fontWeight: 400
    lineHeight: 1.6
rounded:
  sm: "6px"
  md: "8px"
  lg: "12px"
  xl: "16px"
  pill: "999px"
spacing:
  content: "1280px"
  narrow: "760px"
  reading: "800px"
  gutter: "32px"
  gutter-tablet: "24px"
  gutter-phone: "16px"
  header: "60px"
  page-top: "36px"
  page-head: "32px"
  section: "36px"
  section-inner: "28px"
  column-gap: "56px"
components:
  button-primary:
    backgroundColor: "{colors.ink}"
    textColor: "{colors.gray-0}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "7px 16px"
  button-primary-hover:
    backgroundColor: "{colors.gray-700}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "7px 16px"
  button-secondary-hover:
    backgroundColor: "{colors.gray-50}"
  text-link:
    textColor: "{colors.accent}"
    typography: "{typography.label}"
  navigation-active:
    backgroundColor: "{colors.gray-100}"
    textColor: "{colors.ink}"
    typography: "{typography.label}"
    rounded: "{rounded.md}"
    padding: "0 13px"
  segmented:
    backgroundColor: "{colors.gray-100}"
    rounded: "{rounded.md}"
    padding: "3px"
  segmented-active:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.small}"
    rounded: "{rounded.sm}"
    padding: "6px 14px"
  field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "7px 11px"
  status-running:
    backgroundColor: "{colors.brand-50}"
    textColor: "{colors.brand-700}"
    typography: "{typography.small}"
    rounded: "{rounded.pill}"
    padding: "1px 9px"
  status-attention:
    backgroundColor: "{colors.fawn-50}"
    textColor: "{colors.fawn-700}"
    typography: "{typography.small}"
    rounded: "{rounded.pill}"
    padding: "1px 9px"
  deadline-notice:
    backgroundColor: "{colors.fawn-50}"
    textColor: "{colors.fawn-700}"
    typography: "{typography.small}"
    rounded: "{rounded.pill}"
    padding: "0 12px"
  inline-notice:
    backgroundColor: "{colors.brand-50}"
    textColor: "{colors.brand-800}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "12px 16px"
  error:
    backgroundColor: "{colors.danger-50}"
    textColor: "{colors.danger-600}"
    typography: "{typography.body}"
    rounded: "{rounded.md}"
    padding: "10px 14px"
  page-head:
    textColor: "{colors.ink}"
    typography: "{typography.headline}"
  dialog:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.xl}"
    padding: "26px 28px"
  bumilu-helper:
    backgroundColor: "{colors.fawn-50}"
    rounded: "{rounded.pill}"
    size: "60px"
---

# Design System: 研路 AI

## Overview

**Creative North Star: “一张干净的白纸”**

研路 AI 是学生长时间使用的保研准备工作台。界面黑字白底，顶部导航进入功能，每个页面只做一件事；区块靠标题和细线分开，不套卡片。气质是“大气、简明”：大标题、充足留白、短文案。温度来自不迷鹿的小鹿形象和少量暖色，不来自底色、插画铺陈或说明文字。

所有令牌与共享类在 `frontend/src/app/styles.css`。新页面只用令牌和共享类，模块 CSS 只写本页布局。参考实现：`app/HomePage.tsx` + `home.css`（标准）、`modules/interview/`、`modules/applications/`。

## 页面规则

以下九条已由产品负责人确认，所有页面都要遵守。

1. **白底，不套卡片。** 不给区块加灰底或边框容器。区块用 `.page-section`（顶部细线 + 间距）和 `.page-section-head`（h2，右侧可放一个链接或按钮）分隔，列表用 `.row-list`。只有单个自成一体的对象可以有边框或底色：输入框、下拉面板、代码或引文块、一条 `--gray-50` 浅灰提示条、对话框。
2. **一屏一事。** 不把装着长表单或长列表的窄栏放在大面板旁边。列表和从列表打开的对象是两个视图，用现有 URL 参数切换，详情页顶部放 `<Link className="back-link">← 列表名</Link>`。长表单用 `.segmented` 一次显示一段：按钮带 `aria-pressed`，所有字段保持挂载（隐藏段用 `hidden`），一次保存提交全部内容；隐藏段里有无效字段时，提交时切到该段（照抄 ApplicationsPage `Editor` 的 `invalid` 监听）。
3. **两栏只用于等重内容，且等宽。** `grid-template-columns: repeat(2, minmax(0, 1fr))`，栏距 56px（首页）。主次分明的内容一律上下排列。
4. **颜色分工。** 黑字白底；主按钮是黑色 `.button--primary`；绿色只表示链接和选中；浅栗色只表示临近截止、时间紧迫；红色只表示错误和已逾期。详见 Colors。
5. **页头。** 每个页面顶部一个 `.page-head`：h1 写功能名，`.sub` 用一句话说明这页能做什么，右侧 `.page-actions` 放本页主操作。这句灰色副标题是全页唯一的说明。
6. **不写说明小字。** 负责人明确反感灰色小字说明（“像 AI 做的前端”）。删掉：功能介绍段落、存储方式、版本号和修订标签、内部 ID、模型名和重试次数、免责声明、格式和限制说明。只有用户不知道就做不成的限制才保留，并写进占位符或短标签。保留：错误、加载、保存反馈、字段标签、作为内容本身的来源与引文。字段标签可以带“（可选）”。

   | 不要 | 改成 |
   | --- | --- |
   | `新建需求暂存在当前浏览器标签页，刷新后仍可恢复。` | 删除 |
   | `已保存第 1 版` | `已保存。` |
   | 下拉项 `画像 v2 · 11-20` | `11月20日确认的画像`，或只写日期 |
   | `结果由模型生成，仅供参考，请本人核对后使用。` | 删除 |
   | `本平台不代为提交申请。` | 删除 |
   | `支持 PDF、DOCX，单个文件不超过 20MB。` | 标签 `上传简历（PDF 或 Word）` |
   | `你还没有创建任何材料，点击右上角开始，AI 会帮你起草。` | `还没有材料。` |
   | `第 2 次尝试 · DeepSeek · 任务 3f9a…` | 删除，只显示状态徽标 |

7. **宽度居中。** 内容列 1280px 居中；单个表单、分步流程放进 `.page-narrow`（760px，居中）；长段落行宽不超过约 800px。详见 Layout。
8. **手机（390px）。** 不出现整页横向滚动；网格变单列；`.segmented` 可以换行；宽表格放进 `overflow: auto` 容器。
9. **文案和字号。** 中文短句，写功能名和动作。正文 15px，最小 14px，不用更小的字。不写口号、励志句、表情符号。

## Navigation

顶部固定一条导航：品牌（不迷鹿圆形头像 + “研路 AI”）、主导航 **首页 · 我的资料 · 导师 · 信息 · 面试 · 申请**、右侧操作（连接失败提示、浅栗色“新通知”、爪印按钮、使用说明、账号头像）。所在区域有多个页面时，导航下方出现一行**分区标签**（`.section-tabs`），当前项黑字加 2px 黑色下划线。

导航不手写。页面在 `app/navigation.ts` 中登记：`featureGroups` 决定所属区域，`featureSections` 决定同组标签；`app/areas.ts` 由此推出主导航和分区标签（区域名缩写在 `areaTitles`，标签改名在 `tabTitles`）。新增页面在这两处登记并在 `App.tsx` 加路由即可，页面内不要再画一行功能标签。页面内部的视图切换（如面试的“模拟面试 / 题库与专项练习”）用 `.segmented`。

900px 以下隐藏主导航，左侧菜单按钮打开抽屉（`DrawerNavigation`，按区域列出全部页面）；分区标签横向滚动并自动把当前项滚到中间。

## Layout

- **内容列**：`--content: 1280px`，`.main-content` 居中，左右留 `--gutter`。顶栏和分区标签使用同一宽度，品牌、标签和正文左边缘对齐。
- **窄页**：`.page-narrow`（760px，`margin-inline: auto`）。属于这个视图的所有内容都放进去，包括页内 `.segmented` 和返回链接，避免控件贴左而表单居中。
- **模块容器**不另设靠左的 `max-width`（如 880px）。要么用满内容列，要么用 `.page-narrow`。
- **间距**：页面顶部 36px，页头下 32px，区块之间 36px 加细线再 28px，区块标题下 14px。
- **断点**：1080px 留白改 24px，顶栏收紧；900px 主导航收进抽屉，首页两栏变单列；560px 留白 16px，h1 改 26px。模块表单网格在 640–760px 变单列。

## Colors

| 角色 | 令牌 | 用途 |
| --- | --- | --- |
| 正文 | `--ink`、`--ink-2` | 标题、正文、主按钮底色 |
| 次要文字 | `--muted`、`--subtle` | 日期、计数、元信息 |
| 副标题 | `--gray-400` | `.page-head .sub` |
| 线 | `--line`、`--line-strong`、`--gray-300` | 区块细线、行分隔、输入框边框 |
| 浅底 | `--gray-50`、`--gray-100` | 提示条、悬停、`.segmented` 底、当前导航 |
| 链接与选中 | `--accent`、`--accent-hover`、`--accent-soft`、`--brand-*` | 文字链接、选中行、复选框、焦点、进行中/完成状态 |
| 时间紧迫 | `--fawn-*` | 临近截止、倒计时、新通知、需要处理的任务状态 |
| 错误 | `--danger-*` | 错误信息、已逾期 |

绿色来自不迷鹿的围巾，浅栗色来自它的毛色。一个页面上大面积的颜色只有黑和白，彩色只出现在文字、细线、徽标和小面积选中底。

## Typography

系统中文无衬线（`--font`），不加载网络字体。

| 用途 | 规格 |
| --- | --- |
| 首页大标题 | 38px / 650，手机 28px |
| 页面 h1 | 32px / 650，手机 26px；`.sub` 同字号、`--gray-400`、500 |
| 区块 h2 | 18px / 600 |
| h3 | 16px / 600 |
| 正文、输入、按钮、导航、标签 | 15px，行高 1.7（按钮 1.4） |
| 元信息、字段标签、徽标、`.segmented` | 14px，最小字号 |

日期和数字加 `font-variant-numeric: tabular-nums`。字重只用 400、500、600、650。

## Elevation & Shapes

页面内容没有阴影。阴影只用于浮在页面上的东西：对话框 `--shadow-lg`、不迷鹿与它的面板、`.segmented` 当前项和输入框的 `--shadow-sm`。顶栏是半透明白底加细线。

圆角：`--radius-sm` 6px（分段按钮内项）、`--radius` 8px（按钮、输入、提示条）、`--radius-lg` 12px（首页搜索框、浮动面板）、`--radius-xl` 16px（对话框）、999px（徽标、头像、不迷鹿）。

## Components

| 类 | 何时用 |
| --- | --- |
| `.page-head` > `div` > `h1` + `span.sub`；`.page-actions` | 每页顶部；主操作放右侧 |
| `.page-narrow` | 单个表单、分步流程、单个会话 |
| `.page-section`、`.page-section-head` | 页面中的每个区块；标题右侧放“查看全部”“刷新”等 |
| `.row-list` | 可点击的列表，`li > a` 一行一项，悬停时标题变绿 |
| `.back-link` | 详情视图顶部，返回列表 |
| `.segmented` | 同一页面内切换视图或表单分段；按钮用 `aria-pressed`，链接用 `aria-current="page"` |
| `.button.button--primary` | 每屏最多一个主操作（保存、开始、添加） |
| `.button--secondary`、`.button--ghost` | 其他操作；ghost 用于工具栏里的次要动作 |
| `.text-link`、`.text-button` | 行内动作，如“重新读取”“查看全部” |
| `.icon-button` | 只有图标的操作，必须有 `aria-label` |
| `.status-badge[data-status]` | 任务状态：running/queued/succeeded 为绿，partial/failed/interrupted 为浅栗，其余为灰 |
| `.inline-notice` | 需要用户注意的一条提示（浅绿），不要用来写说明 |
| `.muted`、`.sr-only` | 次要文字；仅供读屏的标签 |

输入框、下拉、多行文本和复选框已全局设置样式，模块不要重写边框颜色或圆角。图标用 `lucide-react`，16–18px，`aria-hidden="true"`。旧类 `.welcome-heading`、`.page-title`、`.page-description`、`.section-heading`、`.eyebrow` 以及别名 `--border`、`--green`、`--amber` 只为旧模块保留，新页面不用。

新页面骨架：

```tsx
<div className="xxx-page">
  <div className="page-head">
    <div><h1>申请日历<span className="sub">按日期查看申请节点和自己的安排。</span></h1></div>
    <div className="page-actions"><button className="button button--primary">添加标记</button></div>
  </div>
  <section className="page-section">
    <div className="page-section-head"><h2>本周</h2><Link className="text-link" to="?view=all">查看全部</Link></div>
    <ul className="row-list">…</ul>
  </section>
</div>
```

## 参考页面

- **首页**（`app/HomePage.tsx`，标准）：开放式页头（问候 + 灰色副标题中的下一个截止）、大搜索框和常用功能，右侧是不迷鹿插画；下方“申请进度”一个整宽区块，再往下两组等宽两栏（待办与提醒 / 打卡，最近调研 / 最近材料），每栏一个 `.page-section`。
- **面试**（`modules/interview/`）：设置表单在 `.page-narrow` 中单列，练习记录作为下方区块；打开一次练习后是独立视图，顶部 `← 全部练习`。
- **申请**（`modules/applications/`）：列表页是整宽行列表加页头主操作；打开项目进入独立详情页，顶部返回链接，长表单用 `.segmented` 分为“基本信息 / 材料清单 / 联系记录 / Offer”四段，一次保存全部。

## 不迷鹿

不迷鹿是品牌角色，原画在 `frontend/src/assets/bumilu.png`。只有三种用法：

- **品牌标志**：顶栏 `.brand-mark`，34px 圆形，从全身原画中裁出头部。
- **小助手**：`app/Bumilu.tsx`，60px 圆形头像按钮，默认在右下角，可拖动或用方向键移动。点击打开当前页帮助和“调研进度”，可以收起；面板中的“隐藏”或顶栏爪印按钮可以隐藏和唤回。不在右下角放固定操作条，避免被它挡住。
- **完整插画**：只出现在首页页头（`.home-hero-art`）和登录注册页（`.auth-mascot`）。

不画新的姿势或衍生图，不在其他页面放插画，不做大尺寸悬浮宠物或循环动画。

## 暗色模式

暂不支持，`:root` 声明 `color-scheme: light`。为了以后能加：模块 CSS 只用 `var(--…)` 令牌，不写十六进制或 rgb 颜色，不把颜色写进图片或 SVG，阴影也用令牌。

## Do's and Don'ts

### Do:
- Do 每页一个 `.page-head`，一句 `.sub`，主操作放右上。
- Do 用标题和细线分隔区块，用 `.row-list` 排列表。
- Do 列表与详情分为两个视图，长表单用 `.segmented` 分段。
- Do 只用 `styles.css` 中的令牌和共享类；内容居中，宽页 1280px，窄页 760px。
- Do 在 390px 下检查：单列、无横向滚动、字不小于 14px。

### Don't:
- Don't 使用旧颜色：`#2e634a`、`#234d39`、`#315b43`、`#edf1e6`、`#edf2e8`、`#eff3ec`、`#c9d5c8`、`#dce2d7`、`#fffefa`、`#f5f6f0` 等森林绿、鼠尾草、柔白和暖雾色。
- Don't 给区块套灰底或带边框的卡片，也不逐行加阴影。
- Don't 做左窄右宽布局：窄栏放长表单或列表，旁边放大面板。
- Don't 在界面上显示版本号、修订号、内部 ID、模型名或重试次数。
- Don't 写免责声明、存储说明、功能介绍段落或任何灰色说明小字。
- Don't 用绿色做主按钮，或把浅栗色用于与时间无关的强调。
- Don't 在页面里另做一行功能导航，或给模块容器设靠左的固定宽度。
- Don't 放大尺寸悬浮小鹿或在首页、登录页以外使用完整插画。
