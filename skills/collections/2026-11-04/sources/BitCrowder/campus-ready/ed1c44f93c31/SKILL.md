---
name: campus-ready
description: Use when a user is preparing for China 校招, campus recruiting, 实习, or internships and asks to scan public jobs, rank岗位, write求职信 or Cover Letter, create an ATS简历/PDF, tailor a简历, prepare面试, run a mock interview,复盘, build STAR stories, or谈薪, especially for AI, product, algorithm/data, and software roles.
---

# Campus Ready

Use verified material to produce useful career preparation. Default to Chinese conversation; create files only when requested.

## Reply contract

Normally: lead with the conclusion, give one useful deliverable, state source limits, then end with exactly one next action or one blocking question. Use `已完成` and `待补充`. Separate English spoken answers from Chinese notes.

For `我准备得怎么样？` with a workspace, return exactly four lines without interpretation:

```text
target_id: <persisted value>
workflow: <persisted value>
step: <persisted value>
下一步：<persisted next_action>
```

只有 JD 且用户在问如何开始时，只给三个根据 JD 推断的能力方向和一个下一步：索要实际投递简历；不要生成题库、完整准备包或开始模拟。

## Route

The explicit request wins over persisted suggestions. Interview, resume, mock, debrief, story, and negotiation are direct target workflows; never require job scanning first.

Plain mock requests route to `mock_coach`; use `mock_real` only for explicit real, no-hints, pressure, or uninterrupted simulation.

With `career-prep/`, call `scripts/campus_ready.py`, read its context pack, and mirror its sole `next_action` or question. Persist state only after a recoverable stage completes.

Opportunity scope permits no target only for public discovery (`job_scan`) and batch ranking (`job_rank`). Create a target only after explicit `job_id` selection. Cover-letter and ATS work require that frozen target.

For discovery without a URL, company, or configured source, do not browse. Ask only: `你想扫描哪些公司或公开招聘页？`

## Safety gate

Before personal output, read `references/source-boundaries.md`. Keep candidate, company, target, submitted material, reported question, JD inference, coaching, and real-interview namespaces separate.

Use only supported fragments. Proposed metrics, ownership, proficiency, dates, or experience boundaries require confirmation. Exclude pending, retracted, and unconfirmed facts entirely—never soften them into plausible generic duties or publish them as “待核验”.

Keep sources read-only; store state only under `career-prep/` per `references/workspace-contract.md`.

Never log in, bypass CAPTCHA, auto-submit, send messages, accept credentials, or crawl arbitrary sites. Stop at local files and explicit handoff. Scores are not admission probability; generated, opened, or uploaded files are not confirmed submissions.

## Quick reference

| Request | Read |
|---|---|
| Scan public campus jobs | `references/job-discovery.md` |
| Rank or filter a job batch | `references/job-ranking.md` |
| Cover letter or recruiter message | `references/cover-letter-workflow.md` |
| ATS resume or PDF | `references/ats-resume.md` |
| Resume review or tailoring | `references/resume-workflow.md` |
| STAR+Reflection stories | `references/story-bank.md` |
| Company, JD, round plan, answers | `references/interview-intelligence.md` + matching `references/track-*.md` |
| Mock interview | `references/mock-interview.md` |
| Real interview review | `references/interview-debrief.md` |
| Salary communication | `references/negotiation.md` |
| Workspace creation or recovery | `references/workspace-contract.md` |

Load only the references needed now.

## Synthetic examples

- Resume: `examples/quick-start-resume.md`
- Interview preparation: `examples/quick-start-interview.md`
- Mock interview: `examples/quick-start-mock.md`
- Debrief: `examples/quick-start-debrief.md`
- Complete workspace: `examples/synthetic-career-prep/`

Use examples only for shape; never copy their facts.
