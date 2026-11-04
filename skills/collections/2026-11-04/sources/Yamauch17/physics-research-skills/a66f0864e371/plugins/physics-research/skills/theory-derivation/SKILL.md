---
name: theory-derivation
description: Use when deriving the governing model or equations of a problem by hand or symbolically — a Hamiltonian, Lagrangian, effective theory, master/rate equation, or reduced model — before any code is written. Triggers on 推导, 建模, 从头推, 写下哈密顿量, 拉氏量, 有效理论, derive, governing equations, effective theory, "set up the model", "write down the Hamiltonian", "work out the model", "derive the equations", "derive from first principles", master equation, reduction, low-energy model.
---

# Theory Derivation (Stage 2)

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Derive the model before coding it. The output is a document a referee could check line by line — the
final equations, the conventions they assume, and evidence that each nontrivial step is correct.

## Two mandatory disciplines
- **★ Conventions table.** Record every convention *before* deriving (sign/transform conventions,
  index/component order, unit system, what is set to 1, reference points). Use `convention-table`;
  by default this table lives at the top of `DERIVATION.md`. If the repository designates another
  scope-appropriate convention artifact, reference that instead of creating a parallel record.
- **★ Per-step independent check.** Verify each nontrivial step by the strongest applicable method.
  Use `numerical-spot-check` at random inputs with a counter-candidate for algebraic/index identities;
  use a hand derivation, known limit, or symbolic proof when no meaningful random test exists.

## Output
Write `DERIVATION.md` by default, or use the repository-specified derivation artifact/section. It
contains:

1. The conventions table, or a precise reference to the repository-designated convention record,
   plus any conventions local to this calculation.
2. The derivation with every step shown (no jumps), each nontrivial step annotated with its applicable
   independent-check result.
3. The final form of the model (numbered), its symmetries, and any reduced/effective model with the
   reduction *and its validity range* stated.

Use `templates/DERIVATION.md` as the default template unless the repository supplies another derivation
structure. `implementation-planning` and `convention-driven-coding` reference the selected artifact by
equation/line number. Subject-specific derivations are carried by your **domain pack's** skills, which
write to that same selected artifact.

## Common mistakes
- Deriving first, recording conventions later (or never) — the source of interface bugs.
- "This step is obvious" — obvious steps hide sign errors; perform an applicable independent check.
- Leaving the final equations in a form whose symmetries you never checked (Stage 5 will need them).
