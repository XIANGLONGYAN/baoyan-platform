# Story Bank

## Purpose

The story bank turns project context into reusable interview stories.

One project can produce multiple stories. Do not force one project into one answer.

## Story Extraction

Extract stories when a project context has enough evidence.

Do not summarize the whole project as one story by default.

The goal is to identify event slices inside the project. A story must center on one concrete conflict, decision, failure, blocker, turning point, recovery, persuasion moment, or insight.

## Extract-Stories Workflow

1. Read the full Project Context.
2. Identify 2-5 possible story seeds.
3. Run Story Seed Qualification for each seed.
4. Choose the highest-potential seed, unless the user chooses another.
5. Mine details using either `guided` mode or `worksheet` mode.
6. Build the story in STAR++ format.
7. Run Red Team Review.
8. Write the final story to `Story_Bank/Stories/`.
9. Update `Story_Bank/Story_Index.md`.

## Story Seed Qualification

Score each seed before drafting:

| Criterion | Question |
|---|---|
| Event Boundary | Is this one specific event, not the whole project? |
| Tension | Is there conflict, risk, failure, ambiguity, or tradeoff? |
| Agency | Is the candidate's personal action visible? |
| Proof | Is there a result, validation, feedback, or deliverable? |
| Transferability | What role competency does this prove? |
| Earned Secret | What insight could only come from doing this? |

If a seed lacks event boundary or agency, do not draft yet. Ask follow-up questions.

## Mining Modes

### Guided Mode

Use when the user wants interactive story mining.

Ask one question at a time. After each answer, decide whether to keep probing, switch seeds, or draft STAR++.

### Worksheet Mode

Use when the user wants to fill asynchronously or process multiple seeds.

Generate a worksheet for each selected seed:

```markdown
## Story Seed: [Title]

Why this story matters:

Known from Project Context:

仍不清楚：

Story Mining Questions:
1.
2.
3.

回答状态：
- [ ] Answered
- [ ] Need Reconstruction
- [ ] Weak Evidence
- [ ] Not Applicable
- [ ] Skip

我的备注：

AI 评审：

Extracted STAR++ Story:
```

If the user does not specify a mode, ask whether they prefer `guided` or `worksheet`.

## Story Mining Question Pool

Adapt questions to the seed. Do not ask the entire pool at once unless the user asks for a worksheet.

- What was the key turning point in this project?
- Was there a moment when you disagreed with a manager, user, developer, tester, or stakeholder?
- Was there an approach that looked promising but later failed?
- Was there a blocker that would have stalled without your action?
- Was there a failure, rework, delay, launch blocker, or unexpected issue?
- What was the most important judgment you personally made?
- Did you persuade anyone to accept a plan, tradeoff, or change?
- What moment best proves your ability?
- What did this experience teach you that only someone who did it would know?

## Missing Detail Handling

If the user cannot answer, do not fabricate.

Use answer statuses:

- Answered: real detail is available
- Need Reconstruction: important detail, but the user needs to recall, check notes, logs, documents, or messages
- Weak Evidence: adjacent experience exists but the evidence is thin
- Not Applicable: this did not happen
- Skip: not useful for the current role or story

For `Need Reconstruction`, ask what evidence source the user can check:

- project document
- Git commit
- test log
- chat message
- meeting notes
- deployment record
- user feedback
- screenshot
- demo

## Red Team Review

Before finalizing a story, run:

- Assumption Audit: What does this story assume the interviewer already knows?
- Blind Spot Scan: What is obvious to the candidate but unclear to an outsider?
- Pre-Mortem: Why might this story fail in a real interview?
- Devil's Advocate: Where would a skeptical interviewer attack?
- Strengthening Path: What single fix would improve it most?

Look for:

- a hard decision
- a conflict or tradeoff
- a failure and recovery
- a measurable or verifiable result
- a moment where the candidate changed their mind
- something that would not have happened without the candidate

## Story Template

```markdown
# Story: [Title]

## Metadata
- Source Project:
- Primary Skill:
- Secondary Skill:
- Domain:
- Suitable Roles:
- Suitable Questions:
- Strength: /5
- Use Count:
- Last Used:

## STAR++
- Situation:
- Task:
- Action:
- Result:
- Learn:
- Future Use:

## Earned Secret

What did this experience teach the candidate that is not obvious from the outside?

## Deploy For

- Question type:
- Role type:
- Competency:

## Risks

- What might an interviewer question?
- What detail needs proof?
- What should the candidate avoid overstating?

## Versions

- [date] Initial version
```

