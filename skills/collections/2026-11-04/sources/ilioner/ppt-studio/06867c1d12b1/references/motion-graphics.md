# 动态 SVG 图表规范（motion-graphics）

本文件是本 Skill 的**扩展资源**，不属于原文公开内容。用于阶段六「图形化内容优先自绘」和阶段九「视觉设计」中，把原理图、数据图、流程图、结构图做成**动态 SVG**，让讲述原理和数据的页面更生动。

适用对象：被阶段六判定表判定为「原理 / 数据 / 流程 / 结构」的四类图形化内容。这四类本就应自绘矢量图（首选路径，不是降级），本文件进一步要求「能动就动」。

**不适用**：真实照片、AI 生成的具象画面。照片类不做逐元素动画。

---

## 零、一句话原则

> **动画是锦上添花，静态首帧必须已经是一张完整、可读、可交付的图。**

任何一张动态 SVG，在动画完全不播放时（导入 PowerPoint、转成 PNG、打印、被截图、浏览器禁用动画）都必须**独立成立**：所有文字看得到、所有结构画得全、所有数据读得出。动画只负责"依次呈现 / 强调 / 引导视线"，不负责"让元素出现"。

---

## 一、黄金法则：静态首帧完备（硬约束，会被脚本拦）

这是整个动态方案的命门。**违反下列任意一条 = ERROR**，因为静态渲染时会直接空白或残缺：

| 禁止写法 | 后果 | 正确写法 |
|---|---|---|
| 元素 `opacity:0` 起步，靠动画淡入到 1 | 静态渲染永久不可见 | 首帧 `opacity:1`，动画只做"从 1 到 1 的强调"或用 `begin` 延迟但**不改初始可见性** |
| `visibility:hidden` / `display:none` 起步，靠动画显示 | 静态永久隐藏 | 首帧就 `visible` |
| `transform: scale(0)` / 宽高从 0 生长 | 静态是一个点 / 空条 | 首帧就是目标尺寸；生长动画用**覆盖遮罩**实现，不缩放本体 |
| `stroke-dashoffset` = 全长（线条完全隐藏）作为初始态 | 静态看不到连线 | 首帧 `stroke-dashoffset:0`（线已画全），描边动画只在支持时增强 |
| 数字从 0 计数到目标值，初始文本写 "0" | 静态显示 0，误导 | 静态文本直接写**目标值**，计数动画在 HTML/JS 环境另附 |

### 落地做法：两种安全的动态实现范式

**范式 A —— 首帧完备 + 纯强调动画（推荐，全格式安全）**
元素初始状态就是最终状态；动画只做不改变"可见性/完整性"的强调：轻微脉冲、呼吸式透明度（在 0.6–1 之间，不到 0）、颜色高亮、位置微移（≤10px）、循环流动的箭头/虚线。静态首帧 = 完整图。

**范式 B —— 首帧完备 + 揭示遮罩（用于"依次出现"效果）**
本体（文字、条形、连线）首帧就画全且可见；额外叠一层**与背景同色的遮罩**盖住它们，动画让遮罩移开/收缩来"揭示"。关键：遮罩若不播放（静态），它遮住内容会出问题——所以遮罩必须设 `opacity` 可被静态忽略，或采用「遮罩本身初始 `opacity:0`（不挡）、仅在 HTML 播放时才 `opacity:1` 后退场」的写法。**若无法保证静态下遮罩不挡内容，就退回范式 A。**

> 经验法则：拿不准就用范式 A。绝大多数"生动"效果（流动、脉冲、高亮、循环）范式 A 都能覆盖，且对 PPT 导入零风险。

---

## 二、动画模式库（8 类）

每类给出：适用内容、推荐范式、静态首帧长什么样、动效描述。

### 1. 流程流动（process-flow）
- 适用：步骤、阶段、工作流、数据管道。
- 范式：A。
- 静态首帧：完整的流程条 / 阶梯，所有节点、文字、连接箭头都在。
- 动效：一段高亮色块或箭头沿流程方向循环流动，暗示"推进"；节点依次轻脉冲。

### 2. 数据生长（data-grow）
- 适用：柱状图、条形图、面积图。
- 范式：B（揭示遮罩）或 A（首帧完整 + 顶端数值脉冲）。
- 静态首帧：**柱子已经是目标高度**，数值标签写目标值。
- 动效：HTML 环境可用"从下往上揭示"遮罩；PPT 导入环境保持静态完整。**绝不用 `scaleY(0→1)`。**

### 3. 结构拆解（structure-explode）
- 适用：设备组成、系统模块、分层架构。
- 范式：A。
- 静态首帧：各部件在**组合好的正确位置**，标注引线完整。
- 动效：部件沿法线方向小幅位移（±8px）循环，或选中部件轻微放大高亮，暗示"可拆解"。不要真的散开到看不出结构。

