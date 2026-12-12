---
name: 研路 AI
description: 松绿校园。公共首页演示保研准备流程，登录后的工作台用于搜索、处理事项和打卡。
colors:
  bg: "#f6f8f3"
  surface: "#ffffff"
  surface-sunken: "#f6f8f3"
  ink: "#152e26"
  ink-2: "#152e26"
  muted: "#51675d"
  subtle: "#607368"
  line: "#dce3d9"
  line-strong: "#cfd9cf"
  accent: "#174c3b"
  accent-hover: "#103e30"
  accent-soft: "#eef4ec"
  focus: "#22644c"
  campus-sun: "#e4eeb1"
  brand-50: "#eef4ec"
  brand-100: "#dfeadb"
  brand-200: "#adc8b5"
  brand-500: "#22644c"
  brand-600: "#174c3b"
  brand-700: "#103e30"
  brand-800: "#0b3025"
  fawn-50: "#f7f2ed"
  fawn-100: "#eee2d8"
  fawn-600: "#94623e"
  fawn-700: "#795035"
  danger-50: "#fcf1ef"
  danger-600: "#ac352b"
typography:
  display:
    fontFamily: "var(--font-editorial)"
    fontSize: "62px"
    fontWeight: 600
    lineHeight: 1.16
  headline:
    fontFamily: "var(--font-editorial)"
    fontSize: "36px"
    fontWeight: 700
    lineHeight: 1.3
  title:
    fontFamily: "var(--font)"
    fontSize: "22px"
    fontWeight: 600
  body:
    fontFamily: "var(--font)"
    fontSize: "16px"
    fontWeight: 400
    lineHeight: 1.7
  label:
    fontFamily: "var(--font)"
    fontSize: "14px"
    fontWeight: 500
rounded:
  sm: "4px"
  md: "6px"
  lg: "8px"
  xl: "12px"
spacing:
  content: "1280px"
  public-content: "1200px"
  workspace-content: "1200px"
  narrow: "760px"
  gutter: "32px"
  gutter-phone: "16px"
  header: "60px"
  touch-target: "44px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.surface}"
    rounded: "{rounded.md}"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
  text-link:
    textColor: "{colors.accent}"
  field:
    backgroundColor: "{colors.surface}"
    textColor: "{colors.ink}"
    rounded: "{rounded.md}"
  status-attention:
    backgroundColor: "{colors.fawn-100}"
    textColor: "{colors.fawn-700}"
  error:
    backgroundColor: "{colors.danger-50}"
    textColor: "{colors.danger-600}"
---

# 研路 AI · 松绿校园

公共首页帮助第一次来访的学生判断哪个功能有用。工作台帮助已经开始准备的学生处理手头事项。两个入口沿用同一个松绿字标、像素鹿、宋体标题和中文界面控件，密度随任务变化。共享颜色、字体、间距以及控件状态以 [styles.css](frontend/src/app/styles.css) 与 [foundation.css](frontend/src/shared/foundation.css) 为准。

## 两个入口

| 入口 | 首屏与内容 | 导航 |
| --- | --- | --- |
| 公共首页 `/` | 标题「保研有问题，来问问研路 AI」配松绿底和流动校名。用同一段示例科研经历展示画像、简历、面试追问与申请材料之间的关系，再呈现五个模块的短演示。 | 首屏主操作「进入工作台」，次操作「看功能演示」。五个模块的锚点能直接跳到演示，每个模块另有真实业务入口。访客和已登录用户看同一页。 |
| 工作台 `/workspace` | 「今天，把眼前的一件事做好。」之后紧接搜索，支持「经验与信息」和「院校公告」。消息中心与每日打卡并排，下面是常用功能。在窄屏上依次显示。 | 品牌链接回公共首页。工作台和五个业务区可从主导航进入，小屏使用菜单。直接登录后进工作台；从受保护页面登录后返回原目标。 |

公共首页只展示已标明的示例。每个模块有一句负责人确认的价值文案，直接在场景数据中维护。动画呈现同一个对象的前后变化，例如把已经确认的科研经历放进简历，或把夏令营申请关联的材料带到日历节点。[首页与演示](frontend/src/app/landing/PublicHome.tsx) · [正式文案与步骤](frontend/src/app/landing/scenes.ts)

