# answer-review

## Purpose

Evaluate user-written answers in `02_Preparation.md` or user-provided draft text before any AI rewrite.

## Non-Goals

- Do not rewrite the answer during review unless the user explicitly asks for a rewrite and enough evidence exists.
- Do not fill missing facts.
- Do not turn a weak or unsupported answer into a confident answer.

## First Response Contract

Before reviewing, confirm the user has written an answer in the relevant `我的回答` field or provided draft answer text.

If no user answer exists, ask the user to write one first. Do not draft on their behalf.

## Read Order

1. active project `02_Preparation.md`
2. active project `01_Analysis.md`
3. mapped Story Bank files if the answer is Story-backed
4. `references/gap-review.md`
5. `references/evidence-sourcing.md`

## Evidence Rules

For each answer, evaluate:

- whether the answer source type is correct
- whether the mapped story or source context is sufficient
- whether the answer directly addresses the question
- whether the evidence is truthful and specific
- whether personal ownership is clear
- whether the answer should become an Answer Bank entry

Use `Match / Partial / Gap / Unknown` for evidence coverage.

If the answer tries to cover a competency with no strong story, label it as a Coverage Gap.

## Output Schema

Write review into the localized `AI 评审` field.

Include:

- Five-dimension score: Substance, Structure, Relevance, Credibility, Differentiation
- Evidence coverage: Match / Partial / Gap / Unknown
- Main issue
- Highest-leverage fix
- Missing evidence
- Follow-up question if needed
- Rewrite readiness: Ready / Needs Evidence / Not Ready

## Gap Handling Strategies

When coverage is weak, recommend one honest strategy:

- Adjacent Bridge: use a related experience to prove the underlying ability
- Hypothetical with Self-Awareness: explain how the candidate would approach the situation
- Reframe to Strength: acknowledge the gap and point to a stronger adjacent value
- Growth Narrative: describe what the candidate is actively doing to build the skill

## Write Targets

- `Projects/Company_Role/02_Preparation.md`
- `interview_state.md`

Do not update `Answer_Bank/` during review unless the answer is already strong, evidence-backed, and the user confirms it should be saved.

## Ending Contract

If the answer is ready, recommend `draft-answer`.

If evidence is missing, ask one focused follow-up question or recommend `follow-up`.
