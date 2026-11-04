#!/usr/bin/env node
/* render_qa.mjs — paper-deck-reveal 的 deck render-QA 脚本（reference: references/render_qa.md）
 *
 * 用途：对一份已装配的 reveal deck 做渲染验收，产出问题清单（不改码，喂 audit-then-execute 闭环）。
 *   A 逐页静态：零溢出 / 零控制台 error / 零断链 / 零坏图
 *   B 离线纯净：无真实外链资源(src/href→http(s)) / 无外部 http 请求（注释里的 cdn 字样不算）
 *   C 交互各态：能推进（遇答题门先 autofill 必答控件）/ 边界 {revealNav} 翻页协议 / 按 mode 分档查结果泄漏
 *      —— mode 由模板暴露到 DOM 的 body.dataset.mode 读取（不靠源码 grep）；faithful 是唯一现行模式，
 *         experiential 已废弃——其检查分支保留作防回退硬闸（命中即报 P0）
 *   D notes：speaker-view 分层 bullet 真渲染 / 一页一 aside / 两条去 AI 禁忌
 *   E 双屏+焦点：BroadcastChannel 双向镜像（频道名从 body.dataset.syncChannel 运行时取）/
 *      焦点守卫 self!==top（核 reveal_focus_patch.js 引入+存在，非 grep index.html）+ 按键断言主放映前进
 *   F 独立打开：每个交互单独 file:// 跑得起来 + 自身零溢出
 *
 * 输入（全部参数化——绝不写死某一篇的页数/选择器/频道名，见 references/render_qa.md「泛化」）：
 *   --deck <dir>           deck 根目录（含 index.html / interactive/ / reveal/）。必填。
 *   --phase 1|2            QA 阶段：1=装配后(A/B/C/F)；2=装入后(全部含 notes/双屏/焦点)。默认 2。
 *   --out <dir>            截图+清单输出目录。默认 <deck>/_render_qa/
 *   --interaction-config <file.json>  覆盖 chrome 选择器契约 + 结果泄漏信号词（按篇填）。可选。
 *   --playwright <path>    playwright 模块解析根（默认从 deck 目录 require）。可选。
 *
 * 输出：<out>/slide_*.png、interaction_*_state*.png、speaker_*.png；render_qa_report.{md,json}。
 *   退出码：有 P0/P1 问题时非 0（便于 CI / audit 机器判停）。
 *
 * 为什么这样写：脱胎自案例成片的内部审计脚本（未随发布），但那份把 #btnNext/#progCap/.scene/sadart-deck-sync
 *   等 SadArt 专有选择器与频道名硬编码了——本脚本把它们全抽成「默认契约 + 可覆盖」，并用通用 DOM 快照 diff
 *   兜底「是否前进」，使同一脚本能跑 Grisanzio（单研究/choice-behavior/不同频道名）。
 */

import { fileURLToPath } from 'url';
import { createRequire } from 'module';
import fs from 'fs';
import path from 'path';

// ---------- CLI ----------
function parseArgs(argv) {
  const a = { phase: 2 };
  for (let i = 0; i < argv.length; i += 1) {
    const k = argv[i];
    if (k === '--deck') a.deck = argv[++i];
    else if (k === '--phase') a.phase = parseInt(argv[++i], 10);
    else if (k === '--out') a.out = argv[++i];
    else if (k === '--interaction-config') a.config = argv[++i];
    else if (k === '--playwright') a.playwright = argv[++i];
  }
  return a;
}
const args = parseArgs(process.argv.slice(2));
if (!args.deck) {
  console.error('usage: node render_qa.mjs --deck <dir> [--phase 1|2] [--out <dir>] [--interaction-config <f>]');
  process.exit(2);
}
const deckDir = path.resolve(args.deck);
const indexHTML = path.join(deckDir, 'index.html');
const interactiveDir = path.join(deckDir, 'interactive');
const outDir = args.out ? path.resolve(args.out) : path.join(deckDir, '_render_qa');
const indexURL = 'file://' + indexHTML;
fs.mkdirSync(outDir, { recursive: true });

