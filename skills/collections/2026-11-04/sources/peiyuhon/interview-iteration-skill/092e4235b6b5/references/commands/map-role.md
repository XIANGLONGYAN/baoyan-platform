# map-role

## Purpose

Map decoded JD competencies to verified candidate evidence from project context files, story bank entries, resume ingest, and answer drafts.

## Non-Goals

- Do not invent matches.
- Do not upgrade Partial or Gap into Match through wording.
- Do not generate final questions; that belongs to `generate-questions`.

## First Response Contract

Before mapping, confirm the active project has a completed or usable `JD Decode` section in `01_Analysis.md`.

If JD decode is missing or stale, recommend `decode-jd` first.

## Read Order

1. active project `01_Analysis.md`
2. `00_System/Personal_Profile.md`
3. latest `00_System/Resume_Ingest_[date].md`
4. `Project_Library/`
5. `Story_Bank/Story_Index.md` and story files
6. `Answer_Bank/` if relevant

## Evidence Rules

Use Match / Partial / Gap / Unknown.

Fit labels:

- Match: direct story or project evidence exists
- Partial: adjacent evidence exists and can be honestly bridged
- Gap: no real evidence yet
- Unknown: insufficient information; ask follow-up questions

If project context or story bank evidence is missing, use `Unknown` or `Gap`, then recommend `build-project-context` or `extract-stories` for the missing evidence.

Classify important gaps as:

- Frameable gap: adjacent evidence exists and can be honestly bridged
- Structural gap: real missing requirement that should be named and handled directly

## Output Schema

Each mapped competency must include:

- JD competency
- evidence source
- fit label
- risk
- fix / preparation strategy

When a role competency is important but not covered by story bank evidence, mark it as a Coverage Gap.

## Write Targets

- `Projects/Company_Role/01_Analysis.md` `## 5. Experience Mapping`
- `Projects/Company_Role/01_Analysis.md` `## 7. Coverage Gaps`
- `Projects/Company_Role/02_Preparation.md` gap-handling notes when useful
- `Progress/Training_Plan.md` only for learnable gaps before the next interview
- `interview_state.md`

## Ending Contract

End by recommending `generate-questions` only when mapping is usable. If mapping exposes major evidence gaps, recommend the highest-priority missing evidence workflow first.
