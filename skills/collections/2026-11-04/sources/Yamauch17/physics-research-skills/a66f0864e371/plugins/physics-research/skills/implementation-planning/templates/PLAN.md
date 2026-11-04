# PLAN — <calculation>

<!-- Default template. Use repository-specified planning and derivation formats when they exist. -->

> Stage 3. Reference `DERIVATION.md` or the repository-specified derivation record. Plan verification BEFORE writing the code it tests.

## Modules (each cites selected derivation equations/anchors)
1. model builder — eqs (...), convention anchors (...)
2. observables — ...
3. invariants / derived quantities — ...

## Verification plan (Stage 5 gates — write them NOW)
For each item, specify the evidence to collect or give a concrete `N/A` applicability reason.
- ① units: ...
- ② symmetries: ...
- ③ known limit: reduce to <benchmark>, expect <number> (`REFERENCES.md` or repository-specified reference record)
- ④ convergence: when discretization/truncation exists, scan <knobs>, expect order <n>; otherwise N/A with reason
- ⑤ self-consistency: <A> == <B>

## Acceptance
Encode applicable gates in the repository's required acceptance mechanism. For notebook deliverables,
end with an assert cell (see jupytext-notebook-workflow); a failed gate blocks the next phase.
