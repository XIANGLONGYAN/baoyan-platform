/* ============================================================================
 * _stimuli.example.js  —  faithful_choice.html 的配套示例数据（干净 faithful 形态）
 *
 * 这是 SCHEMA 参考，不是真实数据。配套 faithful_choice.html（行为选择范式的 faithful 模板）。
 * 务必先读 references/interactive_components.md §0「根本视角」：这台交互 = 被试当年真正在用的
 * 程序本身，纯第一人称、零结果、零旁白。只放被试屏上所见（指导语 → 练习 → 正式选图 → 结束语）。
 *
 * 真实 deck 的用法：
 *   1. 跑 scripts/extract_stimuli.py 从论文补充材料 / OSF / 图片目录产出真实 window.<DECK>_STIMULI
 *      （敏感正文在脚本里外置——I-4，绝不手敲）；各 arm 的 `src` 指向 stim/ 下的代表性真实图。
 *   2. 模板以 <script src="_stimuli_<name>.js"></script> 在主脚本前加载（按交互改唯一名）。
 *   3. 全局名按约定为 window.DECK_STIMULI（或设 meta.deck 后 alias）。
 *
 * ★ 反过拟合：armKey / 配对方式不写死进模板逻辑——它们只是数据。换范式只换数据，复用同一份代码。
 * ★ armKey 仅作设计文档（标注该臂的效价/条件），程序里**不渲染、被试看不到**。卡片只放干净图。
 * ★ 没有 norms / curve / tallyNote——那是已废弃的"揭示结果"数据。结果只活在 deck 的**结果页**，
 *   交互内零结果（见 §0 / I-2）。本示例自包含、用 placeholder 纯文字、不引真实图文件（避免坏图）。
 * ============================================================================ */

/* ----------------------------------------------------------------------------
 * FAITHFUL 行为选择（faithful_choice.html）—— 还原被试程序，零结果。
 * 形态：meta + palette(仅 motif fallback 配色) + timing + realTotal + instructions
 *      + practiceTrials + trials(a/b:{armKey,src}) + endText。
 * 真实部署时各 arm 给 `src` 指向 stim/ 的代表图；此处用 placeholder 纯文字占位（避免坏图）。
 * -------------------------------------------------------------------------- */
window.DECK_STIMULI = {
  meta: {
    deck: "example", lang: "zh", mode: "faithful",
    syncId: "example-choice", channel: "example-deck-sync"
  },

  // 论文数据语义色，仅作 motif fallback 配色（无真实图时的退路用）；faithful 不画结果。
  palette: { positive: "#C8A24B", neutral: "#5B7FA6", negative: "#3E7C5A" },

  // 程序内唯一相关节奏：放大图 10s 上限（被试自然经历；按空格可提前结束）。
  timing: { viewMaxMs: 10000 },

  // 真实试次总数（进度显示 "n / realTotal"；演示只走下面几个代表试次）。
  realTotal: 60,

  // 指导语：被试当年屏上所读（第一人称、仅操作；无试次数 / 条件 / 秒数说明——那些归观众层）。
  instructions: [
    "每次会并排出现<b>两张图片</b>。",
    "选出你<b>想放大观看</b>的那一张：按 <b>A</b> 看左边，按 <b>L</b> 看右边。",
    "放大后看完，按<b>空格</b>继续。"
  ],

  // 练习：被试视角就是"两张图、选一张"，无任何标签。真实部署给 src；此处用 placeholder 占位。
  practiceTrials: [
    { a: { armKey: "positive", placeholder: "（正性图占位 · 真实部署给 src）" },
      b: { armKey: "neutral",  placeholder: "（中性图占位 · 真实部署给 src）" } }
  ],

  // 正式：代表试次，覆盖各效价配对（被试只看到图，无标签）。真实部署给 src 指向 stim/ 代表图。
  trials: [
    { a: { armKey: "negative", placeholder: "（负性图占位 · 真实部署给 src）" },
      b: { armKey: "positive", placeholder: "（正性图占位 · 真实部署给 src）" } },   // 负 vs 正
    { a: { armKey: "negative", placeholder: "（负性图占位 · 真实部署给 src）" },
      b: { armKey: "neutral",  placeholder: "（中性图占位 · 真实部署给 src）" } },   // 负 vs 中
    { a: { armKey: "positive", placeholder: "（正性图占位 · 真实部署给 src）" },
      b: { armKey: "neutral",  placeholder: "（中性图占位 · 真实部署给 src）" } }    // 正 vs 中
  ],

  // 结束屏：被试看到的真实结束语（无因变量解释、无"结果见下一页"旁白）。
  endText: "任务结束，谢谢你的参与。"
};
