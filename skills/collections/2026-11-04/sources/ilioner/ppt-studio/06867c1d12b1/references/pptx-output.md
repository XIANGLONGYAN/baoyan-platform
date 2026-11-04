# PPTX 输出路线

本文件是本 Skill 的**扩展资源**，不属于原文公开内容。用于阶段十选择了 PPTX 交付时。

原文的方案是「整页 SVG」，它解决的是"能拖进 PowerPoint 且矢量可编辑"。但如果用户要的是**标准 .pptx 文件**（要母版、要在 PowerPoint 里逐个改文字、要演讲者备注、要企业交付），SVG 不够，必须走本文件的路线。

## 一、先判断走哪条路线

问用户一个问题就能定：**"这份 PPT 交出去以后，别人需要在 PowerPoint 里改文字吗？"**

| 路线 | 可编辑性 | 视觉还原度 | 实现成本 | 适用 |
|---|---|---|---|---|
| **A. python-pptx 原生生成** | 高，每个文本框、色块、图片都是原生对象 | 中高，Bento Grid 用矩形+文本框可以完整还原 | 中 | 客户/同事要接手改内容，且未经过 HTML 预览环节 |
| **B. SVG 转图元素后置入** | 低，整页是一个图形对象 | 最高，与 SVG 稿完全一致 | 低 | 只演示不改，或作为设计稿归档 |
| **C. 复用 `pptx` Skill 的模板工作流** | 高 | 取决于模板 | 低到中 | 用户提供了企业模板/母版 .pptx |
| **D. 基于已确认 HTML 导出** | 高，等同路线 A | 中高，但以用户已看过的 HTML 为准 | 低（复用 A 的脚本） | **默认首选**。两段式交付：HTML 预览确认后再转 PPTX |

判断规则：

- **走完了 HTML 预览确认环节 → D**（这是本 Skill 的默认交付路径，见 SKILL.md 阶段十）。
- 用户提供了企业模板或母版 → **C**，调用本机 `pptx` Skill，把内容灌进模板版式。
- 用户跳过 HTML、直接要标准 PPTX 且要能改内容，无模板 → **A**。
- 用户只是想把已完成的 SVG 稿装进一个 .pptx 里播放 → **B**。
- 用户说"要 PPT"但没说要改 → 按门禁 3 追问一次，不要默认。

**禁止**：把 HTML 或 SVG 文件改扩展名当 .pptx 交付；用截图铺满页面充当 PPTX。

## 二、坐标换算（路线 A 必读）

本 Skill 全流程以 1280×720 px 画布做策划。PPTX 用 EMU（English Metric Unit）。16:9 标准页 13.333in × 7.5in 恰好等于 1280×720 px @96dpi，所以换算是**精确整数**，不存在累积误差：

```text
1 px = 9525 EMU          （12192000 EMU ÷ 1280 px）
1 px = 0.75 pt           （字号换算，96dpi → 72pt/in）
```

因此：

```python
from pptx.util import Emu, Pt

PX = 9525                      # 1 px 的 EMU 值
def px(v):  return Emu(int(round(v * PX)))   # 位置与尺寸
def fpt(v): return Pt(v * 0.75)              # 字号：px → pt
```

字号对照（沿用视觉规范里的 px 值，直接乘 0.75）：

| 用途 | px | pt |
|---|---|---|
| 主标题 | 40 | 30 |
| 页面标题 | 36 | 27 |
| 副标题 | 24 | 18 |
| 卡片标题 | 20 | 15 |
| 正文 | 16 | 12 |
| 注释/来源 | 12 | 9 |

页面尺寸必须显式设置，python-pptx 默认是 4:3：

```python
prs.slide_width  = px(1280)
prs.slide_height = px(720)
```

## 三、卡片无粗边框在 PPTX 中的实现

SKILL.md 的卡片描边规范在 PPTX 里同样适用，但 python-pptx 的默认行为会**自动给形状加上主题描边和阴影**，必须显式关掉，否则每张卡片都会带一圈线，正好违反规范。

```python
from pptx.enum.shapes import MSO_SHAPE
from pptx.dml.color import RGBColor

card = slide.shapes.add_shape(MSO_SHAPE.ROUNDED_RECTANGLE, px(60), px(140), px(560), px(400))
card.fill.solid()
card.fill.fore_color.rgb = RGBColor(0xF6, 0xF7, 0xF9)   # 背景色差建立边界
card.line.fill.background()                              # 关键：无描边
card.shadow.inherit = False                              # 关键：不继承主题阴影
card.text_frame.word_wrap = True
```

圆角半径：`ROUNDED_RECTANGLE` 的圆角由 `adjustments[0]` 控制，取值是圆角半径占**短边**的比例。要落在规范的 8–16px：

```python
card.adjustments[0] = 12 / min(card_w_px, card_h_px)     # 12px 圆角
```

允许的极细线（仅必要时）：

```python
card.line.color.rgb = RGBColor(0xE5, 0xE7, 0xEB)
card.line.width = Pt(0.75)        # ≈1px，不得 ≥ Pt(1.5)
```

