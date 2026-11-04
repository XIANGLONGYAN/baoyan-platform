# 学段风格令牌库

配图风格不是审美选择，是**学段决定**。本文件给出四档学段的完整风格令牌，所有生图 prompt 必须复用对应档位的描述文本。

---

## 一、学段判定速查表

| 线索 | 学段 |
|---|---|
| 识字、拼音、看图说话、加减法、认识图形、幼小衔接 | 小学低段（1-3年级） |
| 分数小数、多边形面积、记叙文、古诗、句型转换 | 小学高段（4-6年级） |
| 应用题、方程、物理力学、化学方程式、史实时间轴 | 初中（7-9年级） |
| 函数导数、有机化学、电磁感应、遗传定律、古文经典 | 高中（含中职） |
| 专业术语、课程代码、实训/案例分析/参数配置 | 大学 / 职校 |

**置信度判定**：
- PPT 封面/页眉/目录已标明"七年级上册·人教版" → 直接采信，不再猜测
- 关键词命中 ≥3 个且无冲突 → 高置信度，直接执行
- 关键词命中 1-2 个 → 中置信度，在配图方案中标注判定依据，继续执行
- 关键词 0 命中或相互冲突 → **必须向用户确认学段后再生成任何图片**

---

## 二、四套风格令牌

### 档位 A · 小学低段（1-3年级）

**视觉目标**：亲切、具象、一眼能懂。孩子看图能自己讲出故事。

| 令牌 | 值 |
|---|---|
| 插画风格 | 儿童绘本水彩 / 扁平卡通 Q 版 |
| 人物比例 | 2-3 头身，大头短颈，眼睛占面部 1/4 |
| 主色 | 亮暖色：明黄 #FFC93C、珊瑚橙 #FF8A3D、草绿 #6BCB77、天蓝 #4EA8DE |
| 配色比例 | 1 主 + 1 辅 + 1 点缀；避免三色以上等面积 |
| 饱和度 | 0.75-0.90（鲜艳但不刺眼，禁纯饱和红/纯饱和绿） |
| 明度 | 整体偏亮，背景保持高明度（#FFF9F0 / #EAF6FF） |
| 线条 | 无描边或 2px 圆头描边，圆润无尖角 |
| 质感 | 轻微纸张颗粒 / 水彩晕染边缘 |
| 圆角 | 12-16px（加强亲和力） |
| 阴影 | 柔和，透明度 15-20%，色相偏暖 |
| 禁忌 | 恐怖元素、写实血迹、复杂写实光影、深色大面积背景、灰调 |

**生图 prompt 模板**（复用这段，不要重写）：

```
children's picture-book illustration style, watercolor and flat vector blend,
2.5-head-tall chibi proportions, large friendly eyes, rounded shapes with no sharp corners,
bright warm palette: sunny yellow #FFC93C, coral orange #FF8A3D, fresh green #6BCB77, sky blue #4EA8DE,
high-key lighting, soft warm shadows, light cream background, playful and welcoming mood,
clean composition, generous white space, no text
```

**负向 prompt**：`photorealistic, dark background, horror, blood, complex lighting, sharp edges, text, watermark, realistic human proportions`

---

### 档位 B · 小学高段 + 初中（4-9年级）

**视觉目标**：清晰、专业感初具、信息可读取。避免幼稚，但保留生动。

| 令牌 | 值 |
|---|---|
| 插画风格 | 半写实插画 / 信息图 / 清晰线稿填色 |
| 人物比例 | 4-6 头身，接近真实但适度概括 |
| 主色 | 沉稳中亮：靛蓝 #3B6FD4、青绿 #16A085、赭石 #C77B30 |
| 配色比例 | 1 主 + 1 辅 + 1 强调；强调色仅用于标注关键部位 |
| 饱和度 | 0.55-0.75 |
| 明度 | 中明度，允许局部深色（衬托主体） |
| 线条 | 2-3px 描边，线条粗细统一 |
| 质感 | 轻微赛璐璐上色，阴影简洁无渐变过渡 |
| 圆角 | 6-8px |
| 阴影 | 中性灰，透明度 20% |
| 禁忌 | 幼儿卡通大头身、纯黑描边、高饱和荧光色、灰蒙蒙低对比 |

**生图 prompt 模板**：

