---
name: research-repo-bootstrap
description: Use when starting a new research project or repository and it needs the standard structure, session bootstrap, and conventions in place. Triggers on new project, 新建项目, 建仓库, 初始化项目, 项目结构, 开新课题, scaffold repo, bootstrap, "set up a research repo", "start a new study", "initialize the project", "new repo for", project skeleton, project template.
---

# Research Repo Bootstrap

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Scaffold a new research repo in the house style so every project resumes the same way and enforces the
same discipline from day one. Not a software product — deliverables are notebooks, figures, and short
physics docs. This is a greenfield fallback: if the user supplies a structure, governance file,
language, or Git policy, scaffold that instead.

## Default scaffold
```
CLAUDE.md            # session bootstrap: what this is + Resume protocol + working rules + conventions
PROGRESS.md          # phase checklist; first unchecked = next task (see checkpoint-and-resume)
REFERENCES.md        # conventions + benchmarks to align with (literature-review-conventions)
notebooks/           # jupytext percent .py + executed .ipynb (jupytext-notebook-workflow)
code/                # reusable modules, each with a permanent self-test (external-anchor-doctrine)
figures/             # PRL-ready PDF + PNG (prl-figure-style)
scratch/             # exploration only; never promoted (exploration-mode)
docs/refs/           # source PDFs (do not edit)
FINDINGS.md          # one-line exploration log (findings-logger)
.venv/ + requirements.txt   # pinned environment
```

## Default bootstrap content
- **What this repo is** (one paragraph) and the **Resume protocol** (read first after any interruption).
- **Working rules** carried in (phased git, verification-before-completion, output language).
- A single **technical convention source** (a table is the default for a new project) — see
  `convention-table`.

Templates: `templates/CLAUDE.md`, `templates/PROGRESS.md`. Pair with `checkpoint-and-resume` and
`phased-git-workflow`.

## Common mistakes
- No Resume protocol — a new session cannot tell what is done.
- Conventions scattered across parallel files instead of the scaffold's designated convention record.
- No `scratch/` boundary, so exploration code leaks toward the deliverables.
