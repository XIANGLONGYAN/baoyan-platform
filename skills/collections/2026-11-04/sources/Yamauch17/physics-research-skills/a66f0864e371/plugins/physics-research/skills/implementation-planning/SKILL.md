---
name: implementation-planning
description: Use when writing the implementation plan for a production calculation, after the derivation record exists and before writing code. Triggers on 实现计划, 代码规划, 怎么实现, 先规划再写, implementation plan, plan the code, "how should I implement", "structure the code", "plan before coding", "before I code", writing-plan for a calculation.
---

# Implementation Planning (Stage 3)

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Turn the derivation into an executable plan. The plan must be anchored to `DERIVATION.md`, or the
repository-specified derivation artifact, and must say in advance how the result will be verified —
plan the checks *before* writing the code they test.

## The plan must include
1. **Reference to the selected derivation artifact** — which equations/anchors each module implements.
2. **Module breakdown** — the model builder, observables, derived quantities — each with the conventions it obeys.
3. **The verification plan (Stage 5 preview):** exactly what `physical-verification` will run — which
   symmetry checks, which known limit to reduce to (the benchmark from `REFERENCES.md` or the
   repository-specified reference record), which
   convergence scans, which self-consistency identity. Write these acceptance gates now.

## Output
Use `templates/PLAN.md` as the default plan artifact, or a repository-specified planning format. It is
done when someone could implement *and* verify from the plan without re-deriving.

## Common mistakes
- A plan that lists code modules but no verification — Stage 5 then gets invented after the fact to
  match whatever the code produced.
- Not citing the selected derivation source, so conventions drift silently during coding.
- Planning the happy path only; no gate for the hard/singular regimes (degeneracies, boundaries, stiff parameters).
