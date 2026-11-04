# render-QA：deck 渲染验收清单

> **何时读我**：装配出 `index.html` 后、把演讲稿装入 `<aside>` 后，各跑一次 render-QA（落点见 `pipeline.md` 的 QA #1 / #2）。审核成片、查"渲染对不对"、查溢出/断链/双屏不同步/焦点丢失/结果泄漏时读我。
>
> 这是**产出 deck 的验收**，不是 skill 自己的 eval。脚本 `scripts/render_qa.mjs` 是本清单的可执行实现——清单定义"查什么"，脚本定义"怎么查"。
>
> ⚠ **脚本覆盖度不是 100%——先看这张表，别以为跑绿了就过了**。本清单里**已脚本化**的是：A 溢出/坏图/控制台 error/断链、B 离线纯净、C 交互推进 + 边界翻页 + 结果泄漏 + 个体归类桥接、D notes 分层 + 一页一 aside + 两条去 AI 禁忌、E 双屏同步 + 焦点、F 独立打开。**尚未脚本化、目前全部由「设计评审」那道把关人工核**（`pipeline.md` §3.5 / `creative_stance.md` §6，有权打回）的是：**A.2 版面纪律四量度**、**A.3a 三条设计硬闸**、**A.3b 灰度红点 ≤3**、**B.2 两项源码 grep**（`\uXXXX` 乱码 / `<link>` 主题）。这四节写的是**判据与量法**（人工照着做即可，B.2 就是两条 grep 命令），**不是脚本已实现的功能**——脚本化是 **v1.1 候选**。各节内另有注。**在此之前，A.3a 那三条 P0 硬闸没有任何机器会替你拦——它们是人的责任。**
>
> **跑前两条 quickstart（环境项，省得卡住）**：
> 1. **Playwright 解析**：脚本默认从 deck 目录 `require` playwright。新 deck 没装时，要么 deck 目录 `npm i playwright`，要么 `--playwright <任一已装 playwright 的目录>` 指过去，并设 `PLAYWRIGHT_BROWSERS_PATH`（macOS 浏览器缓存常在 `~/Library/Caches/ms-playwright`）。
> 2. **整轮 QA 可能 >10 分钟，建议后台跑**：带 viewing-time 倒计时的交互（行为选择范式每 trial 最多 ~10s）会把交互推进段拖长（整轮约 5–10 分钟）；前台 Bash 10 分钟上限会打断。**后台跑（如 Claude Code 的 `run_in_background`；其他环境用等价的后台任务机制）、回来读报告**。好在静态溢出/断链/CDN 在截图阶段（前几十秒）就出，不必等交互走完才看静态问题。

## 为什么需要它（不是 deck-craft 的复制）

deck-craft 的 deck 是单层 PDF，`render_qa.py` 截图比对就够。本媒介是 **reveal 主放映 + iframe 交互 + speaker-view 三件套**，故障面多一个量级：iframe 里跑着独立 JS、双屏靠 BroadcastChannel 跨窗口同步、方向键焦点要在主窗口和 iframe 之间正确交接。这些只在**真实渲染**里才暴露——硬要求：改完版面靠想象判断必漂移，必须 Playwright 渲染再判。

人眼看不出的故障（DOM 溢出 2px、iframe 焦点被预览实例抢走、speaker view 里 bullet 塌成一行、某交互态泄漏了论文结果）正是 render-QA 要兜的底。

## 验收分两道（对应 pipeline 的 QA #1 / #2）

**QA #1（装配后）** 验**静态成片**：设计/溢出/图/离线。此时讲稿可能还没装入，notes 层先不查。
**QA #2（讲稿装入后）** 复跑 #1 的全部 + 追加 **notes 层 + 双屏 + 焦点**：speaker view 分层 bullet、双屏同步、方向键焦点。

两道用同一个脚本、不同 `--phase` 开关。把 notes/双屏检查放 #2 是因为它们依赖 notes 已装入；提前到 #1 会全报"notes 为空"的假阳性。

---

## A. 逐页静态核验（QA #1 + #2 都跑）

