# Empirical Economics Paper Workflow — Detailed Playbook

**Version:** 1.0
**Established:** April–May 2026, validated on two real empirical economics papers
**Applicable to:** UK MSc / PhD / journal-submission empirical economics papers using public data + R + DID / IV / panel-data identification

This document is the detailed companion to the slash command `/论文workflow`.
Use it as the per-project reference manual.

---

## Phase 0 — Inputs from the user

Before starting, collect:

1. **Language** — English / Chinese / other
2. **Submission target** — course paper / dissertation / journal
3. **Word-count range** — strict (e.g. 3,000 for course paper, 12,000 for dissertation)
4. **Deadline** — exact date
5. **Identification training** — DID / IV / RDD / panel FE / time series / GMM
6. **Data constraint** — public-only / institutional access available?
7. **Tool stack** — R / Stata / Python
8. **Reference style** — handbook-specified or default
9. **Topic openness** — predefined / from-zero brainstorm

---

## Phase 1 — Topic + econometric setting lock-in (~30 min)

### 1a. Search GitHub for relevant open Claude Code skills first
- `claesbackman/AI-research-feedback` — econ pre-submission referee report
- `hanlulong/econ-writing-skill` — econ writing rubric, 3-reviewer simulation
- `oceangis/skill_academic-writing-skills` — format polish (LaTeX/Typst/PDF/DOCX)
- `pedrohcgs/claude-code-my-workflow` — academic LaTeX+Beamer+R template
- `zirui-song/claude-skills` — empirical research command set

Read their READMEs to absorb conventions you can apply manually if direct install is blocked.

### 1b. Brainstorm 5 candidate topics
Each candidate must satisfy:
- ① Data downloadable in 1 day
- ② Identification doable in 3 days
- ③ Has anchor paper
- ④ Submission-target-tractable scope
- ⑤ R / Stata packages exist

Output: comparison table with (Topic | Outcome | Data sources | Identification | Anchor paper | Difficulty).

### 1c. Lock econometric setting
Default for staggered DID:
- Main: TWFE event study (region FE + country×round FE)
- Robustness: Callaway-Sant'Anna (2021) doubly-robust ATT(g,t)
- Falsification: 300-permutation placebo
- Pre-trend: joint F-test on β_{−k} coefficients
- Heterogeneity: gender, urban/rural, age band, plus exogenous shock interaction

Default for panel data with country-year:
- Main: country FE + year FE, cluster-robust SE
- Dynamic: Arellano-Bond / Blundell-Bond (with `xtabond2` / `pgmm`)
- IV when available: anchor instrument from anchor paper

Default for non-linear effects:
- Quadratic with country FE + country-specific quadratic time trends
- Compute T* = −β₁ / (2β₂) for the turning point

### 1d. 15-day calendar (or longer for dissertation)
Daily milestones with explicit deliverables.

---

## Phase 2 — Literature review (~1.5 h)

### 2a. Anchor + critique PDFs
- Download anchor paper PDF + any published critique PDFs
- `pdftotext -layout *.pdf > *.txt`
- `grep` the .txt for specification, equations, tables, lag structures
- **Hardcode key parameter tables** from anchor paper appendix (e.g., country-cohort year, treatment dates) into `Data/Raw/<table>.csv`

### 2b. Find 5+ related papers (recent extensions / methodological)
Search for papers from past 5 years that cite or extend the anchor:
- Successor empirical papers
- Methodological refinements
- Recent published critiques
- Surveys / annual reviews

### 2c. Write `Notes/lit_review.md`
For each reference: citation, sample, specification, headline result, what your paper adds.

### 2d. Identify the contribution angle
Three patterns work for short papers:
1. **Replication + extension** — replicate anchor on more recent data, test for structural break
2. **Spec comparison** — apply two competing specs (e.g. linear vs quadratic) on common data
3. **Heterogeneous extension** — re-estimate with new heterogeneity dimension (e.g. COVID, gender)

---

## Phase 3 — Data acquisition (~1 h, NOT 24-48h registration)

### 3a. Public-direct-link strategy
- Test R-package hardcoded URLs first (e.g., `sboysel/afrobarometer` keeps live URLs that bypass institutional registration)
- Verify with `curl -L -s -o /dev/null -w "HTTP=%{http_code} size=%{size_download}\n" <URL>` before bulk downloading
- Document every source URL in `Notes/DATA_ACQUISITION.md`

### 3b. Backup data sources
- **Survey data** — World Bank Microdata Library, university mirrors, replication packages
- **Geographic data** — GADM (UC Davis), Steve Song GitHub, FAO catalog, Natural Earth
- **Climate data** — CRU TS country aggregates (UEA), ERA5 (Copernicus, free)
- **Macro indicators** — WDI (via R `WDI` package), IMF IFS, Penn World Table

