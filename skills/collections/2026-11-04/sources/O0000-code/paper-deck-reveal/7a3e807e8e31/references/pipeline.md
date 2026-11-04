# pipeline：论文→成片的端到端工序

> **何时读我**：开工一篇新论文时先读我建立全局工序观；卡在"逐页 MD 写好了、怎么变成 `index.html` 里的 `<section>`"时读 §2 装配映射；问"哪步先哪步后 / render-QA 跑几次 / 改成片怎么不互相破坏"时读 §1/§3/§5。
>
> 我是 hub，把各 reference 串成一条**可跑的流水线**。具体"怎么写 MD"看 `paper_decomposition.md`，"页型 CSS 长什么样"看 `page_types_and_layout.md`，"验收查什么"看 `render_qa.md`——我只负责把它们排进正确的顺序与交接。

## 0. 一句话工序

论文 →〔判结构〕→ 逐页 MD 文字稿 →〔装配成 HTML〕→ **render-QA #1** →〔写讲稿装入 notes〕→ **render-QA #2** →〔交付前正确性门〕→ 离线投影就绪成片。

工序是**串行主干 + 一处三分叉**。主干顺序是硬的——下面 §1 解释为什么不能乱序。

## 0.5 第二入口：已有逐页 MD / 非论文材料（直接装配）

输入判别：若用户拿来的不是论文，而是**已成形的逐页 MD 文字稿**（或已整理好的其他材料），跳过〔判结构〕与 `paper_decomposition.md` 拆解段，从「页型清单 →〔装配〕」起步——§2 判定表照用，§1.5 外观决策点照走，标 🖱 的页照常做交互识别。其后工序完全不变：render-QA #1 → 讲稿（路径 A/B）→ file→note 装入 → render-QA #2 → 三道把关。**正确性门按输入性质裁剪**：输入无统计内容则统计斜体 / 引用 DOI 子门自然空转；内容归因核实退化为「成片对输入材料忠实、不添改不润色」。不新建管线，只是换了进入主干的位置。

## 1. 依赖图（为什么是这个顺序，不是凑数的步骤）

```
论文 PDF/全文
  └─〔判实证结构：多 Study？单研究？〕                         → paper_decomposition.md
        ↓  先判结构再选模板——单研究硬套四段式 = 把一个研究切成假的多块（B2）
   逐页 Markdown 文字稿  ───〔页型清单：语义名↔data-template〕  → page_types_and_layout.md
        │   每页带：概念定义先行 / 被试展开 / 结果三层 / 统计照原文 / 标 🖱 交互页
        │
        ├──────────────────┬─────────────────────────────┐
   〔装配 HTML 成片〕      〔标🖱页→交互识别〕             〔增量点/节点表〕
   section_templates 复制   faithful（读材料 / 行为选择）    依赖 MD 的页序——
   填充 + theme/tokens/fonts → extract_stimuli(file→file)    页序一变，讲稿映射就要重对
   （D-⑫：无 build 脚本）   → interactive_template
        ↓                   ↓
   ┌──── render-QA #1（装配后）────────────────────────────┐  → render_qa.md / render_qa.mjs --phase 1
   │  逐页零溢出/零error/零断链/零坏图 + 零真实外链请求        │
   │  + 交互各态能推进/边界翻页/结果泄漏分档 + 独立打开       │
   └──────────────────────────────────────────────────────┘
        ↓
   〔讲稿〕：先问用户 路径 A（AI 起草可改稿）or 路径 B（用户自写）   → speaker_notes_method.md
        │  去 AI：写前 academic-voice-zh（装有则）→ 写后 humanizer-zh（缺则自装 op7418，见 speaker_notes §5）；check_notes_voice 必跑（两禁忌=0）
        ↓
   〔file→note 装入〕：replace_notes_from_md（只机械替换，修笔误是装入前人工过，不进脚本 D-⑮）
        ↓
   ┌──── render-QA #2（装入后）────────────────────────────┐  → render_qa.mjs --phase 2
   │  #1 全部 + speaker-view 分层 bullet 真渲染 + 一页一 aside │
   │  + 双屏同步双向镜像 + 焦点守卫按键断言 + 去 AI 禁忌兜底  │
   └──────────────────────────────────────────────────────┘
        ↓
   〔交付前正确性门〕                                          → paper_correctness.md
   统计斜体 lint + APA 引用 + 内容归因核实 + 图表审计 + 引用 DOI 核验(academic-ref-check) + 作者 bio 核实
        ↓
   离线投影就绪成片：index.html + interactive/ + assets/ + reveal/
```

