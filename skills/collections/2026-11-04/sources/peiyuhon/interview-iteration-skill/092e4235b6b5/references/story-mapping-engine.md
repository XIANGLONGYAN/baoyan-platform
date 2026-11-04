# Story Mapping Engine

Use this engine during `map-role`, `generate-questions`, `next-prep`, and any workflow that maps interview questions to candidate stories.

## Purpose

Map role competencies and interview questions to verified candidate stories without overusing, overstating, or forcing weak evidence.

## Inputs

Required:

- target competency or interview question
- `Story_Bank/Story_Index.md`

Recommended:

- active project `01_Analysis.md`
- active project `02_Preparation.md`
- active project `03_Interview.md`
- `interview_state.md`
- relevant story files under `Story_Bank/Stories/`

Optional:

- prior interviewer feedback
- recruiter notes
- company round history

## Fit Levels

| Fit Level | Definition |
|---|---|
| Strong Fit | Primary skill matches the competency, story strength is 4+, evidence is specific, and the earned secret is relevant. |
| Workable | Secondary skill matches, primary skill matches but strength is 3, or domain is adjacent and can be honestly framed. |
| Stretch | No direct skill match, but the story can be reframed with a clear bridge. Requires careful delivery. |
| Gap | No available story credibly addresses the competency. Use gap handling instead of pretending there is a match. |

## Fit Priority

Evaluate in this order:

1. Competency match: Primary Skill > Secondary Skill > adjacent reframe.
2. Strength: 4-5 preferred, 3 usable, 1-2 only as last resort.
3. Evidence quality: personal action, stakes, proof, and result.
4. Earned secret: prefer stories with a real, defensible insight.
5. Company / role alignment: domain, scale, stakeholders, and evaluation focus.
6. Freshness: avoid repeating stories already used in the same company loop.
7. Portfolio variety: avoid relying on the same 2-3 stories for every question.

## Mapping Matrix

Before finalizing question-to-story choices, build a matrix:

```markdown
## Mapping Matrix
| Question | Competency | Candidate Stories | Initial Best Fit | Notes |
|---|---|---|---|---|
| Q1 |  | S001 Strong Fit; S004 Workable | S001 |  |
```

Use the matrix to detect conflicts before writing final recommendations.

## Conflict Resolution

A conflict exists when multiple important questions depend on the same best story.

Resolve conflicts in this order:

1. Assign the story to the question where it has the highest fit.
2. If fit is equal, assign it to the harder or more important competency.
3. If still equal, assign it to the question with fewer backup options.
4. Move the other question to the next-best story and mark the downgrade.
5. If no alternative exists, allow reuse but provide a different framing angle.

Never hide a downgrade. State it plainly:

```markdown
Q4 was downgraded from S003 Strong Fit to S006 Workable because Q2 needs S003 more. Use S006 with a stakeholder-framing bridge.
```

## Freshness Rules

Check active project interview files and state before recommending a story.

- If a story was used in an earlier round at the same company, downgrade it by one level unless the interviewer explicitly asks to go deeper on that same example.
- If a story has `Use Count` 3+, flag overuse risk.
- If a story has `Use Count` 5+, recommend a fresher backup unless no credible alternative exists.
- If the same story must be reused, change the framing angle and warn that range may look limited.

## Backup Story Selection

Every high-priority question should have a backup when possible.

Backup priority:

1. Workable story with different project / domain.
2. Stretch story with honest bridge.
3. Gap-handling pattern.

Use this output:

```markdown
## Final Story Mapping
| Question | Competency | Primary Story | Fit | Backup | Fit | Strategy |
|---|---|---|---|---|---|---|
|  |  | S001 - [title] | Strong Fit | S004 - [title] | Workable |  |

## Portfolio Health
- Unique stories used:
- Conflicts resolved:
- Freshness risks:
- Overuse risks:
- Gaps:
- Highest-leverage story to improve:
```

## Gap Handling

When the best available fit is `Gap`, do not invent a story. Choose one honest strategy:

- Adjacent Bridge
- Hypothetical with Self-Awareness
- Reframe to Strength
- Growth Narrative

Record the gap in `02_Preparation.md`, `Progress/Training_Plan.md`, and `interview_state.md` when it affects an active role.