驱动 reveal 逐页 `Reveal.slide(i)`，每页截图 + 抓 DOM 指标。判定：

- **零溢出**：每个 `.slides section` 的 `scrollHeight - clientHeight ≤ 2px` 且 `scrollWidth - clientWidth ≤ 2px`。留 2px 容差是抗亚像素抖动，不是放水——真溢出都是几十上百 px。**溢出是本媒介头号返工源**（内容比版面多、投影下限 25px 压不下去），逐页报页号。
- **零控制台 error**：`page.on('console')` 收 `type==='error'`。iframe 里的 error 也要收（见 D）。
- **零断链**：`page.on('requestfailed')` 应空。`file://` 下任何 404 都是路径写错或资源没拷进去。
- **零坏图**：`img.complete && img.naturalWidth===0` = 加载失败。文件名可信度低（图号≠文件号，见 `paper_correctness.md`），坏图常是路径漂移。

**gotcha**：截图前必须等 `Reveal.isReady()` **且** `document.fonts.ready`。字体未就绪就截图，量到的是 fallback 字体的行高，溢出判定全错。每页 `Reveal.slide(i)` 后留 ~600–850ms 给过渡动画落定，否则截到半透明中间帧。

**gotcha**：reveal 的缩放（`maxScale`/`minScale`）会让 `getBoundingClientRect` 带缩放，但 `scrollHeight/clientHeight` 是布局像素、不受缩放影响——**用后者判溢出**，别用 rect 宽高。

## A.2 版面纪律的 DOM 量化核验（QA #1 + #2）—— 上一轮评审漏掉的维度，必须能"量出来"

溢出/坏图/断链是"硬故障"，但**"考究 = 可测量的精确"**那一档（对齐、等距、留白、同构）以前只靠眼睛看、被上一轮评审漏过。这些都能用 DOM 量。`getBoundingClientRect` 在这里**可以**用（要的是元素间相对几何关系，缩放对所有元素一致、比值不变；只在判"是否溢出"时才必须避开 rect）。逐项判定：

- **横贯带右缘对齐主内容右缘（dL/dR ≤ 1px）**：焦点带/注释带/读图提示（`.callout`、各 `*-concl`/`*-band`、`.read-hint`、`.footnote-line` 一族）的左右缘，应与同页主内容容器（其所在 `.slide-body` 或上方表格/卡片网格）的左右缘对齐。取两者 `getBoundingClientRect()`，断言 `|left差| ≤ 1px` 且 `|right差| ≤ 1px`。**右缘没对齐（带在中间就停）几乎都是通用类残留的 `max-width` em 上限**（design_spec §2 翻车9）——命中即报"带宽不对齐"，并指出该类的 max-width 应改 `none`。
- **相同关系 = 相同间距**：同一页里"标题→正文"的间距、"区块→区块"的间距应各自一致。对一页内重复结构（如 `info-list .row`、`ev-row`、`subj-line .si`、多个 `.h2sub`+其后段落），量相邻同类元素的垂直 gap（后者 `top` − 前者 `bottom`），断言同类 gap 的极差 ≤ 2px。**层级不倒挂**：区块内 gap < 区块间 gap。不等距的根因常是 `space-between` + 子元素 margin 混用（design_spec §2 翻车5），报出后定位到该容器。
- **无底部大片留白**：量每页最末可见内容元素的 `bottom` 与 `.slides section` 内容区 `bottom`（减去底部 padding）的差。差值过大（如 > 内容区高度的 ~18%）且该页不是 cover/closing/section-divider 这类有意留白页 → 报"底部大片留白"，提示内容应居中/撑满或卡片按内容缩小（design_spec §1C / §2 翻车4）。**注意参数化**：阈值是启发式，cover/divider/closing 白名单豁免，别对有意留白的页假报。
- **同类页同构**：把同名平行页归组（各实验的"目的/设计/结果"——用 `data-template` + 页内主导子版式 class 聚类，**不写死"4 个实验"**，遍历得到 N）。同组页应共享同一套顶层子版式 class 集合（如各结果页都含 `figure result` + `rv-method` + `a-results` + `rv-concl`）。某页缺了同组共有的 class、或独有一个别页没有的布局 class → 报"同类页不同构"（design_spec §1B / §2 翻车3），列出差异 class。这条直接兜住"逐页处理、改完一页就交付"的返工源。

