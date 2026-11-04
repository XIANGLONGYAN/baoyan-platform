# PROGRESS — <project>

<!-- Greenfield fallback. Reuse an existing repository-specified progress record if one exists. -->

> First unchecked box = next task (checkpoint-and-resume). Tick each unit the moment it lands on disk;
> commit/tag/push only when authorized. Every phase has an acceptance gate = an executed assert.

## Phase 0 — setup
- [ ] repo scaffold (research-repo-bootstrap), `.venv` + pinned `requirements.txt`
- [ ] REFERENCES.md (conventions + benchmarks — literature-review-conventions)

## Phase 1 — <name>   (acceptance: <gate / benchmark reproduced>)
- [ ] DERIVATION.md (theory-derivation, spot-checks pass)
- [ ] code + asserts green (convention-driven-coding)
- [ ] VERIFICATION.md — 5 checks (physical-verification)

## Phase 2 — <name>   (acceptance: <gate>)
- [ ] ...

## Review — run on the finished result (review-workflow)
- [ ] self-review sign-off (research-review)
- [ ] adversarial audit before anything leaves the project (adversarial-review)
