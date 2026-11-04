# Interview State Schema

Use this schema when creating, validating, or updating `interview_state.md`.

Keep `interview_state.md` concise. Detailed analysis belongs in project files, story files, question banks, answer banks, and progress files.

## Template

```markdown
# Interview State
Last updated: [date]

## Profile
- Candidate name:
- Target direction:
- Target role(s):
- Seniority / stage:
- Current job-search stage:
- Preferred language:
- Evidence status:
- Current priority:

## Active Projects
| Company | Role | Status | JD Status | Interview Status | Project Folder | Recommended Next |
|---|---|---|---|---|---|---|

## Resume Ingest Status
- Latest resume ingest:
- Resume source:
- Strongest interview assets:
- Likely interviewer concerns:
- Recommended first project:
- Evidence gaps:
- Next command:

## Project Context Status
| Project | Source | Status | Context File | Missing Evidence | Next Action |
|---|---|---|---|---|---|

## Story Bank Health
- Total stories:
- Strong stories:
- Earned secret coverage:
- Overuse risks:
- Same-company freshness risks:
- Competency gaps:
- Health label: Healthy / Needs Work / Critical Gaps
- Next action:

## Question Bank Health
- Generated prep questions:
- Real interview questions captured:
- Repeated question types:
- Prediction hits:
- Questions exposing weak patterns:
- Next action:

## Answer Bank Status
- Reviewed answers:
- Reusable answers:
- Answers blocked by missing evidence:
- Answers needing rewrite:
- Next action:

## Real Interview Log
| Date | Company | Role | Round | Format | Result | Reflection File | Outcome Feedback Status |
|---|---|---|---|---|---|---|---|

## Real Outcome Feedback
- Predicted questions that appeared:
- Stories used:
- Answers that landed:
- Answers that were challenged:
- Follow-up questions missed:
- AI recommendations confirmed:
- AI recommendations contradicted:
- Scoring adjustment needed:
- Next-loop implication:

## Repeated Weak Patterns
| Pattern | Evidence | Affected Competency | Status | Training Action |
|---|---|---|---|---|

## Training Priorities
1.
2.
3.

## Historical Summary
- Older interviews:
- Older JD projects:
- Older repeated patterns:
- Older question / answer bank notes:

## Archive Index
| Date | Archive Type | Source | Archive Path | Summary |
|---|---|---|---|---|

## Recommended Next Action
- Command:
- Reason:
- Required input:
- Files to read next:
- Files likely to update:

## Retrieval Index
- Active state file:
- Active project folder:
- Latest resume ingest:
- Primary story index:
- Primary question index:
- Primary answer index:
- Progress files:
- Archive index:
```

## Status Values

Use these values consistently:

- `Not Started`
- `In Progress`
- `Needs User Input`
- `Need Reconstruction`
- `Ready for Review`
- `Ready for Next Step`
- `Blocked by Missing Evidence`
- `Completed`
- `Archived`

## Update Rules

- Update `Last updated` after every completed major workflow.
- Record only completed work, confirmed user input, or clearly labeled pending status.
- Do not mark an item completed because a draft was generated.
- Do not store private raw material directly in state when a dedicated project or bank file should hold it.
- Preserve uncertainty with `Unknown`, `Partial`, `Gap`, or `Need Reconstruction`.
- Keep the recommended next action to one primary command with a concrete reason.
