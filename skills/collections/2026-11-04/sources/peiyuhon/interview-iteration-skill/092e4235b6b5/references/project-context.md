# Project Context

## Purpose

Project context files come before storybank extraction.

The goal is to make the candidate reconstruct the real project context before AI creates polished stories or answers.

`build-project-context` is an optional clarification layer. It should be used when the project is not yet clear enough to safely extract stories.

Core Questions are a completeness checklist, not a fixed questionnaire.

If the resume or existing notes already answer a dimension clearly, mark it as `Known` and do not ask the user again.

Only ask dimensions marked `Partial`, `Missing`, or `Unclear`.

## Resume-to-Project Extraction

When reading a resume, identify:

- internships
- product projects
- engineering projects
- research projects
- testing work
- independent builds
- AI workflows

For each selected item, create one context file under `Project_Library/`.

Default to one project at a time.

Use `Project_Library/` as a broad experience library, not only a project folder. It can include:

- product projects
- internships
- work experiences
- research experiences
- testing experiences
- independent builds
- AI workflows

Name files by experience, for example:

- `Siemens_PID_Automation.md`
- `Stray_Cat_MiniProgram.md`
- `Battery_Defect_Testing_Internship.md`
- `AI_Interview_Iteration_System.md`

Do not create a blank questionnaire. Create a context-aware worksheet.

Worksheet Mode must explain to the user:

- open the Markdown file
- write rough facts after each localized answer field, e.g. `我的回答：` in Chinese
- use `不确定`, `需要回忆`, or `需要查资料` when unsure
- return with `review-project-context [project name]`
- AI will fill the localized review field, e.g. `AI 评审：`, and decide whether the project is ready for `extract-stories`

Guided Mode should ask one question at a time.

For each major question, include:

1. status
2. question type
3. priority
4. what is already known from the resume
5. what is still unclear
6. why this matters
7. the actual question
8. a filling hint
9. a blank localized user answer field
10. a localized AI review field to be filled only after the user answers

This makes the worksheet feel like: "I understand what your resume says, but I need these missing details to make the story interview-ready."

## Adaptive Question Design

Do not use the same fixed question set for every experience.

First classify the experience type, then generate questions that fit that type.

Use these Core Questions as the minimum completeness checklist:

| Dimension | Core Question |
|---|---|
| Project Snapshot | What is this experience in one sentence, what context did it happen in, and what was the goal? |
| Context / Stakeholders | Who was involved or affected, including users, customers, team, manager, teacher, colleagues, or other stakeholders? |
| Problem / Challenge | What core problem, challenge, constraint, or uncertainty needed to be handled? |
| My Role / Actions | What did the candidate personally own, do, decide, or push? |
| Outcome / Evidence | What happened, and what data, deliverable, feedback, launch status, evaluation result, or lesson proves it? |

For each dimension, classify status:

- `Known`: existing material is clear; do not ask
- `Partial`: some evidence exists, but key details are missing
- `Missing`: little or no evidence exists
- `Unclear`: evidence is vague, conflicting, or hard to interpret

Question count rules:

- Guided mode asks one question per turn.
- Core Questions are capped at 5.
- If a Core Question is Known, do not ask it.
- If there are more than 5 gaps, ask only the 5 highest-impact gaps.
- Optional Deepening Questions are capped at 3.
- Worksheet mode must not exceed 8 total user-answer questions.

Gap priority:

1. personal ownership is unclear
2. stakeholders / user / scenario are unclear
3. outcome evidence is unclear
4. key tradeoff is unclear
5. background / goal is unclear

Use additional universal dimensions as optional deepening prompts, not required prompts:

- solution / approach
- tradeoffs
- blockers
- reflection
- domain-specific evaluation

Experience types may include:

