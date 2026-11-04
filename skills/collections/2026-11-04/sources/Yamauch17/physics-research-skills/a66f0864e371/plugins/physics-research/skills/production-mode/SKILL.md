---
name: production-mode
description: Use when a physics result must be trustworthy — going into a paper or report, reused across the project, or costly if wrong; also when an exploration turned up something that now must be made rigorous. Triggers on 正式计算, 正式算, 论文, 发表, 投稿, 要能信, 要可靠, 认真算, "production", "for the paper", "must be correct", "must be right", "publishable result", "make it rigorous", "trusted result".
---

# Production Mode

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
The result must survive a hostile referee. Work is convention-driven, acceptance-gated, and verified
**independently of the code**. This skill sequences the stages; each stage has its own skill.

## The pipeline (in order)
The output names below are defaults. When the repository specifies another artifact for a stage, map
that stage to the specified artifact rather than creating a parallel file.

| # | Stage | Skill | Default output |
|---|-------|-------|--------|
| 0 | Literature & conventions | `literature-review-conventions` | `REFERENCES.md` |
| 1 | Brainstorm the real question | `physics-brainstorming` | spec |
| 2 | Theory derivation | `theory-derivation` | `DERIVATION.md` |
| 3 | Implementation plan | `implementation-planning` | plan citing the derivation record |
| 4 | Code | `convention-driven-coding` | code, asserts green |
| 5 | Physical verification | `physical-verification` | `VERIFICATION.md` |

**Do not code (4) before the selected derivation record exists (2).** The plan (3) must cite it.

## Handoff
Production ends when the selected verification record is green. Reviewing the finished result is its
own mode — `review-workflow` (self-review → adversarial audit).

## The firewall (non-negotiable)
**Never promote exploration code.** If a result came from `exploration-mode`, that told you *where to
look* only. Re-derive from scratch at stage 2. A quick-and-dirty number in a paper is the most
expensive error in research.

## Rationalizations — STOP
| Excuse | Reality |
|--------|---------|
| "The exploration script already gives the number, just tidy it" | Restart at the derivation stage. Exploration proves nothing about *what* the answer is. |
| "Skip the derivation record, it's in my head" | No derivation/convention anchor ⇒ line-level convention bugs stay invisible. |
| "Asserts passed, so it's verified" | A passing self-test caps the claim at *partially* verified. Stage 5 is independent of the code. |
| "It's obviously converged" | When a discretization or truncation exists, plot the convergence curve (stage 5, check ④). "Looks converged" is not evidence. |

## Red flags
Coding before the derivation record · reusing an exploration script's output · claiming "verified" from the
code's own asserts · skipping any applicable physical check or leaving an `N/A` unjustified.
**All mean: back up a stage.**