**为什么放这里**：这四项是 design_spec §7 检查清单里"间距/对齐/版面"那几条**可机器化的量法**——清单定义"查什么"，本节定义"怎么量"。它们是 P1（影响"考究"观感，非阻断放映），报进同一份问题清单喂 audit 闭环。**参数化**：同构聚类的组数/页型、留白豁免白名单、间距极差容差都随论文，不写死 SadArt 的 4 实验。

> ⚠ **实现现状**：这四量度 **`render_qa.mjs` 尚未实现**（v1.1 候选）——本节是**给人用的量法规范**，不是脚本已有的功能。今天由**设计评审**那道把关执行（`pipeline.md` §3.5）：在 Playwright/DevTools 里按上面的判据取 `getBoundingClientRect()` 实测，或至少逐页人眼核 `design_spec §7`「间距 / 对齐」组。**别等脚本报——它不会报。**

## A.3 设计专项核验（QA #1 + #2）—— 复盘最致命的错因，与 paper_correctness 的科学正确性门互补

A/A.2 兜的是"崩 / 溢出 / 不齐"这类**渲染与版面**故障；本节兜**设计层翻车**——上一轮复盘里最致命、最该一票否决的那类。它与 `paper_correctness.md` 的真图/造色门**互补不重复**：那道门管"科学上不假"（数据来源真、统计照原文），本节从**渲染成片**侧再设一道闸管"设计上不翻车"。

**A.3a 三条设计硬闸（命中任一即判验收失败 · P0 一票否决，不进可累积的 P1 清单）**

- **有没有 `<img>`？** 结果页 / 范式图 / 任何"看起来像论文原图或数据"的页面，必须以真实 `<img>`（论文原图 / 真实数值表）承载。整片 `<img>` 计数为 0、而结果/figure 页却有"图"——几乎必是**自绘涂鸦冒充原图**（复盘三铁证之首：初版全篇 0 张 `<img>`、核心结果页是手画两点直线 SVG）。
- **有没有自绘"数据图"？** 屏幕上任何"看起来像数据"的曲线 / 散点 / 趋势线，若不来自论文真图或真实数值表即违规。典型特征：结果/figure 页里用 `<path>` / `<line>` 画两点直线、手描曲线冒充"随龄上升/下降"。版权受阻的刺激图（如 IAPS）→ 用**明确标注"示意"的占位 / 抽象替身**或诚实流程示意，**绝不**用两点直线假装数据。
- **有没有自造数据语义色？** 一旦自绘图就被迫造色——把金 `#C8A24B` / 蓝 `#5B7FA6` / 绿 `#3E7C5A`（正/中/负这类）引进本应"红点睛 + 中性"的克制画面（复盘铁证：自绘图是因、破色是果）。扫成片是否出现 tokens 色域之外的**饱和数据语义色**（非 `--accent*`、非中性灰阶）。

> **例外（唯一 · 本就不在本闸射程内 · 由 SSOT 裁）**：**原图确不可得**时（`paper_correctness.md` Gate 5 ⑥ 的路径表全数受阻／版权／无逐图来源），**诚实标注的结构示意**（"示意复刻 · 非原图"）是**授权回退**——判准见 **`paper_correctness.md` Gate 5 ⑦（真图纪律的 SSOT）**；"能不能画"属科学域、由它裁，本节是复述、遇 ⑦ 退为指针（`design_spec.md` 附录 authority 表）。
> **读本节第二条时务必看清**："手描曲线**冒充**'随龄上升/下降'"禁的是**冒充**——无诚实标注，或读得出论文没印过的数值。带 ⑦ 的诚实标注、且不发明数字的**同一物理产物是合规的**（⑦ 明文授权画 the age-trend shape / the bar comparison，且要求用论文的数据语义色——那不是"自造色"，恰是本节第三条要保护的东西）。
> **验收动作（命中疑似自绘数据图时按序问，别直接判 P0）**：① 原图**确不可得**吗（⑥ 的路径表画出来了、且全数受阻）？② "示意复刻 · 非原图"类**诚实标注在位**吗？③ 图上**读不出**论文没印过的数字（无刻度值／数据标签／坐标）吗？——**三条全满足＝放行**并在问题清单记一条"已按 ⑦ 放行"；**任一不满足＝P0**。**刺激替身另判**：它不编码数据，故一律不给金/蓝/绿（`creative_stance.md` §2 L1）。

