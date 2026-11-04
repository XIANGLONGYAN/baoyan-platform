---
name: literature-reading-notes
description: Use when reading a paper, textbook, lecture slides (PDF/PPT), or code to understand it and capture thorough study notes, especially when complete step-by-step derivations and physical intuition are wanted. Triggers on 读论文, 精读, 做笔记, 讲义, 课件, 教材, 看代码, 帮我理解, 逐步推导, "read this paper", "study this paper", "take notes", "walk me through", "explain this derivation", "what does this paper do", "understand this code", "read this chapter".
---

# Literature Reading → Notes (Read mode)

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Produce standalone notes that let you reconstruct the physics without the source open. The notes are
the deliverable, not a summary. Use the output language and Markdown conventions required by the
repository or user (default: the user's language; math in `$...$` / `$$...$$` for Obsidian).

## Depth standard (every note)
- **Derive every step, no jumps.** Show the algebra — integration by parts, perturbation sums,
  operator manipulations. State what each symbol is. **Prove** claims (e.g. a symmetry, a conservation law, a bound); don't assert.
- **Physical picture beside the math:** intuition, meaning, significance, limiting cases.
- **Number key equations** (`\tag{}`) so later notes and how-tos can cite them.
- Use the repository's required note/document structure when one is specified. Otherwise end with a
  short summary and a one-line pointer to the next topic.

Write for a reader who knows the prerequisites but has *not* seen this specific material — spell out
what the source skips.

## Workflow
1. When working in a repository, read the instructions and source-routing rules that apply to
   literature notes. Let this source's physics determine the note structure; do not copy an unrelated
   finished note or impose the default template over a repository-specified structure.
2. Skim the source structure first (sections, key results): know the destination before deriving.
3. For each core result, re-derive it in the notes, filling every gap the source glosses over. Treat
   extracted/OCR text as fallible: use it for navigation, then verify disputed formulas, signs, units,
   captions, or proposed errata against the authoritative original when available or required. Never
   declare an erratum from extraction or memory alone.
4. Add a physical-picture paragraph per result: what it means, why it matters, what breaks it.
5. Record the conventions needed to interpret this material (see `convention-table`). Use a
   repository-designated convention record when one applies; otherwise include a compact conventions
   section in the note. If local note rules forbid a repeated preamble, follow their specified
   alternative.
6. When a source figure materially clarifies geometry, signs, apparatus, data, or linked quantities,
   include or adapt it only when permission and repository rules allow, and explain how to read it.
   Generate a clean asset when needed; do not substitute unstable Unicode/ASCII character art for a
   physics figure.
7. Save into the repository-designated note location when one exists, and update an index or progress
   record only when that workflow requires it. Never edit source PDFs.

## Formatting
Follow repository-local formatting rules when specified. Otherwise use `obsidian-safe-markdown` and
the default `templates/NOTE-TEMPLATE.md`; adapt its headings to the source rather than treating them as
a mandatory skeleton.

## Common mistakes
- Copying boxed results without the derivation — the derivation *is* the note.
- Omitting physical meaning: a wall of algebra you can't interpret next month.
- Silent convention switches (source's Fourier sign ≠ the one your later code assumes).
