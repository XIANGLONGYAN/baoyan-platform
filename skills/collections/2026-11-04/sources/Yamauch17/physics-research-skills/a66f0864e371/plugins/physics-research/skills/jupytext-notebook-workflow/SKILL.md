---
name: jupytext-notebook-workflow
description: Use when producing results as Jupyter notebooks that must stay reproducible and diff-able in git. Triggers on notebook, jupyter, jupytext, ipynb, 笔记本, 可复现笔记本, 运行笔记本, reproducible notebook, percent script, paired notebook, "run the notebook", "make a notebook", nbconvert, execute notebook, assert cell.
---

# Jupytext Notebook Workflow

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Notebooks are deliverables, but `.ipynb` diffs are noise and stale outputs lie. Keep a text source of
truth, execute headless, and gate each notebook with an assertion.

## Workflow
1. **Source of truth = jupytext percent `.py`** in the repository's notebook location
   when specified, or `notebooks/` by default, for clean, reviewable diffs.
2. **Build:** `jupytext --to ipynb <repository-notebook-dir>/NN_*.py`.
3. **Execute headless:** `jupyter nbconvert --to notebook --execute --inplace <repository-notebook-dir>/NN_*.ipynb`.
4. **Keep both synchronized:** the `.py`, executed `.ipynb`, and requested figure artifacts belong to
   the same deliverable. Include them together in the next commit only when a commit is authorized;
   this skill does not authorize committing or pushing.
5. **End every notebook with an assert cell = acceptance gate.** A failed assert blocks the next
   notebook (fix, or stop and report). This is where the `physical-verification` checks become
   executable gates.

## Common mistakes
- Editing the `.ipynb` directly — the `.py` source drifts and the diff becomes unreviewable.
- Treating an unexecuted notebook, or one whose outputs predate the last code change, as current.
- A notebook with no assert cell — nothing stops a silently broken result from flowing downstream.

If Git publication is authorized, see `phased-git-workflow` for the commit/tag discipline.