> **为什么是硬闸不是 P1**：这类错"科学上空心、设计上破色"，且渲染/版面检查全过也照样翻车（一张假数据图可以零溢出、零 error、对齐完美）——必须独立成一道**命中即否决**的闸。
>
> ⚠ **谁来执闸（读清楚，这里最容易误以为有机器兜底）**：**这三条目前全部由「设计评审」人工核**（`pipeline.md` §3.5、`creative_stance.md` §6，**有权打回**）。`render_qa.mjs` 对这三条**零实现**——它只判**坏图**（`img.naturalWidth===0`），**没有 `<img>` 计数闸，也没有 tokens 外饱和色扫描**（两者均为 **v1.1 候选**）；而"这张 SVG 是不是在假装数据"本就是语义判断，机器判不了。**脚本不产出本节的候选，跑绿 ≠ 过闸。** 人工核的材料是现成的：脚本已把每页截图逐张写进 `_render_qa/`（`slide_NN.png`），设计评审看图 + 读成片源码即可执这三条。**本 skill 就是被"agent 自绘假数据图活过 5 轮"逼出来的——那 5 轮里也没有任何机器在拦。这道闸的承重构件是人，不是脚本。**

**A.3b 灰度红点 ≤3（P1 · 红色克制的可测核验）**

把整页**转灰度**后，原本的品牌红强调会塌成深色"点"。判定：每页红点（红色像素簇）**≤3 个，且都落在"最该看处"**（焦点统计量 / 关键结论 / 唯一钩子）。超出 3 个、或红点落在**普通标签 / 普通强调**上 = 红色过量，报 P1。这是 `design_spec` 颜色纪律（红只点睛 / 无实心红块 / 每页 ≤1 处粉）的渲染态核验；"最该看处"是参数（随页面焦点，cover/结论页的钩子可豁免到该页唯一焦点）。

> ⚠ **实现现状**：**目前由设计评审人工核**——脚本**已**逐页截图到 `_render_qa/slide_NN.png`（这步是现成的），但**"去饱和 + 红通道阈值"的红色簇计数与定位未实现**（v1.1 候选）。人工核照 `design_spec §7`「克制」组做：把截图转灰度（任何看图工具都行）、数深色点、看落位。**脚本不报本条。**

**gotcha（审阅批注层导出核验 · 血泪教训）**：验证"复制到剪贴板是否产出正确 markdown"时，**绝不用 `navigator.clipboard.readText()`**——自动化 / headless 下该调用会**无限挂起**（实测卡死 2 小时）。改读页面暴露的钩子 **`window.__deckEditLastExport`**（即将写入剪贴板的字符串），或断言 `navigator.clipboard.writeText` 被调用即可；顺带核内容安全：导出只含 `data-edit-id` / 选择器 / ≤16 字文本锚 / 诉求，**不得**出现整段正文。

**gotcha（`t` 直接编辑核验）**：测就地改字用 `window.__deckEdit` 钩子（`enterDirectEdit` / `beginInlineEdit` / `saveEdit`）驱动 + 读 localStorage `deck-edits::<deckId>` + 刷新后查元素是否自动套回（含行内 `<em>/<span>` 是否保留）；**绝不触发原生文件选择器**（FS 写回 picker 无法 headless 自动点、会挂——而默认保存走 localStorage、本就不弹 picker）。

## B. 离线纯净核验（QA #1）

