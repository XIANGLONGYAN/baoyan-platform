# 图像处理管线详解

四条技术路线的参数详解与执行顺序。核心原则：**先把图救清晰，再统一风格，最后才考虑重绘。**

---

## 管线执行顺序（不可颠倒）

```
① 提取原图 → ② 清晰度抢救 → ③ 色调统一 → ④ 风格统一（可选）→ ⑤ 二次创作（仅在前四步仍不达标时）
```

跳过 ②③④ 直接进 ⑤，是导致"风格跳变"和"科学性错误"的首要原因。教材扫描图经过增强 + 调色后，多数场景已经够用。

---

## 路线一 · 高清放大 + HDR 调色 + 去背

**解决什么**：教材扫描图偏灰、偏糊、印刷网点脏、背景发黄。

```bash
# 标准增强：4倍放大 + HDR 色调
python scripts/image_enhance.py 原图.png -o 输出.png --preset hdr --scale 4

# 低段教材：提高饱和与对比，强化亲和力
python scripts/image_enhance.py 原图.png -o 输出.png --preset primary --scale 3

# 高中/大学：低饱和高对比，专业克制
python scripts/image_enhance.py 原图.png -o 输出.png --preset academic --scale 3

# 去背（用于把白底教材图放到彩色底上）
python scripts/image_enhance.py 原图.png -o 输出.png --remove-bg --bg-color "#FFFFFF"

# 把原图色调拉向参考图（混用原图与生成图时必做）
python scripts/image_enhance.py 原图.png -o 输出.png --match 参考图.png
```

**preset 参数对照**：

| preset | 饱和增益 | 对比增益 | 明度提亮 | 适用 |
|---|---|---|---|---|
| `hdr` | +8% | +12% | +6% | 通用首选，扫描图抢救 |
| `primary` | +30% | +10% | +10% | 小学低段 |
| `junior` | +18% | +12% | +6% | 小学高段/初中 |
| `senior` | -10% | +18% | 0 | 高中/中职 |
| `academic` | -18% | +22% | -2% | 大学/职校 |
| `none` | 0 | 0 | 0 | 仅放大 |

**放大算法选择**（`--scaler`）：
- `lanczos`（默认）：通用放大，锐度适中
- `nearest`：像素画/点阵图专用
- `bicubic`：照片类平滑放大，噪点更少

**去背说明**：脚本使用亮度阈值法，适合"白底+彩色主体"的教材图。若主体与背景色接近，阈值法会破坏主体边缘，此时改用 ImageGen 的 `image-to-image` 能力重绘，或保留白底直接在白/浅色底版式上使用。

---

## 路线二 · 矢量重绘（示意图 / 流程图 / 几何图）

**解决什么**：结构图、流程图、几何图、数据图表这类**本身就该是矢量**的内容。教材扫描的这类图放大后必然糊，重绘是唯一正解。

```bash
# 流程图
python scripts/vector_redraw.py --type flow --title "光合作用过程" \
  --nodes "光捕获|水分解|CO2固定|有机物合成" --arrow-style chevron -o 流程图.svg

# 结构图（带标注引线）
python scripts/vector_redraw.py --type structure --title "叶绿体结构" \
  --parts "外膜:最外层薄膜|内膜:内侧薄膜|基质:内含酶和DNA|基粒:膜囊堆叠" \
  --theme junior -o 叶绿体.svg

# 几何图
python scripts/vector_redraw.py --type geometry --title "三角形内角和" \
  --labels "A|B|C|α|β|γ" --theme primary -o 三角.svg

# 数据图表
python scripts/vector_redraw.py --type chart --title "月度气温变化" \
  --data "1月:5|2月:8|3月:15|4月:22|5月:27" --chart-type line --theme senior -o 气温.svg
```

**theme 参数**（决定配色，必须与学段档位对应）：

| theme | 对应学段 | 特征 |
|---|---|---|
| `primary` | 小学低段 | 亮暖色、粗描边、大字号、高饱和 |
| `junior` | 小学高段/初中 | 靛蓝主色、中等描边、标准字号 |
| `senior` | 高中/中职 | 深蓝主色、细描边、低饱和、留白多 |
| `academic` | 大学/职校 | 石墨灰、极细线、无装饰、严格对齐 |

输出 SVG 矢量格式，可无损缩放到任意尺寸；需要 PNG 时用 `--png out.png` 附加导出。

---

## 路线三 · AI 二次创作

**解决什么**：教材里没有现成图的场景——人物、故事场景、实验现象、氛围底图。

### 执行前提（不满足则不要开始）

1. 已读取 `style_tokens.md` 中对应学段的 prompt 模板
2. 已确认 AI 补的内容不会造成科学性错误
3. 已确认该页确实需要图（不是装饰）

### prompt 组装公式

```
[风格令牌段：逐字复用档位模板] + [内容描述：主体+动作+环境] + [构图要求：视角/景别/主体位置] + [负向 prompt]
```

**示例（初中地理 · 地形剖面）**：

```
educational semi-realistic illustration style, clean line art with cel-shaded coloring,
consistent 2.5px line weight, 5-head-tall natural proportions,
balanced palette: indigo #3B6FD4, teal green #16A085, ochre #C77B30, neutral gray accents,
medium contrast, clear focal hierarchy, soft neutral shadow,
plain light background for readability, textbook illustration quality, no text,
---
content: cross-section diagram of mountain terrain showing plateau, mountain range, hill, plain,
side view cutaway view, elevation labeled with horizontal reference lines,
content: contour lines drawn as clean thin indigo strokes on white ground
negative: cartoon, chibi, photorealistic photo, cluttered, text, watermark
```

### 中文乱码问题

AI 生图几乎必然写不对中文。**对策**：

- 生图时明确 `no text, no letters, no labels`
- 所有文字标注改由 PPT 文本框或 `vector_redraw.py` 添加
- 若确需图中带字 → 遮蔽已有乱码区域，或整张重做

### 批量一致性

同一套 PPT 生成 3 张以上配图时，**固定复用同一段风格描述文本**，并保持相同 `内容描述` 句式结构。不要每次重新组织措辞。

若出图风格仍漂移，选一张最满意的图作为参考，改用 image-to-image 模式保持一致。

---

## 路线四 · 线稿风格统一

**解决什么**：教材黑白线稿图 / 扫描稿与彩色生成图混在一起显得杂乱。

```bash
# 线稿转彩色扁平风
python scripts/image_enhance.py 线稿.png -o 输出.png --style flat-vector --theme junior

# 全部素材统一色调（选一张作为基准）
python scripts/image_enhance.py 图1.png -o 图1u.png --match 基准图.png
```

`--style flat-vector` 会做三件事：去背 → 边缘检测提取轮廓 → 按 theme 色板重新填色。产出的图与 AI 生成的扁平插画风格高度接近，可自然混用。

---

## 混用策略

一套课件内同时存在"教材原图"和"AI 生成图"时：

1. 先确定全套主色调（通常以 AI 生成图为准，因其可控制）
2. 所有教材原图统一跑 `--match 基准图`
3. 所有线稿跑 `--style flat-vector --theme 同档位`
4. 最后并排检查，确认色调一致

**宁可降低单张图的画质，也要保证全套色调统一。** 色调不统一的课件，专业感崩塌最快。
