# Output schema

Use this schema when the user requests structured output. Omit `jd_alignment` when no job
description is provided.

## Top-level object

| Field | Type | Meaning |
| --- | --- | --- |
| `target_role` | string or null | Requested role |
| `summary` | string | Short evidence-grounded preparation summary |
| `jd_alignment` | object or null | Matched requirements and evidence gaps |
| `questions` | array | Prioritized interview questions |
| `caveat` | string | Priority is an estimate, not a calibrated probability |

## Question object

| Field | Type | Meaning |
| --- | --- | --- |
| `question` | string | Resume-grounded interview question |
| `priority` | `high`, `medium`, `low` | Preparation priority |
| `assessment_points` | string array | What the interviewer evaluates |
| `answer_guidance` | string array | Recommended answer structure, not a fabricated answer |
| `reference_answer` | string or null | Interview-ready first-person answer when requested |
| `answer_sections` | object or null | Four ordered sections defined in `answer-format.md` |
| `answer_evidence` | object array | Claims used in the answer with `claim`, `level`, and `source` |
| `missing_details` | string array | Candidate facts needed to strengthen or complete the answer |
| `rehearsal_details` | string array | Explicitly permitted but unverified practice details used in the answer |
| `follow_ups` | string array | Likely deeper questions |
| `evidence` | string array | Resume excerpts, repository paths, or detected claims supporting the question |
| `category` | string | Project, technology, business, ownership, or impact |

Consumers should ignore unknown fields for forward compatibility.

`answer_evidence.level` must be one of `verified`, `inferred`, `rehearsal`, or `missing`.
Omit `reference_answer` or set it to `null` when the user requests questions only. An empty
`rehearsal_details` array means the answer contains no fictionalized practice detail.

When `answer_sections` is present, use these keys in order: `one_line_summary`, `core_points`,
`implementation_or_process`, and `spoken_answer`. The human-readable rendering must still follow
`answer-format.md`.