## Story Index Columns

Use these columns in `Story_Bank/Story_Index.md`:

| ID | Title | Primary Skill | Secondary Skill | Source Project | Impact | Domain | Risk/Stakes | Earned Secret | Strength | Use Count | Last Used | Notes |
|---|---|---|---|---|---|---|---|---|---:|---:|---|---|

Column rules:

- `Impact`: quantified result when possible; otherwise explain the strongest verifiable outcome.
- `Domain`: Technical / Product / Business / People / Cross-functional / Other.
- `Risk/Stakes`: what could have gone wrong, who cared, or why the moment mattered.
- `Earned Secret`: the non-obvious insight learned from direct experience. Generic advice does not count.

## Strength Rules

- 5: unique, evidenced, memorable, role-relevant
- 4: strong with one minor gap
- 3: usable but generic
- 2: weak evidence or weak personal contribution
- 1: not ready

If a story does not have a real earned secret, its strength should normally not exceed 3 unless there is unusually strong evidence, impact, and role relevance.

## Story Bank Health Check

Run this check before `map-role`, `generate-questions`, and after `extract-stories`, `capture-interview`, or `reflect-interview` updates the story bank.

Track:

- Total stories: target 8-12 reusable stories over time.
- Strong stories: count stories with Strength 4+.
- Earned secret coverage: percentage of stories with a real earned secret.
- Overuse risk: stories with Use Count 3+.
- Same-company freshness risk: stories already used in earlier rounds for the same company.
- Competency gaps: target JD competencies with no Strong Fit or Workable story.

Health labels:

- `Healthy`: enough strong stories, good skill coverage, low overuse, earned secrets mostly present.
- `Needs Work`: usable story bank, but some weak coverage, missing earned secrets, or repeated story reliance.
- `Critical Gaps`: important role competencies have no usable story, or most available stories are weak / overused.

When health is `Needs Work` or `Critical Gaps`, recommend the highest-leverage next action:

- `extract-stories` for missing stories from existing project context.
- `build-project-context` when raw project facts are still thin.
- `review-project-context` when a worksheet exists but has not been reviewed.
- story improvement before question generation when stories exist but lack proof, stakes, or earned secrets.

## Story-Question Fit Rules

Use these rules after `map-role` and during `generate-questions` when mapping questions to stories.

For full mapping matrix, conflict resolution, freshness checks, overuse handling, backup story selection, and gap-handling output, use `references/story-mapping-engine.md`.

Do not treat role competency coverage and question-story fit as the same thing. A candidate may have evidence for a competency, but a specific story may still be a weak fit for a specific question.

Fit levels:

| Fit Level | Definition |
|---|---|
| Strong Fit | Primary skill matches the competency being tested, story strength is 4+, evidence is specific, and the earned secret is relevant. |
| Workable | Secondary skill matches, or primary skill matches but strength is 3, or the domain is adjacent and can be honestly framed. |
| Stretch | No direct skill match, but the story can be reframed with a clear bridge. Requires careful delivery and should not be the default. |
| Gap | No available story credibly addresses the competency. Use gap-handling strategy instead of pretending there is a match. |

Fit scoring priority:

1. Competency match: Primary Skill > Secondary Skill > reframed adjacent evidence.
2. Strength: stories rated 4-5 are preferred; stories rated 1-2 should not be deployed unless no alternative exists.
3. Evidence quality: personal action, stakes, proof, and result must be visible.
4. Earned secret: prefer stories with a real, defensible earned secret when fit is otherwise similar.
5. Freshness: downgrade stories used in prior rounds at the same company unless the interviewer asks to go deeper.
6. Variety: avoid mapping the same story to multiple questions unless no alternative exists.

Mapping output should include:

- Question
- Primary Story
- Fit Level
- Backup Story
- Fit Level
- Why this fit
- Bridging guidance for Workable or Stretch
- Gap-handling strategy for Gap

If all available mappings are `Stretch` or `Gap`, do not generate a confident answer plan. Flag the coverage problem and recommend building or improving story evidence first.

## Anti-Patterns

- Do not use the same story for every question.
- Do not hide personal contribution behind "we."
- Do not create polished answers before the raw story is complete.
- Do not remove uncertainty; label it and ask for clarification.
