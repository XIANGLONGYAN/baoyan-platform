---
name: 研路 AI
description: 温暖陪伴、按功能操作的保研准备工作台
colors:
  accent: "#2e634a"
  accent-hover: "#234d39"
  hero-forest: "#315b43"
  sage-sidebar: "#edf1e6"
  sage-hover: "#e3e9da"
  bg: "#f5f6f0"
  surface: "#fffefa"
  ink: "#263b30"
  muted: "#627064"
  border: "#dce2d7"
  light-action: "#f5ecd4"
  light-action-hover: "#fff4dc"
  focus: "#75a487"
  status-running: "#e6eddd"
  status-success: "#edf4e6"
  status-warning: "#faf1e3"
  amber: "#8b5c23"
typography:
  headline:
    fontFamily: '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif'
    fontSize: "clamp(25px, 2.1vw, 32px)"
    fontWeight: 600
    lineHeight: 1.45
    letterSpacing: "-0.035em"
  display:
    fontFamily: '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif'
    fontSize: "clamp(25px, 2.4vw, 34px)"
    fontWeight: 550
    lineHeight: 1.5
    letterSpacing: "-0.025em"
  title:
    fontFamily: '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif'
    fontSize: "16px"
    fontWeight: 600
  body:
    fontFamily: '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif'
    fontSize: "15px"
    lineHeight: 1.8
  label:
    fontFamily: '"PingFang SC", "Microsoft YaHei", "Noto Sans CJK SC", sans-serif'
    fontSize: "15px"
    fontWeight: 500
    lineHeight: 1.4
rounded:
  field: "6px"
  control: "8px"
  editor: "10px"
  shortcuts: "14px"
  feature: "16px"
spacing:
  xs: "8px"
  sm: "12px"
  md: "16px"
  panel: "20px"
  section: "24px"
  wide: "34px"
components:
  button-primary:
    backgroundColor: "{colors.accent}"
    textColor: "#fff"
    typography: "{typography.label}"
    rounded: "{rounded.control}"
    padding: "10px 16px"
  button-primary-hover:
    backgroundColor: "{colors.accent-hover}"
  button-secondary:
    backgroundColor: "{colors.surface}"
    textColor: "#45604a"
    rounded: "{rounded.control}"
    padding: "10px 16px"
  button-light:
    backgroundColor: "{colors.light-action}"
    textColor: "#2c5039"
    rounded: "{rounded.control}"
    padding: "10px 16px"
  navigation-active:
    backgroundColor: "{colors.accent}"
    textColor: "{colors.surface}"
    rounded: "{rounded.control}"
    padding: "9px 14px"
  material-field:
    backgroundColor: "#fff"
    textColor: "{colors.ink}"
    rounded: "{rounded.field}"
    padding: "10px 12px"
  task-running:
    backgroundColor: "{colors.status-running}"
    textColor: "#3b6443"
    padding: "4px 8px"
  material-editor:
    backgroundColor: "{colors.surface}"
    rounded: "{rounded.editor}"
    padding: "22px"
  bumilu-panel:
    backgroundColor: "{colors.surface}"
    textColor: "#304834"
    rounded: "{rounded.feature}"
    padding: "20px"
---

# Design System: 研路 AI

## Overview

**Creative North Star: "森林里的准备书桌"**

以“森林里的准备书桌”概括已经实现的视觉方向：温暖浅色工作面、森林绿操作、浅鼠尾草侧栏与栗色小鹿，共同形成安静、有陪伴感的申请工作台。它服务长时间阅读和具体操作，主要功能由分组导航进入。

中文系统无衬线和清楚的字重承载信息；白面、细分隔与适度留白维持密度。二维角色“不迷鹿”提供可关闭的陪伴与页面帮助，任务与保存反馈跟随真实状态，不用装饰性进度替代工作结果。

**Key Characteristics:**
- 森林绿操作与柔白工作面
- 中文系统无衬线，紧凑且可读
- 按功能点击导航
- 可拖动、可收起和可隐藏的不迷鹿
- 真实状态反馈，尊重减少动态效果偏好

## Colors

颜色以森林绿和浅鼠尾草建立方向，以柔白与暖灰绿支持持续阅读；浅奶油仅用于深绿材料入口中的反色操作。

### Primary
- **森林绿 / accent**：主按钮、选中导航和重要文字操作；hover 使用更深的同色。
- **材料森林 / hero-forest**：首页材料主入口，搭配暖白文字。
- **浅鼠尾草 / sage-sidebar、sage-hover**：导航背景及轻量悬停反馈。

### Neutral
- **暖雾底 / bg** 与 **柔白纸 / surface**：页面背景与内容面。
- **深叶墨 / ink**、**灰叶字 / muted**、**叶脉线 / border**：正文、辅助信息与分隔。
- **浅奶油 / light-action**：深绿入口内的浅色按钮，不替代全局主按钮。

任务状态以浅绿区分排队、运行与完成；部分完成、失败和中断沿用浅暖色，并始终显示中文状态文字。聚焦绿色用于键盘轮廓，不能只靠色差表达可操作性。

**The Clear Route Rule.** 主要操作通过清晰的功能导航进入；宠物提供帮助与状态，不承担唯一入口。

## Typography

**Display Font / Body Font:** PingFang SC → Microsoft YaHei → Noto Sans CJK SC → sans-serif。中文系统字体延续操作型工作台，不加载额外展示字体。