**为什么这条线不能乱序**：
- **内容先于形式**（B1）：逐页 MD 是第一交付物，HTML 照它逐字落。先搭 HTML 再填内容，会让设计系统反过来挤压内容（该有的概念定义/被试字段被版面"容不下"而砍掉）。
- **讲稿依赖页序**：增量点、节点表、`<aside>` 装入全靠"第几页讲什么"。SadArt 实测——作者页一插，整体后移一位，讲稿映射全要重对。所以**页序定稿前不写讲稿**。
- **render-QA 必须夹在装配后、讲稿装入前后各一次**：#1 验静态（设计/溢出/图/离线），#2 验动态（notes 渲染/双屏/焦点）。只在末尾跑一次，会让装配期的溢出拖到讲稿都写完才发现，返工成本翻倍。

> **图里只画了 render-QA 与正确性门两道把关；验收落点上还有并列的第三道——设计评审（管"美 / 贴合"、有权打回重做），见 §3.5。** 三道职责不重叠，缺一道就漏一类问题。

**三分叉是并行的**：装配 HTML、交互识别、增量点三件事都只依赖"逐页 MD + 页型清单"，彼此不依赖，可并行推进，在 render-QA #1 汇合。

## 1.5 外观决策点（逐页 MD 定稿后、装配前 · 全片唯一换肤入口）

装配用哪套皮肤（世界观）与哪个强调色（accent），在这里一次定完——**全片只有这一个换肤入口**，装配后不再换肤（要换＝回到本节重走装配）。两层决策有先后：

1. **世界观（experimental · 默认跳过）**：默认 **#0 安静奢华**（现有 `theme.css`/`tokens.css` 资产本体），serious 场合直接用它、跳过选择仪式。仅当用户主动要求换整体气质时，才走 `references/worldviews/_index.md` 的选择仪式（渲染采样片、人眼拍板）。子系统为实验性能力。
2. **强调色（accent 四入口）**：① 问用户机构（查机构判定表）→ ② 用户自报 hex（走校验修正流程）→ ③ 从预设库选 → ④ 都不选则保持默认 `#8B0012`。详见 `references/accent_presets.md`；改色只改 `assets/tokens.css` 三行 `--accent*`（单一真源，见 §4）。

世界观决定整套皮肤（token/字体/组件语言），accent 只动强调色三槽；先定世界观、后定 accent（选非默认世界观时，accent 遵循该世界观 recipe 自带的色域约定）。

## 2. 装配映射：MD → `<section data-template>`（D-⑫，无 build 脚本）

**为什么不用 build 脚本**：pptx 类管线需要构建脚本（如 `deck_kit.py`），是因为 python-pptx 的产物**不可见**（二进制 XML，agent 改不动）。reveal 的产物**就是 HTML**——agent 直接写 `<section>` 更可见，改完真实渲染就能判（肉眼+Playwright）。引入 `build.py` 反而加一层 MD→HTML 的间接，每次微调要回去改脚本再重跑，比直接编辑 HTML 慢且不透明。所以**装配 = `section_templates.html` 复制填充 + 下面这张判定表**，不写 build 脚本。

**装配落点**：从 `assets/deck_scaffold.html` 起骨架（head 已链 tokens/theme/fonts，body 已配 reveal init + notes 插件 + 焦点 patch + nav），MD 的每个 `---` = 一个 `<section>`，按下表选 `data-template` + 子版式从 `section_templates.html` 取骨架填入，标 🖱 的页注入 iframe（表末行）。**判定全在这张表——它把"MD 形态 → data-template"这条唯一需要判断的映射固化下来；HTML 怎么复制填充不赘述。**