- **无真实外链资源**：扫 `index.html` 与所有 `interactive/*.html`，只匹配**真的会发起网络加载**的外链——`src`/`href` 指向 `http(s)://` 或协议相对 `//host` 的资源，且跳过 HTML 注释行。**不再匹配注释里的裸字 `cdn`**：模板自带 "no remote dependencies / 离线" 这类**语义恰好相反**的良性声明，旧版裸字 `/cdn/i` 会把它误杀（自伤误报，REV_γ P2-1）。真正权威的判据是运行期 `page.on('request')` 收到的 `http(s)` 外链（`externalRequests` 应空）——静态扫只是装配期早筛。
- **零外部请求**：`requestfailed` 之外，再扫 `requests` 里有没有 `http(s)://` 协议的资源加载（DOI 文本里的 `https://` 是显示文本不算）。`file://` 应自给自足。

## B.2 装配源码静态核验：编码 / 主题链接（QA #1）—— grep 成片源码，装配期早筛

这两项是装配期的**源码级**硬故障，渲染前 grep 成片就能逮住；逮不住会让整页中文变乱码、或整类页型失样：

- **编码无 `\uXXXX` 转义乱码**：逐页 grep 成片源码（`index.html` 与所有 `interactive/*.html`），**绝不能出现字面 `中文` 这类 Unicode 转义**——写文件时一律按字面写**真实汉字**，绝不用 `\uXXXX`。一旦写成转义，页面会渲染出字面 `内容…` 乱码（复盘点名的最关键编码错）。判据：在 HTML 文本节点里 grep `\\u[0-9a-fA-F]{4}` 应为空；渲染后页面无字面 `\u` 乱码。
- **链接对了主题文件**：一个项目里若并存多套**同名** `theme*.css`（如同一项目内两份 deck 各带一套），成片 `<link href="theme.css">` 可能指向**错的那套** → 本片专属页型类（如 `density-band` / `model-ladder` / `fork-split` 一族）整页失样。落地前 **grep 确认 `<link>` 实际指向的那个 css**：① 含本片**所有**页型类（每个 `data-template` 子版式 class 都有定义）；② token 命名与本片一致（`--accent*` 不能与旧命名遗留（历史版本的机构名变量，如 `--pku*`）混——混了变量名就全表失效）。判据：对 `<link>` 指向的 css grep 本片每个页型 class 与 `:root`/`@import` 的 token 命名同源。

## C. 交互各态核验（QA #1 + #2）—— 本媒介核心，逐态截图

对每个 `data-state="iframe"` 的页，进 iframe 逐态推进、每态截图 + 三项判定：

- **能推进**：找到"下一步"控件点击后，iframe 状态确实变了（DOM 快照前后有 diff）。**判定不能依赖某个特定文本/进度选择器**——那是单篇填充（SadArt 用 `#btnNext`/`#progCap`，别的 deck 不一定叫这名）。脚本默认用一组 chrome 契约选择器，但**允许 `--interaction-config` 覆盖**；判"是否前进"用通用 DOM 快照 diff 兜底，选择器只是优先路径。
- **边界翻页协议在位**：推进到最后一态再点"下一步"，iframe 应 `parent.postMessage({revealNav:'next'},'*')`。脚本注入一个 message 监听器探针，确认收到了 `revealNav`，证明"到边界交还 reveal 翻页"这条链通。缺它 = 交互页方向键翻不动整个 deck。
- **零结果泄漏（普适，不分档）**：
  - **mode 怎么读（契约）**：交互模板在 init 时把运行时 mode 写到 `document.body.dataset.mode`。只有一种交互模型——faithful（§0），所以 `body.dataset.mode` **恒为 `faithful`**。脚本**穿透 iframe 读这个 DOM 属性**（`frame.evaluate(()=>document.body.dataset.mode)`），不靠源码 grep、也不靠脆弱的 `data-mode` HTML 属性。模板与脚本两边都把"mode 经 `body.dataset.mode` 暴露给验收器"当成显式契约。（已废弃的 experiential 模式不再存在——见 `interactive_components.md` §0/§2。）
  - **任何交互页一律拦结果**：**任何态都不许出现论文结果/均值/统计量/年龄结论**。这是 I-2 复刻型护栏——faithful 交互复刻被试当年所见，被试做任务时看不到结果，泄漏就破坏了"纯被试视角"。**没有"允许揭示结果"的放行档**（旧 experiential 放行已废弃）。脚本扫每态文本里的结果信号（`M =`、`p <`、百分比+"平均"、"显著"、年龄曲线/反转等），命中即报。**推进探针遇答题门（next 被 likert/forced-choice 未答禁用）时，先 autofill 一个未选中的必答控件再推进**，否则 gated 交互永远到不了末态、边界协议无从测（解不开则标 gated 而非假报 P0/P1）。
  - **绝不从听众输入反推个体归类**：即便让听众亲手做任务，也**绝不出现"你像 X 岁组 / 你的选择匹配某人群"这类把本场输入回代成归类结论的桥接**（早期祖先成片〔结构参考案例 3〕的 "Matches 4-5 year-olds" 正是越线，§2.1）。脚本扫"你像/你属于/匹配……岁/匹配……组"式桥接句，命中即报。
  - 信号词是**参数化**的——结果信号词随论文变（SadArt 是喜爱度均值，Grisanzio 是选负百分比/年龄曲线），别把 SadArt 的词表写死。