// ---------- 默认 chrome 契约（interactive_template 约定）+ 可覆盖 ----------
// 这些是模板默认；任何不遵循默认契约的 deck 用 --interaction-config 覆盖。判「前进」时
// 优先用这些选择器，但最终靠 DOM 快照 diff 兜底，所以选择器对不上也不会假阴性。
const DEFAULT_CONFIG = {
  nextSelector: '#btnNext',          // 「下一步」控件
  prevSelector: '#btnPrev',          // 「上一步」控件
  // 用于「是否前进」的状态指纹（可选；缺失则用整页 innerText 哈希兜底）
  stateSelectors: ['#progCap', '.scene.on', '[data-scene].on'],
  // 结果泄漏信号词（faithful 页任一命中即报）——按论文填，默认是通用统计信号
  resultSignals: ['M =', 'M=', 'p <', 'p<', 'p =', '显著', 'SD ='],
  // experiential 越线桥接句式（把听众输入回代成归类结论）——任一命中即报（experiential 模式已废弃；此表为防回退硬闸，勿删）
  bridgeSignals: ['你像', '你属于', '你的选择像', '匹配.{0,4}岁', '匹配.{0,4}组', 'Matches'],
  // 去 AI 两条硬禁忌（notes 层）
  voiceTaboos: ['不是.{0,12}而是', '[\\u4e00-\\u9fa5]{2,8}很[\\u4e00-\\u9fa5]：'],
  // 答题门 autofill：推进探针遇到 disabled 的 next 时，先点一个「未选中的必答控件」再推进。
  // 这些是 interactive_template 默认控件类（likert 量表点 / 选项 / radio）；按篇可覆盖。
  autofillSelectors: ['.scale button', '.opt', '[role="radio"]'],
};
let CFG = { ...DEFAULT_CONFIG };
if (args.config) {
  try { CFG = { ...DEFAULT_CONFIG, ...JSON.parse(fs.readFileSync(path.resolve(args.config), 'utf8')) }; }
  catch (e) { console.error('bad --interaction-config:', e.message); process.exit(2); }
}

// ---------- playwright（从 deck 目录或显式根解析，零网络）----------
const requireRoot = args.playwright ? path.resolve(args.playwright) : path.join(deckDir, 'pw-loader.cjs');
const requireFrom = createRequire(requireRoot.endsWith('.cjs') ? requireRoot : path.join(requireRoot, 'x.cjs'));
let chromium;
try { ({ chromium } = requireFrom('playwright')); }
catch (e) {
  console.error('playwright 未找到。请在 deck 目录或其父目录 npm i playwright，或用 --playwright 指定解析根。');
  console.error(String(e.message || e));
  process.exit(2);
}

// ---------- 问题清单累加器 ----------
const issues = [];            // {sev:'P0'|'P1'|'P2', area, where, msg}
function flag(sev, area, where, msg) { issues.push({ sev, area, where, msg }); }
const consoleErrors = [];     // 含来源标签
const failedRequests = [];
const externalRequests = [];  // 非 file:// 的资源加载

const pad = (n) => String(n).padStart(2, '0');
const hash = (s) => { let h = 0; for (let i = 0; i < s.length; i += 1) { h = (h * 31 + s.charCodeAt(i)) | 0; } return h; };

async function waitDeck(page) {
  await page.goto(indexURL, { waitUntil: 'networkidle' });
  await page.waitForFunction(() => window.Reveal && window.Reveal.isReady(), null, { timeout: 20000 });
  await page.evaluate(async () => { if (document.fonts && document.fonts.ready) await document.fonts.ready; });
  await page.waitForTimeout(300);
}