### 3c. When restricted-access blocks the design
- Substitute coarser public alternative (e.g., admin1 GADM centroid instead of cluster-level AidData geocode)
- Acknowledge resolution loss explicitly in §3 and §6.4
- Frame as "trade resolution for reproducibility" — this is a positive contribution to the public-data movement

### 3d. Document everything
`Notes/DATA_ACQUISITION.md` should let any reader re-run the full pipeline in under one hour.

---

## Phase 4 — R analysis pipeline (~2.5 h, 6 scripts)

```
Code/
├── 00_setup.R              # packages, paths, options, seed
├── 01_clean_<source>.R     # parse and harmonise per-source raw data
├── 02_compute_distance.R   # spatial / merging operations (if needed)
├── 03_main_regression.R    # main + sensitivity-radii specs + event study
├── 04_robustness.R         # CS, placebo, heterogeneity, drop-X
└── 05_tables_figures.R     # descriptives, maps, saved CSV/PDF
```

### Per-script conventions
- Each sources `00_setup.R` first
- Writes intermediate output to `Data/Intermediate/` or `Data/Clean/`
- Saves final tables to `Results/Tables/*.csv` and `*.tex`
- Saves figures to `Results/Figures/*.pdf`
- Logs progress with `log_step()` for diagnostic clarity

### Encoding traps to anticipate
- `read_sav()` fails on non-UTF-8 → wrap in `tryCatch` with `latin1`/`windows-1252` fallback
- `st_centroid()` fails on invalid GADM polygons → call `st_make_valid()` first AND `sf_use_s2(FALSE)`
- `WDI` returns named columns based on the named indicator vector — use names not WB codes in downstream `select()`
- CRU TS .per files have fixed-width format — parse with `read.table` not `read.csv`

### Choosing "preferred" specification
- Use **ex ante** criterion: sample-median threshold, pre-registered choice, or theoretical motivation
- **NEVER** use max |t| or "where significance appears" — that is specification searching / p-hacking and a referee will catch it instantly

---

## Phase 5 — Drafting (~2 h, single sitting)

### 5a. Markdown source
Write `Paper/full_paper_v1.md` with YAML frontmatter:
```yaml
---
title: "..."
author: "..."
date: "..."
abstract: |
  ...
keywords: a, b, c
---
```

### 5b. Structure (IMRAD + Lit Review + Appendix)
1. Abstract (200–300 words, with key robustness numbers in narrative form)
2. Introduction (700–800 words: hook → debate → 3 contributions → preview results → roadmap)
3. Related Literature (300–700 words depending on word budget)
4. Data and Sample (300–1000 words)
5. Empirical Strategy (350–900 words)
6. Results (600–1900 words: sample → naive → main table → event study → CS → robustness)
7. Discussion and Conclusion (500–1100 words: reconcile → magnitude → policy → limitations → future)
8. References
9. Appendix (reproducibility note; pre-submission checklist optional)

### 5c. Embed figures and tables
- Tables in **markdown table syntax** (Pandoc converts to native Word tables). **Combine β + SE into single cell** as `0.129** (0.060)` to keep column count ≤ 5; otherwise Word wraps cells vertically.
- Figures via `![**Figure X.** caption.](relative/path.png)`
- Always **bold** the "Figure X." or "Table X." prefix

### 5d. Pandoc to Word
```bash
pandoc full_paper.md -o output.docx \
  --toc --toc-depth=2 \
  --number-sections \
  --metadata=lang:en-GB
```

**IMPORTANT**: Don't use both manual `# 1 Introduction` numbering AND `--number-sections` — that produces "1 1 Introduction" double-numbering. Either strip manual numbers OR drop the pandoc flag.

---

## Phase 6 — Multi-layer review (~1 h)

Three independent passes:

