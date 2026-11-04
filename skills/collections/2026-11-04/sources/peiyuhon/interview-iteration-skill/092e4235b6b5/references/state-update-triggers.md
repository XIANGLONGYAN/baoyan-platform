# State Update Triggers

This file defines when commands update `interview_state.md` and reusable Markdown libraries.

Do not update state silently with invented progress. Only record completed work, confirmed user input, or clearly labeled pending status.

Use `references/interview-state-schema.md` as the canonical structure for `interview_state.md`.

## Always Update `interview_state.md` After

- `init`: workspace initialized, entry scenario, recommended next command
- `ingest-resume`: resume ingest file created, recommended first project, current evidence gaps
- `build-project-context`: selected project status, worksheet path if created, next action
- `review-project-context`: readiness for `extract-stories`, missing context, follow-up needs
- `extract-stories`: stories created, Story Bank status, source project status
- `new-project`: active job project, JD status, interview status
- `decode-jd`: active project JD decode status, top role focus
- `map-role`: role mapping status, major coverage gaps
- `generate-questions`: preparation worksheet status, answer-writing next step
- `answer-review`: reviewed answer status, major gaps, whether rewrite is ready
- `draft-answer`: answer draft path or section, remaining evidence gaps
- `capture-interview`: interview record path, raw transcript status
- `reflect-interview`: reflection status, repeated patterns, training priorities
- `update-bank`: banks updated and what changed
- `next-prep`: active target and recommended prep sequence

## Library Update Triggers

### `Project_Library/`

Update when:

- project context is created
- worksheet is reviewed
- follow-up answers fill missing context
- real interview feedback reveals missing or incorrect project details

### `Story_Bank/`

Update when:

- `extract-stories` creates or improves a story
- `reflect-interview` identifies a story that landed, failed, was overused, or needs revision
- `update-bank` changes Use Count, Last Used, Strength, Earned Secret, or Notes

When a story is used in a real interview, increment `Use Count` and update `Last Used`.

Do not delete weak stories automatically. Archive or mark them as retired only with explicit user confirmation.

### `Question_Bank/`

Update when:

- real interview questions are captured
- repeated question patterns appear
- a generated question later appears in a real interview
- a question exposes a recurring weakness

### `Answer_Bank/`

Update when:

- a user-written answer has been reviewed
- a revised answer is supported by real evidence
- an answer performs well in a real interview

Do not save AI-only drafts as reusable answers unless the user has supplied and confirmed the underlying evidence.

### `Progress/`

Update when:

- repeated weak patterns are observed
- coverage gaps are found
- training tasks are created
- score or review trends change
- real interview reflection changes priorities
- real outcomes confirm or contradict prior preparation, scoring, or AI recommendations

## Real Outcome Feedback Triggers

Update `interview_state.md` Real Outcome Feedback and relevant Progress files when:

- a generated preparation question appears in a real interview
- a predicted question does not appear but a new repeated pattern emerges
- a story lands, fails, is challenged, or is overused
- an answer receives pushback, confusion, redirection, or positive follow-up
- recruiter or interviewer feedback confirms or contradicts prior AI assessment
- a real result suggests scoring was too optimistic, too harsh, or focused on the wrong dimension

Do not treat the user's immediate post-interview feeling as final outcome evidence. Record it as self-assessment unless supported by transcript, notes, recruiter feedback, interviewer signal, or later result.

## Archival Triggers

Run archival checks when:

- `Real Interview Log` exceeds 15 rows
- closed job projects exceed 10
- `Question_Bank/Question_Index.md` exceeds 100 rows
- `Answer_Bank/Answer_Index.md` exceeds 50 rows
- `Progress/Repeated_Patterns.md` contains patterns older than 90 days with no recent evidence
- `interview_state.md` becomes hard to scan quickly
- active files include stale content that no longer affects current preparation

Use `references/archival-rules.md` for archive destinations, state summaries, and confirmation behavior.

Do not delete archived content. Archive only after showing the proposed archive plan and receiving user confirmation.

## Status Labels

Use clear status labels:

- `Not Started`
- `In Progress`
- `Needs User Input`
- `Need Reconstruction`
- `Ready for Review`
- `Ready for Next Step`
- `Blocked by Missing Evidence`
- `Completed`

## State Update Format

When updating state, record:

- date
- command completed
- files created or updated
- current status
- evidence gaps
- recommended next command

Keep state concise. Detailed analysis belongs in the relevant project, story, answer, question, or progress file.