// ===== A. 逐页静态 =====
async function perSlide(page) {
  const total = await page.evaluate(() => window.Reveal.getTotalSlides());
  const slides = [];
  for (let i = 0; i < total; i += 1) {
    await page.evaluate((idx) => window.Reveal.slide(idx), i);
    await page.waitForTimeout(750);                         // 等 fade 过渡落定
    const info = await page.evaluate((idx) => {
      const sec = document.querySelectorAll('.slides section')[idx];
      if (!sec) return null;
      const ov = {
        overY: Math.max(0, sec.scrollHeight - sec.clientHeight),  // 布局像素、不受 reveal 缩放影响
        overX: Math.max(0, sec.scrollWidth - sec.clientWidth),
      };
      const imgs = Array.from(sec.querySelectorAll('img')).map((im) => ({
        src: im.getAttribute('src'), broken: im.complete && im.naturalWidth === 0,
      }));
      const ifr = sec.querySelector('iframe');
      const asideCount = sec.querySelectorAll('aside.notes').length;
      return {
        no: idx + 1,
        title: (sec.querySelector('h1,h2')?.textContent || '').replace(/\s+/g, ' ').trim().slice(0, 60),
        template: sec.getAttribute('data-template'),
        state: sec.getAttribute('data-state'),
        iframeSrc: ifr ? ifr.getAttribute('src') : null,
        ov, imgs, asideCount,
      };
    }, i);
    if (!info) continue;
    await page.screenshot({ path: path.join(outDir, `slide_${pad(i)}.png`) });
    if (info.ov.overY > 2 || info.ov.overX > 2) {
      flag('P1', 'overflow', `第${info.no}页「${info.title}」`, `Y +${info.ov.overY}px X +${info.ov.overX}px`);
    }
    for (const im of info.imgs) if (im.broken) flag('P0', 'broken-image', `第${info.no}页`, im.src);
    if (args.phase >= 2 && info.asideCount > 1) {
      flag('P1', 'notes-dup', `第${info.no}页`, `aside.notes ×${info.asideCount}（应≤1，重复会显示两次）`);
    }
    slides.push(info);
  }
  return slides;
}

// ===== B. 离线纯净（扫真实外链资源 + 外部请求）=====
// 只匹配「真的会发起网络加载」的外链——src/href 指向 http(s):// 或协议相对 //host 的资源。
// 不再匹配注释里的裸字 "cdn"（模板自带 "no remote dependencies" 之类良性声明会被自伤误报）。
const EXTERNAL_RES = /(?:\bsrc|\bhref)\s*=\s*['"](?:https?:)?\/\/[^'"]+['"]/i;
function offlinePurity() {
  const files = [indexHTML, ...listInteractive()];
  for (const f of files) {
    const txt = fs.readFileSync(f, 'utf8');
    const lines = txt.split('\n');
    lines.forEach((ln, i) => {
      // 跳过 HTML 注释行（注释里出现 cdn/http 不会真正加载）
      const t = ln.trim();
      if (t.startsWith('<!--') || t.startsWith('*') || t.startsWith('//')) return;
      if (EXTERNAL_RES.test(ln)) flag('P2', 'external-res', `${path.basename(f)}:${i + 1}`, t.slice(0, 90));
    });
  }
  // 真正的运行期外链由 page.on('request') 收集（externalRequests），见 main()——那是权威判据。
}
function listInteractive() {
  if (!fs.existsSync(interactiveDir)) return [];
  return fs.readdirSync(interactiveDir)
    .filter((f) => f.endsWith('.html') && !/\.before-|_backup/.test(f))   // 排除备份/早期件
    .map((f) => path.join(interactiveDir, f));
}

