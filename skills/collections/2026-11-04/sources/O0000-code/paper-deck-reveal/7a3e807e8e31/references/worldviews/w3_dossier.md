# W3 ·「手记」The Annotated Dossier — 世界观 recipe

> **本 recipe 继承 `science_invariants.md` 全部冻结条款，仅覆盖 L1-craft（色/字/装饰/版式/signature/气质）；复用档判定见 `reuse_spectrum.md`。**
> 任何与 science_invariants 的冲突，一律 science 赢——这份 recipe 只换"看起来属于哪个世界"，不动"论文级严不严谨"。
> 资产单一真源：token=`assets/worldviews/w3_dossier/tokens-w3.css`｜皮肤=`assets/worldviews/w3_dossier/theme-w3.css`｜A 类组件 store=`assets/worldviews/w3_dossier/components.html`｜字体本地 woff2=`assets/worldviews/fonts/`。

---

## A 层 · YAML 机器契约

```yaml
name: W3 · 手记 The Annotated Dossier

# ── vibe（压缩种子 · 最载荷的一格；拿不准任何决策就回这段问"那本手册会怎么做"）[craft] ──
vibe: >
  一本被研究者反复翻阅、用酒红笔在页边标注、最后归档进档案夹的「当代」学术工作手册——
  一份被认真使用过的 research dossier。不是古籍、不做旧、不博物学旧书味：是现代设计的研究卷宗
  （气质参照：Pentagram 年报 / 现代博物馆档案美学 / 一份反复批注过的研究笔记）。
  所有视觉元素都从这个隐喻长出：净纸面、左侧装订线、档案页眉(folio：档案号/日期/页码)、
  页边刻度尺(margin ruler，天然编码连续变量轴如 4–25 岁年龄)、批注式强调(酒红波浪线/便签/marginalia)、
  ledger 式表格、章节索引标签(index tab)。元素比 #0 多，但不乱——因为全部服从这一个物件。
  字体角色：Spectral 当标题与阅读衬线（编辑档案气质），IBM Plex Sans 当正文，
  IBM Plex Mono 专管档案元数据/页边刻度/批注标签（"被打字机/系统登记过"的语气）。
  调色哲学：净纸 + 近黑 + 中性灰阶占 ~90%；酒红 oxblood 是唯一彩色信号，且它意指"批注/学术警示"
  （视觉修辞，不是泛用强调色）；冷灰蓝只做档案结构线。
  mood：克制、被使用过、可信、有人在页边思考过的痕迹。现代 · 非复古 · 非黑底。

# ── 调色板（闭合 · 材料/角色命名 · 守去饱和高级感〔science_invariants 色彩底线〕+ science A2 远离真图金/蓝/绿）[craft] ──
colors:
  paper:    "#FAF9F6"   # 现代净纸地基（比暖纸更冷净、更现代）
  canvas:   "#E6E4DF"   # 舞台外画布灰——让净纸幻灯成为可见的「卷宗页」
  card:     "#FFFFFF"   # 卡白 / 档案图版 plate 衬底
  card-2:   "#FCFBF9"   # 微差卡白（对照卡）
  ink:      "#1F1D1A"   # 近黑主文字
  ink-2:    "#55504A"   # 次级文字
  ink-3:    "#8C867D"   # 三级 / mono 元数据灰
  line:     "#DCD8D1"   # 暖中性内容发丝线
  line-2:   "#ECE9E3"   # 更淡分隔
  arc:      "#C2CAD0"   # 冷灰蓝档案结构线（装订线/folio 框，克制）
  arc-2:    "#D9DEE2"   # 更淡档案线
  ox:       "#7A2E33"   # 酒红 oxblood：批注 / 学术警示（唯一彩色信号 · 视觉修辞）
  ox-deep:  "#5E2227"   # 更深酒红（反白标签/强调文字）
  ox-tint:  "#F4EDEC"   # 极低彩度酒红 callout 底（警示/沉底结论，至多一两处/页）
  ox-tint-2:"#F8F3F2"   # 更淡酒红底（this 卡/微焦点）

# ── color-aliases（角色→值 · 一致性强制器：物理上用不出第 N+1 色）[craft] ──
color-aliases:
  page-base:        paper
  surface-card:     card
  text-primary:     ink
  text-secondary:   ink-2
  text-tertiary:    ink-3
  hairline:         line          # 内容发丝线（ledger 行/卡边）
  archive-line:     arc           # 档案结构线（装订线/folio/页眉框）
  signal:           ox            # 唯一彩色信号（批注/警示/选中/Fig.编号）
  signal-fill:      ox-tint       # 信号填充底（警示批注/结论 band）
  # ⚠ 论文图表「数据语义色」(如 正=金/中=蓝/负=绿) 是另一色域、属论文不可改，绝不进此表、绝不复用 signal。

# ── typography（按角色命名的字阶 · px · W3 固定舞台 1280×720 · 含科学内容 token）[值 craft / 存在 science] ──
typography:
  # —— chrome / 元数据（mono 角色）——
  micro:        9.5px   # mono 微标签：批注 lab / ruler 标 / plate caption
  folio:        10px    # 档案页眉 / 页脚 / mono 元数据戳
  tab:          10.5px  # 装订线索引标签 / 刻度数字
  eyebrow:      11px    # kicker 眉标（mono uppercase）
  # —— 正文（sans / serif 角色）——
  compact:      13px    # 紧凑正文 / 漏斗描述
  body-s:       13.5px  # 次级正文 / 三段式段落
  body:         14px    # 正文主档 / ledger 单元格 / 警示批注（绝大多数文字）
  body-serif:   14.5px  # 衬线页边批注 / 操作化注 / 概念卡正文
  cite:         15.5px  # 档案折页标签引文
  lead:         16.5px  # 沉底结论 / 引导句（serif）
  read:         17px    # 封面导读句（serif）
  def:          18px    # 定义先行 / 概念卡名（serif）
  # —— 标题 / 嗓音（display 角色，不泄漏进正文）——
  h2-tight:     27px    # 内容密页章标题
  h2:           30px    # 章标题主档
  display:      50px    # 封面论文标题
  hero:         62px    # 收尾大字
  # —— 科学内容 token（存在=science 冻结；字号取值=craft）——
  stat-figure:        23px    # 拎出的统计/计数大数字：tabular
  stat-symbol-italic: 14px    # 行内统计量符号：拉丁单字母仅 <em> 斜体（F/r/p/N/M/SD…），随正文流
  table-cell-num:     14px    # ledger 数值单元格：mono tabular，右对齐
  fig-caption:        9.5px   # 真图图版 plate 图注：mono
  source-line:        9.5px   # 归因 / SOURCE / DOI / 出处行：mono

# ── fonts（display+text+utilitarian 三角色 · distinctive · 非 Inter/Arial · 全部本地 woff2 零 CDN）[craft] ──
fonts:
  display: "Spectral"          # 现代高对比衬线（标题 + 阅读体同源）· OFL · 静态分字重 300/400/500/600 + italic 400/500/600
  text:    "IBM Plex Sans"     # 正文 · OFL · normal 变量字重单文件(100–700) + italic 400
  mono:    "IBM Plex Mono"     # 档案元数据/刻度/批注 · OFL · 静态 400/500 + italic 400
  cjk:     "PingFang SC / Songti SC（系统体·不内嵌 · science E15）"
  local:   "assets/worldviews/fonts/{Spectral-*, IBMPlexSans-*, IBMPlexMono-*}.woff2（@font-face 在 tokens-w3.css，路径 ../fonts/）"

# ── spacing / canvas / components ──
canvas: { w: 1280px, h: 720px }   # [science] 固定舞台
spacing:                          # [craft]
  bind-w:   58px      # 左装订线宽
  folio-h:  46px      # 顶档案页眉高
  folio-b-h:38px      # 底页脚高
  margin-w: 256px     # 页边批注区宽（main/margin 不对称双区的窄列）
  gutter:   32px      # 主区↔页边列 column-gap
  pad:      "30px 32px 22px 36px"  # canvas 内边距

# components（带"何时用" + 复用档 A/B/C 的组件词汇表 · 信息结构=science / 皮肤=craft）
# 真源在 components.html（A 类成品）/ 本 recipe 语法（C 类）。这里是索引。
components:
  cover:         { reuse: A, craft: 重, when: "deck 第 1 页 · 嗓音页" }          # 见 components.html#1
  divider:       { reuse: A, craft: 重, when: "每章入口 · 罗马数字+章名 · 嗓音页" } # #2
  agenda:        { reuse: A, craft: 中, when: "全片地图 · 章节编号列" }            # #3
  metadata:      { reuse: A, craft: 中, when: "出处/刊/分区/规范/取向" }          # #4
  participants:  { reuse: A, craft: 中, when: "被试漏斗 intake + ledger" }        # #5（★实测复用胜）
  results-plate: { reuse: A, craft: 中, when: "真图嵌 plate + 三段式（暧昧→可漂移 C）" } # #6
  closing:       { reuse: A, craft: 重, when: "末页 · 与封面回环 · 嗓音页" }       # #7
  # —— 旋钮件 / 生成件（不在 store 出成品，按本 recipe 语法长）——
  marginalia(note): { reuse: B,       craft: 中, when: "页边批注：结论/警示/演讲者增量点（旋钮：普通 / .warn）" }
  ruler:            { reuse: B,       craft: 中, when: "页边连续变量轴（旋钮：tick 数 / 高亮区段）" }
  ledger:           { reuse: B,       craft: 中, when: "任何标签—数值对（旋钮：行数 / key 行）" }
  neq-contrast:     { reuse: C-craft, craft: 中, when: "核心概念 A≠B 区分（生成式，store 无成品）" }
  hypothesis/gap/alt:{ reuse: C-craft, craft: 中, when: "假设/研究空白/替代解释（从本世界语法生成 · 见 §7/§9）" }
  interactive:      { reuse: C-faithful, craft: "轻(近零皮肤)", when: "被试程序复刻 → 冻结引擎 interactive_components.md，几乎不套 W3 皮肤" }
```

