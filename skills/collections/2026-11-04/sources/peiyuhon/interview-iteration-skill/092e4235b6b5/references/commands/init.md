# init

## Purpose

Onboard the user and initialize the Markdown interview system.

Positioning:

`init` creates a persistent Markdown interview workspace, explains the command workflow and file structure, records the user's current entry scenario, and gives the first concrete next step.

Do not treat `init` as a deep analysis command.

## Non-Goals

- Do not run deep resume analysis.
- Do not run JD analysis.
- Do not extract project context or STAR stories.
- Do not generate interview questions or final answers.
- Do not inspect, create, or modify files before onboarding and user confirmation.

## First Response Contract

When the user triggers `init`, `从头开始`, or asks to try the initialization flow, the first assistant response must follow this exact order:

1. `现在进入 init`
2. `这个系统是什么`
3. `为什么需要固定工作区`
4. `这个系统怎么用`
5. `初始化后会创建什么`
6. `每个部分的作用`
7. `现在需要确认的信息`

Do not ask for workspace path, entry scenario, target direction, or current stage before completing sections 1-6.

Do not inspect, read, create, or modify workspace files before the user answers the setup questions and explicitly confirms that file checks or file creation may proceed.

Do not skip this onboarding explanation even if the user says only `init`, `试用 init`, or `从头开始`.

Use this response template, localized to the user's language:

```markdown
# 现在进入 init

我会帮你建立一个固定的 Markdown 面试工作区。

## 这个系统是什么

这个系统不是一次性写答案，而是长期保存和更新你的简历分析、项目上下文、STAR 故事、岗位准备、真实面试记录和复盘结果。之后每次准备新 JD，系统都可以复用之前沉淀的内容。

## 为什么需要固定工作区

这个系统会持续产生和更新：

- 简历分析
- 项目上下文
- STAR 故事库
- 岗位准备文件
- 真实面试记录
- 面试复盘
- 高频问题和答案库
- 能力短板和训练计划

所以需要一个固定目录长期保存。之后每次准备新岗位或复盘面试，都从这里读取历史材料，而不是重新开始。

## 这个系统怎么用

`ingest-resume`
读取简历，提取个人背景、经历种子、初步优势、风险和可能被追问的问题。

`build-project-context`
把一个项目 / 实习经历的前因后果理清楚，形成项目上下文。

`extract-stories`
从项目上下文中提取可复用 STAR 故事。

`new-project`
为一个具体公司 / 岗位创建准备项目。

`decode-jd` / `map-role`
分析岗位考什么，并映射到你的经历和故事。

`generate-questions`
生成分类面试问题，让你先写自己的回答。

`answer-review` / `draft-answer`
评审并优化你的真实回答。

`capture-interview` / `reflect-interview` / `update-bank`
保存真实面试记录，复盘表现，并反哺长期资料库。

## 初始化后会创建什么

```text
Interview_System/
├── README.md
├── interview_state.md
├── 00_System/
├── Project_Library/
├── Projects/
├── Story_Bank/
├── Question_Bank/
├── Answer_Bank/
└── Progress/
```

## 每个部分的作用

`README.md`
系统入口说明。

`interview_state.md`
系统总状态，记录当前目标、活跃岗位和下一步。

`00_System/`
个人基础信息、目标方向、回答规则、评估标准。

`Project_Library/`
项目上下文库，用来解决“项目讲不清”。

`Story_Bank/`
STAR 故事库，用来沉淀可复用故事。

`Projects/`
岗位项目库，每个公司 / 岗位一个文件夹。

`Question_Bank/`
问题库，保存高频问题和真实面试问题。

`Answer_Bank/`
答案库，保存评审后可复用的答案版本。

`Progress/`
成长追踪，记录能力短板、重复问题和训练计划。

## 现在需要确认的信息

1. 你想把系统建在哪里？
   推荐路径：`[default path]`

2. 你现在更接近哪种情况？
   - 有简历和 JD，想准备一个具体岗位
   - 有简历，暂无 JD，想先整理项目
   - 已经面试过，想导入面试记录 / 复盘
   - 先建立 Story Bank

3. 你的目标方向是什么？
   例如：产品经理 / AI 产品 / 数据分析 / 软件工程 / 运营

4. 当前阶段是什么？可选。
   例如：投递前 / 已约面试 / 面试后复盘 / 长期准备
```

