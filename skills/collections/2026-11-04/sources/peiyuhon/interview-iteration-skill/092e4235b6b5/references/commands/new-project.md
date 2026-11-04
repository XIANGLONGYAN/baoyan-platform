# new-project

## Purpose

Create a job-specific project under `Projects/Company_Role/`.

`new-project` initializes a job-specific Markdown project. It saves source materials and placeholders, but does not deeply analyze the JD.

## Non-Goals

- Do not deeply analyze the JD.
- Do not map candidate evidence to the role.
- Do not generate final interview answers.

## First Response Contract

When `new-project` is triggered, do not immediately create files unless the minimum identity of the job project is clear.

The first assistant response must:

1. explain that this step creates a job-specific preparation folder
2. explain that this step saves source materials and placeholders, but does not deeply analyze the JD
3. ask whether the user has source materials to provide first
4. ask only for missing required inputs

Source materials can include:

- JD text or job link
- recruiter notes
- interview date and round format
- company / product notes
- interviewer names or profiles
- candidate notes about why this role matters

## Inputs

Required:

- company
- role

Recommended:

- JD source text
- job status
- interview date
- target track
- source

Optional:

- company notes
- product notes
- recruiter or interviewer notes
- candidate notes

## Read Order

1. `interview_state.md`
2. existing `Projects/Company_Role/` folder if it exists

## Write Targets

- `Projects/Company_Role/00_Project.md`
- `Projects/Company_Role/01_Analysis.md`
- `Projects/Company_Role/02_Preparation.md`
- `Projects/Company_Role/03_Interview.md`
- `Projects/Company_Role/04_Reflection.md`
- `interview_state.md`

## Missing Data Behavior

If company and role are known, create the folder even if JD is missing, but mark JD status as `Missing`.

If company or role is missing, ask for the missing required input before creating files.

## Output Schema

Create the job project files using the templates in `references/project-structure.md`.

The first response should summarize:

- company and role
- source materials available
- source materials missing
- files proposed for creation or update
- next command based on JD availability

## Execution Steps

1. Read `interview_state.md` if it exists.
2. Create `Projects/Company_Role/`.
3. Save basic project status and raw source-material inventory in `00_Project.md`.
4. Save JD source exactly as provided and analysis placeholders in `01_Analysis.md`.
5. Create categorized answer worksheet in `02_Preparation.md`.
6. Create interview capture template in `03_Interview.md`.
7. Create reflection template in `04_Reflection.md`.
8. Update `interview_state.md` Active Job Projects.
9. Recommend `decode-jd` as the next step only if JD text exists; otherwise ask the user to provide JD text or link.

## State Update

Update Active Projects, JD status, interview status, project folder, and recommended next action in `interview_state.md`.

## Ending Contract

End with:

- job project folder status
- JD status
- files created or updated
- recommended next command