单边强调线不要用描边实现，用一个 3–4px 宽的窄矩形贴在卡片左侧或顶部。

**python-pptx 的阴影 API 不完整**，无法精细设置模糊半径与透明度。柔和阴影只能二选一：接受"关掉阴影、纯靠背景色差"（推荐，且天然符合规范），或走路线 C 用带阴影的模板母版。不要为了做阴影而改用粗描边替代。

## 四、图片在 PPTX 中做 aspect-fill

SVG 里用 `preserveAspectRatio="xMidYMid slice"`，PPTX 里对应的是**先按目标框放置、再裁切**。python-pptx 的 `crop_*` 是比例值（0–1），表示从该边裁掉的比例：

```python
pic = slide.shapes.add_picture(img_path, px(x), px(y), px(w), px(h))

box_ar = w / h
img_ar = pic.image.size[0] / pic.image.size[1]
if img_ar > box_ar:                      # 图更宽 → 裁左右
    cut = (1 - box_ar / img_ar) / 2
    pic.crop_left = pic.crop_right = cut
else:                                    # 图更高 → 裁上下
    cut = (1 - img_ar / box_ar) / 2
    pic.crop_top = pic.crop_bottom = cut
```

注意：**先设 `width`/`height` 再设 crop**，顺序反了 PowerPoint 会二次拉伸。

图片圆角：`add_picture` 出来的是 `Picture`，没有圆角属性。三种做法，按优先级：

1. 直角图，靠版式和留白就够（最稳，推荐）。
2. 用 Pillow 预先把图裁成带圆角的 PNG（带 alpha），再置入。
3. 在图上盖一个与页面底色同色的"四角遮片"——不推荐，页面换底色就会露馅。

图片占页比例、最短边、大图版式的硬指标与 SVG 完全一致，见 `image-sourcing.md` 第五节，PPTX 不因格式不同而放宽。

## 五、演讲者备注与来源

阶段五「超限处理」里"把辅助细节移入演讲者备注"这一步，在 PPTX 里才真正有落地位置，务必用上：

```python
slide.notes_slide.notes_text_frame.text = (
    "核心结论：……\n\n"
    "数据来源：中国民航局《2024 年通用航空发展报告》，2024-12\n"
    "配图来源：Bing 图片 / 官网，获取时间 2026-08-25，授权待确认"
)
```

来源信息优先放备注，不要挤占页面正文字数额度。

## 六、路线 B：把 SVG 装进 PPTX

`python-pptx` 的 `add_picture` **不支持 SVG**（支持 png/jpg/gif/bmp/tiff/wmf/emf）。所以有两种做法：

- **手动置入（最可靠）**：告知用户在 PowerPoint 2016 及以上版本用"插入 → 图片"选中 .svg，再右键"转换为形状"即可逐元素编辑。这条路不需要脚本，也是原文推荐的用法。
- **转 EMF 后脚本置入**：若本机有 Inkscape 或 `cairosvg`，把 SVG 转 EMF/PNG 再 `add_picture`。EMF 仍是矢量但在部分 Office 版本上字体替换风险高；PNG 会彻底丢失可编辑性和矢量清晰度，仅用于纯播放场景。转换前后必须逐页目视比对文字是否走形。

不要向用户承诺"脚本能直接把 SVG 无损塞进 PPTX 并保持可编辑"——做不到。

## 六点五、路线 D：基于已确认的 HTML 导出 PPTX

这是本 Skill 的**默认交付路径**。用户先看 HTML、在页面上改到满意，明确说"导出 PPTX"之后，才把那份已确认的成果转成 .pptx。技术上复用路线 A 的脚本，区别在于**输入来自 HTML 编辑态导出的 `deck.json`，而不是重新生成的策划稿**。

### 6.5.1 为什么必须走 deck.json，不能"解析 HTML"

HTML 与 PPTX 共用同一份 `deck.json`（schema 见本文件第二节与 `references/html-output.md` 第二节）。转换时**只读这份 JSON**，不去反向解析渲染后的 DOM：

- DOM 里有编辑器工具栏、提示横幅、临时选中框等运行时产物，解析必然带进垃圾元素。
- CSS `scale()` 适配屏幕后的坐标不是逻辑坐标，反算会引入误差。
- `deck.json` 本身就是唯一数据源，用户的每一次编辑都已写回它。

因此铁律是：**用户在 HTML 里改完，必须先点「导出 deck.json」，再用那份 JSON 转 PPTX。**

### 6.5.2 标准操作序列

```bash
# 1. 用户在浏览器里改完 → 点「导出 deck.json」，得到 deck.json
# 2. 转换前先只校验，确认用户的手动编辑没把硬指标改坏
python3 scripts/build_pptx.py deck.json --check-only

# 3. 通过后生成
python3 scripts/build_pptx.py deck.json -o 演示文稿.pptx
```

**第 2 步不可跳过。** 所见即所得的自由拖拽很容易违反卡片间距 ≥20px、越界、密度上限这些门禁——HTML 编辑态虽有实时提示，但用户可以无视警告强行保存。转换前必须重跑一次静态校验。