---

## B 层 · 散文教义

### 1. 继承声明
本 recipe 继承 `science_invariants.md` 全部冻结条款（科学诚实 / 学术信息架构 / 去 AI 文案 / 交互保真 / 零 CDN 离线 / 零溢出 / 字号原则 / 工序纪律），仅覆盖 L1-craft。冲突时 science 永远赢。具体每条科学规则不在此重写，指针见 science_invariants 各条。

### 2. Overview
**vibe 深化**：W3 不是"给论文配一套好看皮肤"，而是把整份汇报当成**一件真实物件——一本被认真用过、批注过、归档过的当代研究手册**来执行。判断任何设计选择时回到这个物件：手册会有装订线（左侧 `.bind`），会有档案页眉登记档案号/日期/页码（`.folio`），研究者会在页边用酒红笔写批注（`.note` marginalia），会贴一把刻度尺去标连续变量（`.ruler`），会用 ledger 记数据，会把图裱进图版（`.plate`）。**元素比安静奢华(#0)多，但不乱**——因为每个元素都"意指"手册里的某个真实部件，不是凭感觉堆装饰。

**density 教义**：**medium-high**。W3 的信息密度明显高于 #0——它欢迎页边批注、刻度尺、ledger 多行、folio 元数据同屏存在，这正是"被认真使用过的手册"的样子。但密度有纪律：**主区(main)一条主线 + 页边(margin)一两条批注**，不是把所有东西塞进一栏。超档 → `split-don't-shrink`（science E16）：拆成卷宗的下一 leaf，绝不缩字。

**"什么算 broken"诊断（W3 的失败形态）**：
- 装订线 / folio / 页边刻度尺**缺席** → 退化成普通白底 deck，世界观蒸发。
- 页边 margin 列**空着没东西** → 双区张力塌掉，变成单栏左对齐文档（W3 的命就在不对称双区）。
- 酒红**泛滥成泛用强调色**（到处下划线/到处红字）→ 批注语义稀释，从"研究者偶尔标一笔"变成"营销高亮"，违背视觉修辞。整页酒红填充至多一两处。
- 真图**没裱进 plate**（裸 `<img>` 直接贴）或更糟**自绘数据图** → 既破 W3 体例又破 science A1（P0 一票否决）。
- folio/ruler/批注用了**非 mono 字体** → 失去"被系统登记/打字机记录"的档案语气。
- 出现**圆角 / 彩色阴影 / 渐变立体** → 破直角档案形状法。

**Key Characteristics**：净纸 + 装订线 + 档案页眉；主区/页边**不对称双区**；mono 档案元数据；酒红=批注/警示的单一信号；ledger + plate + ruler 三件套天然装"统计/真图/连续变量"。

### 3. Colors / Typography 注解 + Defaults + Signature Treatments
**Colors 注解**：地基永远 `paper`(#FAF9F6) + `ink` 近黑 + 中性灰阶（~90% 面积）。**酒红 `ox` 是唯一彩色信号**，只在三处出现：① 批注（marginalia 边/波浪下划线 `.ann`）② 学术警示（`.note.warn` / `.conclude` 的 tint 底）③ 档案标记（Fig. 编号、`.tab .on`、`.dividers i.act`、选中态）。冷灰蓝 `arc` **只**做档案结构线（装订线、folio 上下框），绝不当文字色。
- **"拿不准用哪个色"**：正文 `ink`/`ink-2`，元数据 `ink-3`，要强调先问"这是不是批注/警示"——是→`ox`（克制）；只是结构线→`arc`/`line`。不确定就**不上色**（净纸是默认）。

**Typography 注解**：三角色锁死——**Spectral**=标题+阅读衬线（定义/引文/批注/结论），**IBM Plex Sans**=正文（卡片/警示批注/漏斗描述），**IBM Plex Mono**=一切"被登记过"的东西（folio/kicker/刻度/批注标签/ledger 数值/Fig.编号）。
- **"拿不准用哪个字阶"**：正文走 `--ts-body`(14px)；衬线阅读块走 `--ts-body-serif`(14.5)/`--ts-lead`(16.5)/`--ts-def`(18)；章标题 `--ts-h2`(30) 密页 `--ts-h2-tight`(27)；嗓音大字 `--ts-display`(50)/`--ts-hero`(62)。**绝不硬写散值**，只从 `--ts-*` 取（science F18）。

**Signature Treatments（硬规则）**：
- 统计量：拉丁单字母（F/r/p/N/M/SD/t/β…）**仅** `<em>` 斜体，希腊/缩写正体，数字正体 + `tabular-nums`（science A3）。Spectral/Plex 的 italic 已本地内嵌。
- 酒红波浪批注下划线 `.ann`：`text-decoration:underline wavy var(--ox)`，是**形状法唯一允许的曲线**，语义=笔注，一页用一两处。
- 真图必裱 `.plate`（白衬底+发丝框+mono Fig.编号+`SOURCE` 归因行），图注完整、归因落 `source-line`。
- 页边批注 `.note` 默认 Spectral italic（"手写"语气）；升级为 `.warn` 时切 Plex Sans roman + ox-tint 底（"正式警示"语气）。

### 4. Layout + 固定 Chrome 框
**deck 内每页恒在、随世界观替换的 chrome（坐标固定，逐页只换槽内文字）**：
- 左 `.bind`（宽 58px）：双发丝装订线 + `.dividers`（档案分隔刻痕，act=酒红标当前章）+ `.tab`（竖排 mono 索引标签：`§NN · Section · 章名`）。
- 顶 `.folio`（高 46px，arc 下框）：左=`作者 et al. (年)` / 中=`Folder NN — Section`(mid 加重) / 右=`Leaf NN / 总数`。
- 底 `.folio-b`（高 38px，arc 上框）：左=`研究档案 · 本章一句话` / 右=`刊缩写 卷(期) · 文号 · DOI`。
- 中 `.canvas`：`grid 1fr / 256px` = **主区 `.main` + 页边批注区 `.margin`**（W3 核心张力）。嗓音页可用 `.canvas.solo` 去掉 margin 列。
- kicker 三件套：`.kick`（mono eyebrow，`.n` 段号酒红）→ `.hed`（Spectral 章标题）→ 正文。

### 5. 唯一深度法 + 形状法
- **深度法（三级，全世界一套）**：净纸平面 + 发丝边 + 极轻暖灰投影 `rgba(40,34,30,·)`。L1 舞台 `.slide`(0 14px 50px /.16)；L2 图版/折页标签 `.plate`/`.flabel`(0 2–3px 10–14px /.05–.06)；L3 纯发丝/底色分层（无投影，靠 1px 线 + ox-tint）。**禁止**：彩色阴影、内阴影、玻璃拟态、渐变立体。
- **形状法**：直角档案——一切矩形 + 1px 发丝线，`border-radius` 恒为 0。**唯一允许的曲线 = 酒红波浪批注下划线 `.ann`**（语义=笔注）。

### 6. Decorative Element Types（signature device 在此命名）
W3 的签名装置是一**套**（互相印证、共同构成"手册"），deck 内复用、世界观间替换、**嗓音页（封面/分割/收尾）发力最重**：
1. **装订线 + 章节索引标签**（`.bind`/`.tab`/`.dividers`）——"这是一本装订归档过的卷宗"。
2. **页边刻度尺 `.ruler`**——天然编码**连续变量轴**（默认年龄 4–25，但任何连续 IV 都行：剂量/时间/年龄）；酒红 `.span` 标样本覆盖区段，`.tick.maj` 标关键点（min/M/max）。
3. **批注式 marginalia `.note`**——页边酒红便签，承载**结论 / 学术警示 / 演讲者增量点**（W3 把"演讲者洞见"天然变成页边批注，这是它对组会汇报的绝配点）。
4. **档案折页标签 `.flabel`**（封面/收尾的"FILE"折角标签，装 APA 引文+汇报人）+ **endstamp**（收尾的 File Closed 戳）。
> 嗓音页发力：封面让 1+2+4 全员到场；分割页用超大罗马数字 + `.canvas.solo` 留白；收尾用 `.closing .big` 大字 + endstamp + 与封面同引文的 flabel 形成"开卷—合卷"回环。

### 7. 两速接口（本世界如何接 reuse_spectrum 的 A/B/C）
> A 类成品在 **`../../assets/worldviews/w3_dossier/components.html`**（store · 占位 `〔…〕`，复制结构别复制内容）。皮肤改 `theme-w3.css`，token 改 `tokens-w3.css`。
- **A 类（填槽换皮）**：cover/divider/agenda/metadata/participants/results-plate/closing 已在 store 出成品。装配=取组件 + 用本篇真内容填 `〔…〕` 槽。**嗓音页（cover/divider/closing）即便是 A，craft 权重【重】**，禁止"直接用"一标带过——必须让本世界签名装置在这里全力发力。
- **B 类（旋钮调整）**：在 W3 皮肤下，旋钮是**已声明的有限枚举**——`ledger` 行数、`ruler` 的 tick 数/高亮区段、`note` 的 普通↔`.warn`、`intake` 是否带人口学 ledger、results-plate 的 左图右文↔上图下文。内容能进旋钮就留 B、别重建；进不了就升 C。
- **C-craft（生成式创作）**：理论/假设/核心概念/研究空白/替代解释——store **无成品**，只能从本世界语法生成。语法 = 「净纸 + 装订线/folio chrome 恒在 + 新论证骨架用 W3 词汇（`.stage` 阶梯 / `.note` 批注 / `.neq` 对照 / 酒红信号 / mono 标签）长出」。例：假设页把 marginalia 升级成"封存伏笔"封条（页边一个 dashed 酒红边 + 斜纹底的便签，写"待 §结果 Leaf NN 开封"，把"设定→颠覆"轴显式封进页边），这是固定组件做不到、必须从语法生成的——已在复用测试中渲染验证（"复用 vs 生成"对照：生成胜）。**⚠ C-craft 是自绘假数据图破 P0 的高发区**：任何"像数据的 `<svg>`"（趋势线/散点/坐标轴+数据线）且本页无对应论文真图 → P0 失败（science A1 + reuse_spectrum §4 结构硬闸，不靠本 recipe 散文）。
- **C-faithful（交互保真）**：被试程序复刻走冻结引擎 `interactive_components.md`，**几乎零 W3 皮肤**（证明复用轴 C ≠ 美学自由）；只在外框 chrome 上轻贴 W3 folio 即可。

### 8. Do's / Don'ts + CJK 章
**Do**：净纸 + 装订线 + folio 恒在；主区一主线、页边一两批注；酒红只标批注/警示；真图必裱 plate;统计 tabular + 单字母斜体；mono 管一切元数据；`--ts-*` 取字号、`color-aliases` 取色。
**Don't**：黑底（science 硬修正：学术汇报不接受黑底）；复古/做旧/羊皮纸/噪点；圆角/彩色阴影/渐变立体；酒红当泛用强调；裸图或自绘数据图；page 边白塞满（留白是档案的呼吸）；散值字号；用 arc 当文字色。
**CJK 章**：中英配对（kicker/folio 走"中文 · ENGLISH"双语，如 `核心概念 / CORE CONCEPT`）；中英之间加盘古之白（半角空格）；正文用全角标点；CJK 行高比 latin 略松（1.5–1.55）；**CJK 字距归零**（letter-spacing 只给 latin uppercase mono 标签，CJK 正文不加字距）；标题 CJK 走 Spectral→Songti 系统衬线（编辑气质），正文 CJK 走 PingFang。

### 9. Iteration Guide（生成式扩展律 · 治过度套用核心）
**"any new X uses Y"**：遇到 store 里没有的新页型，不回退成"普通白 deck"，而是用 W3 语法现造——
- **任何新页** = 净纸舞台 + 装订线/`.tab`/`.folio`(上下) chrome **恒在** + kicker 三件套开头。
- **任何新内容块** 从 W3 既有词汇长：标签—数值 → `ledger`；阶梯论证 → `.stage`；二元对照 → `.neq`；连续变量 → `.ruler`；要点便签/警示/增量点 → `.note`(/.warn)；真图 → `.plate`。
- **任何新强调** = marginalia 批注 或 酒红信号，**绝不引入第 N+1 个颜色**、绝不新造装饰族。
- **没见过的新页也属于这个世界**：先问"这本手册里这一页会长什么样"，再落 HTML。新 pattern 沉淀后按 `_recipe_format.md` 回灌入对应世界观 recipe（入 recipe，不入成品仓）。

### 10. Known Gaps
- **字号尺度比 #0 密**：W3 正文 14px@720（#0 reveal 基 ~19–25px）。已由 sampler 渲染验证可读，但投影到小屏时比 #0 吃紧——大场地/大字需求时优先选 #0，或整体上调 `--ts-*`（同角色同档地调，别只调一处）。
- **字体子集仅 latin**：本地 woff2 只取 `latin` 子集（覆盖基本拉丁 + 统计符号，与 #0 一致）。若某篇作者名含扩展拉丁字符（ü/é/ñ 等），需补取该字体 `latin-ext` woff2 入 `assets/worldviews/fonts/` 并加 @font-face（unicode-range），否则该字符回退系统字体。**TODO**：扩展拉丁需求出现时再补，不预取以保持资产精简。
- **IBM Plex Sans 为变量字重单文件**：normal 100–700 由一个变量 woff2 承载（`IBMPlexSans-Variable.woff2`，@font-face 声明 `font-weight:100 700`）；italic 仅本地 400（W3 只在 400 用 sans 斜体）。若需 sans 斜体非 400 字重，需补取。
- **ruler 高度固定 284px**：刻度尺竖条为固定高，tick 用百分比定位；连续变量轴够用，但极端多 tick（>6）会拥挤——超出改用 ledger 列出。
- **results 页 A/C 暧昧**：三段式默认 A 填槽；若某篇"反转修辞"要求结构本身服从戏剧节奏（而非填进三段式），按 reuse_spectrum §3 results 行漂移 C 重建——这是 Stage F 必测点。

---

## 8 条统一机制自检（条条答到 = 这个世界立得住）
1. **单一压缩种子**：✓ vibe = "被批注、归档过的当代学术工作手册"这一个物件；所有元素从它长出。
2. **闭合 + 角色锁死字体**：✓ 三角色锁死——Spectral(display+serif) / IBM Plex Sans(text) / IBM Plex Mono(档案 utilitarian)，全本地 woff2。
3. **闭合 + 配给制调色板**：✓ `color-aliases` 把角色指向极少 hex；唯一彩色信号=`ox`，结构线=`arc`，物理上用不出第 N+1 色。
4. **一个签名装置**：✓ "装订线 + 页边刻度尺 + 批注 marginalia（+ 档案折页标签）"一套四件，互相印证，嗓音页发力最重。
5. **固定 chrome 框**：✓ `.bind`/`.tab` + 上下 `.folio` + `.canvas`(main/margin) 坐标固定，逐页只换槽。
6. **统一深度法 + 形状法**：✓ 净纸+发丝+极轻暖灰投影三级 / 直角档案 radius=0，唯一曲线=酒红波浪批注。
7. **密度教义 + broken 诊断**：✓ medium-high + split-don't-shrink；broken 五条（装订线/folio 缺席、margin 空、酒红泛滥、裸图/自绘图、非 mono 元数据、圆角彩影）。
8. **生成式扩展律**：✓ §9 "any new X uses Y"——新页恒带 chrome、新块从 W3 词汇长、新强调=批注/酒红，没见过的页也属于这个世界。

---

## 反过拟合（如何适配不同论文结构 · 须证明案例 A（multi-study）＋案例 B（single）都能生成）
W3 不为案例 B（Grisanzio 单研究）过拟合，对案例 A（multi-study）同样原生适配——**因为"卷宗"隐喻天生能装多份子研究**：
- **多实验（multi-study）**：每个 study = 卷宗里的一个 **Folder**。`.folio` 的 `Folder NN — Section` 槽天然编码"Folder 02-A / 02-B"；`.tab` 索引标签 + `.dividers` 刻痕标记 study 边界；每个 study 复用 participants/results-plate 各一份，study 入口用 divider（罗马数字=Study I/II/III）。**多研究循环不需要新世界语法，只是卷宗多了几个 Folder。**
- **中介 / 调节 / 交互**：路径系数表 → `ledger`（标签—数值对，β/SE/p 右对齐 tabular）；中介/交互图 → `.plate` 裱论文真图；"机制如何解读" → `.note` 批注；候选机制裁决（3↔5、✗✓）→ B 类旋钮（reuse_spectrum mechanism 行）。
- **连续变量轴非年龄**：`.ruler` 默认年龄 4–25，但任何连续 IV（剂量、时间、刺激强度）都能用——改 `rlab` 与 tick 标签即可，刻度尺语义=连续测量，不绑定年龄。
- **更长结构（讨论/限制/贡献多页）**：limitations/summary 走 B 旋钮（条目数）；alt-explanation/contribution 走 C-craft（决策树/排除逻辑从 W3 语法生成）。
> 红线：W3 是"菜单样例"非"每篇必换"；serious 场合默认 #0 完全正当；世界观由人在选择仪式拍板，L3 只供候选（见 `_index.md` / `creative_stance`）。
