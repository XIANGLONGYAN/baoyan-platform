# extract-stories

## Purpose

Extract one or more reusable interview stories from project context, resume bullets, notes, or existing draft stories.

One project can produce multiple stories. Do not summarize the whole project as one story by default.

## Non-Goals

- Do not invent missing facts.
- Do not polish weak evidence into a strong story.
- Do not create a final STAR story before the story seed has enough event boundary, agency, tension, and proof.

## First Response Contract

Before extracting STAR stories, ask whether the user has source materials to provide first, such as project context files, resume bullets, notes, interview requirements, JD excerpts, or existing draft stories.

Use available materials before deciding whether the context is ready. If materials are missing or insufficient, run the readiness check and ask only the necessary follow-up questions.

## Inputs

Required:

- a selected project, experience, or draft story source

Recommended:

- reviewed project context
- resume bullets
- project notes or documents
- target JD or interview focus

Optional:

- existing answer draft
- interview feedback
- stakeholder notes, README, metrics, screenshots, logs, or demo links

## Read Order

1. `interview_state.md`
2. selected `Project_Library/` project context file
3. `Story_Bank/Story_Index.md`
4. existing related story files under `Story_Bank/Stories/`
5. active project `01_Analysis.md` if a JD is relevant

## Missing Data Behavior

If source material is too thin, ask one targeted question at a time or mark the missing detail as `Need Reconstruction`.

Use `Unknown` or `Gap` when evidence is missing. Do not draft through missing event boundary, personal agency, or result proof.

## Output Schema

Identify event slices: a concrete conflict, decision, failure, blocker, turning point, recovery, persuasion moment, or earned insight.

Support two optional modes:

- `guided`: ask one story-mining question at a time
- `worksheet`: generate story-mining worksheets for selected seeds

If the mode is not specified, continue naturally after the source-materials check. Offer worksheet mode only when asynchronous filling would help.

Each completed story must follow the template in `references/story-bank.md`.

## Write Targets

- `Story_Bank/Stories/[Story_ID]_[Title].md`
- `Story_Bank/Story_Index.md`
- `interview_state.md`

## State Update

Update story bank status, source project status, story IDs created, and recommended next action.

## Ending Contract

End with:

- stories created or pending
- story bank health impact
- remaining evidence gaps
- recommended next command
