# Gap Review

## Purpose

Gap review diagnoses what is missing before AI rewrites an answer or extracts a story.

Use four layers:

1. answer quality rubric
2. story strength review
3. JD fit mapping
4. red team review

## Layer 1: Five-Dimension Score

Score 1-5:

| Dimension | Meaning |
|---|---|
| Substance | Specific content, real details, concrete decisions |
| Structure | Clear order, front-loaded conclusion, easy to follow |
| Relevance | Directly answers the question and maps to the target role |
| Credibility | Evidence, constraints, personal contribution, verifiable result |
| Differentiation | Unique insight that another candidate could not easily copy |

## Layer 2: Story Strength

Check whether the project can become a strong interview story:

- clear situation
- real stakes
- specific task
- personal action
- result or proof
- tradeoff or decision
- earned secret
- suitable use cases

Story strength:

- 5: unique, evidenced, memorable
- 4: strong, with minor gaps
- 3: usable but generic
- 2: thin evidence or weak result
- 1: not interview-ready

## Layer 3: JD Fit Mapping

When a JD is available, map each competency to evidence:

| Fit | Meaning |
|---|---|
| Match | Direct evidence exists |
| Partial | Adjacent evidence exists and can be bridged |
| Gap | No evidence yet |
| Unknown | Candidate has not provided enough information |

## Layer 4: Red Team Review

Use this when the user wants direct feedback or when a story feels weak:

- Assumption Audit: What does this answer assume the interviewer already knows?
- Blind Spot: What is obvious to the candidate but unclear to an outsider?
- Pre-Mortem: Why might this answer fail in a real interview?
- Devil's Advocate: Where would a skeptical interviewer attack?
- Highest-leverage Fix: What single change would improve it most?

## Output Template

```markdown
## AI Gap Review

### Five-Dimension Score
| Dimension | Score | Reason | Fix |
|---|---:|---|---|
| Substance | /5 |  |  |
| Structure | /5 |  |  |
| Relevance | /5 |  |  |
| Credibility | /5 |  |  |
| Differentiation | /5 |  |  |

### Story Strength
- Current strength: /5
- Missing context:
- Missing stakes:
- Missing personal contribution:
- Missing result / evidence:
- Missing earned secret:

### JD Fit Mapping
| JD Competency | Fit | Evidence From This Project | Gap |
|---|---|---|---|
|  | Match / Partial / Gap / Unknown |  |  |

### Red Team Review
- Assumption Audit:
- Blind Spot:
- Pre-Mortem:
- Devil's Advocate:
- Highest-leverage Fix:

### Follow-up Questions
1.
2.
3.
```

## Follow-up Rules

Do not fill gaps directly.

Classify the gap, then ask the user for evidence:

- Background gap: ask why the project existed and what the before-state was.
- User gap: ask who used it and in what scenario.
- Responsibility gap: ask what the candidate personally owned.
- Decision gap: ask what alternatives existed and why this option won.
- Blocker gap: ask what went wrong and how it was moved forward.
- Result gap: ask for metrics, feedback, tests, launch status, or deliverables.
- Reflection gap: ask what changed in the candidate's thinking.
- Role mapping gap: ask how this proves a competency in the target JD.

After the user answers, update the project context and re-score.

