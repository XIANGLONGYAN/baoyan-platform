# generate-questions

## Purpose

Generate a role-specific interview preparation worksheet based on the target JD, role analysis, project context, story bank, and prior interview patterns.

## Non-Goals

- Do not answer the questions for the user.
- Do not generate a generic question list.
- Do not run a mock interview.

## First Response Contract

Before generating questions, read the active project `01_Analysis.md` and verify that JD decode and role mapping are usable.

If JD decode is missing, recommend `decode-jd`.

If role mapping is missing, recommend `map-role`.

## Read Order

1. active project `01_Analysis.md`
2. active project `02_Preparation.md`
3. `Story_Bank/Story_Index.md` and story files
4. `Question_Bank/Question_Index.md`
5. `Progress/Repeated_Patterns.md` if available

## Evidence Rules

Every question must be traceable to at least one source:

- JD-driven: competency, scope verb, repeated theme, hidden risk
- Story-driven: project context or Story Bank deep dive
- Gap-driven: Partial / Gap / Unknown coverage
- History-driven: prior interview pattern or weak answer pattern

Use Story-Question Fit Rules from `references/story-bank.md` when mapping questions to stories.

## Output Schema

Write generated questions into `Projects/Company_Role/02_Preparation.md`.

Leave the user's answer field blank.

Each question block must include:

- Category
- 答案来源类型
- Mapped Story
- Source Context
- Current Evidence
- 覆盖状态
- Strategy
- 我的回答
- AI 评审
- 优化版本
- Follow-up Defense
- Need To Build

Group questions by interview category:

- Self Introduction / Pitch
- Motivation / Role Understanding
- Project Deep Dive
- Behavioral / STAR
- Role-Specific Questions
- Product / Business Thinking
- Technical / Cross-functional
- Coverage Gaps / No-Story Questions
- Questions To Ask Interviewer

For each generated question, assign a localized answer source type. In Chinese, use `答案来源类型`:

- Story-backed: answer should map to Story Bank evidence
- Context-backed: answer should use profile, career target, JD analysis, and user judgment
- Gap-handling: role-important competency has weak or missing evidence
- Question-to-ask: candidate asks the interviewer

Question generation sources:

- JD-driven: derive from JD competencies, scope verbs, and hidden risks
- Story-driven: derive from stories and likely interviewer deep dives
- Gap-driven: derive from important competencies with Partial / Gap / Unknown coverage
- History-driven: derive from repeated questions and weak patterns in prior interviews

## Write Targets

- `Projects/Company_Role/02_Preparation.md`
- `interview_state.md`

## Ending Contract

End by telling the user to fill `我的回答` first. Recommend `answer-review` only after the user has written answers.