**gotcha**：进 iframe 用 `frameElement.contentFrame()`，不是再 `goto` 一遍 iframe 的 src。直接 goto 会脱离 reveal 上下文，`parent.postMessage` 的 parent 就不是主放映窗口了，边界翻页探针测不到。

## D. speaker-view / notes 核验（QA #2）—— 装入后才有意义

- **notes 分层 bullet 真渲染**：reveal 的 notes 是 `RevealNotes` 插件弹出的独立窗口/iframe，`<aside class="notes">` 里的 `<ul><li>`+嵌套必须在**真实 speaker view 里渲染成层级列表**，不是塌成一行纯文本。脚本打开 speaker-view（`reveal/plugin/notes/speaker-view.html` 或触发 `s` 键）、截当前页 notes 区、断言 DOM 里有 `aside.notes ul li`（且嵌套层 `li ul li` 存在时也渲出）。**E6 要求：notes 必须在真实 speaker view 渲染过才算完成**——只在主文档里 grep 到 `<ul>` 不算数，notes 插件可能没解析。
- **一页一个 `<aside>`**：同一 section 里两个 `<aside class="notes">` 会被 reveal 显示两次（去重过的就该恰好 1 个）。脚本断言每 section 的 `aside.notes` 数 ≤ 1。
- **两条去 AI 硬禁忌 grep（配额 = 0）**：notes 文本里不许有"不是…而是"族否定式排比、不许有 label:colon 内联标题列表（"方法很硬："这种）。这是 `check_notes_voice.py` 的活，render-QA 顺带在渲染态再扫一遍兜底（有时 MD 模板里没有、装入后手动补的笔误会引入）。

## E. 双屏同步 + 焦点核验（QA #2）—— 跨窗口、headless 也要测

- **双屏同步双向镜像**：开两个 page 都加载同一交互，在 A 推进一步，B 应通过 BroadcastChannel 收到 `state` 并跟上。**频道名运行时从 DOM 取**——模板把它写到 `document.body.dataset.syncChannel`（频道名是 `DATA.meta.channel||(DECK_ID+"-sync")` 运行时构造，源码里没有字面量可 grep，所以**不能**靠正则抓 `new BroadcastChannel('...')` 实参）。脚本先发一条裸 BroadcastChannel ping 探测**两个独立 page 间是否互通**：互通 → 镜像测试可信，A 推进后 B 不跟 = 真 P1；不互通（某些 headless Chromium 把 file:// 顶层 page 放进不同 agent-cluster，BC 跨 page 不通）→ 记 P2「环境无法验证」，不假报 P1。
- **方向键焦点 headless 前后对比**：
  - 进**交互页**（`data-state="iframe"`）时，主窗口（`self===top`）应把焦点交给 iframe（`f.contentWindow.focus()`），方向键先驱动交互、到边界再翻页。
  - 进**普通页**时焦点交还窗口，方向键照常翻 reveal。
  - **焦点守卫 `window.self !== window.top` 必须在位**：演讲者视图里 current/upcoming 预览各跑一份 index.html，若预览实例也抢焦点，方向键会被拽进"upcoming"预览、主放映翻不动。守卫按设计抽进外置 `assets/reveal_focus_patch.js`（D-④ 单一真源），**不内联在 index.html**——所以脚本核「index.html 引入了该 patch + patch 文件存在且含守卫」，而非 grep `index.html` 找字面量（那对任何正确装配的 deck 都恒定误报 P0）。真正判据是动态：headless 里 `keyboard.press('ArrowRight')` 后断言主放映页号 +1（焦点没被预览偷走）。