// ===== C. 交互各态（进 iframe 逐态推进 + 边界协议 + 结果泄漏分档）=====
async function interactions(page, slides) {
  const targets = slides.filter((s) => s.state === 'iframe' && s.iframeSrc);
  const results = [];
  for (const s of targets) {
    await page.evaluate((no) => window.Reveal.slide(no - 1), s.no);
    await page.waitForTimeout(500);
    const fEl = await page.$('.slides section.present iframe');
    const frame = fEl ? await fEl.contentFrame() : null;   // 进 iframe 用 contentFrame，不 re-goto
    if (!frame) { flag('P0', 'interaction', `第${s.no}页`, 'iframe contentFrame 不可用'); continue; }

    // mode: read the template's DOM contract (body.dataset.mode), penetrating the iframe.
    // The interaction templates set `document.body.dataset.mode = DATA.meta.mode` at init —
    // this is the verification interface, NOT a source grep. Fall back to DECK_STIMULI.meta,
    // then 'faithful', so a non-conforming deck still gets a (conservative) bucket.
    const mode = await frame.evaluate(() =>
      (document.body && document.body.dataset && document.body.dataset.mode)
      || (window.DECK_STIMULI && window.DECK_STIMULI.meta && window.DECK_STIMULI.meta.mode)
      || 'faithful').catch(() => 'faithful');

    // 注入 revealNav 探针：监听 iframe→parent 的边界翻页消息
    await page.evaluate(() => { window.__revealNavSeen = []; window.addEventListener('message', (e) => {
      if (e.data && e.data.revealNav) window.__revealNavSeen.push(e.data.revealNav);
    }); });

    // 逐态推进，最多 12 步（防失控）；每态截图 + 抓状态指纹 + 扫泄漏
    const fingerprints = [];
    let advanced = 0;
    let gatedStuck = false;   // 推进卡在答题门、且 autofill 也没能解锁（→ 标 gated，不假报 P0/P1）
    for (let step = 0; step < 12; step += 1) {
      const fp = await frame.evaluate((cfg) => {
        const fromSel = cfg.stateSelectors.map((sel) => {
          const el = document.querySelector(sel); return el ? el.textContent : '';
        }).join('|');
        return fromSel || document.body.innerText.replace(/\s+/g, ' ').trim();   // 选择器缺失→整页文本兜底
      }, CFG);
      fingerprints.push(fp);
      await frame.evaluate(() => {}).catch(() => {});
      await page.screenshot({ path: path.join(outDir, `interaction_s${pad(s.no)}_step${pad(step)}.png`) });

      // 结果泄漏分档扫描
      const text = await frame.evaluate(() => document.body.innerText).catch(() => '');
      if (mode === 'faithful') {
        for (const sig of CFG.resultSignals) {
          if (new RegExp(sig).test(text)) {
            flag('P0', 'result-leak', `第${s.no}页 step${step} (faithful)`, `命中结果信号「${sig}」——faithful 不许展示结果`);
            break;
          }
        }
      } else {
        // experiential 已废弃——此分支为防回退闸，命中即 P0（勿删）
        for (const sig of CFG.bridgeSignals) {
          if (new RegExp(sig).test(text)) {
            flag('P0', 'bridge-leak', `第${s.no}页 step${step} (experiential)`, `命中越线桥接「${sig}」——不许把听众输入回代成归类结论`);
            break;
          }
        }
      }

      // 点「下一步」。先看 next 是否被答题门禁用——禁用则尝试 autofill 一个未选中的必答控件再推进。
      const next = await frame.$(CFG.nextSelector);
      if (!next) { if (step === 0) flag('P2', 'interaction', `第${s.no}页`, `未找到 next 控件 ${CFG.nextSelector}（用 --interaction-config 覆盖）`); break; }
      let nextDisabled = await next.evaluate((el) => el.disabled === true || el.getAttribute('disabled') !== null).catch(() => false);
      if (nextDisabled) {
        // 答题门：在 iframe 内点一个「可见、未选中」的必答控件（likert 点 / 选项 / radio），解锁后再推进。
        const filled = await frame.evaluate((sels) => {
          for (const sel of sels) {
            const cands = Array.from(document.querySelectorAll(sel)).filter((el) => {
              const r = el.getBoundingClientRect();
              const visible = r.width > 0 && r.height > 0;
              const chosen = el.classList.contains('sel') || el.getAttribute('aria-checked') === 'true';
              return visible && !chosen && !el.disabled;
            });
            // 量表多题：每个 .scale 容器各点一个，否则只解一题不够解锁
            const groups = new Map();
            cands.forEach((el) => {
              const grp = el.closest('.qitem') || el.closest('.scale') || el.closest('.choices') || document.body;
              if (!groups.has(grp)) groups.set(grp, el);
            });
            if (groups.size) { groups.forEach((el) => el.click()); return true; }
          }
          return false;
        }, CFG.autofillSelectors).catch(() => false);
        await page.waitForTimeout(250);
        nextDisabled = await next.evaluate((el) => el.disabled === true || el.getAttribute('disabled') !== null).catch(() => false);
        if (nextDisabled) {
          // autofill 没能解锁这道门——优雅跳过，标 gated（需人工 / --interaction-config 提供 autofill 选择器），不假报。
          gatedStuck = true;
          flag('P2', 'interaction', `第${s.no}页 step${step}`, `答题门未解锁（autofill 未命中必答控件）→ gated，需人工或 --interaction-config 补 autofillSelectors`);
          break;
        }
      }
      await next.click().catch(() => {});
      await page.waitForTimeout(400);
      const fp2 = await frame.evaluate((cfg) => {
        const fromSel = cfg.stateSelectors.map((sel) => { const el = document.querySelector(sel); return el ? el.textContent : ''; }).join('|');
        return fromSel || document.body.innerText.replace(/\s+/g, ' ').trim();
      }, CFG);
      if (hash(fp2) !== hash(fp)) advanced += 1;
    }
    if (advanced === 0 && !gatedStuck) flag('P1', 'interaction', `第${s.no}页`, '点击 next 后状态无变化（交互可能坏了）');

    // 边界翻页：推到末态后再点 next，应发出 revealNav:next。
    // 只有「探针真正走到了末态」才有资格判定边界协议——若卡在答题门（gatedStuck），标 gated 而非假报 P1。
    const navSeen = await page.evaluate(() => window.__revealNavSeen || []);
    if (!navSeen.includes('next')) {
      if (gatedStuck) {
        flag('P2', 'boundary-nav', `第${s.no}页`, 'gated—探针卡在答题门未达末态，边界翻页协议未测（需人工或 --interaction-config 补 autofillSelectors）');
      } else {
        flag('P1', 'boundary-nav', `第${s.no}页`, '到边界未发 postMessage{revealNav:"next"}——交互页方向键将翻不动整个 deck');
      }
    }
    results.push({ slide: s.no, mode, advanced, navSeen, gated: gatedStuck });
  }
  return results;
}

