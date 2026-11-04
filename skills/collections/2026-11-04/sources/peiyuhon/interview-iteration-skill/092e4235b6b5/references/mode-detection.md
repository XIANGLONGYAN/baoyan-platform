# Mode Detection

Use this file when the user does not provide an explicit command.

The goal is to route natural-language requests into the existing Markdown-first workflow without turning `interview-iteration` into a mock interview simulator or one-off answer generator.

## Priority Order

Use the first confident match.

1. Explicit command -> run that command.
2. Resume path, resume text, or "帮我看简历里的项目怎么准备" -> `ingest-resume`.
3. "从头开始", "初始化", "建立面试系统", "先搭工作区" -> `init`.
4. "我刚面完", "刚结束面试", "面试完想复盘", "我记得面试问了..." -> `capture-interview` first if raw transcript or recalled notes are not saved yet; otherwise `reflect-interview`.
5. Transcript pasted or transcript file path provided -> `capture-interview` first, then recommend `reflect-interview`.
6. Recruiter / interviewer feedback, result update, rejection reason, advancement, offer, or follow-up feedback -> `capture-interview` if tied to a specific interview; otherwise record through `reflect-interview` or `update-bank` depending on whether reflection already exists.
7. JD text, job link, "帮我看这个 JD", "这个岗位考什么", "这个岗位适合我吗" -> `decode-jd`.
8. Company + role but no project folder yet -> `new-project`.
9. "准备 [company] 面试", "我要面 [company]", "帮我准备某公司岗位" -> multi-step sequence: `new-project` -> `decode-jd` -> `map-role` -> `generate-questions`.
10. "这个岗位怎么匹配我的经历", "我哪些项目能证明这个 JD", "帮我把 JD 映射到经历" -> `map-role`.
11. "帮我生成面试题", "给我准备问题清单", "这个岗位可能问什么" -> `generate-questions`.
12. User asks "这道题怎么答", "帮我回答这个问题", or pastes an interview question:
    - If the user has already provided their own answer draft -> `answer-review`.
    - If no user answer exists -> ask the user to write a rough answer first, then run `answer-review`.
    - If the user has a reviewed answer with verified evidence and asks for an improved version -> `draft-answer`.
13. User provides a rough answer draft, says "帮我改", "帮我看看这个回答", "这个回答行不行" -> `answer-review`.
14. User asks for a polished version after review, or says "基于这些证据帮我优化版本" -> `draft-answer`.
15. Project / internship / experience description is unclear, or user says "这个项目怎么讲", "帮我梳理项目" -> `build-project-context`.
16. User has project context and wants STAR stories, or says "提炼故事", "整理 STAR", "这个项目能讲哪些故事" -> `extract-stories`.
17. User wants to reuse prior interview learnings for a new target -> `next-prep`.
18. User asks to update reusable libraries after reflection or answer review -> `update-bank`.
19. Otherwise -> recommend `init` if no `interview_state.md` exists; recommend the state-aware next action if state exists.

## Multi-Step Intent

When a request implies a sequence, state the sequence briefly and execute the first step only.

Do not run all steps without user confirmation when files would be written or when required source material is missing.

### Prepare For A Company

Signals:

- "准备 [company] 面试"
- "我要面 [company] 的 [role]"
- "帮我准备这个岗位"
- company + role + JD in one message

Sequence:

1. `new-project`
2. `decode-jd`
3. `map-role`
4. `generate-questions`

If company and role are missing, ask for the missing item first.

If JD is missing, create or recommend `new-project`, then ask for JD text or link before `decode-jd`.

### Just Finished Interview

Signals:

- "刚面完"
- "面试刚结束"
- "我记得问了这些"
- transcript / recalled notes / interviewer signals

Sequence:

1. `capture-interview`
2. `reflect-interview`
3. `update-bank`
4. `next-prep`

Save raw material before analysis. If raw material is already saved, start from `reflect-interview`.

### Answer A Question

Signals:

- "这题怎么答"
- "帮我回答"
- "这个问题怎么说"
- pasted single interview question

Sequence:

1. Ask for the user's rough answer first if absent.
2. `answer-review`
3. `draft-answer` only after evidence is verified.

Do not produce a final answer before the candidate writes or supplies evidence.

## Ambiguity Rules

Ask one clarifying question when:

- company or role is unknown for a job project
- a JD request lacks JD text or link
- an answer-writing request has no user answer and no verified evidence
- transcript notes are too thin to distinguish capture from reflection
- the request could mean resume optimization rather than interview preparation

When asking, recommend the likely next command and explain why in one sentence.

## Non-Routing Rules

Do not route to:

- `practice`
- `mock`
- salary negotiation workflows
- LinkedIn optimization
- outreach coaching
- resume rewriting

If the user asks for those, explain that this skill is focused on Markdown-first interview iteration and offer the nearest supported workflow.