**装配末步 · 注入「页内审阅批注层」（每篇都带）**：成片装好后，① 跑 `scripts/inject_edit_ids.py <deck>/index.html` 给可批注元素打 `data-edit-id` + deck 根打 `data-deck-id`（无损幂等）；② 把 `assets/deck_edit_overlay.js` 拷进 deck 的 `assets/`；③ body 末加 `<script src="assets/deck_edit_overlay.js"></script>`。它**默认完全隐身、`file://` 零依赖、Shadow DOM 隔离，放映不受影响**；审阅者按 `e` 进审阅态 → 点元素 / 选文字写批注 → 跨页攒（localStorage 按 deckId）→ `a` 总览 → 复制 markdown（三层定位：`data-edit-id` ▸ 选择器 ▸ ≤16字文本锚）交给 Claude Code / Codex 落地、**复制即自动清空**。另有 **`t` 直接编辑态**：点任一「文本叶子块」就地改字、`Enter` 保存，**localStorage 无感持久**（按 deckId、加载自动套回、刷新不丢、零 picker、不必 Agent；要烧进 .html 文件则用工具里 `commitEdit` 的可选 FS 写回）。工具自身已套同款安静奢华皮肤（见 `design_spec` / `creative_stance`）。

**判定表（MD 标记 → data-template / 子版式）**：

| MD 里的形态 | → data-template | → 子版式（class，详见 page_types_and_layout） | 判据 |
|---|---|---|---|
| 文件首页（标题+作者+刊名+汇报人） | `cover` | `.cover` | 全片唯一 |
| 章节分隔（罗马数字 + 中文章名） | `section` | `.section-divider` | MD 里的一级章标题 → 一张分割页；**分割页数 = 实际章数，不照规划**（D-⑨） |
| **概念定义段**（"X 是什么 → 怎么测"） | `content` | `.info-list` 或定制版式 | 概念定义先行是命脉（B3），单独成页、深度靠分页承载、绝不削减 |
| **被试段**（招募/排除/N/年龄/性别/平台/报酬/预注册/功效） | `content` | `.exp-method`（`e-funnel` 漏斗 + `e-meta` 三列人口学） | 罗列型信息用"标题+信息行/小表"，**绝不一排等宽卡**（C1） |
| 现象/对照（claim→例子，或两三栏并列） | `content` | `.phenom-panel` / `.compare` / `.tri-plain` | 真并列才用卡；递进关系用 `.flow` 横向箭头不用并列卡（C2） |
| 假设/逻辑链 | `content` | `.rq-slide` / `.hyp-chain` | — |
| 实验设计骨架 + 变量表 | `content` | `.var-table` / `.des-grid`（新增变量=焦点行） | — |
| **结果页**（结论→分析→解读 三层 + 图） | `figure` | `.figure.result`（统计方法→数据+大图→结论 `rv-concl`） | 结果三层结构（B5）；图给足空间、统计量分组不贴边（C7） |
| 纯表格（多行对照数据） | `table` | `.content.table-slide` | 横向 hairline、表头近黑、关键行 `tr.hl` 淡红底 |
| 纯大图 + 读图提示 | `figure` | `.figure`（`.read-hint` 左红边） | 每图配"替听众读图"一句 |
| **标 🖱 的交互页** | `interactive` | `.interactive-slide` + `data-state="iframe"` | 注入 `<iframe src="interactive/<name>.html">`；交互内容走 file→file（A1） |
| 末页（谢谢） | `closing` | `.closing` | 复用 cover 气质 |