- **Headline**：页面标题（25–32px），首页28px，中等偏重。
- **Display**：首页材料入口28px，手机端25px。
- **Title**：首页区块19px，快捷操作18px，功能分组16px。
- **Body**：主要说明和任务文案15–16px，常用行高1.7–1.9；业务模块必要信息最低14px。
- **Label**：按钮和主导航15px，日期、版本、辅助信息14px。禁止用10–12px的小字承载信息。

文案只保留名称、操作说明、必要条件与真实状态。首页、登录页、宠物和模块页头不使用励志句、宣传口号或重复的功能描述。

## Layout

桌面采用固定左栏（232px）与可滚动主区；主区最大宽度（1450px），常规内边距（42px 44px 38px），顶栏高度（68px）。内容区使用明确的段落和列表分隔，不要求每个分区套卡片。

首页材料入口与快捷操作并列，最近材料和提醒并列；（900px）以下改成单列。（780px）以下隐藏固定侧栏、主区取消左偏移，顶栏菜单打开导航抽屉；（520px）以下工具分组单列，正文左右留白（18px）。实际业务模块可保留各自已实现的表单断点，不能仅按首页推断所有页面。

常用间距来自前置 tokens；容器内边距视密度使用（20–34px）。内容允许长标题换行、列表压缩及内部滚动，宠物与面板须限制在可视区域内。

## Elevation & Depth

工作内容主要靠浅色面、细边框和分隔表达层次。阴影用于有悬浮语义的帮助面板、提示及登录面；不迷鹿图片使用轻微投影。精确阴影、焦点与动态值记录在 sidecar。

**The Quiet Depth Rule.** 工作内容默认以色面和分隔线组织，浮动帮助与登录面板才使用明显阴影。

## Shapes

输入框为小圆角（6px），按钮与导航为温和圆角（8px），材料编辑容器（10px），快捷操作面（14px），材料入口及宠物面板（16px）。状态标签沿用小圆角（5px）。边框轻而明确；小鹿保留二维透明背景原画轮廓，不扩展为复杂绘制或动画帧系统。

## Components

### Buttons
主按钮采用森林绿填充和白字，最小高度（42px），前置 tokens 定义常用内边距。hover 加深；disabled 为不可用光标与（0.55）透明度。次按钮使用柔白底与浅绿色边；深绿材料入口使用奶油浅色按钮。全局键盘焦点为外扩（3px）的（3px）绿色描边。

### Inputs / Fields
材料输入框白底、细灰绿边、小圆角；内边距见 tokens，行高（1.7），长文本可纵向扩展。材料表单焦点使用其现有浅绿色轮廓。账号表单保留既有（14px）、最小高度（44px）的输入规格，不将旧模块差异误写成统一改造。

### Cards / Containers
材料编辑容器以柔白背景、细边框和圆角组织操作；首页深绿入口是高强调特例。快捷入口与列表用分隔线组织，不逐行添加卡片阴影。

### Chips
调研状态标签（11px、4px 8px）同时包含状态文字和浅色面；状态由真实任务数据决定，不制作假进度。

### Navigation
工作台首页独立保留；业务入口统一为我的资料、导师推荐、信息搜集、面试准备、申请与进度五组，共12个页面。桌面、手机与首页功能入口复用同一配置，快捷入口按路由取图标，手机顶部保留当前页面标题。以图标、中文名称和活动分组组成主要导航，默认灰绿字，hover 浅鼠尾草底，active 森林绿底与柔白字。最小高度（39px），实际文字（14px）；手机使用同一导航内容的抽屉。路由变化将焦点送到主内容，保留跳到主要内容入口。

### 不迷鹿
二维小鹿来自 `frontend/src/assets/bumilu.png`，复用于品牌、材料入口与悬浮宠物。宠物外框（94 × 122px），图片（86 × 100px），默认右下角；可拖动，也可用方向键每次移动（16px），位置与隐藏偏好保存到本地。

点击打开当前页帮助与“调研进度”面板，可收起、隐藏、点击外部关闭或按 Escape 返回；顶部可唤回。帮助面板宽度上限（310px），根据屏幕与宠物位置选择上下方并允许内部滚动。任务状态来自现有 API，材料保存消息由真实保存事件触发；提示约（8s）后消失，也可手动关闭。

呼吸动画为（5s ease-in-out），仅轻微上下（3px）与摆动（±1deg）；hover 暂停。`prefers-reduced-motion` 停止小鹿动画并缩短全局过渡，打印隐藏宠物和外壳导航。Sidecar 展示真实帮助面板的静态结构，不重画小鹿原画，不声称预览片段具备应用运行时。

## Do's and Don'ts

### Do:
- Do 沿用现有森林绿主操作、柔白内容面和鼠尾草导航底色。
- Do 保持中文系统无衬线、正文可读和键盘焦点可见。
- Do 在手机上将内容改为单列，并保留可打开的功能导航。
- Do 让不迷鹿的帮助、任务与保存提示对应真实页面和事件，保留关闭入口。

### Don't:
- Don't 用大幅营销标题挤压操作型工作台的任务内容。
- Don't 将所有区块改成带重阴影的浮卡。
- Don't 将小鹿改成无法关闭的遮挡层，或用复杂动画替代现有轻微呼吸摆动。
- Don't 将文档中的组件静态示例视作已经接入的业务交互。

## 2026-11-16工作台调整

首页使用浅鼠尾草进度区、森林绿搜索区与柔白事项区。六阶段采用同一套 Lucide 树与幼芽图标，以尺寸和状态文字区分当前、已到达及后续节点。主区采用左宽右窄布局，最近调研紧接搜索，手机转为单列。侧栏五组八个入口，旧功能归入模块内导航。事项勾选后划线并显示已完成，支持恢复。实际交付与预览见 docs/frontend-review/home-refresh/README.md。
