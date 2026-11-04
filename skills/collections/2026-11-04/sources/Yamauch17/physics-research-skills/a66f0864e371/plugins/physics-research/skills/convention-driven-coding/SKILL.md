---
name: convention-driven-coding
description: Use when writing code for a derived model — implementing the governing equations, observables, or derived quantities — where every symbol must match the derivation's conventions and the object must satisfy structural invariants. Triggers on 写代码, 实现模型, 把公式写成代码, 按推导实现, 编程实现, implement the model, "implement the Hamiltonian", "code the equations", "translate the equations to code", "build the operator", "write the solver", turning a derivation into code.
---

# Convention-Driven Coding (Stage 4)

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Not test-driven — **convention-driven**. The thing under test is the *physical convention* and the
*structural invariants*, not the function signature. Every symbol must trace to the selected
derivation/convention record, and the object you build must prove its required properties the instant
it exists.

## Ironclad rules
1. **Every symbol convention matches the selected derivation/convention record**, and the comment
   cites its section, equation, or convention anchor. Use `DERIVATION.md` by default, or the
   repository-specified Stage 2 artifact. If you cannot cite the source, go back to Stage 2.
2. **Immediately after constructing the core object, assert its structural invariants** — whatever it
   must satisfy by construction: Hermiticity/unitarity, a symmetry, a conservation law, a sum rule, a
   boundary/periodicity condition, positivity, normalization. If you cannot assert it in one line, you
   do not yet understand the object. *(Your domain pack gives the concrete asserts — the specific invariants its objects must satisfy.)*
3. Keep external-anchor self-tests permanent (see `external-anchor-doctrine`): a reduction to a solvable
   limit runs on every execution, not once.

## Rationalizations — STOP
| Excuse | Reality |
|--------|---------|
| "I'll match conventions to the derivation later" | Later = never; the bug is already compiled in. Cite the selected record now. |
| "The invariant obviously holds by construction" | Assert it anyway — a transposed index or dropped term is invisible until you test it. |
| "TDD says write the failing test first" | Different discipline. Here the test target is the convention and the structural invariant, not a signature. |

## Common mistakes
- Symbols named after the paper but silently using a different sign/transform convention than the selected record.
- No structural-invariant assertion at construction — the most common source of downstream sign bugs.
- Deleting the invariant assert once "it works" — keep it; it is cheap insurance.
