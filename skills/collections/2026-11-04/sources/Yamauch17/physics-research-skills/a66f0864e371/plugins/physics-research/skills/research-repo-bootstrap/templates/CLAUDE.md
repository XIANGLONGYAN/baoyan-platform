# CLAUDE.md — session bootstrap for <project>

<!-- Greenfield fallback. Replace this structure with user-specified repository rules when provided. -->

## What this repo is
<one paragraph: the research goal. "Not a software product — deliverables are acceptance-gated
notebooks, figures, and short physics documents.">

## Resume protocol (read first after any interruption)
1. Read `PROGRESS.md` — the first unchecked phase is the next task.
2. If Git milestones are authorized, inspect `git log --oneline -8` and `git tag`; otherwise recover
   from the on-disk progress record.
3. Environment: `.venv` (pinned `requirements.txt`). Sanity check: `python code/<module>.py` → `ALL PASSED`.

## Working rules
- **Phased execution, results persisted immediately** (checkpoint-and-resume): execute headless →
  asserts green → update the progress record. Commit, tag, and push only when each action is authorized
  (phased-git-workflow).
- **production-mode** for trusted results; **exploration-mode** for cheap probes (never promoted).
- **review-workflow** before a result is declared final: self-review → adversarial audit for
  anything leaving the project.
- **verification-before-completion:** nothing is "done" without executed evidence (physical-verification).
- Deliverables carry no internal plan codenames; write the physics out. Output language: <English / 中文>.

## Technical conventions (the default convention table for this greenfield scaffold)
| # | Convention | Choice |
|---|-----------|--------|
| C1 | units / what = 1 | ... |
| C2 | sign / transform | ... |
<!-- fill from literature-review-conventions (REFERENCES.md) + theory-derivation (DERIVATION.md) -->