| Type | Question focus |
|---|---|
| Product / app project | users, scenarios, MVP, user journey, feature priority, launch validation |
| AI workflow / agent project | AI role, human-AI boundary, evaluation, failure handling, repeatability |
| Engineering project | architecture, constraints, implementation decisions, reliability, testing |
| Testing / QA experience | test object, failure scenarios, reproduction, severity, fix verification |
| Project management experience | stakeholders, milestones, action tracking, risks, dependencies, delivery |
| Research / data project | research question, data source, method, assumptions, findings, limitations |
| Operations / process project | original process, bottleneck, redesign, adoption, measurable improvement |
| Content / creator project | audience, insight, content format, distribution, feedback, iteration |

If the type is unclear, infer the closest type from resume evidence and label confidence as High / Medium / Low.

## Project Context Template

```markdown
# Project: [Name]

## How To Use This Worksheet

1. 在每个 `我的回答：` 后填写你的真实回答。
2. 不需要写成正式面试答案，先写事实。
3. 不确定的地方可以写 `不确定` / `需要回忆` / `需要查资料`。
4. 填完后对 AI 说：`review-project-context [项目名]`。
5. AI 会补充 `AI 评审：`，判断是否可以进入 `extract-stories`。

## 0. Resume Source

Original resume text:

>

## 1. What I Already Know From Resume

-

## 2. What I Still Need To Understand

-

## 3. Completeness Check

| 维度 | 状态 | 已知信息 | 缺失 / 不清楚 | 是否需要用户回答 |
|---|---|---|---|---|

## 4. Core Questions

Experience type:
[Product / app project, AI workflow / agent project, engineering project, testing / QA experience, project management experience, research / data project, operations / process project, content / creator project, or mixed]

Type confidence:
[High / Medium / Low]

Generate up to 5 Core Questions based on the completeness check. Do not ask Known dimensions.

Each question must use this format:

```markdown
### [Question Topic]

状态：
[已知 / 部分已知 / 缺失 / 不清楚]

问题类型：
[必填 / 选填]

优先级：
[高 / 中 / 低]

简历中已知：

-

仍不清楚：

-

为什么重要：

问题：

填写提示：

我的回答：

AI 评审：
```

## 5. Optional Deepening Questions

Generate at most 3 optional questions based on experience type, target role, and important gaps.

Example question sets are below. Adapt them instead of copying mechanically.

### Example: Product / App Project

- Why did this product need to exist?
- Who are the target users and what did they do before this product?
- How did you decide the MVP scope?
- What was the core user journey?
- Which feature was hardest to prioritize?
- How did you validate that the product worked?

### Example: AI Workflow / Agent Project

- Which workflow step did AI improve?
- Why was this step suitable for AI?
- What did AI do and what did the human decide?
- How did you verify AI output?
- What failure modes appeared?
- How did you make the workflow repeatable?

### Example: Testing / QA Experience

- What system or feature were you testing?
- What failure would matter most to users or delivery?
- How did you reproduce the issue?
- How did you judge severity?
- How did you communicate the issue to developers?
- How did you verify closure?

### Example: Project Management Experience

- What was the project goal and delivery standard?
- Who were the stakeholders?
- How were requirements aligned?
- How were tasks, owners, deadlines, and dependencies tracked?
- What risk or blocker appeared?
- How was the final delivery verified?

## 6. Context Summary

[Filled by AI after the user answers.]

## 7. AI Gap Review

[Filled by AI after the user answers.]

## 8. Potential Story Seeds

[Filled after enough context exists. Do not write final STAR stories here.]

## 9. Next Step

Recommended next command:
`review-project-context` or `extract-stories`
```

## Rules

- Leave the localized user answer field blank for the user.
- Do not fill missing facts with invented details.
- Use the localized AI review field only after the user has answered.
- Use targeted follow-up questions to complete missing context.
- Do not ask questions whose answers are already Known from resume or existing notes.
- Do not exceed 5 Core Questions plus 3 Optional Deepening Questions.
- Do not write final STAR stories during `build-project-context`; only record Potential Story Seeds.
- Every worksheet question must show what the resume already says and what is still missing.
- Questions must be adapted to the experience type and resume evidence.
- If a universal dimension does not apply, skip it or mark it as not applicable.
- If a critical dimension is missing, ask a targeted question instead of using a generic template.