### 6.5.3 data URI 图片会自动落盘

自包含 HTML 要求图片内嵌为 `data:image/*;base64,...`，而 python-pptx 只能 `add_picture(文件路径)`。`build_pptx.py` 已内建处理：

- 自动识别 data URI，解码后写入 `deck.json` 同目录的 `assets/extracted/`，按 `id` 命名，回填真实路径。
- **按魔术字节校验真实类型**，不信任声明的 MIME。解码后不是可识别图片数据（截断、损坏）→ ERROR 阻断；声明与实际不符（如标 jpeg 实为 png）→ WARN 并按实际类型落盘。
- 非法 base64 → ERROR，提示重新从 HTML 导出，不要手工编辑该字段。
- 内嵌 SVG（`data:image/svg+xml`）→ WARN。PowerPoint 对 SVG 图片支持不稳定，建议先光栅化为 PNG，或该页改走路线 B。

落盘目录会随 PPTX 一起留在工作区，便于复核实际使用的图片。

### 6.5.4 HTML 独有特性的降级映射（必须提前告知用户）

HTML 能做的一部分事情 PPTX 做不到。转换前应主动说明，不要让用户以为"看到的就是拿到的"：

| HTML 特性 | PPTX 结果 | 处理方式 |
|---|---|---|
| 动态 SVG 动画（见 `motion-graphics.md`） | 不播放，只剩静态首帧 | 首帧完备是硬规范，转换后目视确认该图仍可读 |
| CSS 过渡、hover 效果 | 完全丢失 | 无需处理，本就是锦上添花 |
| 页面内跳转、可点击导航 | 丢失 | 如属关键信息，改为页面上的文字指引 |
| 页内滚动区域 | 丢失，超出部分不可见 | 该页内容必然超载，应在阶段五拆页而非靠滚动 |
| 编辑模式本身 | 不存在 | PPTX 的编辑就是 PowerPoint 原生编辑 |
| base64 内嵌图 | 转为外部图片文件 | 脚本自动落盘，见 6.5.3 |
| 半透明叠加、混合模式 | 部分支持，可能偏色 | 生成后目视复核 |
| Web 字体 | 不嵌入，按名替换 | 改用 `Microsoft YaHei` / `Arial`，见第八节 |

### 6.5.5 一致性要求

- **以 HTML 为准**：用户确认的是 HTML，PPTX 是它的派生物。不得在转换时"顺手优化"版式、改配色、调文案——那会让用户拿到一份没见过的东西。
- **改动只在 deck.json 上做**：若转换后发现必须调整（如某页图太小触发 ERROR），改 `deck.json` 后**同时重新生成 HTML 和 PPTX**，保持两份产物一致，并告知用户 HTML 也已更新。
- **交付时说明差异**：列出上表中实际发生的降级项（尤其"动画不播放"和"字体可能被替换"），不要沉默。

## 七、路线 A / D 的脚本

`scripts/build_pptx.py` 同时实现路线 A 与路线 D：读一份页面规范 JSON，生成原生可编辑 PPTX，并内建卡片描边、卡片间距、正文字数、图片尺寸的门禁校验（与 `validate_svg.py` 同一套指标）。两条路线的差别只在 JSON 的来源——A 来自策划稿，D 来自 HTML 编辑态导出的 `deck.json`（data URI 图片自动落盘，见 6.5.3）。用法：

```bash
python3 scripts/build_pptx.py deck.json --check-only        # 只校验不生成（转换前必做）
python3 scripts/build_pptx.py deck.json -o 输出.pptx        # 通过后生成
python3 scripts/build_pptx.py --emit-sample > deck.json    # 取样例规范
```

存在 ERROR 时不生成文件，退出码 1。JSON 结构见脚本 `--help` 与 `--emit-sample`。

## 八、PPTX 特有的兼容性坑

- **字体**：PPTX 不嵌入字体（python-pptx 无此能力）。用了思源黑体、苹方一类非系统字体，对方电脑没装就会替换，版面全乱。交付前确认对方环境，或统一用 `微软雅黑` / `Microsoft YaHei`（Windows 通用）、`Arial`。中英文要分别设 `latin` 和 `ea` 字体。
- **自动缩放文字**：PowerPoint 的"溢出时自动缩小字号"会让你精心定的字号层级失效。python-pptx 生成的文本框默认不开启，但从模板继承时可能带上；路线 C 需检查母版占位符设置。
- **文本框实际行高**不等于你算的字数上限。生成后必须打开 PowerPoint 目视复核一次是否溢出——脚本只能按字数估算，无法真正测量渲染后的换行。
- **16:9 与 4:3**：确认用户投影环境。改页面尺寸不会自动重排已有元素，尺寸必须在建页前定好。
- **图表**：python-pptx 能生成原生可编辑图表（`chart_data` + `add_chart`），优于贴图片。数据类页面优先用原生图表，对方能改数据。
- **深色底 + 打印**：深色科技风在投影上好看，打印会糊成一片且费墨。若用户要打印，门禁 2 阶段就该排除深色方案。
