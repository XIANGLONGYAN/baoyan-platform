---
name: convention-table
description: Use when starting a derivation or code that involves sign conventions, transform conventions, index/component ordering, a reference point, or a unit system — anywhere an implicit convention could silently differ between your derivation, your code, and the literature. Triggers on 约定, 符号约定, 约定表, 正负号, 傅里叶约定, 相位约定, 单位制, sign convention, Fourier convention, index order, index convention, gauge choice, unit system, "which convention", "sign of the", "plus or minus", ħ=1, c=1.
---

# Convention Table

## Repository contract
Repository-local instructions and explicit user constraints override this skill's defaults where they apply. Otherwise, follow this skill's default workflow and artifacts. Do not import rules from a different workflow category. Never commit, tag, or push unless that specific Git action is authorized by the user or repository policy.

## Overview
Most cross-checking failures are not math errors — they are two halves of a calculation using
*different* conventions that each look right alone. Pin every convention **once within the current
calculation's scope**, normally in a table, and make the code cite it. If the repository designates a
different convention artifact or format for this workflow, use that instead. A shared *wrong*
convention passes every end-to-end self-test, so conventions must also be anchored externally (see
`external-anchor-doctrine`).

## Fields to pin before deriving or coding

| Convention | Example choices to state explicitly |
|-----------|-------------------------------------|
| Transform / Fourier sign | e^{+iωt} vs e^{−iωt}; e^{+ik·r} vs e^{−ik·r} |
| Sign / metric conventions | metric (+,−,−,−) vs (−,+,+,+); sign of a coupling constant |
| Index / component order | which index is first; row- vs column-major; tensor index order |
| Units / what is set to 1 | ħ=1? c=1? k_B=1? which unit system |
| Reference / zero point | energy zero, phase origin, gauge origin |
| Normalization | of states/fields; of transforms (2π and 1/√N factors) |

*(Your domain pack adds its own rows — e.g. a gauge choice or a curvature-sign convention — and cites
the same selected convention record.)*

## Usage
1. If the repository specifies a convention location or format for this calculation, update it.
   Otherwise create the default table at the top of `DERIVATION.md` (see `theory-derivation`).
2. In code, cite the section, equation, or table row implemented (see `convention-driven-coding`).
3. Comparing to a paper: record the mapping from *their* convention to yours in the same selected
   record — never assume they coincide.

## Common mistakes
- "Everyone uses the same convention" — they do not (transform sign, metric signature, index order vary).
- Choosing a convention implicitly by how the code happened to be written, then never recording it.
- A convention record that is never cited by the code — the citation is what prevents drift.