// ===== D. speaker-view notes 分层 + 去 AI 禁忌 =====
async function speakerNotes(browser) {
  // 真实渲染 notes：reveal notes 插件的 speaker-view 解析 aside.notes
  const sv = path.join(deckDir, 'reveal', 'plugin', 'notes', 'speaker-view.html');
  // 在主页面里断言每页 aside.notes 的 ul/li 结构 + 去 AI 禁忌（渲染态兜底）
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await waitDeck(page);
  const layered = await page.evaluate(() => {
    const out = [];
    document.querySelectorAll('.slides section').forEach((sec, idx) => {
      const a = sec.querySelector('aside.notes');
      if (!a) return;
      const hasList = !!a.querySelector('ul li');
      const hasNested = !!a.querySelector('li ul li');
      out.push({ no: idx + 1, hasList, hasNested, text: a.innerText.replace(/\s+/g, ' ').trim() });
    });
    return out;
  });
  for (const n of layered) {
    if (!n.hasList) flag('P1', 'notes-flat', `第${n.no}页`, 'aside.notes 无 <ul><li> 分层结构（备注塌成纯文本）');
    for (const taboo of CFG.voiceTaboos) {
      if (new RegExp(taboo).test(n.text)) flag('P1', 'voice-taboo', `第${n.no}页 notes`, `命中去 AI 硬禁忌「${taboo}」`);
    }
  }
  await page.close();
  if (!fs.existsSync(sv)) {
    flag('P2', 'speaker-view', 'reveal/plugin/notes/speaker-view.html', '未找到 speaker-view.html，无法在真实演讲者视图复核分层（请确认 notes 插件已内置）');
  }
  return layered;
}

