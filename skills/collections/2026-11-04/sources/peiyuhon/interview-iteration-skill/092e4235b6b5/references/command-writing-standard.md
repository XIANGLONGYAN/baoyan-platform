# Command Writing Standard

This file defines the writing standard for every command in `interview-iteration`.

The goal is to make commands predictable, evidence-grounded, and easy to maintain.

## Required Sections

Every command should define these sections unless there is a clear reason not to.

### Purpose

What this command does in one or two sentences.

### Non-Goals

What this command must not do.

Examples:

- Do not write final answers before the user supplies evidence.
- Do not analyze a JD before JD source text exists.
- Do not create STAR stories during project-context clarification.

### First Response Contract

What the assistant must say or ask before taking action.

This should include:

- what this step does
- what this step does not do
- what input or source materials the user can provide
- whether files will be read or written
- what happens next

### Inputs

Separate inputs into:

- Required
- Recommended
- Optional

Only block on required inputs. Ask for recommended or optional inputs when they would materially improve output quality.

### Source Material Check

Before asking new factual questions, ask whether the user has existing materials.

Examples:

- resume
- JD text or job link
- project notes
- project documents
- README / code links
- interview transcripts
- recruiter notes
- existing answer drafts
- reflection notes

Use available materials before asking follow-up questions.

### Read Order

List which workspace files should be read before the command runs.

Prefer this order when relevant:

1. `interview_state.md`
2. active project files under `Projects/Company_Role/`
3. `00_System/Personal_Profile.md`
4. latest `00_System/Resume_Ingest_[date].md`
5. `Project_Library/`
6. `Story_Bank/`
7. `Question_Bank/`
8. `Answer_Bank/`
9. `Progress/`

### Write Targets

List exactly which files the command may create or update.

Do not write outside those targets unless the user explicitly confirms.

### Missing Data Behavior

When information is missing:

- ask one focused follow-up question when the answer is necessary
- mark `Unknown` when the missing detail can be deferred
- mark `Gap` when the evidence does not exist
- mark `Need Reconstruction` when the user may need to check notes, logs, documents, or messages

Never fill missing facts with plausible guesses.

### Output Schema

Define the exact Markdown shape the command should produce.

Use localized field names when the user is working in Chinese.

### Evidence Rules

Every recommendation must be grounded in real source material.

If making an inference, label it clearly.

Do not:

- invent facts
- overstate ownership
- upgrade `Partial` or `Gap` into `Match`
- convert weak evidence into strong evidence through wording

### State Update

Define how the command updates `interview_state.md`.

At minimum, update:

- current phase
- active project or story status
- files created or changed
- recommended next action

### Ending Contract

End every command response with:

```markdown
## 当前状态

- ...

## 推荐下一步

...
```

Localize these headings to the user's language when appropriate.

## Command Quality Checklist

Before finalizing a command definition, check:

- Does it say what the command does and does not do?
- Does it ask for source materials before asking new detail questions?
- Does it define read order and write targets?
- Does it define what happens when data is missing?
- Does it prevent fabrication and over-polishing?
- Does it produce a reusable Markdown artifact?
- Does it update state?
- Does it end with a concrete next step?
