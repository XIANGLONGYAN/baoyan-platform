---
name: obsidian-safe-markdown
description: Use when writing or editing Markdown notes and theory documents that render in Obsidian with LaTeX math. Triggers on obsidian, 笔记格式, 公式渲染, 公式显示不对, 双美元符, markdown math, LaTeX in markdown, MathJax, "$$", table with math, "renders wrong", "math broke in Obsidian", "equations don't display", writing a theory note.
---

# Obsidian-Safe Markdown

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Obsidian's Markdown + MathJax has a few sharp edges that silently corrupt math. Follow these rules so
theory docs render correctly and diff cleanly.

## Rules
- **Long, unwrapped lines** — one line per paragraph. Do *not* hand-wrap at ~80 chars; manual wrapping
  breaks list/paragraph rendering and makes diffs noisy.
- **Never put a Markdown table inside a blockquote.** A table row must not begin with `> |`.
- **Never put a raw ASCII pipe inside a table cell.** The character `|` is reserved only for column
  separators, including when the would-be content is inside math or backticks. Use `\lvert x\rvert`,
  `\lVert x\rVert`, or `\mid`; write kets as `\lvert\psi\rangle`, bras as
  `\langle\psi\rvert`, and matrix elements as `\langle a\rvert\hat O\lvert b\rangle`.
- **Use lazy continuation for display math inside a blockquote.** The opening line is `> $$`; formula
  lines and the closing `$$` have no `>` prefix. Never write `> $$formula$$` or prefix the formula
  body/closing delimiter with `>`.
- **No blank lines inside `$$…$$`** blocks — a blank line ends the math block early.
- **MathJax-compatible LaTeX only** — no packages/macros MathJax lacks. Test-render before finalizing.
- **Lint every modified table before finishing:** no blockquote prefix, no raw content pipe, and the
  same number of columns on every row.
- Do not edit source PDFs the notes derive from.

## Common mistakes
- A raw absolute-value, bra–ket, or backtick pipe in a table cell that splits the row.
- A quoted table or a blockquote whose display-math body is prefixed with `>`.
- Hand-wrapped paragraphs that turn into hard line breaks.
- A multi-line aligned block with a blank line in the middle that stops rendering halfway.

Used by `literature-reading-notes` and any theory `.md`.
