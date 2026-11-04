# Workflow

## Purpose

This workflow converts job preparation and real interviews from isolated events into reusable training data.

It is Markdown-first and real-interview-first. It does not include `practice` or `mock` interview simulation commands.

## Interaction Style

This workflow is Markdown-first, but the interaction should be coach-like.

The assistant should continuously answer:

- Where is the user in the system?
- What has already been established?
- What is still missing?
- What is the next highest-leverage action?
- Does this step require user confirmation before writing files?

Every command should start with a clear opening contract and end with a current-state summary plus recommended next command.

When collecting facts from the user, ask one question at a time by default. Exceptions are `init`, worksheet mode, or explicit user requests for batch questions.

Use evidence-first reasoning: do not invent facts, overstate ownership, or turn Partial / Gap evidence into Match.

## Phase 0: System Setup

`init` is the onboarding phase.

The first `init` response is governed by the `init Response Contract` in `references/commands.md`.

Do not inspect, read, create, or modify workspace files before completing the onboarding explanation and receiving the user's setup answers plus permission to proceed.

First explain that the system uses a fixed Markdown workspace because it will continuously save and update resume analysis, project context, STAR stories, job-specific preparation, real interview records, reflection, reusable banks, and training plans.

Then show the command map:

- `ingest-resume`: read a resume and extract profile, experience seeds, initial strengths, risks, and likely follow-up areas
- `build-project-context`: turn each project or internship into a user-fill context worksheet
- `extract-stories`: extract reusable STAR stories from project context
- `new-project`: create a job-specific folder for one company and role
- `decode-jd` / `map-role`: analyze what the JD evaluates and map it to user evidence
- `generate-questions`: write categorized preparation questions into `02_Preparation.md`
- `answer-review` / `draft-answer`: review user-written answers and draft improved versions using only verified evidence
- `capture-interview` / `reflect-interview` / `update-bank`: capture real interview data, reflect, and update reusable assets

Ask for:

- workspace path
- current entry scenario
- target direction
- current stage, optional

Entry scenarios:

- has resume and JD, wants to prepare for a specific role
- has resume, no JD yet, wants to organize projects first
- already interviewed, wants to import transcript or recalled notes
- wants to build Story Bank first

Create the base Markdown workspace:

- `00_System/`
- `Project_Library/`
- `Projects/`
- `Story_Bank/`
- `Question_Bank/`
- `Answer_Bank/`
- `Progress/`

Output:

- `README.md`
- `interview_state.md`
- `00_System/Personal_Profile.md`
- `00_System/Career_Target.md`
- `00_System/Answer_Framework.md`
- `00_System/Evaluation_Rules.md`
- `00_System/Workflow_Rules.md`

After setup, give a concrete next prompt based on the entry scenario:

- resume plus JD: ask whether both materials are ready now; if yes, ask for resume path or content plus JD text; if no, finish initialization and explain they can continue later from `ingest-resume` or `new-project`
- resume only: ask for resume path
- transcript: ask for transcript or recalled notes
- Story Bank first: ask for project experience or resume

Do not run resume analysis, JD analysis, project context extraction, story extraction, or question generation inside `init`.

## Phase 0.5: Resume Ingest

Read the resume and present an interview preparation map before writing files.

The map should tell the user:

- overall positioning
- top experiences worth preparing first
- what each experience can prove
- current evidence gaps
- likely STAR story seeds
- recommended first project to expand
- first `build-project-context` question

User action in this phase is light:

- confirm the analysis
- correct inaccurate assumptions
- choose or change the recommended first project

Do not ask the user to fill project details in this phase.

After user confirmation, write:

- `00_System/Resume_Ingest_[date].md`
- `00_System/Personal_Profile.md`
- `interview_state.md`
- `Progress/Skill_Scorecard.md`
- `Progress/Training_Plan.md`

## Phase 0.6: Project Context Clarification

Clarify one project at a time only when needed.

`build-project-context` is optional. Recommend it when the resume seed is complex, personal ownership is unclear, stakeholders are vague, results lack evidence, or direct story extraction would be thin.

