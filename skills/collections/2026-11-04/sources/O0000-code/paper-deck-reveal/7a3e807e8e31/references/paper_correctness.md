# Paper-grade correctness & figures — the gate that survives a line-by-line empiricist advisor

> Read this when you are about to **finalize** a deck made from an empirical paper, or whenever
> the work touches statistics typesetting, in-text citations, "what the paper actually said", or
> figures. This is the gate the SadArt (案例 A) deck passed for an advisor who "要求非常高，一定要
> 是论文级别的". It is the increment this skill adds over a generic deck builder — a generic
> presentation tool has no opinion about whether *p* is italic or whether a footnote attributed a
> finding to the right group of studies. This file does.
>
> **Five sub-gates, run before delivery, none skippable** (risk_distillation A4):
> 1. Statistics italics (APA 7 §6.44)
> 2. In-text APA citation judgment (parenthetical = borrowed; none = the paper's own view)
> 3. Content-attribution check against the original (claims, verbs, counts)
> 4. Citation-metadata DOI verification — hands off to the `academic-ref-check` skill
> 5. Figures (figure-number ≠ file-number, eyes-on color semantics, read-aids, provenance)
>
> Gate 4 ("is the citation real?") and gate 3 ("is the statement right?") are complementary: one
> checks the reference, the other checks the sentence. Both are required.
>
> **Non-paper input (the direct-MD entry, `pipeline.md` §0.5): the gates idle — they are not skipped.**
> All five still run. A gate with nothing of its kind to check simply comes up empty: no statistics →
> Gate 1 finds nothing to italicize; no citations → Gates 2 and 4 have no references to judge or verify;
> no source paper → Gate 3 degrades from "check the claim against the original" to "**the deck is
> faithful to the input material — nothing added, nothing embellished**", which is the same gate aimed
> at the material the user actually gave you. **"Idle" and "skipped" are different states**: idle is a
> *result* you report ("Gate 2: no borrowed claims on any slide — empty"); skipped is a *discipline
> failure*. `pipeline.md` §0.5's 「正确性门按输入性质裁剪」 means the first, and the two statements do
> not conflict. Declaring a gate inapplicable **without running it** is the thing 「不可省」 forbids.

---

## Table of contents (this file is >300 lines — jump to the gate you need)

- **Why these and not "just proofread"** — the recurring trap stated once
- **Gate 1 — Statistics italics** (APA 7 §6.44): container precondition · per-token algorithm · α/β stance · batchable
- **Gate 2 — In-text APA citation judgment**: parenthetical=borrowed / none=own-view · three hard requirements
- **Gate 3 — Content-attribution check** against the original PDF: two worked cases + the reusable sub-procedure
- **Gate 4 — Citation-metadata DOI verification**: hand off to the `academic-ref-check` skill
- **Gate 5 — Figures**: six extensions (content-hash map · PIL stitch · read-aid · provenance · eyes-on color · sourcing table)
- **Appendix — APA 7 Table 6.5** italic/upright reference + Grisanzio self-check

---

## Why these and not "just proofread"

A generic model already proofreads prose. What it does **not** do by default, and what costs
credibility in front of an empiricist advisor, is: it leaves *p* upright, it invents a citation
year, it attributes a constraint to the wrong subset of prior studies, and it captions a figure
from its filename. Each of these is invisible while writing and only surfaces when someone checks
against the manual or the source PDF. That checking is what this file encodes — as judgment
algorithms keyed on *symbol category* and *sentence nature*, not as a checklist of the specific
symbols one paper happened to use.

**The recurring trap, stated once:** a rule's *full set* is not any one paper's *actual set*. The
SadArt deck's visible text reports `b p M N SD t α h`; the APA italic rule also covers `r SE d F R
χ η² z` etc. that simply did not appear in that slide. Do not encode "the symbols SadArt used" as
the rule. Encode the category test, which covers symbols no sample paper contained (Grisanzio's
`r(190)`, `β`, `AIC`, spline — none in SadArt).

---

## Gate 1 — Statistics italics (APA 7 §6.44 + Table 6.5)

### The container precondition (do this first, or the lint is unreliable) — D-③

Decide **one** element that owns italic *semantics* and keep sizing/color on a *separate*
element. In the SadArt source, italics leaked across two owners: `<em>` carried
`font-style: italic`, **and** `.stat` independently carried `font-style: italic` (theme.css:103),
and `α` was wrapped as `<span class="stat">α</span>` while statistic letters elsewhere used
`<em>`. Two italic owners means a lint that scans for "unwrapped symbols" cannot trust either
container, and a restyle of one silently desynchronizes the other.

**Convention this skill adopts:**
- `<em>` is the **only** element that means "this is italic because it is a Latin statistic
  symbol." If it is a statistic letter, it is in `<em>`. Full stop.
- `.stat` (and `.bv`, `.sv`, `.num` etc.) control **size / color / tabular-nums only** — never
  `font-style`. Numbers inside them stay upright automatically; an `<em>` inside them is what
  goes italic (`.stat em`, not `.stat`).

This makes `stat_italic_lint.py` meaningful: "a Latin statistic glyph not inside `<em>`" becomes a
true defect signal instead of a false positive on `.stat`-styled spans.

> **Gotcha caught live.** Running `stat_italic_lint.py` against the SadArt deck *after* it was
> declared "paper-grade final" still surfaced three residuals: `<span class="bv">b = 1.49</span>`,
> `b = 1.03`, and `<span class="stat">r</span> = .81`. The `.bv`/`.stat` classes italicize via
> `font-style: italic` on the **whole span**, so the `b`/`r` looked right on screen — but the
> *digits* (`1.49`) were italicized too (APA wants numbers upright), and the italic came from a
> class instead of `<em>`. This is precisely the dual-owner drift: it renders "fine" yet is wrong
> on two counts and invisible to the eye. Wrapping the *letter only* in `<em>` and stripping
> `font-style` off `.bv`/`.stat` fixes both. The lesson: "looks italic in the browser" is not the
> same as "the right token is italic for the right reason."

### The judgment algorithm — decide per token, never per block

Statistics typesetting is **not** "italicize the whole stat line." A single line mixes italic and
upright by token: `χ²(1, N = 261) = 1.8, p = .18` → χ² upright, *N* italic, every number upright,
*p* italic. Scan left to right and classify each glyph:

| Token class | Decision | Why |
|---|---|---|
| **Single Latin letter as a statistic** | **italic** (`<em>`) | APA 7 §6.44 — *M SD N n p t F r R b SE d g z U Mdn HR OR* etc. The letter, not the word: *N* the sample size is italic; "N/A" is not. |
| **Greek letter** | **upright** | APA 7 is explicit: "Greek letters are not italicized." Covers χ², η², λ, ρ, population parameters. (One nuance for α/β below.) |
| **Multi-letter abbreviation / vector / algorithm name** | **upright** | ACME, ADE, CI, AIC, GAMM, lme4, OLS, ANOVA. Multi-letter ⇒ upright. |
| **Number, subscript, operator, bracket, df in parens** | **upright** | always — `[1.23, 1.76]`, `= .001`, `(190)`. |

The covering set (APA Table 6.5) is broader than any one deck. **Give the writer the table, not a
guessed subset** — see the appendix at the bottom. The two-letter cases are where a naive
"single=italic, multi=upright" heuristic breaks: *SE*, *Mdn* are **italic** (two letters but still
statistics), while *CI* is **upright**. The table resolves each individually; do not heuristically
infer them.

### α / β — the one defensible stance, stated explicitly (D-③, P1_E blind-spot 1)

α and β are Greek, so the blanket rule says upright — yet the SadArt deck italicizes Cronbach's
*α*, and the Grisanzio writeup italicizes *β*. This is not an error to "fix"; it is a real APA
ambiguity. The defensible, internally-consistent stance this skill takes:

> **A Greek letter used as a *sample statistic* — Cronbach's *α* (a reliability coefficient), a
> standardized regression *β* (a coefficient estimate) — is italic. A Greek letter used as a
> *population parameter or test statistic* — population α, β, ρ; χ², η², λ — is upright.**

So `α = .95` for a measured reliability is italic; χ² is upright; both are consistent under "is
this glyph a computed sample statistic, or a parameter/test statistic?" State this basis in the
deck's correctness notes so the choice is defensible if questioned. (The alternative — "all Greek
upright, including Cronbach's α" — is also defensible and stricter; pick one and be consistent.
The forbidden state is α italic while χ² upright with **no stated rule**, which is what "carries
internally inconsistent" means.)

### Risk level — batchable, unlike citations

Italics barely change glyph width, so toggling them is near-zero layout risk and can run as a
batch pass (the SadArt fix was 5 upright residuals → `<em>`, zero overflow). Contrast gate 2:
adding a citation parenthesis **can** reflow a tightly-packed slide and must be checked per
instance. **Italics batch; citations do not.**

---

## Gate 2 — In-text APA 7 citation judgment

### The decision axis (the user's own rule, encode it verbatim)

> **A sentence with a parenthetical = it is reporting another work → it must carry `(Author,
> Year)`. A sentence with no parenthetical = default it is the paper's own view → add nothing.**

The default state is "the paper's own view → no citation." **Adding** a citation is the marked
move, triggered when a sentence states a *prior finding, prior method, or prior phenomenon* —
typically in the intro, literature review, or "where this hypothesis comes from" passages.

| Sentence nature | Action |
|---|---|
| Reporting others' literature (phenomenon, prior evidence, prior hypothesis) | sentence-final `(Author, Year)`, APA 7 |
| The paper's own view / inference / conclusion (mechanism, discussion, summary, limitation) | add nothing — already "own view" by default |
| A **borrowed concept** the paper runs inside its own framework | **gray zone → Open Question, escalate to the user. Do not silently decide.** |

### Three hard requirements

1. **Author + Year, both, always.** APA in-text with an author but no year is half a citation. The
   SadArt v1 bug was exactly this: phenomenon source-lines had `Koopman；Rozin et al.…` with no
   years; the fix was `Koopman, 2013；Rozin et al., 2013`. Missing year = defect.
2. **The gray zone escalates, it does not self-resolve.** When a construct is *both* "a concept
   the paper borrowed" and "the paper's own theoretical framing," it is a judgment call. List it as
   an Open Question for the user; do not pick a side. (SadArt did exactly this for two borrowed
   concepts.)
3. **Citation completion is per-instance render-checked.** A single added parenthesis can break a
   density-tuned layout. After adding, re-render that page and confirm no overflow; if it breaks
   and cannot be nudged, escalate rather than force it. (Italic edits skip this; citation edits
   require it.)

---

## Gate 3 — Content-attribution check against the original PDF

This is the hardest and most advisor-proof sub-gate: **go back to the source and verify the
sentence, not just the citation.** Two canonical SadArt cases show the shape of the work:

**Case A — a footnote attributed a constraint to the wrong group of studies.** A footnote said
"prior stimuli were all visual/images," but the same page's table listed Zwaan (1991), who used
*text*. Back to the paper: it actually split prior work into two groups — one on "framing changes
*response*" (includes Zwaan, who changed *reading time*, not liking) and one on "framing raises
*liking*" (the all-images set). The "all visual" constraint belonged only to the liking group; the
deck had pinned it onto the group containing Zwaan. Fix: re-attribute the constraint to the
liking-measuring studies and note "Zwaan used text but measured reading, not liking." The
contradiction dissolved.

**Case B — term precision is context-dependent, not global.** The user flagged that "empathy" in
one place was more precisely "interpersonal response." Fix: change only the one general-usage
heading; **keep "empathy"** on the hypothesis page where it is a *precise construct contrast*
against appropriation. Same word, different precision demand by context — **never a global
find-replace.**

### The sub-procedure (the reusable method)

1. For **any** "prior research / others found X" sentence, go back to the source and check three
   things: **attribution** (which group of studies does this constraint belong to?), **verb** (did
   Zwaan measure *reading* or *liking*?), **count** (4 studies or 5?).
2. **A same-page self-contradiction is a high-value signal** — two statements that both look right
   but conflict usually mean two different sources got stacked onto one page. Split them back at the
   source.
3. **The check chain extends** — fixing one spot often surfaces an adjacent second (Case A's fix
   led to re-checking Kirk/Silveira). Follow it to the end.
4. **Term precision tracks context** — a loose general usage and a precise construct contrast can
   use different words; do not unify them globally.
5. **A doubtful exact count is better deleted than gambled** — SadArt deleted a self-written "(4
   studies total)" that was easy to challenge and did not affect the conclusion. Delete beats bet.

---

## Gate 4 — Citation-metadata DOI verification (hand off to `academic-ref-check`)

Gate 3 checks whether the *statement* is right; gate 4 checks whether the *reference* is real —
does the paper exist, do author/journal/year match. These are complementary; run both.

**Do not reimplement verification.** The `academic-ref-check` skill owns it. **If the skill is
present in this environment, load it via the `Skill` tool first**; loading is also what locates
it, so do not hardcode an absolute path. Then drive its HTTP entry point — a script named
`verify_http.py` that ships **inside that skill's own directory, not this repo** (nothing by that
name exists here; resolve it from the loaded skill, e.g. discover it under
`~/.claude/skills/academic-ref-check/` if present rather than assuming that path exists on every
machine):

```bash
# OpenAlex + CrossRef public HTTP, no API key. Parses a raw citation list itself.
# Resolve verify_http.py from the loaded academic-ref-check skill (path varies per machine):
python3 "$(dirname "$(find ~/.claude/skills/academic-ref-check -name verify_http.py 2>/dev/null | head -1)")"/verify_http.py \
  --in-text <deck_references.md> --out-dir <out>
```

If `academic-ref-check` is not installed in this environment, **do not skip Gate 4** — fall back to
MCP DOI lookup (`mcp__openalex__*` / `mcp__semantic-scholar__*` if present) or manual per-reference
DOI verification. The gate is non-skippable; only the *tool* used to satisfy it is environment-dependent.

**Where to get it:** `academic-ref-check` is distributed inside the author's
`O0000-code/meta-analysis-skill` repository (under `skills/academic-ref-check/`), licensed
**noncommercial** (PolyForm-Noncommercial-1.0.0 for code, CC-BY-NC-SA-4.0 for docs). It is
deliberately **not bundled** into this repo — those terms are incompatible with this repo's
license; clone it separately and mind the noncommercial restriction.

- Output: `L11_ref_verify_report.md` (human, green/yellow/red/unverified) + `.json` (machine, with
  `title_sim` / `matched_by`).
- **Exit codes wire straight into the delivery preflight:** red → 1, else unverified → 3, else
  yellow → 2, else all-green → 0. Treat non-zero as "do not deliver until resolved."
- **Iron law (from that skill, do not break):** a network failure or a no-match is **never** faked
  green. "Unverified" renders as yellow and must be re-run; it is not a pass. Chinese-language refs
  the international DBs do not cover land yellow (normal), not red.
- MCP cross-check (`mcp__openalex__*`, `mcp__semantic-scholar__*`) is **optional and conditional** —
  only if those MCP servers exist in the environment. Do not block on loading them; the HTTP path is
  the main route.

**Why this gate earns its place — the Grisanzio pressure test.** A draft cited "Grisanzio & Nook
(2021)." The truth: **six** authors (Grisanzio & **Sasse** co-first), corresponding author
**Somerville** (not Nook), online **2020** vs issue **2021**. Every one of those is a
metadata-DOI-gate catch and an author-page catch — exactly the class of error a deck's cover/author
slide ships if no one verifies. Pair this gate with the author-bio multi-source check in
`paper_decomposition.md`.

---

## Gate 5 — Figures

Figure handling follows the image-audit method (origin: the deck-craft pptx pipeline's
`image_audit.md` precedent — its core is inlined here in full; no external file needed) and
extends it. **Core principle: figure number ≠ file number; filenames and original captions are
not trustworthy.** The inlined core:

1. **Contact sheet first (batch triage).** `python3 scripts/contact_sheet.py --dir <images>
   --out contact.png`, then *look* at it — every cell carries a red filename label so
   file↔subject cannot be confused. Open key or ambiguous images at full resolution
   (roughly a third of them).
2. **Correction list + manifest, eyes-on.** For every candidate image record: original
   caption → real main subject (what you actually see) → severity (subject-wrong: must not
   be used as-is / caption-skewed: usable with corrected caption / minor-drift: tidy it) →
   corrected caption + correct use. The only reliable caption is the one written after
   looking at the picture.
3. **The manifest is the ONLY selection source.** Build-time image assignment reads the
   manifest — never filenames, never figure-number arithmetic (source files are routinely
   reused across different "Figure N" captions, and captions routinely describe a minor
   element in frame).
4. **Discipline.** When two images share a name/concept, call out the distinction in the
   manifest; never overstate what a low-resolution image shows (if a label isn't legible,
   don't claim it). Caption tone: neutral on introduction pages (no critique); result /
   diagnosis pages may name the finding.

The extensions below are this skill's paper-specific additions.

**Extension ① — content-hash files: build the file↔figure map by eyes, into a manifest.** A clean
re-extraction often yields content-hashed names (`91a516….jpg`) from which the figure number is
*unrecoverable*. Identify each by **un-fakeable in-frame content**: y-axis labels ("Appropriation"
vs "Liking"), legend text. In SadArt, a legend spelling difference ("Not-Art" in Fig4 vs "Non-Art"
in Fig2/3) became the fingerprint that assigned panels to Fig4. Record file→figure in a manifest;
build-time reads the manifest, never the filename, never figure-number arithmetic.

**Extension ② — rebuild a paneled figure with PIL, not ImageMagick.** When a figure ships as N
separate panels (SadArt Fig4 = 4 violins + 4 scatter + legend), stitch with `stitch_panels.py`
(PIL). **Explicitly not ImageMagick `montage`/`convert`** — its font config breaks on macOS (the
verified failure). Look at each panel to place it (violin row y-axis left, scatter row y-axis left,
legend bottom-right = the original layout), **left-align by row**, reproduce the original geometry.
This is *triggered by* whether this paper's extraction came out paneled — a per-paper condition,
not a per-paper step. (SadArt happened to have Fig4 paneled and the rest whole; Grisanzio may have
none.)

**Extension ③ — every figure gets a read-aid.** Dense paper figures (3–4-panel violin+scatter)
cannot be read at a glance on a projector, so place a one-line read-aid that reads the figure *for*
the audience: `<b>Fig.N</b>` + per-panel gloss + the key slope called out, e.g. "右：挪用×喜爱度
散点，呈强正斜率 (*b* = .66)." Tone follows the inlined image-audit core (point 4 above): neutral
on intro pages, may name the finding on result pages. (The read-aid's *styling* — card class, size, position — is the design
system's job; this gate owns its *content method*: per-panel gloss + key slope.)

**Extension ④ — keep the raw extraction as provenance.** Keep the whole original `images/` folder
in the deliverable even for figures the final deck did not use (SadArt kept Fig3 + Tables 1–5
unused). It answers "where did this figure come from?" under questioning. Layer finished products
(`assets/`) apart from raw material (`images/`).

**Extension ⑤ — color semantics must be eyes-on, never inferred from caption.** A figure's data
colors are the *paper's* encoding and are **not** the deck's `--accent` (see D-②: data-semantic
color ≠ framework accent color, two non-overlapping color domains). They must be confirmed by
looking: SadArt red=non-art/teal=art; **Grisanzio gold=positive / blue=neutral / green=negative**.
These are per-paper and un-inferable from a filename or caption — `eyes-on` is mandatory.

**Extension ⑥ — record the figure-sourcing path as a table.** Getting the original figure is often
a multi-path investigation; record which path worked and which was blocked, e.g. SadArt: Wiley CDN
direct → 403 (Cloudflare); not in PMC OA; OSF had only csv+R; **the only working path** = firecrawl
stealth fetch of the full-text page (200, past Cloudflare) → full-page screenshot → crop per figure.
The method (try multiple paths, record as a table) is universal; which path works is per-paper
(Grisanzio is on Dev Sci + open OSF — likely a different route).

**Extension ⑦ — when the original figure is genuinely unavailable (all paths blocked / copyright /
no per-figure source), an inline SVG schematic + honest label is a SANCTIONED fallback, not a
last resort to apologize for.** If extension ⑥'s path table comes up empty (e.g. Grisanzio's IAPS
images are copyright-blocked and the source dir holds no Grisanzio figures at all), **do not** screenshot
a guessed image or omit the figure. **Hand-draw the figure's *structure* as inline SVG** — the paradigm
flow, the age-trend shape, the bar comparison — in the paper's data-semantic colors (extension ⑤), and
label it honestly: "示意复刻 · 非原图"（schematic, not the original). This is often *clearer* on a
projector than a cropped dense original (a controlled schematic beats an unreadable scan), and it never
fabricates data — it visualizes the *reported* relationship (slope direction, the AIC verdict, the
reversal) without inventing numbers. Rule: **a schematic that honestly diagrams what the paper reported
is legitimate and high-quality; a guessed/AI-generated *facsimile* of the original figure is forbidden**
(that crosses into fabrication, I-3). The honest label is the line between the two.

> **⑦ is the SSOT for the real-figure discipline's one authorized exception.** Three other files state
> the prohibition — `creative_stance.md` §2 L1 (绝对禁令), `render_qa.md` A.3a (设计硬闸),
> `reuse_spectrum.md` §4 (C-craft 结构硬闸) — and each now defers here for the exception. Precedence is
> not a contest: "may this figure be drawn?" is a **science-domain** question and this file is the
> science-domain authority (`design_spec.md` 附录 authority 表). Those three state the rule; ⑦ states
> its boundary.
>
> **The operational test — so the boundary is checkable, not a matter of taste.** A sanctioned schematic
> may render only **directions and orderings the paper itself reported** (this slope rises; A > B; the
> curve reverses at the reported age). It must carry **no axis tick values, no data labels, no point
> coordinates, no legend magnitudes** the paper did not print. **The one-line test: if a viewer can read
> a *number* off your schematic that the paper never stated, you have invented data — P0.** Reported
> numbers may still appear as *text* (a caption reading *b* = .66), because that is transcription, not
> depiction.
>
> **Two boundaries that stay hard:**
> - **The precondition is a genuinely empty path table (⑥), not an inconvenient one.** A schematic is
>   never a shortcut around a figure you could have fetched. Record the blocked paths as ⑥'s table; an
>   undrawn path table means the fallback is not yet authorized.
> - **⑤'s data-semantic colors apply only where the schematic encodes data.** A copyright-blocked
>   *stimulus* stand-in (an IAPS photo, a face) encodes no data, so it gets **no** data-semantic palette
>   — placeholder / abstract stand-in only. That case is exactly what `creative_stance.md` §2 L1's
>   「更不准为此引入金/蓝/绿」 governs, and the two rules do not collide: **data figure → the paper's
>   colors are mandatory; stimulus stand-in → they are forbidden.**

---

## Appendix — APA 7 Table 6.5 italic / upright reference

Give the writer this, not a guessed subset. Italicize when the symbol denotes a sample statistic;
keep upright when it is a number, a Greek letter (parameter/test stat), or a multi-letter
abbreviation.

**Italic (Latin statistic symbols):**
`M` (mean), `Mdn` (median), `SD` (std dev), `SE` (std error), `N` / `n` (sample sizes), `p` (prob),
`t`, `F`, `r` (corr), `R` / `R²` (multiple corr), `b` / `B` (regression coeffs), `d` / `g` (effect
sizes), `z`, `U`, `Q`, `HR` (hazard ratio), `OR` (odds ratio), `df` (as a symbol), `f²`, `s²`.

**Upright (Greek — parameters & test statistics):**
`χ²`, `η²`, `λ`, `ρ`, `τ`, `φ`, population `μ σ α β` (as parameters).
**Sample-statistic exception (this skill's stance):** Cronbach's *α*, standardized *β* → italic.

**Upright (multi-letter abbreviations, numbers):**
`CI`, `ACME`, `ADE`, `AIC`, `BIC`, `GAMM`, `ANOVA`, `OLS`, `lme4`, all digits, df-in-parens, CI
bounds, subscripts, operators, brackets.

**Mixed-line worked example:** `χ²(1, N = 261) = 1.8, p = .18`
→ `χ²` upright, `(1, ` upright, `N` **italic**, ` = 261) = 1.8, ` upright, `p` **italic**, ` = .18`
upright.

---

## Grisanzio self-check: this file's parameter slots

(The generic universal-vs-fill discipline is stated once in SKILL.md's 反过拟合 section; not
repeated here.) **Universal in this file** (any paper, do not hardcode): the per-token italic
algorithm keyed on symbol category; the α/β stance; the container precondition (`<em>` owns italic,
`.stat` owns size); the parenthetical=borrowed / none=own-view citation axis; author+year mandatory;
gray-zone→escalate; the content-attribution sub-procedure (attribution/verb/count, same-page
contradiction, extend the chain, context-dependent term precision, delete-doubtful-counts); the DOI
gate via `academic-ref-check`; figure-number≠file-number; manifest-only selection; read-aid method;
provenance; eyes-on color; the sourcing-path-as-table method; PIL-not-ImageMagick.

**Per-paper fill (parameter slots, never written into the skill):**
- **Abbreviation whitelist** for the lint — rule "multi-letter abbreviation = upright" is universal;
  the *set* is per-paper. SadArt = `{ACME, ADE, CI}`; **Grisanzio = `{AIC, GAMM, CI}` (no ACME/ADE,
  it has no mediation)**. Do not hardcode the SadArt set into `stat_italic_lint.py`.
- **Symbol set actually present** — SadArt `b p M N SD t α h`; Grisanzio adds `r(190)`, `t(191)`,
  `β`, df-in-parens, spline/GAMM. Same rule covers both.
- **Citation density** — Grisanzio's intro cites far more than SadArt's (Larsen 2000, Nolen-Hoeksema
  et al. 2008, Kerr et al. 2019, Oosterwijk 2017, Carstensen & Mikels 2005, Riediger et al.
  2009…). Same judgment rule; more per-instance render-checks.
- **Author/metadata** — N authors, co-first markers, corresponding author, year-vs-issue. Grisanzio:
  6 authors, Sasse co-first, Somerville corresponding, 2020-online vs 2021-issue.
- **Figure list & color semantics** — SadArt Fig1/2/4/5 (skips Fig3), red/teal; Grisanzio
  Fig1-paradigm / Fig2-bars / Fig3★age-reversal / Fig4-viewing-time / Table1-AIC, gold/blue/green.
- **Whether PIL stitching fires** — depends on this paper's extraction being paneled.
- **Sourcing path** — which of CDN / PMC / OSF / full-text-screenshot worked.

**Grisanzio self-check verdict:** every rule in this file holds unchanged on a single-study,
choice-behavior, six-author, no-mediation paper. Only the fill changes — and the fill is exactly the
DOI gate's job to catch (the "& Nook 2021" → six-author/Somerville/2020 correction). That is the
proof the gate is not SadArt-specific.

**Blind spots left for the lead agent:** (a) the α/β stance is a stated *position*, not an APA
mandate — if the advisor insists on strict "all Greek upright," flip the stance and re-lint (one
parameter). (b) Color-semantics eyes-on is currently human; no script extracts a legend's color
mapping — `contact_sheet.py` only triages subjects, not colors. (c) The figure-sourcing table is
documentation, not automation; the actual fetch (firecrawl stealth etc.) lives outside this skill.
