# Interactive Experiment Components

> Read this when a deck has a slide marked 🖱 — i.e. an experiment whose *paradigm* you
> want the audience to walk through inside the slide, as an embedded `<iframe>`. This is the
> one capability that separates a reveal deck from a static slide set: a faithful, playable
> reconstruction of what a participant actually saw and did, living inside the presentation.
>
> Companion: `speaker_dual_screen.md` (the engineering that makes these iframes survive the
> presenter view). Template: `assets/interactive_template/` (copy & fill, don't write from scratch).

A reveal deck on its own can already animate, fade, and show video. None of that is why this
file exists. It exists because a *psychology paradigm* has a participant-side timeline — read a
framing → read a stimulus → answer a scale → pass a check — and the highest-fidelity way to
present it is to let the room **be the participant for ninety seconds**. Claude knows HTML; it
does not, by default, know the **root viewpoint** (§0) — that this *is* the participant's actual
program, not a visualization that explains the experiment — nor the four fidelity invariants below.
Everything here is "push Claude off its default."

---

## 0. 根本视角：交互 = 被试当年真正用的那个程序本身（最高原则，先于一切）

动手前先认清这台交互**是什么**，否则形式做对了、本质仍错（Grisanzio 实测连栽两轮）。它**不是**"给观众解释这个实验"的可视化，它就是还原被试当年坐在屏前、亲手操作的**那个实验程序本身**。判断任何一个元素该不该出现，只问一句：

> **被试当年在屏幕上看得到这个吗？** 看得到→放；看不到→它不属于程序。

由此推出的硬规则（每条都是返工换来的）：

- **纯被试第一人称，零旁白。** 指导语就是被试当年屏上逐字所读、实验员逐句所念的操作说明；结束屏就是被试看到的那句结束语。**绝不**出现"你将作为被试""测试室里只有你、家长在外""实验员坐你身后"这类**跳出来解释**的第三方语境——被试的程序不会这样描述它自己。视角在第一/第三人称间横跳就是错。
- **一切"说明 / 方法学 / 设计事实"都不进程序，归观众层。** 被试看不到、但观众需要知道的：试次总数与条件设计（60 试次 / 3 条件 ×20）、效价或操纵如何界定、刺激的代表性与版权声明、样本量与剔除统计、测了哪些因变量——**全部移到观众层**（前面的设计页 / 这张 slide 的一行小注 / 讲者备注），绝不塞进被试程序。这恰好化解"诚实 vs 干净"的张力：代表性图、非原始材料、效价按成人常模这些**诚实声明照做**，但做在观众层。
- **被试自会感知的，不要讲。** 试次间 1 秒空屏这类，被试一走就感觉到了，无需文字说明；说明性内容属于前一张设计页，不属于程序复刻。
- **只放论文确证被试被告知的。** 如"放大图最多 10 秒"，仅当论文（正文/补充材料的指导语）确实这样告诉过被试才写进指导语；不确定就让它作为程序行为自然发生，别替论文断言。
- **删到不能再删（如无必要勿增实体）。** 第一版必然过量——复盘的核心动作是**删**，把每一处不服务"被试实际所见所做"的描述、标签、声明、装饰删干净，删到可以直接拿给真被试去做为止。
- **动画极简。** 选中只用一个**红色边框**表示即可，不要悬浮上浮、阴影、花哨过渡。
- **结果永不进程序**（见 I-2）。

创作时就从这个视角设计，而非先堆功能再删；修缮时重点查两件事：**视角对不对（第一 vs 第三人称有没有混）、还能删掉什么。**

> 这条原则是 Grisanzio 两轮返工逼出来的：第一版做成"做任务→对照论文均值→年龄曲线"的结果揭晓秀（抢了结果页的活、又跳出被试视角）；第二版指导语仍混"你将作为被试/室内设置"旁白、卡片堆条件名+版权标。**同一个病根：把它当成"讲实验"，而非"还原被试程序"。**

---

## 1. The four fidelity invariants (I-1…I-4) — the soul of the component

These are paradigm-independent. They are *why* the interaction is trustworthy, not decoration.
If a build violates one, it is not a faithful reconstruction — it is a teaching cartoon.

**I-1 — Reconstruct what the participant saw and did, not the author's results narrative.**
The interaction is the *participant-view timeline* (the screens, in the order the participant met
them), never the paper's findings story. SadArt's timeline is `framing → text → liking scale →
quality-control`; Grisanzio's trial is `① 两图并排 2s（只看不选）→ ② 图消失·"Which one do you want
to look at? A=Left/L=Right"·按键选 → ③ 选中图放大 ≤10s·空格继续 → ④ 空屏 1s`.
Different timelines, same rule: build the experience, not the conclusion.

> **★ 精确复刻 trial 的微观时序——别凭直觉简化次序（实测连栽：把"先看 2s→图消失→再问→才选"做成了"两图常驻、即看即选"）。**
> ① **找论文 trial 示意图（通常 Figure 1）逐屏读**，对照 Methods 的 procedure 句**逐拍核对**：每屏显示什么、停多久、
> 哪一步图还在/已消失、键盘还是点击、自定步还是定时——次序与"刺激何时消失"是载荷性的，不能想当然；把 trial 拆成显式
> 相位（preview/choose/view/iti）而非一拍带过。
> ② **★ 第一性原理 · 来源权威：论文 Methods 正文 > 任何示意图。** trial 图可能是**重制**的，其上的屏上文字会**编错、
> 甚至与 Methods 矛盾**——实测真栽过：重制图写 "You can look for as long as you like"，而 Methods 是 "view … for
> **up to 10s**"（有 10s 上限），二者直接矛盾、还和屏上倒计时打架。**每一句屏上文字、每一个参数（停留/上限/试次数/按键）
> 都回 Methods 正文核**；图与正文冲突**以正文为准**；正文没给逐字 prompt（常在 Supplement）就用**忠于正文所述行为的转述**，
> **绝不写出与已陈述参数相矛盾的话**（"up to 10s" 就不能说"想看多久看多久 / as long as you like"）。
> ③ **prompt 语言 + 不滥加翻译**：原任务是什么语言就以那个语言为主（被试真实所见）；**别每条都配中文 gloss**（满屏翻译很
> 啰嗦，用户实测点名）——指导语可用本地语作框定，trial 内屏上文字保持原任务语言即可。prompt 文字外置数据文件、别散在 HTML。

> **★ "质控 / 注意力检查"要照论文实际有的来，不是默认加一个、也不是默认没有。** 回 Methods 的 procedure / 排除句核
> 实：很多范式的质控是**任务前的练习**（主试在旁确认理解、可重复，对应"未理解/不配合指导语被剔除"），**没有**任务后的
> 注意力检查（Grisanzio 即如此）；也有范式带任务后的操作/注意检查（如 SadArt）。复刻该篇真实有的那种：练习就放练习屏、
> 有事后检查才放检查屏，别张冠李戴。被试看不到的剔除统计仍归观众层（§0）。

> **代表试次也要忠于论文的刺激结构（实测栽过）。** 回 Methods 核每 trial 用几张图、整场多少张、是否
> 跨 trial 复用。Grisanzio = "two images per trial, 120 images total"——即**每 trial 2 张唯一图、全程
> 张张不复用**（负性也逐 trial 换，不是留同一张负性图反复和正性/中性比）。所以 demo 的代表试次（含练习）
> 必须**张张不同、不跨试次复用同一张**——复用同一张去对比是失真。需要几张干净代表图就备几张（练习+N
> 试次 = 2×(N+1) 张全不同），别用一张图填多个位。

**I-2 — 程序里永不出现结果（无任何模式例外）。** 没有均值、没有 *b*、没有 ACME、没有主效应、没有
"你的选择像 4–5 岁组"。结果只活在 deck 的**结果页**——交互负责"被试怎么做"、结果页负责"做出来是什么"，
分工清楚，交互绝不越界揭示结果。**历史修正**：旧版本曾把 I-2 设为"mode-scoped"、允许 experiential
模式"以揭示论文群体结果作高潮"——这是**方向性错误**，它既复刻了下一张结果页的内容、又把被试程序变成
结果揭晓秀、断了"我是被试"的沉浸。该例外已废弃（见 §2）。"让观众亲手做任务"仍然可取，但那只是"被试
程序由观众操作"，**做完进结果页看结果，交互内零结果**。

**I-3 — Real stimuli first; never fabricate.** Use the verbatim public stimuli (paper appendix /
OSF). If a stimulus was not published verbatim, **do not invent one** — render the condition
honestly and label it ("题面论文未逐字公开，下面按其功能如实复刻"). When stimuli are images that
may be copyright-blocked (IAPS), show a representative placeholder with an honest note rather than
a guessed image. **For the deck's *figures* (not stimuli) that are missing or copyright-blocked, the
sanctioned fallback is an inline SVG schematic + an honest "示意复刻 · 非原图" label** — diagram the
*reported* relationship (flow / slope / reversal) in the paper's data-semantic colors, never a guessed
facsimile of the original. (Full rule in `paper_correctness.md` Gate 5, extension ⑦; an honest
schematic is legitimate, a fabricated facsimile is the I-3 death line.)

**I-3a — 取代表性真实图，别只给文字。** 交互的体验核心是"看到刺激"；只放文字描述体验感差（实测被用户点名）。**刺激材料获取决策树**：① 用户提供材料 → 用之。② **查 OSF / 论文补充材料 / 预注册**——论文常把刺激放这里（SadArt 正是从 OSF 拿到完整材料）→ 用真实材料（最忠实）。③ **无 / 受版权**（如 IAPS：不可公开重分发；且发展样本的负性本就是温和版）→ 用 **`scripts/acquire_stimuli.py`** 取同类别**代表性免费照片**（默认 **Openverse**：聚合 CC/公共领域真实照片、免 key、实测可用、质量够）。④ 特定器材/装置图、免费图库没有 → **FireCrawl 爬**。⑤ 需抽象/绝对安全/无许可顾虑的示意 → **图像生成**（nanobanana / Codex image）。
> 纪律（每条都踩过坑）：(a) **别取第一个结果就用**——下候选池看 contact sheet，挑清晰/平实/**无水印**/非艺术化的（第一个常是艺术化/模糊/带水印——"木椅"实测翻车）。(b) **内容安全**：负性/厌恶用温和代表（蛇/蜘蛛/风暴，非血腥暴力）。(c) **CC 需署名**：`acquire_stimuli.py` 出 `_manifest.json`（license+作者），落进 deck 旁署名文件。(d) **诚实声明放观众层、不放程序卡片上（§0）。** 被试当年屏上看到的是干净的图——没有"正性条件""代表性图片·非原刺激"这类字。所以交互各 arm **只给 `src`（干净图）**，**条件名、"非原刺激/受版权"声明、效价说明一律不渲染在刺激卡上**；"代表性图非原始材料 + 受版权"这条诚实声明移到**观众层**（这张 slide 的一行小注 + 讲者备注）。诚实照做、但做在观众看的地方，绝不冒充原始材料、也绝不污染被试程序。(e) 仍守 I-4 file→file：图片**路径清单**进数据文件。(f) **忠于原文的刺激定义（核实在前，呈现在观众层）。** 取代表图前回论文 Methods 核实类别（Grisanzio 负性 = "potentially dangerous animals / distress / abstract death / violence"，故蛇/蜘蛛忠实），别凭直觉猜。而"效价按标准化常模评定而非被试感知""neg-vs-pos 匹配唤起""论文自己的 caveat（儿童是否同样感知为负）"这些**界定与 caveat 属于观众层**（设计页 / 小注 / 备注）——被试当年屏上没有这些字，**不写进程序的刺激屏**。

**I-4 — Content safety, file→file.** Sensitive stimulus bodies (bereavement, trauma, suicide
references; IAPS violent/death imagery) are extracted by `scripts/extract_stimuli.py` into a
separate data file and exposed as a global (`window.<DECK>_STIMULI`). The HTML references the
global only — **neither the main Agent nor any sub-Agent types the sensitive body inline.** For
image stimuli, "file→file" means the *path list* lives in the data file; the HTML never hardcodes
filenames either.

> **Generalization check (Grisanzio):** I-1 ✅ 还原选图时间线（指导语 → 练习 → 选图 → 结束）。
> I-2 ✅ **零结果**——28.3% 与年龄反转曲线都属结果页，交互内绝不揭示（这正是第一版栽的地方）。
> I-3 ⚠️ IAPS 受版权、发展样本"温和版"未必逐图公开 → 取 CC 代表图，**诚实声明放观众层、不放程序卡片**。
> I-4 ✅ IAPS 负性图敏感 → 路径外置。四条不变量无一 SadArt 专属；只是各自被满足的方式不同。

---

## 2. 一种做法：还原被试程序（"experiential 揭示结果"已废弃）

**只有一种正确做法：忠实还原被试的程序（§0）。** `meta.mode` 取 `"faithful"`。让现场观众**亲手做这个
任务**是好的——但那只是"被试程序由观众来操作"，仍然零结果、纯第一人称、纯被试视角。

**已废弃的反模式：experiential"做任务 → 揭示论文结果作高潮"。** 它曾被当作与 faithful 并列的第二种
"模式"（Grisanzio 第一版就栽在这），现确认为反模式，两条致命伤：① 结果是下一张结果页的活，交互里再
揭示 = 重复且抢戏；② 一旦交互开始"对照论文均值 / 画年龄曲线"，被试视角立刻断裂，程序复刻沦为结果
演示。**要观众参与，就让他们做被试程序本身；做完进入结果页看结果，交互内不揭示任何结果。**

### 2.1 仍然适用的护栏：绝不从观众输入反推个体归类（D-①）

即便让观众亲手做任务，有一条数据流硬约束始终成立——它原是为已废弃的揭示层设的边界，现在揭示层整个
不存在了，但作为通用护栏保留：

- **系统绝不把观众的输入回代成任何"人群 / 年龄归类"输出。** 绝不出现"基于你这 9 个 trial，你的行为像
  5 岁小孩"——早期祖先成片（结构参考案例 3）的 `tryIt()` → "Matches 4–5 year-olds" 是典型越线：它凭空制造了一个论文从未测量、
  demo 也支撑不了的个体结论，是"把编造的发现伪装成个性化"。
- 观众输入只用于**程序本身的运行**（你选了哪张 → 放大哪张），不喂给任何分类器、不做任何反推。

> 一句话：交互的价值是"让一屋子人亲历被试的程序"，不是"告诉每个人他像几岁"。后者既不诚实也越权。

---

## 2.2 两类交互之分：faithful 还原 vs 解释性 demo（学科对应谱系）

- **faithful「还原参与者程序」**（本文件全部内核所属、本 skill 唯一建模的类）：适用于**有参与者程序**的范式——实验心理（主场景）、行为 / 实验经济、HCI 用户研究、临床流程（后者更严：隐私 + 绝不个体归类）。§0 / §1 内核零改动直接迁移。
- **「解释性 demo」是另一类**（CS 算法步进、生物机制动画、交互式图——distill.pub 传统）：它解释机制而非还原体验，**允许且应当展示输出 / 结果**，天然不受 I-2 约束。正因是两类，**别用 faithful 的零结果规则硬套它（会杀死 demo 的价值），也别让它冒充 faithful（会毁掉忠实性）**。本 skill 暂不提供其模板；需要时按其自身逻辑另建，不复用本文件模板。
- **无对应 = 正常**：数学 / 纯理论 / 多数人文没有「某人经历的程序」可还原——**交互整段缺席是正确状态**（交互是标 🖱 才有的可选能力，不是必经工序）。体裁判定见 `paper_decomposition.md §0.5`。

---

## 3. The unified chrome (paradigm-independent skeleton)

Every multi-step "participant walkthrough" interaction shares one chrome. This is the source of
product-level consistency and is **not** SadArt content — any stepped paradigm fits it:

- **Top bar** — step indicator (left: number + name, lit step in `--accent`) | control group
  (right: any selectors + the core manipulation control).
- **Body** — stacked scenes, absolutely positioned `inset:0`, cross-faded by an `.on` class.
  One scene visible at a time.
- **Bottom nav** — prev / hint / next.
- **One focus per screen** — the framing instruction is its own centered hero step *before* the
  material; never split "guidance" and "material" into two columns on one screen.
- **One strict type scale for the whole interaction** — hero / title / body / label / note, plus a
  scale-dot size. No ad-hoc sizes. (Specific px live in the template's `:root`; they're a
  per-interaction choice, not a deck token — see §6.)

What is *SadArt filling* inside this chrome: the framing toggle (艺术/非艺术), the pair selector,
per-item QC. What is *universal*: "step indicator + a core-manipulation control + stepped nav +
accessible scene switching." Grisanzio keeps the skeleton and swaps the filling: the "core
manipulation control" becomes the audience's own image choice; QC disappears.

### 3.1 Accessibility & state hygiene (universal, invisible, load-bearing)

Two details that separate a polished interaction from a leaky one — mind them when you adapt:

- **Focus cannot leak into a scene that isn't mounted.** The shipped templates keep **one scene in
  the DOM at a time**: `render()` clears `elHost` and appends only the current scene
  (`faithful.html:333-341`, `faithful_choice.html:216-218`), so there is no off-screen scene for Tab
  to wander into and nothing to mark `inert`. The `.scene` CSS is nonetheless written for stacking
  (`position:absolute; inset:0; opacity:0`, revealed by `.on` — `faithful.html:108-113`), because
  that is the cheap way to get the cross-fade. **So the guarantee is architectural, not defensive:
  if you switch to keeping every scene mounted and merely toggling `.on`, it evaporates** — hidden
  scenes stay focusable, and you must then set `inert` + `aria-hidden` on the inactive ones and
  `tabindex=-1` on their focusable children. Either architecture is defensible; drifting from the
  first into the second without adding the guards is what leaks. Independent of both: a
  `prefers-reduced-motion` kill-switch for transitions (`faithful.html:205`).
- **Answer state survives re-render.** Keep each answer in state *independent of the DOM* — the
  templates hold them in `answers`, keyed by measure index (`faithful.html:258`) — and on re-render
  repaint the selected state from it (`:405`, `:425`). This is why flipping the core manipulation
  and returning to the measure screen doesn't lose answers, and it is what `serialize()` / `restore()`
  hand to the speaker-view sync (`:487-490`). A declarative-schema interaction re-renders
  constantly; without this it drops inputs.
- **两个会复发的布局陷阱（实测踩过，无悬浮动画也照样出）。** ① **绝对定位的 scene 别加 `max-width`**：
  scene 是 `position:absolute; inset:0`（满宽），再叠 `max-width` 而无 `margin:auto` → 盒子缩到该
  宽度却**锚死在左边**，内容看着偏左（指导语"没居中"的真因）。要约束宽度就放到**内层包裹**或子元素上，
  别放在 `inset:0` 的 scene 自身。② **居中列里的动态文字第一帧就要有内容**：倒计时/计数这类文字若先空、
  ~100ms 后才填入，会把垂直居中的列撑高、把图片**往上顶 ~10px**，看着像"先偏下、停一下、再上移"的抽搐。
  首帧即写入初值（必要时给固定 `min-height`），列高从一开始就稳定。这类回流抖动与 transition 无关，
  `prefers-reduced-motion` 也挡不住——靠布局稳定解决。

---

## 4. Declarative stimulus schema — kill the double-framing hardcode

### 4.1 Why the SadArt schema is overfit (proof, not assertion)

The shipped `window.SAD_STIMULI` already carries **two incompatible schemas** inside one paper:

```js
window.SAD_STIMULI = {
  vignettes: [ {labels, art, non, source, text}, … ],   // one text, two framings; art/non are FORM NAMES, text identical across framing
  study4:    [ {type, artist, real, control, note, work, link}, … ] // frame is real/control; TWO description bodies; work is the artwork (empty for paintings → real image)
}
```

`vignettes` is built for "same text, art-vs-non framing"; `study4` manipulates "author's real
experience vs. control" and renders a real image when the work is a painting. Two schemas, two
render branches, **one paper.** That is the empirical proof that hardcoding `vignettes/art/non`
into the *logic* is overfitting — it broke within SadArt itself.

### 4.2 The generalized schema (use this)

Make the data declare the manipulation; don't bake arm names into code.

```js
window.DECK_STIMULI = {
  meta: { deck: "grisanzio", lang: "en", mode: "faithful" },  // mode is always faithful (§0/§2)
  trials: [
    {
      id: "t1",
      source: "Grisanzio et al., 2020",
      // 0..n manipulation dimensions. SadArt's "framing" is ONE such dimension.
      manipulations: [
        { key: "valencePair",
          // an arm can be experimenter-set (a toggle) OR participant-chosen (a behavior)
          control: "choice",                 // "toggle" | "choice"  ← see §4.3
          arms: [ {id:"neg-pos", label:"负 vs 正"}, {id:"neg-neut", label:"负 vs 中性"} ] }
      ],
      // kind decides the render branch — text reading card vs. real image vs. paired images
      stimulus: { kind: "pair-of-images", a:"img/neg_07.jpg", b:"img/pos_12.jpg" }
    }
  ],
  measures: [ { kind: "choice-behavior" }, { kind: "viewing-time", maxMs: 10000 } ],  // §5
  timing:   { displayMs: 2000, viewMaxMs: 10000, itiMs: 1000 }                         // per-trial pacing
}
```

Mapping SadArt onto it: `art/non` = one `manipulations[]` binary (`control:"toggle"`); `real/control`
= another binary; the `pair`/`type` selector = the index into `trials`. **Everything collapses to
"declarative trial + declarative manipulation."** `stimulus.kind` absorbs the exp1↔exp4 split that
currently needs two code files: `kind:"text"` → serif reading card; `kind:"image"` → real-image
hero; `kind:"pair-of-images"` → two side-by-side images in a faithful walkthrough.

### 4.4 ★ Two faithful templates, two trial shapes — this is the authoritative contract (gotcha)

There is one interaction model — faithful (§0) — but it ships in **two templates** for two paradigm
families, and they consume **different trial shapes**. Pick the template that matches the paradigm,
and feed it its shape:

- **`faithful.html`** — the *read-material → measure* paradigm (SadArt: read a vignette → rate it).
  Consumes the §4.2 schema: `t.stimulus.{kind, src | a/b | text}` + `t.manipulations` + top-level
  `measures[]`.
- **`faithful_choice.html`** — the *behavioral-choice* paradigm (Grisanzio: see two images → pick
  one → view it). Consumes a CLEAN paired-trial program shape (mirror it; `_stimuli.example.js` is
  the worked copy):

```js
window.DECK_STIMULI = {
  meta: { deck, lang, mode:"faithful", syncId, channel },
  palette: { positive, neutral, negative },   // motif fallback color only (when an arm has no real image)
  timing:  { viewMaxMs: 10000 },              // the program's view-cap (the only relevant pacing)
  realTotal: 60,                              // the REAL trial total (progress shows "n / realTotal")
  instructions: [ "被试屏上所读的操作说明，纯第一人称，每行一条" ],
  practiceTrials: [ { a:{armKey, src}, b:{armKey, src} } ],
  trials: [ { a:{armKey, src}, b:{armKey, src} }, … ],   // clean paired images, no labels
  endText: "任务结束，谢谢你的参与。"
};
```

**Critically: NO `norms` / `curve` / `tallyNote` / `palette`-as-data.** Those were the
**deprecated** "reveal the paper's results" data — they made the program a results-reveal show and
broke the participant viewpoint (§0/§2). Results live ONLY on the deck's results page; the program
is zero-results. `armKey` is a **design annotation only** (it marks each arm's valence for the
design doc) — the program never renders it, the participant saw a clean image (I-3a). The cards
carry only `src` (a clean image); `placeholder` is the no-image text fallback. No condition names,
no "代表图/受版权" notes, no valence labels on the stimulus card — those honest declarations go to
the audience layer (§0).

`extract_stimuli.py` (image kind) emits this clean paired skeleton — instructions / practiceTrials
/ endText / timing as TODO-slots for the agent to fill with the participant's actual on-screen text.
The §4.2 `stimulus.kind` schema feeds `faithful.html`; this clean paired schema feeds
`faithful_choice.html`. Both are single-sourced in their template + `_stimuli.example.js`.

> **History (deprecated):** an earlier `experiential.html` template consumed a different shape with
> `norms`/`curve`/`actNames` to stage a "do the task → reveal the paper's group results → draw the
> age curve" finale. That whole template and data shape are **removed as an anti-pattern** (§0/§2):
> it duplicated the next results page and broke "I am the participant." If you see old decks carrying
> `norms`/`curve` in a stimuli file, that is the dead shape — migrate to the clean schema above and
> move any results to the deck's results page.

### 4.3 The manipulation can be a *toggle* or a *choice* — generalize the "core manipulation"

SadArt's manipulation is an experimenter-set switch the presenter flips. Grisanzio's "manipulation"
is **the participant choosing which image to look at** — the core action *is* the behavior. So a
manipulation arm carries `control: "toggle" | "choice"`. With `"toggle"` the chrome renders the
top-bar segmented control (SadArt). With `"choice"` the chrome renders the trial as a selectable
stimulus and *records* which arm the audience picked (Grisanzio). One schema, both paradigms.

---

## 5. Measurement-type library (parameterized, extensible)

The dependent measure is *not* always a Likert scale. Declare it; render the matching widget.
Start with these four (SadArt + Grisanzio cover two each); mark the list extensible.

| `kind` | What the participant does | Widget | Seen in |
|---|---|---|---|
| `likert` | Rate on an N-point scale | row of dot-buttons (44px), anchors at ends | SadArt liking / approp / QC attention |
| `forced-choice` | Pick one of K options | option buttons / radio group | SadArt manipulation check; Grisanzio pick-an-image |
| `choice-behavior` | The *choice itself* is the datum (tally which arm) | selectable stimuli + a running count | Grisanzio "选了几次负性图" |
| `viewing-time` | How long they dwell on a stimulus | a timed view screen (countdown to `maxMs`) | Grisanzio ≤10s view |

A measure may need **trial timing** (Grisanzio: 2s display, 10s view cap, 1s ITI); SadArt has no
timing at all. So timing is parameterized (`timing` block), present only when the measure needs it.
The full "paradigm → measurement type" map needs more papers; this is the two-point starting line,
explicitly extensible.

---

## 6. Tokens: `@import`, never re-copy (D-④, the F3↔F1 lesson)

The interaction's color/font tokens come from the **single source of truth** —
`@import "../tokens.css"` at the top of the interaction's `<style>`. **Do not re-type
`--accent: #8B0012`** or any color: the shipped interactions hardcoded their own `:root` and
drifted (`#FBF2F3` in the interaction vs. `#FBF0F1` in the deck). The template already imports;
keep it.

Two nuances when you adapt:

- The deck's `tokens.css` defines colors and *font* tokens, but **not** the interaction-specific
  things: the strict type scale (`--fs-hero…--fs-note`), the scale-dot size, `--surface-2`, the
  `--accent`-derived tint for selected option backgrounds. Define those **after** the import, in the
  interaction's own `:root` — they're interaction-chrome decisions, not deck-wide tokens. (Note: this
  interaction `--fs-*` set is the interaction's *own local* chrome scale, defined inside the iframe;
  the deck's global type scale is `--ts-*` in `tokens.css` — two separate namespaces, no collision.)
- Interaction code ported from older internal decks may still use the legacy `--pku` variable; **that name is dead.** tokens.css renamed it to the
  semantic-neutral `--accent` (so the palette can re-skin without find-replace). Adapt to
  `--accent / --accent-deep / --accent-tint`. If you're porting old interaction code, that rename
  is the first thing to do.

### 6.1 Framework accent vs. data-semantic color — two color domains, no crossing (D-②/D2b)

`--accent` (default deep-red / oxblood preset) is the **framework** accent: selected toggles, lit step, key numbers,
highlight underline. A paper figure's **data encoding** is a *different domain* — Grisanzio's
gold=positive / blue=neutral / green=negative is the paper's semantic, **not changeable**, and
**must not** reuse `--accent`. So when the deck's **results page** redraws a paper data figure (e.g.
the age-reversal curve), it is painted in the **paper's** semantic colors, never the framework
accent. The two domains never touch. (The interaction itself draws no data viz — it is the faithful
participant program with zero results, §0/§2 — so this color rule now lands on the results page.)

---

## 7. The rework laws — how the first version was wrong, three rounds

Highest-value section: these are the failures the shipped deck actually hit, so future builds skip
them. Each is paradigm-independent.

| Round | How v1 was wrong | The fix | One-line law |
|---|---|---|---|
| **R1 fidelity** | too much info / tiny type / **results inside the interaction** / **fabricated stimuli** | delete result scenes; add the QC step; delete pair+type switchers; enlarge type; **delete all invented text**, use only verbatim public stimuli | *The interaction reconstructs the participant's experience, not the paper's conclusion — inventing stimuli and injecting results are the two death lines.* |
| **R2 layout** | "now big now small" (no type system); guidance crammed in a side column splitting focus; redundant elements | **one strict type scale** (hero/title/body/label/note, the whole interaction's only set); framing instruction becomes its own centered step *before* the material; remove decorations, don't add entities | *One focus per screen + one type scale, ironclad; guidance (the manipulation context) and material (the stimulus star) are separate steps, not separate columns.* |
| **R3 de-dup** | English sub-labels (FRAMING / LIKING / CRITICS' NOTE…); a kicker repeating the top step bar; a "current condition: real" line repeating the toggle's own state | delete all English sub-labels; three-line construct → one line; delete the redundant kicker; the background step keeps only description (focus) → quiet italic note → one-line hint | *Whatever the top step bar already says, the screen doesn't repeat; whatever the toggle already shows as state, the screen doesn't write again (de-dup = entropy reduction).* |

These five — *don't fabricate stimuli / don't inject results / one type scale / one focus per screen
/ don't repeat the chrome* — hold for any paper.

---

## 8. Generalization: universal vs. per-paper filling (with Grisanzio self-check)

| Item | Universal guardrail | SadArt filling | What a different paradigm (Grisanzio) parameterizes |
|---|---|---|---|
| Fidelity I-1…I-4 | ✅ all universal | — | I-3 gains a "stimulus availability" branch; I-1 gains trial timing |
| One model: faithful (zero results) | ✅ universal | exp1–4 faithful | Grisanzio is also faithful (behavioral-choice template); `mode:"faithful"` always |
| No-classification boundary (§2.1) | ✅ universal hard rule | n/a | never back-infer "you're like age X" from audience input — true even when the audience does the task |
| Unified chrome | ✅ skeleton universal | framing toggle, pair selector, per-item QC | manipulation can be a *choice* not a toggle; QC optional (`hasQC`); measure declared |
| Strict type scale + one focus | ✅ universal | hero26/title22/body19… exact px | px may be tuned; "one scale, ironclad" never changes |
| Stimulus schema | ✅ "declarative + externalized" universal | `vignettes{art,non,text}` / `study4{real,control,work}` | becomes `trials + manipulations[] + stimulus.kind` |
| Flow = framing→material→measure→QC | ❌ **SadArt instance** | yes | Grisanzio = present-pair → choose → view → (no per-item QC); flow is data-driven |
| Core manipulation = double-framing | ❌ **biggest overfit point** | yes | no double-framing; manipulation = valence-pair condition + the audience's choice |
| Measure = 7-point Likert | ❌ SadArt instance | yes | Grisanzio = choice-behavior + viewing-time |

**This file's slots:** universal = fidelity 4-core + the single faithful model (zero results) +
unified chrome + declarative stimuli + measurement-type library. Per-paper filling = trial count,
flow, manipulation arms, measurement kind, QC on/off, trial timing, and which faithful template
(read-material `faithful.html` vs. behavioral-choice `faithful_choice.html`). (The generic
universal-vs-fill discipline is stated once in SKILL.md's 反过拟合 section; not repeated here.)

---

## 9. Interface & blind spots for the main Agent

- The template ships **two faithful variants** (`faithful.html` = read-material → measure;
  `faithful_choice.html` = behavioral-choice) — both are `mode:"faithful"`, zero results; pick by
  paradigm (§4.4). (The old `experiential.html` is removed — see §2.) Both `@import "../tokens.css"`
  and both call `initDeckSync` + `initBoundaryNav` (see `speaker_dual_screen.md`).
- **Stimulus extraction is a prerequisite.** Run `scripts/extract_stimuli.py` first; the HTML must
  load the produced `window.<DECK>_STIMULI` global *before* its main script (I-4). Never type a
  sensitive body into the template.
  - **The skeleton shape matches the source kind** (§4.4): `--kind text|csv` emits the
    `stimulus.kind` + `measures[]` shape that `faithful.html` reads; `--kind images` emits the clean
    paired `a/b`+`armKey` trials + `instructions`/`practiceTrials`/`endText`/`timing` slots that
    `faithful_choice.html` reads. There is **no** `norms`/`curve`/reveal data — results live on the
    deck's results page only.
  - **Pure-copyright-placeholder case (no local stimulus files at all):** when every stimulus is a
    copyright placeholder (Grisanzio IAPS — no image bytes on disk), `extract_stimuli.py` degrades to
    "emit the global-name + trial skeleton" — feed it a path-list (even of intended/placeholder names)
    so it still produces one source of truth; then fill `placeholder` text + the participant-facing
    instructions/endText by hand. This still satisfies I-4 (HTML hardcodes no content/filenames);
    you need not fabricate a fake image directory just to run the script.
- **The "paradigm → measurement type" map is two points** (SadArt, Grisanzio). When a third paper
  lands, extend §5 rather than special-casing.
- **Acceptance criteria specific to interactions** (beyond the deck's render-QA): zero results
  leaked in faithful mode; stimuli come from the data file, not inline; boundary paging works; sync
  mirrors both ways. These live in `render_qa.md`; this file is the *why*, that file is the *check*.