**装配 gotcha**：
- 标 🖱 页的 iframe `src` 是**相对 index.html** 的路径（`interactive/expN.html`）；交互 HTML 自己 `@import "../tokens.css"` + `../assets/fonts/fonts.css`（注意是 `../`，因为它在 `interactive/` 子目录）。路径写错 = render-QA #1 的断链/坏图报警。
- **每个交互引各自唯一命名的 stimuli 文件**：模板的 `<script src="_stimuli_REPLACE.js">` 是占位名，复制进 `interactive/` 后必须按交互改成唯一名（`_stimuli_exp1.js` / `_stimuli_exp2.js` …），`extract_stimuli.py --out` 也按交互产出同名文件。多交互 deck 若都沿用单数 `_stimuli.js`，会**抢同一个文件**、彼此覆盖数据（装配期实测踩到）。
- 交互页标题要**对齐内容页**（同字号+红线），别让 iframe 页的标题比正文页矮一截（SadArt R8 返工点）。
- `data-state="iframe"` 是**焦点管理的触发属性**——少了它，进交互页方向键不会聚焦 iframe，到边界翻不动。装配时务必带上。
- 交互依赖 `assets/interactive_template/` 里的 `speaker_sync.js` + `iframe_nav.js`（交互 HTML 以 `../assets/interactive_template/*.js` 引用）——装配时这一层必须从 skill assets 拷进 deck（见 §4 布局），漏拷 = 双屏同步与边界翻页全废。
- **编码与主题两条陷阱（逮不住会整页中文乱码 / 整类页型失样）**：写真实汉字、**绝不 `\uXXXX` 转义**；项目里并存多套同名 `theme*.css` 时，**grep 确认 `<link>` 指向含本片全部页型类、token 命名同源的那套**。两条的完整检查与判据见 `render_qa.md` B.2（此处只点一句、不重复）。

## 3. render-QA 落点（两次，对应 §1 图）

详清单见 `render_qa.md`，脚本见 `render_qa.mjs`。这里只说**落点与命令**：

- **#1 装配后**：`node scripts/render_qa.mjs --deck <deck> --phase 1`。此时讲稿未装入，跳过 notes/双屏检查（否则全报 notes 为空假阳性）。盯：溢出、坏图、断链、真实外链请求、交互推进/边界/结果泄漏。
- **#2 装入后**：`node scripts/render_qa.mjs --deck <deck> --phase 2`。复跑 #1 全部 + notes 分层 + 双屏同步 + 焦点。
- 脚本**只报问题不改码**（输出 `_render_qa/render_qa_report.md`），喂下面的 audit 闭环。有 P0/P1 时脚本非 0 退出，便于判停。
- **参数化**：换论文时按 `render_qa.md`「泛化」节填 `--interaction-config`（chrome 选择器 + 结果信号词 + 双屏频道名随论文变，别用 SadArt 默认硬扛 Grisanzio）。

## 3.5 三道把关：设计评审 · render-QA · 正确性门（设计评审有权打回重做）

§3 的 render-QA 只兜"崩 / 溢出 / 断链"，但**"够不够好、贴不贴合这篇"它测不出来**——那要靠**设计师的眼**。所以验收落点上是**三道并列、职责互不重叠**的把关，缺一道就漏一类问题：

| 把关 | 职责（管什么） | 落点 / 依据 | 产出 |
|---|---|---|---|
| **设计评审 SubAgent** | **美 / 贴合**：够好吗 · 雷同吗 · 焦点清楚吗 · 贴合这篇吗 | 渲染成片，用设计师的眼逐页挑刺（`creative_stance.md` §6） | 设计问题清单 + **有权打回重做** |
| **render-QA** | **崩 / 溢出 / 断链 / 不同步 / 结果泄漏** | `render_qa.md` / `render_qa.mjs`（QA #1/#2；**脚本实现的是 A/C/D/E/F 各节，A.2 版面量度、A.3 设计硬闸、B.2 源码静态核目前是人工清单**——覆盖度表见 `render_qa.md` 头部） | 渲染问题清单 |
| **正确性门** | **统计 / 引用 / 真图 / 归因** | `paper_correctness.md`（交付前） | 正确性问题清单 |

