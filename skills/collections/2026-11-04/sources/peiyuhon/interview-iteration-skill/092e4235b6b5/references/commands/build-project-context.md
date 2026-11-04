# build-project-context

## Purpose

Clarify one selected resume project, internship, work experience, research experience, or substantial initiative into interview-ready project context.

## Non-Goals

- Do not write final interview answers.
- Do not directly create STAR stories.
- Do not ask for facts already clear from existing source material.
- Do not force every project through this command when context is already strong.

## First Response Contract

When `build-project-context` is triggered or recommended, do not directly ask the first project-detail question.

The first assistant response must include:

1. `现在进入 build-project-context`
2. `这一步是做什么`
3. `这一步不会做什么`
4. `推荐先梳理哪个项目，以及为什么`
5. `先问用户有没有资料可以提供`
6. optionally mention Guided Mode and Worksheet Mode as available paths

Use this response template, localized to the user's language:

```markdown
# 现在进入 build-project-context

我建议先梳理：
`[项目名]`

原因：
`[为什么这个项目最值得先梳理]`

## 这一步是做什么

这一步是把一个项目 / 实习经历的前因后果理清楚，形成项目上下文。

它会帮助你补清：

- 这个经历一句话是什么
- 它发生在什么背景下
- 和谁有关
- 核心问题或挑战是什么
- 你具体负责什么
- 结果有什么证据
- 哪些地方可以发展成面试故事

## 这一步不会做什么

- 不会直接写最终面试答案
- 不会直接生成 STAR 故事
- 不会让你一次性补完所有项目
- 不会重复问简历里已经清楚的信息

正式 STAR 故事会在 `extract-stories` 里生成。

## 开始前先确认资料

你手头有没有和这个项目相关的资料可以先给我？

可以是：

- 简历 bullet
- 项目文档
- 复盘笔记
- 周报 / 汇报材料
- README / 代码链接
- JD 或面试官关注点
- 任何你已经写过的项目说明

如果有，先发给我或告诉我文件位置。我会先基于资料判断缺口，再问必要的问题。

如果没有，也可以直接继续。我会用一问一答的方式补项目上下文；如果你想慢慢填，也可以让我生成 Worksheet。
```

Do not proceed to the first project-detail question until the user has had a chance to provide source materials or explicitly says to continue without materials.

## Inputs

Required:

- selected project, internship, work experience, research experience, or substantial initiative

Recommended:

- resume bullet
- project notes
- project documents
- target JD or interview focus

Optional:

- README / code links
- metrics, screenshots, logs, user feedback, demo links, meeting notes, or reports

## Read Order

1. `interview_state.md`
2. latest `00_System/Resume_Ingest_[date].md`
3. selected `Project_Library/` context file if it exists
4. active project `01_Analysis.md` if a JD is relevant

## Write Targets

- `Project_Library/[Project_Name].md`
- `interview_state.md`

## Missing Data Behavior

Use `Known`, `Partial`, `Missing`, and `Unclear` to classify project context. Ask only for Missing / Partial / Unclear details that materially improve interview readiness.

If event boundary, personal ownership, or outcome evidence is missing, do not move to story extraction yet.

## Evidence Rules

Use source material before asking follow-up questions. Do not upgrade unclear ownership, team results, or weak proof into strong personal evidence.

## Output Schema

Use the localized worksheet fields and completeness labels defined below. Generated project context must separate known source material from user-provided answers and AI review.

## State Update

Update selected project status, context file path, missing evidence, readiness for `extract-stories`, and recommended next action in `interview_state.md`.

## Ending Contract

End with:

- project context status
- remaining evidence gaps
- whether the project is ready for `extract-stories`
- recommended next command

Positioning:

`build-project-context` is an optional clarification layer. It turns one resume experience into project context by asking only for missing facts, not polished answers.

It is not mandatory for every project. Recommend it when:

- the project is complex
- the description is too technical
- personal ownership is unclear
- stakeholders or context are unclear
- outcome evidence is weak
- the active JD is likely to deep-dive on this project
- direct story extraction would be too thin

Allow the user to skip it and go directly to `extract-stories` if they already have clear project context or a usable STAR story. In that case, `extract-stories` must run a readiness check first.

Before starting, explain:

- this command does not write final interview answers
- this command does not directly create STAR stories
- it clarifies project facts, context, ownership, decisions, evidence, and potential story seeds
- default scope is one project at a time
- core questions are a completeness checklist, not a fixed questionnaire
- if something is already clear from the resume or existing notes, do not ask it again

Modes are available but not mandatory:

- `guided`: ask one question at a time
- `worksheet`: generate a Markdown worksheet for the user to fill asynchronously

If the user does not specify a project:

1. Read `interview_state.md`.
2. Read the latest `Resume_Ingest_[date].md` if available.
3. Recommend the first project from the resume ingest map.
4. Ask the user to confirm or choose another project.

If the user does not specify a mode, continue naturally after the source-materials check. Do not force a mode choice.

Do not create a blank questionnaire and do not fill candidate answers.

Before generating the worksheet:

1. classify the experience type
2. summarize what the resume already says
3. identify missing context
4. run the Core Questions completeness check
5. ask only Missing / Partial / Unclear questions
6. generate context-aware optional questions adapted to the experience type only when needed

Core Questions:

- Project Snapshot: what is the experience in one sentence, what context did it happen in, and what was the goal?
- Context / Stakeholders: who was involved or affected, including users, customers, team, manager, teacher, colleagues, or other stakeholders?
- Problem / Challenge: what core problem, challenge, constraint, or uncertainty needed to be handled?
- My Role / Actions: what did the candidate personally own, do, decide, or push?
- Outcome / Evidence: what happened, and what data, deliverable, feedback, launch status, evaluation result, or lesson proves it?

Completeness labels:

- Known: existing material is clear; do not ask
- Partial: some evidence exists, but key details are missing
- Missing: little or no evidence exists
- Unclear: evidence is vague, conflicting, or hard to interpret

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

Each question must include localized equivalents. In Chinese, use:

- `状态`
- `问题类型`
- `优先级`
- `简历中已知`
- `仍不清楚`
- `问题`
- `为什么重要`
- `填写提示`
- `我的回答`
- `AI 评审`

For each project, pre-fill:

- resume source text
- inferred experience type and confidence
- what is already known from the resume
- what is still unclear
- Core Questions completeness check
- context-aware questions only for missing, partial, or unclear items
- filling hints

Worksheet Mode user instructions:

Before generating a worksheet, explain that the user can open the Markdown file and fill answers after each localized answer field, e.g. `我的回答：` in Chinese. They do not need polished interview answers; they should write real facts, rough notes, uncertainties, and details.

Tell the user to come back with:

`review-project-context [project name]`

The worksheet file must include a `How To Use This Worksheet` section:

1. Fill in real answers after each answer field, e.g. `我的回答：`.
2. Do not write polished interview scripts; write facts first.
3. Use `不确定`, `需要回忆`, or `需要查资料` when unsure.
4. After filling, ask the AI to run `review-project-context [project name]`.
5. AI will fill the localized review field, e.g. `AI 评审：`, and decide whether the project is ready for `extract-stories`.

Do not write STAR stories here. Only create `Potential Story Seeds` after enough context exists.
