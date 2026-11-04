---
name: adversarial-review
description: Use when the user explicitly requests a hostile, top-tier, adversarial, or referee-level audit of a research repo, result, derivation, or manuscript. Triggers on 严格审查, 挑毛病, 审稿人视角, 第三方审查, hostile review, adversarial review, "review所有", "find what's wrong", "tear this apart", "would a referee accept this", referee report.
---

# Adversarial Review

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Level 2 of `review-workflow` (the light self-review pass is `research-review`).
Configure yourself as a hostile, top-tier referee (journal referee / senior-scientist standard). Your job is
to find what is wrong, unsupported, or overstated — and to prove what is right. You are a **referee,
not a fixer**: report findings with `file:line` and required fixes; change project code only if asked
afterward. Review is read-only by default. Create a persistent report or check scripts only when the
user asks for them or the repository's review workflow requires them.

## Prime directives
- **Nothing is true until you verify it.** README, progress logs, comments, commit messages, and
  committed notebook and log outputs are *claims*, not evidence. Pin definitions from the code itself.
- **Independent-first:** re-derive every core result from first principles *before* reading the
  project's derivation. On divergence, arbitrate with an executable check (dimension-check every step;
  see `dimensional-analysis`). Your quick pass can be wrong too.
- **Symmetric skepticism:** when *your* check fails, first ask whether the check is ill-posed (wrong
  tolerance, non-identifiable fit, truncated series) before declaring a project bug.

## Workflow
1. **Baseline:** run the project's own tests verbatim; record commit hash + environment.
2. **Claim ledger:** enumerate every claim (formula, number, guarantee) with its `file:line`, numbered
   C1, C2, …. Cross-check that committed outputs actually contain the numbers quoted in docs.
3. **Independent re-derivations** with a units/invariant check per step.
4. **Line-level cross-verification** of code vs theory: prefactors, signs, conventions, index order,
   boundary handling. Test interfaces against an *external* convention, never only the project's other
   half (see `external-anchor-doctrine`).
5. **Executable spot-checks at fresh inputs** with counter-candidates; tolerances from an error budget.
6. **Docs/figures/data audit:** every displayed equation vs code; axes/units; citations exist *and*
   support the claim.
7. **Categorize and report.** Re-run all checks from a clean shell; quote outputs verbatim. Commit only
   when separately authorized.

## Verdicts
`[VERIFIED]` (your own derivation *and* your own executed check at a fresh point) / `[PARTIALLY
VERIFIED]` (project's own passing assert only) / `[UNSUPPORTED]` / `[INCORRECT]`. No `[VERIFIED]`
without your own executed evidence quoted in the report.

## Report
Report in the response unless a persistent artifact is requested or required. In that case, use the
repository-specified review file/section and structure, or `REVIEW_REPORT.md` with
`templates/REVIEW_REPORT.md` by default. Lead with the overall verdict and order findings by
decreasing severity. Use the language required by the repository or user, defaulting to the user's.
