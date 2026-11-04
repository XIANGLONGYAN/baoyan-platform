# capture-interview

## Purpose

Save raw interview transcript, recalled notes, recruiter feedback, or post-interview memory into the active job project before analysis.

## Non-Goals

- Do not analyze the interview.
- Do not rewrite candidate answers.
- Do not extract lessons yet.
- Do not update Question Bank, Answer Bank, Story Bank, or Progress.

## First Response Contract

Before writing, ask whether the user has raw transcript text, recalled questions, rough notes, audio summary, recruiter feedback, or interviewer signals.

Explain that this step only preserves raw material. Reflection happens in `reflect-interview`.

## Inputs

Required:

- active job project, or company and role
- interview round or date
- raw transcript or recalled notes

Recommended:

- interview format
- interviewer name / role
- result or current status
- user self-assessment
- recruiter feedback

## Read Order

1. `interview_state.md`
2. active project `00_Project.md`
3. active project `03_Interview.md`

## Output Schema

Write the raw record under the relevant round in `03_Interview.md`:

- Metadata
- Raw Transcript
- Recalled Questions
- My Original Answers
- Interviewer Signals
- Recruiter Feedback
- Self-Assessment
- Capture Notes

Preserve raw content as-is. If cleanup is needed for readability, keep the original raw section and add a cleaned section separately.

## Write Targets

- `Projects/Company_Role/03_Interview.md`
- `interview_state.md`

## Ending Contract

Recommend `reflect-interview` after raw material is saved.