When entering this phase, do not directly ask a project-detail question. First ask whether the user has source materials for the selected project, such as resume bullets, project docs, notes, README links, JD excerpts, or draft answers. Use available materials before asking follow-up questions.

Use Core Questions as a completeness checklist, not a fixed questionnaire.

Only ask what is Missing, Partial, or Unclear from the resume and existing notes.

Do not write STAR stories in this phase. At most, record Potential Story Seeds for `extract-stories`.

## Phase 1: Job Project Intake

For every target opportunity, create a folder under `Projects/Company_Role/`.

Before creating or updating the job project, ask whether the user has source materials for the role, such as JD text, job link, recruiter notes, interview format, company notes, product notes, interviewer information, or candidate notes.

Save raw source materials before analysis. If JD text is missing, the project may still be created, but mark JD status as missing and do not run JD decode.

Store:

- JD
- company notes
- product notes
- interview status
- role analysis
- preparation worksheet
- real interview transcripts or recalled notes
- reflection notes

## Phase 2: Role Analysis

Decode the JD:

- repeated themes
- first-listed responsibilities
- required vs nice-to-have criteria
- verbs that signal scope
- missing information
- likely interviewer concerns

Map competencies to the candidate's project context and story bank.

Keep `decode-jd` and `map-role` separate:

- `decode-jd` analyzes what the role evaluates from the JD itself
- `map-role` maps those requirements to candidate evidence

Do not invent evidence. Use Match / Partial / Gap / Unknown, and classify important gaps as frameable or structural.

## Phase 3: Generate Preparation Worksheet

Generate questions, but do not answer them first.

Only generate questions after JD decode and role mapping are usable. If either is missing, recommend the missing prior command.

Every generated question must be traceable to JD signals, story evidence, coverage gaps, or prior interview patterns.

Write categorized questions into `02_Preparation.md`.

Every question must include:

- Category
- 答案来源类型
- Mapped Story, if Story-backed
- Source Context, if Context-backed
- 覆盖状态
- 我的回答
- AI 评审
- 优化版本
- 追问防守

Use these categories:

- Self Introduction / Pitch
- Motivation / Role Understanding
- Project Deep Dive
- Behavioral / STAR
- Role-Specific Questions
- Product / Business Thinking
- Technical / Cross-functional
- Coverage Gaps / No-Story Questions
- Questions To Ask Interviewer

Then wait for the user to fill the localized user-answer field, e.g. `我的回答`, before any rewrite.

This exposes real gaps:

- unclear project background
- weak personal contribution
- missing evidence
- poor structure
- answer not mapped to the role

## Phase 4: Gap Review

Evaluate user-written answers with:

- five-dimension score
- story strength review
- JD fit mapping
- red team review

See `gap-review.md`.

## Phase 5: Follow-up Loop

After the gap review:

1. classify missing information
2. generate targeted follow-up questions
3. wait for the user to provide real details
4. update the project context
5. rewrite the answer using only verified information
6. re-score the answer

## Phase 6: Story Bank Extraction

When a project context is complete enough, extract reusable stories.

Each story must include:

- situation
- task
- action
- result
- learned insight
- future-use angle
- earned secret
- suitable questions
- suitable roles

See `story-bank.md`.

## Phase 7: Answer Bank Drafting

Only draft answers after the user has supplied enough project context.

Create:

- 30-second version
- 1-minute version
- 3-minute deep-dive version
- likely follow-up defense

## Phase 8: Real Interview Capture

Store raw transcripts before cleaning or rewriting.

Capture:

- company
- role
- round
- date
- interviewer type
- raw transcript
- recalled questions
- user self-assessment
- observed interviewer signals

Save the material into `03_Interview.md`.

## Phase 9: Reflection and Pattern Mining

Analyze:

- what interviewers repeatedly asked
- where the candidate got stuck
- where interviewers seemed confused
- which stories landed
- which stories failed
- what ability each question tested

Save the analysis into `04_Reflection.md`.

## Phase 10: Library Update

Update:

- `Question_Bank/`
- `Answer_Bank/`
- `Story_Bank/`
- `Progress/Repeated_Patterns.md`
- `Progress/Training_Plan.md`

The next job should start from prior assets, not from a blank prompt.