工作台消息中心合并申请截止、面试或联系提醒、项目和独立待办、各项目材料清单。同一条截止消息只出现一次；已处理的可恢复。每条消息显示事项、来源、已有日期和操作，链接回对应的真实记录。资讯订阅位于「消息速递」。今日签从每日打卡揭晓，展示真实的当日签面、宜忌和连续、累计天数。[工作台](frontend/src/app/HomePage.tsx) · [消息中心](frontend/src/app/workspace/WorkspaceInbox.tsx)

## 配色与排版

- 页面使用纸白的浅底 `--bg`，表单、编辑面和弹层使用白色 `--surface`。正文用 `--ink`，来源、日期、副标题用 `--muted`。
- 松绿 `--accent` 用于主要按钮、链接、当前导航和区块顶部横线。浅绿用于选中行，浅栗色用于截止和需要关注的状态。错误信息使用 `--danger-600`，同时给出能读懂的反馈。首页主按钮和签印可以使用浅黄绿 `--campus-sun`。
- 首屏、工作台鼓励语和业务页标题用 `--font-editorial`。输入框、按钮、长正文、表格和日期用 `--font`。接口返回的长院系名、论文标题和文件名允许换行；日期使用等宽数字。
- 工作台标题在桌面为 44px，在手机降至 32px 或 28px。通用业务页标题在桌面为 36px，小屏为 28px。正文和表单 16px，次级操作和日期多用 14px。12px 用于短来源和计数，长正文和重要操作保留常规字号。
- 页面基于任务选择分栏比例。工作台让消息区占较大宽度；导师比较保留对齐的字段，材料编辑器优先保证正文阅读宽度。用分隔线建立连续的阅读顺序，使用卡片承载独立材料、结果或工具。

## 业务页面

| 区域 | 用户在页面上需要分辨什么 |
| --- | --- |
| 我的资料 | 问卷中的经历、确认后的画像、正在编辑的材料、保存状态、预览和导出。长文档以正文和编辑工具为中心。 |
| 导师推荐 | 姓名、学校、院系、研究方向和依据。进入匹配比较、意向导师及联系准备时保留所选上下文。 |
| 信息搜集 | 问题、检索来源和每条结果的出处。原文、收藏、关注来源的后续消息各有对应操作。 |
| 面试准备 | 练习设置、当前题、学生回答、追问和复盘。文字和视频沿用各自的输入与反馈方式。 |
| 申请进度 | 在目标列表找到项目，打开详情编辑日期、材料清单与待办。日历按天组织，工作台消息可回到来源。 |

使用 [PageHead](frontend/src/shared/PageHead.tsx) 组织业务页标题与本页操作。长表单保留字段标签、校验、保存和失败反馈。列表页区分读取中、无记录、筛选无结果和读取失败。独立来源部分读取失败时保留已经可用的信息，并给出对应的重试操作。路由、页面标题和已选操作一起更新，保留已有深链接。

## 动效、品牌与验收

首页模块进入视口轻演示一次。提供可见的暂停、继续、重播和选步控制，离开视口或切换标签页时停止推进。启用系统「减少动态效果」时使用静态校名背景，保留关键步骤与结果。公共示意动画不会发起业务操作。[演示控制](frontend/src/app/landing/FeatureScene.tsx)

沿用像素鹿标、字标和 favicon。工作台保留不迷鹿的拖动、方向键移动、帮助、隐藏和唤回，保存已有位置与可见性偏好。品牌和业务入口不依赖动画，也可通过键盘操作。[品牌](frontend/src/shared/BrandIdentity.tsx) · [不迷鹿](frontend/src/app/Bumilu.tsx)

在桌面和 390px 手机宽度核对主导航、模块演示、消息动作、打卡和业务主流程。键盘焦点应可见，纯图标按钮有可朗读的名称，同名待办可读出来源。触屏按键留足点按空间。宽表格在局部容器内滚动；页面主体、长标题和操作按钮保持可见。对有身份数据的页面，切换账号后再核对一次数据与草稿归属。
