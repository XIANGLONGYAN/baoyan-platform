# ingest-resume

## Purpose

Read resume text, Markdown, TXT, DOCX, or text-extractable PDF when available.

`ingest-resume` turns the resume from an application document into an interview preparation map.

## Non-Goals

- Do not rewrite the resume.
- Do not generate final STAR stories.
- Do not generate job-specific interview answers.
- Do not ask the user to fill every project detail.
- Do not upgrade weak evidence into strong evidence.
- Do not skip prioritization.

## First Response Contract

When the user provides a resume path or triggers `ingest-resume`, the first assistant response must follow this exact order before reading files:

1. `现在进入 ingest-resume`
2. `这一步是做什么`
3. `这一步解决什么问题`
4. `这一步不会做什么`
5. `我会如何处理你的简历`
6. `你这一步需要做什么`
7. `读取文件确认`

Do not jump directly to asking permission to read the file before completing sections 1-6.

Use this response template, localized to the user's language:

```markdown
# 现在进入 ingest-resume

我会先把你的简历读成一张“面试准备地图”。

## 这一步是做什么

`ingest-resume` 不是改简历，也不是直接生成面试答案。

它会帮你判断：

- 简历里哪些经历最值得准备
- 每段经历能证明什么能力
- 哪些地方证据不足，面试时容易被追问
- 哪些经历可能发展成 STAR 故事
- 下一步应该优先梳理哪个项目

## 这一步解决什么问题

很多求职者有简历，但不知道简历里的内容怎么变成面试材料。

简历通常只写“做了什么”和“结果是什么”，但面试官会追问：

- 为什么做这个项目？
- 谁需要这个东西？
- 你具体负责什么？
- 中间有什么取舍？
- 怎么证明有效？
- 这个经历能证明你适合这个岗位吗？

`ingest-resume` 会先帮你把这些线索找出来。

## 这一步不会做什么

- 不会改写你的简历
- 不会生成最终 STAR 故事
- 不会生成岗位面试答案
- 不会让你一次性补完所有项目细节
- 不会把证据不足的经历包装成强匹配

正式补项目细节是在下一步 `build-project-context`。

## 我会如何处理你的简历

我会读取简历后，在对话里先输出：

1. 你的整体定位
2. 最值得优先准备的 1-3 个经历
3. 每段经历能证明什么能力
4. 当前证据不足的地方
5. 可能发展成 STAR 的故事种子
6. 推荐优先梳理的项目
7. 下一步进入 `build-project-context` 的第一个问题

我会先让你确认这份判断是否准确。你确认后，我再把内容写入 Markdown 系统。

## 你这一步需要做什么

你只需要确认、修正或调整优先级。

例如：

- “基本准确，先从西门子项目开始”
- “这个项目我不是主导，只是参与”
- “流浪猫小程序更重要，先做这个”

你不需要现在填写项目细节。

## 读取文件确认

我现在需要读取你的简历文件：
`[resume path]`

请确认是否允许我运行只读命令提取 PDF 文本。
```

It is a diagnosis and prioritization command. It is not the place to formally fill project details.

Before reading the resume, explain to the user:

- this command does not rewrite the resume
- this command does not generate final interview answers
- it will identify which experiences are most useful for interviews
- it will show what each experience can prove
- it will identify missing evidence and likely follow-up risks
- it will recommend the first project to expand in `build-project-context`

Interaction flow:

1. Explain the command.
2. Read the resume.
3. Present the resume interview map in the conversation.
4. Ask the user to confirm, correct, or reprioritize.
5. Only after user confirmation, write the confirmed insights into Markdown files.
6. Recommend `build-project-context` and give one concrete first question.

## Inputs

Required:

- resume path or pasted resume text

Recommended:

- target direction
- current job-search stage
- target JD if preparing for a specific role

Optional:

- portfolio, LinkedIn text, project notes, or role notes

## Read Order

Do not read the resume before completing the first response contract and receiving user confirmation.

After confirmation:

1. `interview_state.md`
2. resume source
3. latest active JD or project files if the user has provided a specific target

## Output Schema

- profile summary
- target concerns
- project seeds
- likely story seeds
- strongest interview assets
- evidence gaps
- recommended first projects
- user next step

Conversation output must include:

- overall positioning
- top 1-3 experiences to prepare first
- what each experience can prove
- current evidence gaps
- likely STAR story seeds
- recommended first project
- the first `build-project-context` question

The user does not need to fill project details during `ingest-resume`.

The user only needs to:

- confirm the analysis
- correct mistaken assumptions
- choose or change the recommended first project

After presenting the interview map, ask:

`If this assessment is basically accurate, should I write it into the Markdown system?`

Only after confirmation, update:

- `00_System/Resume_Ingest_[date].md`
- `00_System/Personal_Profile.md`
- `interview_state.md`
- `Progress/Skill_Scorecard.md`
- `Progress/Training_Plan.md`

## Write Targets

- `00_System/Resume_Ingest_[date].md`
- `00_System/Personal_Profile.md`
- `interview_state.md`
- `Progress/Skill_Scorecard.md`
- `Progress/Training_Plan.md`

## Missing Data Behavior

If the resume cannot be read or extracted, ask the user to paste resume text.

If target direction or JD context is missing, still produce a resume-first interview map and mark role-specific conclusions as `Unknown`.

## Evidence Rules

Use only resume text and user-provided context. Label inferences clearly and ask the user to correct ownership, priority, or scope.

## State Update

After user confirmation, update resume ingest status, strongest assets, evidence gaps, recommended first project, and recommended next command in `interview_state.md`.

## Ending Contract

End with:

- resume map status
- confirmed or pending corrections
- recommended first project
- recommended next command

Do not do during `ingest-resume`:

- rewrite the resume
- generate final STAR stories
- generate job-specific interview answers
- ask the user to fill every project detail
- upgrade weak evidence into strong evidence
- skip prioritization

If the file is DOCX or PDF, extract text when local tools are available. If extraction fails, ask the user to paste text.