### 4. 受力/流向示意（force-flow）
- 适用：受力分析、气流、电流、信号、力矩。
- 范式：A。
- 静态首帧：所有受力箭头、标签、物体都画全，箭头是完整实心。
- 动效：沿箭头方向的流动虚线（`stroke-dasharray` + 循环平移 `dashoffset`，但**初始 offset=0**）、或粒子沿路径循环。

### 5. 时间轴推进（timeline）
- 适用：发展历程、里程碑、路线图。
- 范式：A。
- 静态首帧：完整时间轴，所有节点和年份/事件文字都在。
- 动效：一个进度光点沿主轴循环移动；或"当前"节点脉冲高亮。

### 6. 占比填充（ratio-fill）
- 适用：环形图、进度环、百分比、完成度。
- 范式：A。
- 静态首帧：环/条**已填充到目标百分比**，中心数值写目标值。
- 动效：填充部分做呼吸式高亮，或末端小圆点脉冲。**不要从 0% 开始扫。**

### 7. 路径追踪（path-trace）
- 适用：连接关系、数据流向、拓扑、地理路线（示意）。
- 范式：A。
- 静态首帧：所有连线**已完整画出**（`stroke-dashoffset:0`）。
- 动效：在完整连线之上，叠一段短高亮虚线循环流动，表示"流向"。

### 8. 层级展开（hierarchy-reveal）
- 适用：树图、组织结构、分类体系、思维导图。
- 范式：A。
- 静态首帧：所有层级节点和连线都在、都可读。
- 动效：从根到叶的高亮波纹循环，或各层节点轻微错峰脉冲。

---

## 三、两种实现方式

### SMIL（`<animate>` / `<animateTransform>` / `<animateMotion>`）

- 优点：**自包含在 SVG 内**，无需外部 JS；浏览器直接播放。
- 缺点：**导入 PowerPoint 不播放**（PPT 只取静态渲染）；部分旧环境支持差。
- 关键写法（范式 A，静态安全）：

```xml
<!-- 正确：首帧就可见，只做 0.6→1→0.6 的呼吸强调，永不到 0 -->
<circle cx="200" cy="160" r="14" fill="#38BDF8" opacity="1">
  <animate attributeName="opacity" values="1;0.6;1"
           dur="2.4s" repeatCount="indefinite"/>
</circle>

<!-- 正确：连线首帧已画全，流动高亮靠叠加的短虚线循环平移 -->
<path d="M120,300 L520,300" stroke="#CBD5E1" stroke-width="2" fill="none"/>
<path d="M120,300 L520,300" stroke="#38BDF8" stroke-width="2" fill="none"
      stroke-dasharray="40 360" stroke-dashoffset="0">
  <animate attributeName="stroke-dashoffset" from="0" to="-400"
           dur="2s" repeatCount="indefinite"/>
</path>
```

```xml
<!-- 禁止：初始 opacity=0，静态渲染永久空白 -->
<text opacity="0"><animate attributeName="opacity" from="0" to="1" .../></text>
```

### CSS（`<style>` 内 `@keyframes`）

- 优点：写法熟悉，可用 `prefers-reduced-motion` 降级。
- 缺点：同样**不被 PowerPoint 播放**；`@keyframes` 只在浏览器/HTML 环境生效。
- 静态安全同理：`animation` 只改不影响可见性的属性，或给起始关键帧就设为可见目标态。
- 必须附带无障碍降级：

```css
@keyframes pulse { 0%,100% { opacity: 1 } 50% { opacity: 0.65 } }
.node { opacity: 1; animation: pulse 2.4s ease-in-out infinite; }
@media (prefers-reduced-motion: reduce) {
  .node { animation: none; opacity: 1; }   /* 关闭动画后仍完整可见 */
}
```

> 选择建议：**SVG 页面（面向导入 PPT）优先 SMIL 且严格范式 A；HTML 演示页两者皆可**。无论哪种，静态首帧完备是不可协商的前提。

---

## 四、输出格式动画支持矩阵

| 目标格式 | 动画是否播放 | 处理策略 |
|---|---|---|
| **SVG 在浏览器打开** | ✅ SMIL / CSS 均播放 | 正常使用动态效果 |
| **SVG 导入 PowerPoint** | ❌ 不播放，只渲染静态首帧 | **必须**保证首帧完备；动画视为不存在 |
| **SVG 转 PNG / 截图 / 打印** | ❌ 只有首帧 | 同上 |
| **HTML 自包含演示页** | ✅ 播放 | 动态效果的主战场；配 `prefers-reduced-motion` 降级 |
| **PPTX（路线 A 原生）** | ⚠️ SVG 动画不带入 | 用 PowerPoint 原生"进入/强调动画"重建，或交付静态图 + 备注说明 |
| **PPTX（路线 B 插入 SVG/图片）** | ❌ 变静态图 | 只保留首帧 |

