# decode-jd

## Purpose

Analyze a JD and extract what the role evaluates.

## Non-Goals

- Do not infer role requirements from company or title alone.
- Do not map candidate evidence in depth; that belongs to `map-role`.
- Do not generate a final question worksheet; that belongs to `generate-questions`.

## First Response Contract

Before analyzing, check whether the active project has JD source text in `01_Analysis.md`.

If JD source is missing, ask the user to provide JD text, a job link, or a file path. Do not infer role requirements from company / title alone.

## Inputs

Required:

- JD source text

Recommended:

- company
- role
- interview round or target format
- recruiter notes

Optional:

- company / product notes
- interviewer information

## Read Order

1. active project `00_Project.md`
2. active project `01_Analysis.md`
3. `interview_state.md`
4. `00_System/Personal_Profile.md` if available
5. latest `00_System/Resume_Ingest_[date].md` if available

## Output Schema

Decode the JD using these lenses:

- repeated themes and frequency
- order and emphasis
- required vs nice-to-have
- scope verbs
- between-the-lines risks
- missing information / unknown assumptions

Extract:

- role type
- top competencies
- required signals
- nice-to-have signals
- repeated themes
- scope verbs
- hidden risks
- likely interview question seeds

## Write Targets

Write results to `Projects/Company_Role/01_Analysis.md`:

- `## 3. JD Decode`
- `## 4. Role Focus`
- `## 6. Likely Questions` as prediction seeds only

Update `interview_state.md` with JD decode status.

## Ending Contract

End by recommending `map-role`.