**设计评审 SubAgent 是这次复盘最该补的那道闸**：纯 skill 跑完没人挑、初稿即终稿，而"在这里能做好"靠的正是"有人当场逐页挑错"。这道节点把**"用户在环逐页挑错"工程化**——专设一个 SubAgent，唯一职责是扮演"最挑剔的评审"，用设计师的眼（够好 / 雷同 / 焦点 / 贴合）逐页挑刺，**有权打回重做**（不是给建议，是判不合格、退回精调）。它与 render-QA、正确性门一样把问题清单喂进 §5.3 的 audit-then-execute 闭环，但 rubric 是**设计品味**，不是渲染正确性、也不是科学正确性。注意分工边界：A.3 那三条设计硬闸（缺 `<img>` / 自绘数据图 / tokens 外造色）**目前没有脚本实现——它们就是设计评审这双眼睛的活**（`render_qa.md` 头部覆盖度表列明了脚本实现到哪一节）。别指望 QA 脚本替你拦住一张假装数据的 SVG：能判它的只有人（或扮演人的设计评审 SubAgent）。

**落点**：装配出成片后即可起设计评审（此时设计已可见，与 render-QA #1 同期）；讲稿装入、版面若有动，再复评一次。打回 → 回装配/精调 → 再渲染 → 三道把关再走，循环至三道全过。

**修完回灌出厂模板**：三道把关跑在**成片**上，而成片的 `theme.css` 只是 `assets/theme.css` 的一份拷贝——**设计评审挑出的通用缺陷，修完必须回灌 `assets/theme.css`**；只有这一篇的专属扩展（`page_types_and_layout.md` §6 授权）留在成片。判别看落点：**改在通用选择器上＝出厂缺陷，改在本篇自创的 class 上＝成片扩展。** 且**验收载体取出厂模板、不取成片**——成片自带已修副本，拿它验证永远绿，模板缺陷则永久隐形。本 skill 自己踩过：一整趟设计评审的 11 处通用修复只落进 demo、从未回灌，出厂模板的表格页因此一直缺顶线（`design_spec` §1D.4 / 翻车11 / §7 清单三处都写死的规则），而每次验证都用 demo，于是没有一次发现得了。

## 4. 最终 deck 文件布局（装配产物落这里）

```
<deck>/
├── index.html              # 单文件主成片：可见 slides + <aside class="notes"> + iframe 引用
├── tokens.css              # 设计 token 单一真源（:root 变量；从 skill assets 拷入）
├── theme.css               # 设计系统（@import "tokens.css"）
├── interactive/            # 交互组件，每个单文件 HTML + 各自唯一命名的 stimuli
│   ├── <name>.html         #   @import "../tokens.css" + "../assets/fonts/fonts.css"
│   ├── _stimuli_<name>.js  #   每个交互一份、命名唯一（extract_stimuli.py --out）
│   └── ...
├── assets/
│   ├── fonts/              # Inter + Fraunces woff2 + fonts.css（从 skill assets 拷入）
│   ├── reveal_focus_patch.js   # 焦点守卫 self!==top + 进交互页聚焦 iframe + {revealNav} 转发（拷自 skill）
│   └── interactive_template/    # 交互运行时脚本，随交互一起拷入（缺则双屏/边界全废）
│       ├── speaker_sync.js #   跨窗口 BroadcastChannel 同步层（交互以 ../assets/interactive_template/ 引用）
│       └── iframe_nav.js   #   方向键边界翻页转发
└── reveal/                 # 本地 reveal（dist + plugin/notes），从 skill assets 拷入——离线放映结构保证
```

**为什么要 `assets/interactive_template/` 这一层**：每个交互 HTML 以 `../assets/interactive_template/speaker_sync.js` + `iframe_nav.js` 引用双屏同步与边界翻页脚本。装配时若只拷 `fonts/` 不拷这一层，两个脚本断链 → 交互的双屏同步与边界翻页全废，且 render-QA 双屏测试也无从跑起。装配时从 skill 的 `assets/interactive_template/` 把这两个脚本拷进 deck（交互模板 HTML 本身在 `interactive/`，脚本在 `assets/interactive_template/`——两个目录，别混）。