// ===== E. 双屏同步 + 焦点 =====
async function dualScreenAndFocus(browser, slides) {
  // 焦点守卫核验：守卫按设计抽进外置 assets/reveal_focus_patch.js（D-④ 单一真源），
  // 不在 index.html 内联。所以核「index.html 引入了该 patch + patch 文件存在 + 含守卫」，
  // 而非 grep index.html 找字面量（那必然误报 P0）。真正的判据是下面的 ArrowRight 行为测试。
  const idxTxt = fs.readFileSync(indexHTML, 'utf8');
  const patchRef = /<script[^>]+src=['"][^'"]*reveal_focus_patch\.js['"]/i.test(idxTxt);
  const patchPath = path.join(deckDir, 'assets', 'reveal_focus_patch.js');
  const patchExists = fs.existsSync(patchPath);
  const guardInline = /self\s*!==\s*window\.top|window\.self\s*!==\s*window\.top|self\s*!==\s*top/.test(idxTxt);
  const guardInPatch = patchExists
    && /self\s*!==\s*window\.top|window\.self\s*!==\s*window\.top|self\s*!==\s*top/.test(fs.readFileSync(patchPath, 'utf8'));
  if (!guardInline && !(patchRef && guardInPatch)) {
    flag('P0', 'focus-guard', patchRef ? 'assets/reveal_focus_patch.js' : 'index.html',
      '缺焦点守卫 self!==window.top（index.html 未内联、外置 patch 也未引入/不含守卫）——演讲者视图预览实例会抢焦点、主放映方向键翻不动');
  }

  // 焦点动态：进交互页 → 按右键 → 主放映 slide index 应 +1（焦点没被偷走的可观测证据）
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  await waitDeck(page);
  const firstIv = slides.find((s) => s.state === 'iframe');
  if (firstIv) {
    await page.evaluate((no) => window.Reveal.slide(no - 1), firstIv.no);
    await page.waitForTimeout(600);
    const before = await page.evaluate(() => window.Reveal.getIndices().h);
    // 在交互末态按右键应触发边界翻页；这里直接按右键看主放映是否最终能前进
    await page.keyboard.press('ArrowRight');
    await page.waitForTimeout(500);
    const after = await page.evaluate(() => window.Reveal.getIndices().h);
    if (after <= before) {
      // 不一定是 bug（可能交互内部还有步），仅记观察项
      flag('P2', 'focus-nav', `第${firstIv.no}页`, `交互页按右键后主放映索引未前进(${before}→${after})——若交互已在末态则为焦点/边界问题`);
    }
  }
  await page.close();

  // 双屏同步：开两个独立 page 加载同一交互，A 推进 → B 应通过 BroadcastChannel 镜像。
  // 频道名「运行时从 DOM 取」——模板把它写到 body.dataset.syncChannel（不靠源码正则抓字面量，
  // 因为频道名是 DATA.meta.channel||(DECK_ID+"-sync") 运行时构造的，源码里根本没有字面量）。
  const ivFiles = listInteractive();
  if (ivFiles.length === 0) return;
  const url = 'file://' + ivFiles[0];
  const A = await browser.newPage({ viewport: { width: 1192, height: 600 } });
  const B = await browser.newPage({ viewport: { width: 1192, height: 600 } });
  await A.goto(url, { waitUntil: 'networkidle' });
  await B.goto(url, { waitUntil: 'networkidle' });
  await A.waitForTimeout(400); await B.waitForTimeout(400);

  // 运行时读频道名（仅用于报告/确认契约；镜像测试本身不依赖知道频道名）
  const channel = await A.evaluate(() =>
    (document.body && document.body.dataset && document.body.dataset.syncChannel)
    || (window.DECK_STIMULI && window.DECK_STIMULI.meta && window.DECK_STIMULI.meta.channel)
    || null).catch(() => null);
  // 探测 BroadcastChannel 是否可用：不可用则记 P2（该 deck 不支持双屏同步），不假报 P1。
  const bcAvailable = await A.evaluate(() => typeof window.BroadcastChannel === 'function').catch(() => false);
  if (!bcAvailable) {
    flag('P2', 'dual-sync', path.basename(ivFiles[0]), 'BroadcastChannel 不可用（环境不支持）——双屏同步无法验证');
    await A.close(); await B.close();
    return;
  }

  // 环境前置探测：raw BroadcastChannel 能否在「两个独立 page」之间传播。
  // 某些 headless Chromium 把每个顶层 page（尤其 file://）放进不同的 agent cluster，
  // BroadcastChannel 在 page 间根本不互通——此时即便 deck 同步代码完全正确，B 也收不到，
  // 会把环境局限误报成「双屏同步断裂」(REV_γ P0-2 的延伸坑)。所以先发一条裸 ping：
  //   能跨页 → 镜像测试可信，A 推进后 B 不跟 = 真 P1；
  //   不能跨页 → 该 harness 无法承载此信号，记 P2「环境不互通，未能验证」，不假报 P1。
  const probeCh = channel || 'deck-sync';
  await B.evaluate((ch) => { window.__bcProbe = null; const c = new BroadcastChannel(ch); c.onmessage = (e) => { if (e.data && e.data.__rqProbe) window.__bcProbe = 1; }; }, probeCh).catch(() => {});
  await A.evaluate((ch) => { const c = new BroadcastChannel(ch); c.postMessage({ __rqProbe: 1 }); }, probeCh).catch(() => {});
  await A.waitForTimeout(400);
  const bcCrossesPages = await B.evaluate(() => window.__bcProbe === 1).catch(() => false);
  if (!bcCrossesPages) {
    flag('P2', 'dual-sync', channel ? `channel=${channel}` : path.basename(ivFiles[0]),
      'BroadcastChannel 在本 headless 环境的两个独立 page 间不互通（agent-cluster 隔离）——双屏镜像无法在此验证；需有头/同 context iframe 复核');
    await A.close(); await B.close();
    return;
  }

  const snap = (p) => p.evaluate((cfg) => {
    return cfg.stateSelectors.map((s) => { const el = document.querySelector(s); return el ? el.textContent : ''; }).join('|')
      || document.body.innerText.replace(/\s+/g, ' ').trim().slice(0, 200);
  }, CFG);
  const bBefore = await snap(B);
  // A 推进一步（同样要过答题门——先 autofill 必答控件再点 next）
  await A.evaluate(({ sels, next }) => {
    const nx = document.querySelector(next);
    if (nx && (nx.disabled || nx.getAttribute('disabled') !== null)) {
      for (const sel of sels) {
        const cand = Array.from(document.querySelectorAll(sel)).find((el) => {
          const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0
            && !el.classList.contains('sel') && el.getAttribute('aria-checked') !== 'true' && !el.disabled;
        });
        if (cand) { cand.click(); break; }
      }
    }
  }, { sels: CFG.autofillSelectors, next: CFG.nextSelector }).catch(() => {});
  await A.waitForTimeout(200);
  const aNext = await A.$(CFG.nextSelector);
  if (aNext) {
    await aNext.click().catch(() => {});
    await A.waitForTimeout(600);   // 给 BroadcastChannel 传播
    const bAfter = await snap(B);
    if (hash(bAfter) === hash(bBefore)) {
      flag('P1', 'dual-sync', channel ? `channel=${channel}` : path.basename(ivFiles[0]),
        'A 窗口推进后 B 窗口未镜像（双屏同步断裂或 applyingRemote 回环防护误伤）');
    }
  }
  await A.close(); await B.close();
}