**gotcha**：headless 下焦点行为和有头略有差异，但守卫逻辑是 JS 层的、headless 照样执行；关键是断言"按右键 → 主放映 slide index 真的前进了"，这是焦点没丢的可观测证据，比直接查 `document.activeElement`（headless 下不可靠）稳。

## F. 独立打开核验（QA #1）

每个 `interactive/*.html` 单独 `file://` 打开也要能跑（演讲者可能单独演示某个交互）+ 自身零溢出零 error。这复用 A 的指标，只是脱离 iframe 上下文。

---

## 输出契约

脚本产出一份**问题清单**（Markdown + JSON），喂给 audit-then-execute 机器（见 `pipeline.md`）。**脚本只报问题不改码**——修复由 audit 闭环统一做，符合 audit-then-execute 的两阶段分离。

**脚本实际产出的条目**（按页/按交互列）：溢出页号、坏图、控制台 error、断链、CDN 残留（external-res）、结果泄漏页+态、越线个体归类桥接、交互推不动、边界翻页协议缺失、双屏不同步、焦点丢失/焦点守卫缺失、notes 未分层、一页多 aside、去 AI 硬禁忌命中。

**不在脚本输出里、必须由人核完并手工并进同一份清单的条目**（脚本未实现 · v1.1 候选 · 别因为脚本没报就当它们过了）：

| 条目 | 判据在 | 今天谁核 |
|---|---|---|
| 设计硬闸命中（缺 `<img>` / 自绘数据图 / 自造数据色，**P0**） | A.3a | 设计评审（`pipeline.md` §3.5）看 `_render_qa/slide_NN.png` + 成片源码 |
| 灰度红点超量（P1） | A.3b | 设计评审把截图转灰度数点 |
| 版面纪律四量度（横贯带右缘 / 等距 / 底部留白 / 同类页同构，P1） | A.2 | 设计评审按判据取 rect 实测或人眼核 |
| 编码 `\uXXXX` 转义乱码、`<link>` 主题指错（P0 级源码故障） | B.2 | 装配期两条 grep（B.2 已给命令，跑一次即可） |

**清单是一份，不是两份**——人核结果并进脚本那份，audit 闭环才拿得到全景。**一份"脚本全绿"的清单不等于验收通过**，它只覆盖了上表之外的部分。

`ground truth` 纪律（G4）：清单里的页号/计数**以渲染成片为准**，与规划文档/早期数字不符时信成片（SadArt 规划说 6 分割页、成片实际 4 个——信成片那个）。

---

## 泛化：普适 vs 每篇填充（含 Grisanzio 自检）