**为什么 tokens.css 在根、交互 `@import "../tokens.css"`**：单一真源（D-④）。SadArt 实测交互 `:root` 硬抄 deck token、`--accent-tint` 值已漂移（F3 vs F1）。抽出 tokens.css 后，换强调色一处改全局生效（deck + 所有交互同步），否则要改 N+1 处。装配时从 skill 的 `assets/tokens.css` 拷到 deck 根，theme.css 与每个交互都 `@import` 它，**绝不另抄变量**。

**reveal/ 与 fonts/ 直接从 skill assets 拷**（D-⑬）——它们已内置在 skill 里，装配只 copy，不跑任何 localize 脚本（脚本会跑失败；内置不会）。这让"零 CDN 离线"成为**结构保证**而非工序纪律。

## 5. 贯穿纪律（跨工序、每步都守）

### 5.1 改前备份（G1）

每次改成片**之前**，先 `cp index.html index.before-<change>.html` 备份，并把回滚命令记在手边（`cp index.before-<change>.html index.html`）。skill 是给用户对**新论文反复跑"审到精调"**的——迭代里一旦丢基线，"回滚"就退化成"凭记忆重写"，而记忆恰恰漏掉那些当初靠反馈挣来的细节。备份成本是一次原子拷贝，不备份的成本是 10 秒回滚 vs 一小时重建的差。**改动看着小也要备**——小改动备份零成本，改动比预期大时（正是需要备份时）已经来不及。案例 A 的构建期决策日志（内部记录·未随发布）里 `.before-{focusfix,notes,notes2,userscript,deslang,sync}.html` 一路备份就是这条的实践。

### 5.2 单文件 deck 三层分离编辑（G2）

`index.html` 是单文件，但承载**三个可独立编辑、互不污染的关注点**：

| 层 | 是什么 | 谁改它 |
|---|---|---|
| **可见层** | `<section>` 里的 slides 内容/版式 | 装配、设计精调 |
| **notes 层** | `<aside class="notes">` | 讲稿装入（replace_notes_from_md） |
| **交互层** | `<iframe>` 引用的 `interactive/*.html` | 交互组件开发 |

**铁律：改一层不碰另一层。** SadArt 决策日志每条都标"只动 X 未碰 Y"——"只动 `<aside>` 未碰可见版面"、"只改可见幻灯/交互、备注后由用户脚本整篇替换"。这条是 **audit-then-execute 能在单文件 deck 上成立的前提**：能"只改设计不动内容""只换讲稿不动版面"，靠的就是三层物理隔离。修可见层溢出时手滑改了 notes 文本，会让讲稿偏离用户原文（违反"绝不润色用户原文"E5）。

### 5.3 audit-then-execute 闭环（G3，流程本身要交付给用户）

```
构建/改版 → Playwright 逐页渲染(render_qa.mjs) → 多并行审核 Agent 按 rubric 出问题清单(不改码)
  → 主 Agent 用 ground truth 校验(去伪正、校页号漂移) → 汇总成统一修复方案
  → 执行 Agent 按方案统一修复 → 再渲染再审 → 循环至 0 P0/P1
```

**为什么 audit 与 execute 必须分两阶段**：两者要的是相反的心智——audit 要对抗性找茬（"哪里错了，哪怕我还不知道怎么修"），execute 要建设性收敛（"什么最小改动能修掉，且不破坏已工作的"）。同一遍里又找又修，会让 agent 把不会修的问题合理化掉（找到=多干活）、把没诊断清的问题抢着改（决定=有进展感）。问题清单（render-QA 产物）持久化为 audit 的可检查计划，修复 diff 可逐条对账。

**ground truth 校验（G4，信成片不信规划）**：审核以**渲染后的成片**为准。报告/规划说的页数、计数与成片不符，一律以成片为准——SadArt 规划说"6 分割页"、成片实际 4 个 `data-template="section"`，信成片那个。主 Agent 这一关专门抓"两个独立审核 Agent 共享的盲点"（都信了规划页数）——各自独立的审核并不能互相兜底，共享的错误前提得靠一道专门回头核对原件的交叉验证来兜。