// ===== F. 独立打开 =====
async function standalone(browser) {
  const files = listInteractive();
  for (const f of files) {
    const page = await browser.newPage({ viewport: { width: 1192, height: 600 } });
    const name = path.basename(f);
    page.on('console', (m) => { if (m.type() === 'error') { consoleErrors.push(`[standalone:${name}] ${m.text()}`); flag('P1', 'console-error', name, m.text().slice(0, 100)); } });
    page.on('requestfailed', (r) => { failedRequests.push(`[${name}] ${r.url()}`); flag('P0', 'broken-link', name, r.url()); });
    page.on('request', (r) => { if (/^https?:/.test(r.url())) externalRequests.push(`[${name}] ${r.url()}`); });
    await page.goto('file://' + f, { waitUntil: 'networkidle' });
    await page.evaluate(async () => { if (document.fonts && document.fonts.ready) await document.fonts.ready; });
    const ov = await page.evaluate(() => ({
      overY: Math.max(0, document.documentElement.scrollHeight - window.innerHeight),
      overX: Math.max(0, document.documentElement.scrollWidth - window.innerWidth),
    }));
    if (ov.overY > 2 || ov.overX > 2) flag('P1', 'overflow', name, `独立打开溢出 Y +${ov.overY}px X +${ov.overX}px`);
    await page.screenshot({ path: path.join(outDir, `interaction_standalone_${name.replace('.html', '')}.png`) });
    await page.close();
  }
}