**结论**：动态效果的收益主要在 **HTML 演示** 和 **浏览器直接看 SVG** 两个场景。凡是会落到 PowerPoint / 图片 / 打印的产物，动画都等于不存在——所以静态首帧完备既是"降级安全网"，也是"大多数交付场景下用户真正看到的东西"。**不要为了动画牺牲首帧质量。**

---

## 五、性能与时长约定

- **单页动画元素数**：≤ 12 个独立 `animate`/`@keyframes` 目标。过多会卡顿且分散注意力。
- **循环时长**：呼吸/脉冲 2–3s，流动 1.5–2.5s；过快显廉价，过慢没存在感。
- **缓动**：优先 `ease-in-out` / `calcMode="spline"`；线性只用于匀速流动。
- **同页节奏**：错峰启动（`begin="0.2s" / "0.4s"`）比全部同时动更自然，但错峰**不得**用"延迟出现"实现（见黄金法则）。
- **不干扰阅读**：文字本体不做持续位移或闪烁；动效集中在图形、箭头、高亮、数据元素上。
- **无障碍**：CSS 实现必须响应 `prefers-reduced-motion: reduce`，关闭后保持完整可见。
- **体积**：SMIL/CSS 动画几乎不增加体积，放心用；真正占体积的是内嵌位图，与本文件无关。

---

## 六、自检要点（对接 validate_svg.py）

生成动态 SVG 后，`scripts/validate_svg.py` 会额外检查动画的静态安全性：

- **ERROR**：存在元素以 `opacity:0`、`visibility:hidden`、`display:none`、`transform:scale(0)` 或等效方式作为初始态，且依赖动画才可见 → 静态渲染会空白。
- **ERROR**：`stroke-dashoffset` 初始值等于路径可见长度（线条初始完全隐藏）且靠动画才画出。
- **WARN**：单页动画目标数 > 12，或存在时长 < 0.8s 的高频闪烁。
- **WARN**：CSS 动画缺少 `prefers-reduced-motion` 降级。

处理要求：ERROR 必须改成"首帧完备 + 范式 A/B 安全动画"后重跑至退出码 0。人工另需在浏览器看一遍动效是否服务于理解、在"禁用动画"或导入 PPT 后确认首帧完整。

---

## 七、最小可用模板（范式 A，静态安全）

一张"三阶段流程 + 流动高亮"的骨架，可直接改内容：

```xml
<svg viewBox="0 0 1280 720" xmlns="http://www.w3.org/2000/svg">
  <rect width="1280" height="720" fill="#F6F7F9"/>
  <text x="80" y="120" font-size="40" fill="#0B1F3A">三阶段作业流程</text>

  <!-- 底层：完整连线（首帧已画全，静态可见） -->
  <line x1="220" y1="380" x2="1060" y2="380" stroke="#CBD5E1" stroke-width="3"/>
  <!-- 强调层：短高亮沿线循环流动（初始 offset=0，不隐藏底层） -->
  <line x1="220" y1="380" x2="1060" y2="380" stroke="#38BDF8" stroke-width="3"
        stroke-dasharray="60 780" stroke-dashoffset="0">
    <animate attributeName="stroke-dashoffset" from="0" to="-840"
             dur="2.2s" repeatCount="indefinite"/>
  </line>

  <!-- 三个节点：首帧完整可读，仅做呼吸强调 -->
  <g font-size="26" fill="#0B1F3A" text-anchor="middle">
    <circle cx="220" cy="380" r="22" fill="#38BDF8" opacity="1">
      <animate attributeName="opacity" values="1;0.65;1" dur="2.4s" begin="0s"
               repeatCount="indefinite"/>
    </circle>
    <circle cx="640" cy="380" r="22" fill="#38BDF8" opacity="1">
      <animate attributeName="opacity" values="1;0.65;1" dur="2.4s" begin="0.4s"
               repeatCount="indefinite"/>
    </circle>
    <circle cx="1060" cy="380" r="22" fill="#38BDF8" opacity="1">
      <animate attributeName="opacity" values="1;0.65;1" dur="2.4s" begin="0.8s"
               repeatCount="indefinite"/>
    </circle>
    <text x="220" y="450">规划航线</text>
    <text x="640" y="450">自主飞行</text>
    <text x="1060" y="450">数据回传</text>
  </g>
</svg>
```

把动画全部删掉后，这张图仍是一条完整的三阶段流程图——这就是"静态首帧完备"的验收标准。