**普适（任何 paper-deck 不变，照搬）**：
- 溢出/坏图/控制台 error/断链判定算法；离线纯净只扫**真实外链资源**（src/href→http(s)），不匹配注释里的裸字 cdn；等 `Reveal.isReady()`+`fonts.ready` 再截图；用布局像素判溢出不用 rect；进 iframe 用 `contentFrame()` 不 re-goto；`{revealNav}` 边界翻页协议探针（遇答题门先 autofill 再推进）；焦点守卫核**外置 patch 引入+存在**（非 grep index.html）+ 按键断言主放映前进；speaker view 真渲染分层 bullet + 一页一 aside；两条去 AI 禁忌 grep；QA 分 #1/#2 两道；问题清单喂 audit 闭环；信成片不信规划。
- **A.2 版面纪律四量度**（横贯带右缘对齐 dL/dR≤1px、相同关系相同间距+层级不倒挂、无底部大片留白、同类页同构）：判定算法普适，照搬。
- **A.3 设计专项核验 + B.2 源码静态核验**：三条设计硬闸（缺 `<img>` / 自绘数据图 / 自造数据色，命中即判失败）+ 灰度红点≤3 + 无 `\uXXXX` 转义乱码 + `<link>` 指向含全部页型类的正确主题——判定算法/grep 普适，照搬。**执闸的是人不是脚本**：这四项 `render_qa.mjs` 均未实现（v1.1 候选），由设计评审逐页核（`pipeline.md` §3.5 / `creative_stance.md` §6）+ 装配期两条 grep；其中"这张 SVG 是否在假装数据"本就是语义判断，只能由设计评审之眼定性。**普适的是判据，不是"脚本会替你查"。**
- 交互页一律零结果泄漏 + 禁"你像 X"个体归类桥接——**这两条护栏本身普适**（任何 deck 任何交互都一律拦截结果，无放行档；mode 经 `body.dataset.mode` 由模板暴露、脚本穿透 iframe 读，恒为 faithful，不靠源码 grep）。

**每篇填充（参数槽，绝不写死）**：
- **页数 N / 交互数 M**：SadArt 落地 ~40 页 / 5 交互，脚本不假设任何具体数，遍历 `getTotalSlides()` 与所有 `data-state="iframe"` 页。
- **BroadcastChannel 频道名**：SadArt=`sadart-deck-sync`，**运行时从 `body.dataset.syncChannel` 取**（频道名是运行时构造的，源码里没有字面量可抓），别 hardcode、别 grep 源码。
- **chrome 选择器**：SadArt 的"下一步"=`#btnNext`、进度=`#progCap`、场景=`.scene[data-scene]`。这些是**模板默认契约**（`interactive_template` 约定），脚本默认用它们但接受 `--interaction-config` 覆盖；判"前进"靠通用 DOM 快照 diff 兜底，不锁死单篇选择器。
- **结果泄漏信号词表**：SadArt 是喜爱度均值（`M =`、"平均喜爱"）；Grisanzio 是选负百分比（`28%`/`42%`/"选负"）+ 年龄曲线。信号词随论文填。
- **stimuli 全局名**：SadArt=`window.SAD_STIMULI`，每篇一个（`window.<DECK>_STIMULI`）。
- **交互文件名清单**：SadArt=`exp1-4 + mediation`；遍历得到、不写死文件名。
- **数据语义色判别 / 本片页型类清单 / 红点"最该看处"**：A.3 造色检测里 tokens 色域外"数据语义色"的具体值、B.2 要 grep 的本片专属页型 class（`density-band`/`model-ladder`… 随论文论证结构而变）、A.3b 灰度红点的焦点白名单（哪几处算"最该看"）都随论文填，不写死。

**Grisanzio 自检（案例 B 端到端验证）**：① 单研究、交互少（可能 1–2 个）→ 脚本不能假设"≥4 交互"，M 任意值都跑 ✓（遍历）。② 交互是 **faithful**（行为选择范式，`faithful_choice.html`，零结果）→ 结果泄漏检查一律拦截：**任何态都不许出现** 28% 均值 / 年龄反转曲线（那些归结果页），且**拦截**"你的选择像 4-5 岁组"式个体归类桥接 ✓。③ 频道名会是 `grisanzio-deck-sync` 之类 → 运行时从 `body.dataset.syncChannel` 取 ✓。④ choice-behavior 范式的 chrome 可能没有 `#progCap`（不是分步阅读而是配对选择）→ 选择器走 `--interaction-config` 覆盖、DOM diff 兜底 ✓。⑤ 结果信号词是百分比/曲线不是 Likert 均值 → 信号词表填 Grisanzio 的 ✓。**一个样本只定义一个点；这五条参数化是从 SadArt→Grisanzio 两点连成的线。**