// ---------- 报告 ----------
function writeReport(meta) {
  const bySev = (s) => issues.filter((i) => i.sev === s);
  const L = [];
  L.push('# deck render-QA 报告');
  L.push('');
  L.push(`- deck：\`${deckDir}\``);
  L.push(`- phase：${args.phase}（${args.phase === 1 ? '装配后' : '装入后'}）｜ 生成：${new Date().toISOString()}`);
  L.push(`- 总页数：${meta.totalSlides}｜交互页：${meta.interactiveCount}`);
  L.push(`- 问题：P0 ${bySev('P0').length}｜P1 ${bySev('P1').length}｜P2 ${bySev('P2').length}`);
  L.push('');
  for (const sev of ['P0', 'P1', 'P2']) {
    const list = bySev(sev);
    L.push(`## ${sev}（${list.length}）`);
    if (list.length === 0) L.push('- 无。');
    for (const it of list) L.push(`- [${it.area}] ${it.where}：${it.msg}`);
    L.push('');
  }
  if (externalRequests.length) {
    L.push('## 外部请求（应为空——离线纯净）');
    for (const r of externalRequests) L.push(`- ${r}`);
    L.push('');
  }
  fs.writeFileSync(path.join(outDir, 'render_qa_report.md'), L.join('\n'));
  fs.writeFileSync(path.join(outDir, 'render_qa_report.json'),
    JSON.stringify({ meta, issues, consoleErrors, failedRequests, externalRequests }, null, 2));
}

// ---------- main ----------
(async () => {
  offlinePurity();
  const browser = await chromium.launch({ headless: true });
  const page = await browser.newPage({ viewport: { width: 1280, height: 720 } });
  page.on('console', (m) => { if (m.type() === 'error') { consoleErrors.push(`[deck] ${m.text()}`); flag('P1', 'console-error', 'index.html', m.text().slice(0, 100)); } });
  page.on('requestfailed', (r) => { failedRequests.push(r.url()); flag('P0', 'broken-link', 'index.html', r.url()); });
  page.on('request', (r) => { if (/^https?:/.test(r.url())) externalRequests.push(r.url()); });

  await waitDeck(page);
  const slides = await perSlide(page);
  const ivResults = await interactions(page, slides);
  await page.close();

  await standalone(browser);

  if (args.phase >= 2) {
    await speakerNotes(browser);
    await dualScreenAndFocus(browser, slides);
  }

  await browser.close();
  writeReport({
    totalSlides: slides.length,
    interactiveCount: slides.filter((s) => s.state === 'iframe').length,
    interactions: ivResults,
  });

  const p0 = issues.filter((i) => i.sev === 'P0').length;
  const p1 = issues.filter((i) => i.sev === 'P1').length;
  console.log(`render-QA done → ${outDir}/render_qa_report.md`);
  console.log(`P0 ${p0} | P1 ${p1} | P2 ${issues.filter((i) => i.sev === 'P2').length}`);
  process.exit(p0 + p1 > 0 ? 1 : 0);   // 有 P0/P1 非 0 退出，便于 audit 机器判停
})().catch((e) => { console.error('render-QA 失败：', e); process.exit(2); });
