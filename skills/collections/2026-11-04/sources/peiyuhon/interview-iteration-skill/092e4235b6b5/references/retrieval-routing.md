# Retrieval Routing

## Purpose

Use `interview_state.md` as a state index, not as a full memory dump.

Read only the files needed for the user's current intent.

## Core Rule

Always start from `interview_state.md` when it exists.

Then route to the smallest useful file set.

Do not read every project, story, question, answer, or progress file unless the workflow explicitly requires a full health check.

## Routing Table

| User Intent | Read First | Then Read | Avoid Reading |
|---|---|---|---|
| Start or resume session | `interview_state.md` | files listed in `Recommended Next Action` | all project folders |
| Init | no files before onboarding | target workspace after confirmation | existing files before onboarding |
| Ingest resume | `interview_state.md` after onboarding | resume source | story bank unless needed |
| Build project context | `interview_state.md` | latest resume ingest, selected project context | unrelated projects |
| Extract stories | `interview_state.md` | selected project context, story index, related stories | all stories |
| New project | `interview_state.md` | matching project folder if present | unrelated projects |
| Decode JD | `interview_state.md` | active project `01_Analysis.md`, JD source | answer bank |
| Map role | `interview_state.md` | active `01_Analysis.md`, story index, relevant story files | unrelated answer drafts |
| Generate questions | `interview_state.md` | active `01_Analysis.md`, story mapping, question index | raw transcripts |
| Answer review | `interview_state.md` | active `02_Preparation.md`, mapped story/context, answer bank index | unrelated projects |
| Draft answer | `interview_state.md` | reviewed answer, verified evidence, relevant story/context | unsupported evidence |
| Capture interview | `interview_state.md` | active `03_Interview.md` | story bank unless story usage is provided |
| Reflect interview | `interview_state.md` | active `03_Interview.md`, `04_Reflection.md`, relevant prep file | unrelated JDs |
| Update bank | `interview_state.md` | reflection/prep outputs, target bank indexes | all archives |
| Next prep | `interview_state.md` | latest progress, repeated patterns, active project, relevant question/story indexes | old archives unless relevant |

## Retrieval Index

Maintain this section in `interview_state.md`:

- Active state file
- Active project folder
- Latest resume ingest
- Primary story index
- Primary question index
- Primary answer index
- Progress files
- Archive index

## File Selection Rules

Use indexes before details.

Examples:

- Read `Story_Bank/Story_Index.md` before opening individual story files.
- Read `Question_Bank/Question_Index.md` before topic files.
- Read `Answer_Bank/Answer_Index.md` before answer drafts.
- Read `Progress/Repeated_Patterns.md` before older progress summaries.
- Read `Archive Index` before opening archived files.

Open detail files only when:

- the index points to them
- the active command requires them
- the user's request names them
- the current recommendation depends on them

## Memory Discipline

Keep `interview_state.md` short.

Store:

- pointers
- statuses
- summaries
- next action
- file paths

Do not store:

- full transcripts
- full resumes
- full answer drafts
- full JD text
- full story bodies
- long coaching analysis

Those belong in dedicated files.

## Missing Index Behavior

If `interview_state.md` exists but lacks a Retrieval Index:

1. Add the section using `references/interview-state-schema.md`.
2. Populate only paths that can be confirmed.
3. Mark unknown paths as `Unknown`.
4. Do not scan the whole workspace unless the user confirms a rebuild.

## Rebuild Rule

If indexes are stale or missing, propose a retrieval-index rebuild.

Before rebuilding, show:

- directories to scan
- files to update
- what will not be changed

Proceed only after user confirmation.
