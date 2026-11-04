# Archival Rules

## Purpose

Keep `interview_state.md` and active library files small enough to scan while preserving historical evidence.

Archival is a memory-management workflow. It is not cleanup by deletion.

## Core Rule

Never delete user data automatically.

Archive means one of:

- move older material to an archive location
- summarize older material in place
- keep an index in `interview_state.md` that points to the archived source

Before archiving, show the proposed archive plan and ask for user confirmation.

## What To Archive

Archive older or inactive material when it no longer affects the current preparation loop.

Candidates:

- closed job projects
- old real interview reflections
- old JD analyses
- old generated question sets
- old answer drafts
- stale repeated patterns
- inactive training plans
- old state rows that have been summarized elsewhere

Do not archive:

- active job projects
- current interview-round materials
- unresolved evidence gaps
- reusable stories still used for active roles
- raw source files without preserving an index

## Thresholds

Run an archival check when:

- `Real Interview Log` exceeds 15 rows
- closed job projects exceed 10
- `Question_Bank/Question_Index.md` exceeds 100 rows
- `Answer_Bank/Answer_Index.md` exceeds 50 rows
- `Progress/Repeated_Patterns.md` contains patterns older than 90 days with no recent evidence
- `interview_state.md` becomes hard to scan quickly
- the assistant needs only a small subset of history but active files contain many stale records

These thresholds trigger a check, not an automatic archive.

## Archive Locations

Use these destinations:

```text
Progress/Archive/
├── Interviews/
├── JD_Analyses/
├── Question_Bank/
├── Answer_Bank/
└── Progress_Summaries/
```

Create archive folders only when needed.

## State Summary

After archiving, keep a compact record in `interview_state.md`.

Update:

- `Historical Summary`
- `Archive Index`
- `Recommended Next Action` if the archive changes the current workflow

Archive index format:

```markdown
## Archive Index
| Date | Archive Type | Source | Archive Path | Summary |
|---|---|---|---|---|
|  |  |  |  |  |
```

The summary should include:

- what was archived
- why it was archived
- whether anything remains relevant to current prep
- which patterns should still influence future work

## Confirmation Rule

Before archiving, show:

- source files or sections
- proposed archive path
- summary that will remain in state
- what will not be changed
- whether any files will be moved or only summarized

Proceed only after user confirmation.

## Summarization Rules

When summarizing archived material:

- preserve concrete dates, companies, roles, rounds, and outcomes
- preserve repeated weak patterns and confirmed strengths
- preserve prediction hits and misses
- preserve scoring adjustments caused by real outcomes
- label uncertain conclusions as `Unknown`, `Partial`, or `Low Confidence`

Do not summarize away:

- raw transcripts
- user-written answers
- recruiter or interviewer feedback
- evidence needed to support a reusable answer or story

## Restoration Rule

If archived material becomes relevant again, read the archive file before making recommendations.

Examples:

- the user interviews again with the same company
- a repeated question type returns
- an old story becomes relevant to a new JD
- a prior scoring adjustment affects the current answer review
