---
name: prl-figure-style
description: Use when producing figures for a paper, report, or slides that should look publication-ready. Triggers on 画图, 出图, 论文图, 期刊图, 图美化, 配图, figure style, publication figure, publication-quality, PRL figure, APS, "figure for the paper", "figure for the manuscript", matplotlib style, panel labels, tick style, font size, "make this figure nice".
---

# PRL-Ready Figure Style

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Every figure is submission-ready as produced — no post-hoc cleanup. Use one shared style module so all
figures in a project match. Helper: `scripts/figstyle.py` (`prl_rc()`, `panel_label()`, `save_fig()`).
Use repository-specified output paths, captions, and formats when provided.

## Conventions
- **Size at final scale:** APS widths — 3.375 in single-column, 7.0 in double-column. Do not shrink a
  big figure; author it at final size so fonts land at the right point size.
- **Fonts:** serif (STIX) 7–8 pt to match the journal body text.
- **Ticks:** inward on all four sides, with minor ticks.
- **Panel labels:** bold `(a) (b) (c)`, via `panel_label()`.
- **No plot titles.** Put the ready-to-use caption in a text/markdown cell next to the figure instead.
- **Legends:** frameless.
- **Save the formats the repository or user requests.** For a journal figure with no other rule,
  `save_fig()` defaults to vector **PDF** (submission) + **600 dpi PNG** (preview). Do not force both
  for single-format or web outputs, and include artifacts in Git only when authorized.

## Usage
```python
from figstyle import prl_rc, panel_label, save_fig
prl_rc()                      # apply rcParams once
fig, ax = plt.subplots(figsize=(3.375, 2.6))
# ... plot ...
panel_label(ax, "a")
save_fig(fig, "figures/03_gap_vs_M")   # journal default writes .pdf + .png
save_fig(fig, "figures/03_gap_vs_M", formats=("png",), png_dpi=300)
```

## Common mistakes
- Titles on the plot instead of a caption (journals strip titles).
- Authoring large then scaling down — fonts become inconsistent across figures.
- Ignoring repository asset paths/formats, or assuming figure creation authorizes a Git commit.

See `jupytext-notebook-workflow` when figures are generated from notebooks.