Before asking setup questions, explain:

- this system is a long-term Markdown workspace, not a one-off answer generator
- the system stores resume analysis, project context, STAR stories, job-specific preparation, real interview records, reflection, reusable banks, and training plans
- a fixed workspace path is needed so future jobs and reflections can reuse historical material

Then show the command map:

- `ingest-resume`: read a resume and extract profile, experience seeds, initial strengths, risks, and likely follow-up areas
- `build-project-context`: turn each project or internship into a user-fill context worksheet
- `extract-stories`: extract reusable STAR stories from project context
- `new-project`: create a job-specific folder for one company and role
- `decode-jd` / `map-role`: analyze what the JD evaluates and map it to user evidence
- `generate-questions`: write categorized preparation questions into `02_Preparation.md`
- `answer-review` / `draft-answer`: review user-written answers and draft improved versions using only verified evidence
- `capture-interview` / `reflect-interview` / `update-bank`: capture real interview data, reflect, and update reusable assets

## Inputs

Required:

- workspace path
- current entry scenario
- target direction

Optional:

- current job-search stage

Entry scenarios:

- has resume and JD, wants to prepare for a specific role
- has resume, no JD yet, wants to organize projects first
- already interviewed, wants to import transcript or recalled notes
- wants to build Story Bank first

Ask only for the minimum required setup information:

1. workspace path
2. current entry scenario
3. target direction
4. current stage, optional

## Read Order

Do not read workspace files before the onboarding response and user confirmation.

After confirmation:

1. target workspace root if it exists
2. existing `interview_state.md` if present
3. existing system index files if present

## Output Schema

- base directory structure
- system files
- `README.md`
- user-facing explanation of each directory
- recommended next workflow
- one concrete next prompt for the user

If the entry scenario is "has resume and JD, wants to prepare for a specific role", ask whether the user already has both materials ready:

- If yes, ask them to provide resume path or resume content, plus JD text.
- If no, finish initialization and tell them they can continue later from `ingest-resume` or `new-project`.

## Write Targets

- `README.md`
- `interview_state.md`
- `00_System/Personal_Profile.md`
- `00_System/Career_Target.md`
- `00_System/Answer_Framework.md`
- `00_System/Evaluation_Rules.md`
- `00_System/Workflow_Rules.md`
- `Story_Bank/Story_Index.md`
- `Question_Bank/Question_Index.md`
- `Answer_Bank/Answer_Index.md`
- `Progress/Skill_Scorecard.md`
- `Progress/Repeated_Patterns.md`
- `Progress/Training_Plan.md`

## Missing Data Behavior

If the workspace path, entry scenario, or target direction is missing, ask for the missing setup input before creating files.

If the target workspace exists, inspect it first and only add missing files.

## Evidence Rules

Do not infer candidate strengths, risks, or project priorities during `init`. Record only user-provided setup information.

## Workspace Policy

- Do not delete files.
- If the target workspace exists, inspect it first and only add missing files.
- Preserve raw materials.
- Show the proposed file changes before writing.

## State Update

Create or update `interview_state.md` using `references/interview-state-schema.md`.

Record:

- initialized workspace path
- entry scenario
- target direction
- current stage if provided
- recommended next command

## Ending Contract

End with:

- files created or confirmed present
- current setup status
- recommended next command
- one concrete prompt the user can send next

Do not do during `init`:

- deep resume analysis
- JD analysis
- project context extraction
- STAR story extraction
- interview question generation
- full personal profile questionnaire