### 5.4 macOS / zsh 渲染坑（G6）

`file://` 路径用绝对路径；macOS 自带无 `timeout` 命令（别在脚本里用）；空 glob 在 zsh 下会报错断链（拷文件前确认源存在）；Playwright 从 deck 目录或其父目录解析（`createRequire`），别假设全局装了 playwright。

---

## 泛化：普适 vs 每篇填充（含 Grisanzio 自检）

**普适（任何 paper-deck 不变，照搬）**：
- 工序主干顺序（判结构→MD→装配→QA#1→讲稿→装入→QA#2→正确性门）与"内容先于形式""讲稿依赖页序""QA 夹两次"三条排序理由。
- "无 build 脚本、靠 section_templates 复制填充"的判定法（判定**表的列结构**普适：MD 形态→data-template→子版式→判据）。
- 文件布局（index.html 根 + tokens.css 单一真源 + interactive/ 子目录 `../` 引用 + `assets/interactive_template/` sync/nav 脚本随交互拷入 + reveal/fonts 拷自 skill）。
- render-QA 两落点 + 命令形态 + 只报不改 + 喂 audit 闭环。
- 三条贯穿纪律：改前备份、三层分离编辑、audit-then-execute + 信成片不信规划。
- 三道把关分工（§3.5）：设计评审（"美 / 贴合"、**有权打回重做**）· render-QA（"崩 / 溢出 / 断链"）· 正确性门（"统计 / 引用 / 真图"），职责不重叠、共喂同一 audit 闭环——设计评审把"用户在环逐页挑错"工程化，这道闸普适、照搬。

**每篇填充（参数槽，绝不写死）**：
- **判定表的"行"会增删**：~7 一级页型是 SadArt 落地的菜单**不是上限**（D-⑯）。新论文的新论证结构触发新页型（Grisanzio 要 AIC 模型比较页、机制证伪卡 3✗→1✓，SadArt 判定表里没有），装配时往判定表**加行**。
- **页数 / 分割页数 / 交互数**：照实际章节与论证结构，不照任何规划数字（D-⑨）。
- **交互文件名与个数**：SadArt=`exp1-4 + mediation`（5 个 faithful）；新论文随交互识别结果定。
- **交互模板**：只有一种模型——faithful（零结果，§0）。两个 faithful 模板按范式选：`faithful.html`（读材料→测量，SadArt）/ `faithful_choice.html`（行为选择，Grisanzio）。（旧 experiential 揭示结果模式已废弃。）
- **render-QA 参数**：chrome 选择器 / 结果信号词 / 双屏频道名（`--interaction-config`），见 render_qa.md。
- **强调色 / 英文字体 / stimuli 全局名**：走 tokens.css 与 stimuli 参数槽。

**Grisanzio 自检（案例 B 端到端验证）**：① 单研究 → 判结构走"单研究降级模板"，装配判定表里**不出现"逐实验循环"**，被试段仍是 `.exp-method`（漏斗结构普适）✓。② 结果是"按因变量(效价选择/观看时长)×按分析层级(整体→年龄交互→机制证伪)"展开 → 判定表**加两行新页型**（AIC 模型比较页、机制证伪卡），证明判定表"行可增删"是真支持的，不是 SadArt 四段式硬套 ✓。③ 交互是 faithful（行为选择范式，注入 `faithful_choice.html`，零结果）→ render-QA #1 的结果泄漏检查一律拦截（任何态都不许出现年龄曲线/均值——那些归结果页，且拦截"你像 X 岁组"个体归类桥接）✓。④ 6 作者并列一作 → 作者页 schema 参数化（在 paper_decomposition）+ 引用 DOI 核验门更吃重，但**工序顺序不变**（正确性门照样在末尾）✓。⑤ 文件布局/备份/三层分离/audit 闭环完全不变——这些是工序骨架，与论文范式解耦 ✓。**SadArt→Grisanzio 两点连成的线，确认工序主干普适、判定表行随论文增删、render-QA 走参数。**
