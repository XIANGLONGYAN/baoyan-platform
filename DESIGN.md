---
name: 研路 AI
description: 纸页研习。校园手册介绍保研准备流程，工作台提供检索、消息处理和每日签。
colors:
  bg: "#faf9f4"
  surface: "#fffef9"
  surface-sunken: "#f3f1e8"
  ink: "#262922"
  ink-2: "#262922"
  muted: "#606159"
  subtle: "#68695e"
  line: "#d9d7c9"
  line-strong: "#bab8a7"
  accent: "#214d3e"
  accent-hover: "#193f32"
  accent-soft: "#edf1e8"
  focus: "#35694e"
  paper-stamp: "#a44331"
  campus-sun: "#f0e8d5"
  brand-50: "#edf1e8"
  brand-100: "#dde5d9"
  brand-200: "#acbfae"
  brand-500: "#35694e"
  brand-600: "#214d3e"
  brand-700: "#193f32"
  brand-800: "#173328"
  fawn-50: "#f9f1e8"
  fawn-100: "#f4e6d8"
  fawn-600: "#925533"
  fawn-700: "#7b432a"
  danger-50: "#faeee8"
  danger-600: "#ac302d"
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
  sm: "2px"
  md: "3px"
  lg: "4px"
  xl: "6px"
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

# 研路 AI · 纸页研习

公共首页以申请书桌插画、松绿标题和砖红重点字介绍五个模块。进入工作台后，学生可以检索、处理消息或打卡。业务页以纸色底、墨色标题和细线组织信息，长正文、日期、表单使用易于扫读的无衬线字。共享颜色、字体、间距以及控件状态以 [styles.css](frontend/src/app/styles.css) 与 [foundation.css](frontend/src/shared/foundation.css) 为准。

## 两个入口

| 入口 | 首屏与内容 | 导航 |
| --- | --- | --- |
| 公共首页 `/` | 「研路AI，你的全程保研搭子」配书桌上的工作台实拍。用青岚大学交通学院夏令营的虚构申请串起简历、导师、信息、面试和申请清单。 | 顶部六个入口直达业务，封面下方五章与工作台模块同名同序。每章入口保持一行，进入视口后循环演示，暂停和手动操作优先。访客和已登录用户看同一页。 |
| 工作台 `/workspace` | 「今天，把眼前的一件事做好。」之后紧接搜索，支持「经验与信息」和「院校公告」。消息中心与每日打卡并排，下面是常用功能。在窄屏上依次显示。 | 品牌链接回公共首页。工作台和五个业务区可从主导航进入，小屏使用菜单。直接登录后进工作台；从受保护页面登录后返回原目标。 |

公共首页只展示已标明的示例。每个模块有一句负责人确认的价值文案，直接在场景数据中维护。动画呈现同一个对象的前后变化，例如把已经确认的科研经历放进简历，或把夏令营申请关联的材料带到日历节点。[首页与演示](frontend/src/app/landing/PublicHome.tsx) · [正式文案与步骤](frontend/src/app/landing/scenes.ts)

工作台消息中心合并申请截止、面试或联系提醒、项目和独立待办、各项目材料清单。同一条截止消息只出现一次；已处理的可恢复。每条消息显示事项、来源、已有日期和操作，链接回对应的真实记录。资讯订阅位于「消息速递」。今日签从每日打卡揭晓，展示真实的当日签面、宜忌和连续、累计天数。[工作台](frontend/src/app/HomePage.tsx) · [消息中心](frontend/src/app/workspace/WorkspaceInbox.tsx)

## 配色与排版

- 页面使用纸白的浅底 `--bg`，表单、编辑面和弹层使用白色 `--surface`。正文用 `--ink`，来源、日期、副标题用 `--muted`。
- 松绿 `--accent` 用于主要按钮、链接和选中状态。砖红 `--paper-stamp` 用于签章、来源提示和日历中的当天标记。截止状态搭配日期文字，错误信息使用 `--danger-600` 和具体反馈。
- 首屏、工作台鼓励语和业务页标题用 `--font-editorial`。输入框、按钮、长正文、表格和日期用 `--font`。接口返回的长院系名、论文标题和文件名允许换行；日期使用等宽数字。
- 工作台标题在桌面为 44px，在手机降至 32px 或 28px。通用业务页标题在桌面为 36px，小屏为 28px。正文和表单 16px，次级操作和日期多用 14px。12px 用于短来源和计数，长正文和重要操作保留常规字号。
- 页面基于任务选择分栏比例。导师名录对齐姓名、单位和方向；材料使用左侧目录与按文件夹排列的清单，文稿保留较宽行距。消息速递按标题、来源与日期排列。细线分隔条目，单独的编辑面用较亮的纸色区分。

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

申请书桌为单张封面。平板画面使用真实工作台组件与虚构数据生成静态截图，宽版保留搜索和常用功能，窄版突出消息中心。五个模块逐章占满视口。进入屏幕中央的章节每 4.2 秒前进一步，循环播放。离开视口或切到后台时停止计时。可暂停或选步，编辑示例简历时暂停。偏好减少动态效果时手动选步。手机上文案和演示上下排布，短屏允许自然延展。演示使用本地虚构案例。[演示控制](frontend/src/app/landing/FeatureScene.tsx)

鹿径组合标用于页头，独立鹿角图形用于 favicon。青岚在工作台保留拖动、方向键移动、帮助、隐藏和唤回，保存已有位置与可见性偏好。品牌和业务入口也可通过键盘操作。[品牌](frontend/src/shared/BrandIdentity.tsx) · [不迷鹿](frontend/src/app/Bumilu.tsx)

在桌面和 390px 手机宽度核对主导航、模块演示、消息动作、打卡和业务主流程。键盘焦点应可见，纯图标按钮有可朗读的名称，同名待办可读出来源。触屏按键留足点按空间。宽表格在局部容器内滚动；页面主体、长标题和操作按钮保持可见。对有身份数据的页面，切换账号后再核对一次数据与草稿归属。