```
educational semi-realistic illustration style, clean line art with cel-shaded coloring,
consistent 2.5px line weight, 5-head-tall natural proportions,
balanced palette: indigo #3B6FD4, teal green #16A085, ochre #C77B30, neutral gray accents,
medium contrast, clear focal hierarchy, soft neutral shadow,
plain light background for readability, textbook illustration quality, no text
```

**负向 prompt**：`chibi, big head cartoon, neon colors, photorealistic photo, cluttered background, text, watermark, heavy black outline`

---

### 档位 C · 高中 / 中职（10-12年级）

**视觉目标**：专业准确、克制的视觉表现力。图像是知识的载体，不是情绪的载体。

| 令牌 | 值 |
|---|---|
| 插画风格 | 写实技术插画 / 精确示意图 / 实景照片 |
| 人物比例 | 6.5-8 头身，写实 |
| 主色 | 深蓝 #1F4E79、青灰 #5A6B7A、暖橙 #E07A2F |
| 配色比例 | 1 主 + 1 辅 + 1 强调（低频出现） |
| 饱和度 | 0.40-0.60（克制） |
| 明度 | 中低明度，允许深色背景衬托实验/装置图 |
| 线条 | 1-2px 细描边，或无描边（纯写实照片） |
| 质感 | 真实材质：金属、玻璃、纸张、液体 |
| 圆角 | 4-6px（写实照片不加圆角） |
| 阴影 | 真实光源逻辑，方向统一 |
| 禁忌 | 卡通化、表情包化、鲜艳撞色、装饰性边框、可爱滤镜 |

**生图 prompt 模板**：

```
technical educational illustration, precise realistic rendering, natural 7-head-tall human proportions,
restrained professional palette: deep blue #1F4E79, slate gray #5A6B7A, warm orange #E07A2F as accent,
physically plausible materials and lighting, single consistent light source,
clean neutral background, diagram clarity, textbook figure quality for high school, no text
```

**负向 prompt**：`cartoon, anime, chibi, cute, pastel, vibrant neon, cluttered, decorative frame, text, watermark`

---

### 档位 D · 大学 / 职校专业课

**视觉目标**：学术严谨、图表规范、可直接用于专业语境。

| 令牌 | 值 |
|---|---|
| 视觉类型 | 工程图 / 原理图 / 真实照片 / 数据图表 |
| 主色 | 石墨 #2C3E50、深青 #16697A、中性灰阶 |
| 配色原则 | 严格遵循学科惯例：电路图红/绿/黑，力学图冷色，化学分子图CPK配色 |
| 饱和度 | 0.30-0.50（学科惯例优先于美学） |
| 线条 | 1-1.5px，严格等宽，遵循 GB/T 电气制图或 ISO 标准 |
| 质感 | 无修饰，重信息准确性 |
| 圆角 | 0-4px |
| 阴影 | 无阴影或极弱 |
| 禁忌 | 任何美化倾向、任何影响信息准确性的风格化、装饰性元素 |

**生图 prompt 模板**：

```
engineering technical figure, CAD-style precision, ISO/GB drawing conventions,
strict line weight consistency, functional color coding per discipline standard,
monochrome-dominant with single accent, no decorative elements,
high information density, publication-ready quality, white background, no text
```

**负向 prompt**：`stylized, decorative, cartoon, artistic, gradient background, drop shadow, text, watermark`

---

## 三、跨档位通用规则

### 一套 PPT 只用一个档位

不得在同一套 PPT 内混用档位。小学课件里插一张高中写实示意图会显得突兀，反之亦然。

### 风格描述文本必须逐字复用

同一套 PPT 的所有 prompt，必须复用同一段风格描述文本（同一档位模板）。每次重新组织语言都会导致出图风格漂移。

### 情绪曲线

- 封面 / 章节页：可使用氛围图，允许更强的视觉张力
- 知识讲解页：图必须克制、清晰、让位于内容
- 总结 / 练习页：可回用已出现过的图，形成视觉呼应

### 教材原图与生成图的色调对齐

若混用"教材原图 + AI 生成图"，必须先对原图运行 `image_enhance.py --match <参考图>`，把原图色调拉向生成图的主色调。全套统一色调比"一部分彩色一部分灰"更专业。
