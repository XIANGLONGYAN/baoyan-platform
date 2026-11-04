# Career Facts Repository

This directory is the internal source of truth for resume and application work. It is not a public portfolio and should not be uploaded to a public repository.

## Intake

- Put newly supplied files in `inbox/`, or record their existing path in `material-index.csv`.
- Prefer indexing existing large or sensitive files instead of copying them.
- Move or copy source files only with the user's authorization.
- Keep direct identifiers, contact information, portraits, signatures, and identity documents in `private/`.
- Record SHA-256, byte size, observation date, and `reference` or `copy` ingest mode in `material-index.csv`. A changed file becomes a new material revision linked through `supersedes`; do not rewrite the previous row silently.

## Update contract

For each new fact or material:

1. assign a stable evidence ID;
2. record the source and status in `evidence-ledger.csv`;
3. update `career-profile.md` and `material-index.csv`;
4. append the change to `change-log.md`;
5. mark affected resume versions stale in the root `project-state.md`.

Keep unresolved high-value questions in `pending-questions.md`, disclosure authorization in `disclosure-rules.md`, and strong-wording risks in `claim-risk-register.csv`.

Recommended material-index values: `status=new|indexed|reviewed|superseded|excluded`, `ingest_mode=reference|copy`, `confidentiality=public|private|confidential|restricted`, `pii_level=none|low|high`, and `extract_status=not-requested|pending|complete|failed|unsupported`.

Use `verified-artifact`, `user-confirmed`, `inferred`, or `missing` consistently. Do not silently promote inferred information into an external claim.