### 6a. Content review
**Tool:** [claesbackman/AI-research-feedback](https://github.com/claesbackman/AI-research-feedback) → `/review-paper-light` (2 parallel agents: contribution + identification, overclaiming + caveats)

**Apply manually** if installing skills is blocked: dispatch 2 sub-agents with the skill's prompt verbatim, consolidate their outputs into `QUICK_REVIEW_<date>.md`.

**Output:** list of CRITICAL / MAJOR / MINOR items with priorities.

### 6b. Format review
**Tool:** [oceangis/skill_academic-writing-skills](https://github.com/oceangis/skill_academic-writing-skills) — apply checklist:
- In-text vs reference-list cite consistency (every entry cited at least once)
- Number-precision consistency across narrative and tables
- Punctuation (em-dash usage, smart quotes if APA)
- British vs American spelling consistency
- Hyphenation in compound modifiers
- Figure/table caption format
- Double-numbering from pandoc
- Quote/apostrophe style

**Output:** `FORMAT_REVIEW_<date>.md`.

### 6c. Reference verification
For each entry in References:
- WebSearch the paper title + author → confirm DOI / volume / issue / page numbers / publisher
- Save to `references_verified.csv` with author, year, journal, vol(issue), pages, DOI/URL, verification date, notes

This catches stale or fabricated citations.

---

## Phase 7 — Word-count management

### 7a. Per-section count
```bash
awk '/^# / { if (sec) print sec, count; sec=$0; count=0; next } { count += NF } END { if (sec) print sec, count }' paper.md
```

### 7b. Find expansion targets
- Skip Abstract, References, Appendix
- Expand sections that are thin relative to others
- Avoid expanding Results (usually already heavy)

### 7c. Substantive expansion strategies
- **Lit Review** — add specific findings (numbers) for each cited paper
- **Data** — more on cohort context, boom periods, data construction details
- **Method** — elaborate identification assumptions concretely (numerical SUTVA argument, etc.)
- **Discussion** — add 5th limitation that addresses the strongest reviewer critique; expand each future research direction with specific actionable steps; add policy nuance
- **Intro** — add forward-looking relevance (recent infrastructure investment, upcoming policy change), expanded roadmap

### 7d. Don't pad
Every added paragraph must contain at least one of: a number, a citation, a mechanism, a limitation acknowledgement, or a concrete future-work step.

---

## Phase 8 — Reference-format adaptation

### 8a. Default candidates
- **APA 7** (with DOI) — broad social-science default
- **Harvard Manchester** — University of Manchester default
- **AER traditional** — econ journals
- **Chicago author-date** — humanities-econ overlap
- **Vancouver** — health economics

### 8b. Harvard Manchester (most common UK econ default)
Format features:
- `Author, Initial.` (no space between initials)
- Article title in `'single quotes'`, sentence case
- Journal *italicised*, volume(issue) no space, `pp.` prefix on pages
- DOI as `doi: 10.xxx/...` (lowercase prefix)
- Working papers / arXiv / websites: `Available at: URL.` (with `(Accessed: date)` for websites only)
- "and" not "&" in author lists

### 8c. Always check the user's handbook
If the course handbook specifies, follow that. Otherwise default to Harvard Manchester for UK MSc, APA 7 elsewhere.

---

## Phase 9 — Versioning

Maintain `Paper/full_paper_vN.md` history (don't overwrite). Approximate semantics:

| Version | Trigger |
|---------|---------|
| v1 | First Pandoc draft |
| v2 | Tone polish (more academic, less promotional) |
| v3 | External editor revisions (e.g., Codex pass) |
| v4 | Independent re-review fixes |
| v5 | Real numbers + figures embedded |
| v6 | DOIs added to references |
| v7 | Format review fixes (CRITICAL items) |
| v8 | Reference style adaptation |
| v9 | Word count adjustment |

Generate `<paper>_vN.docx` for each. Copy final to user's Desktop and `open -a "Microsoft Word"`.

---

## Time budget (single working day = 8 h)

| Phase | Time | Cumulative |
|-------|------|------------|
| 1 — Topic + method | 30 min | 0.5 h |
| 2 — Literature review | 1.5 h | 2.0 h |
| 3 — Data acquisition | 1 h | 3.0 h |
| 4 — R pipeline | 2.5 h | 5.5 h |
| 5 — First draft | 2 h | 7.5 h |
| 6 — Multi-layer review | 1 h | 8.5 h |
| 7-8 — Polish / adapt | 30 min | 9.0 h |

In practice, an experienced operator can compress this to a single 8-hour working day for a 3,000-word course paper, or expand it across 5 days for a 12,000-word dissertation.

---

## Departures from the standard workflow

- **Long-form paper (≥10,000 words)** — expand §3 (descriptives + balance), §4 (formal proof if applicable), §5 (sub-sample + mechanisms), §6 (external validity), Appendix (full robustness)
- **Short brief (<3,000 words)** — collapse phases 5–9 into a single editorial pass
- **Non-DID identification (RDD / IV / RCT replication)** — Phase 4 changes accordingly; ask user about new identification before proceeding
- **Stata-only pipeline** — replace R scripts with `.do` files; same structure (00_setup.do … 05_tables.do)

---

## Output artefacts

```
project/
├── Code/                              # 6 scripts
├── Data/{Raw,Intermediate,Clean}/     # data per phase
├── Results/{Tables,Figures}/          # all outputs
├── Notes/                             # lit_review.md, DATA_ACQUISITION.md, anchor PDFs
├── Paper/                             # full_paper_vN.md, .docx, reviews, refs.csv
└── docs/                              # WORKFLOW.md (per-project copy of this file)
```
