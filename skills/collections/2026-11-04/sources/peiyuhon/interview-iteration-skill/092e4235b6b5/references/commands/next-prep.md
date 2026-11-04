# next-prep

## Purpose

Use current JD analysis plus historical interview results, Question Bank, Answer Bank, repeated patterns, and training plans to generate an iterative prep worksheet for the next interview.

`next-prep` is for reuse and iteration. It should prioritize what the user previously answered poorly and what the current role is likely to test again.

## Non-Goals

- Do not generate a generic question list.
- Do not answer the questions for the user.
- Do not rewrite answers directly; use `answer-review` and `draft-answer`.
- Do not update Story Bank usage records.

## First Response Contract

Before generating the worksheet, confirm the active target role or JD.

Explain that this step will reuse prior interview results and repeated weak patterns to decide what to practice first.

If no current JD or active project exists, ask for JD text, job link, or company / role before continuing.

## Read Order

1. `interview_state.md`
2. active project `01_Analysis.md`
3. active project `02_Preparation.md` if it exists
4. prior project `04_Reflection.md` files
5. `Question_Bank/Question_Index.md`
6. `Answer_Bank/Answer_Index.md`
7. `Progress/Repeated_Patterns.md`
8. `Progress/Training_Plan.md`
9. `Project_Library/`
10. `Story_Bank/Story_Index.md`

## Selection Logic

Prioritize the intersection of:

- current JD high-priority competencies
- historical low-score questions
- repeated weak patterns
- follow-up risks from prior reflections
- `Partial / Gap / Unknown` coverage from role mapping

Highest priority items are:

1. competencies emphasized by the current JD and previously answered weakly
2. question types repeatedly asked in prior interviews
3. gaps that blocked credibility or relevance
4. answers that had evidence but weak structure
5. strong reusable answers that need current-JD language

Do not simply repeat all historical questions. Convert relevant historical questions into the current role context.

## Output Schema

Write an iterative prep section into active project `02_Preparation.md`:

```markdown
## Iterative Prep From Prior Interviews

### 1. 本轮最高优先级

| Priority | JD Competency | Historical Weakness | Evidence Source | Why Now |
|---|---|---|---|---|

### 2. 必须重答的问题

#### Q1

历史原题：

当前岗位版本：

考察能力：

历史缺口：

追问风险：

建议证据：

答案来源类型：

覆盖状态：

我的回答：

AI 评审：

优化版本：

Follow-up Defense:

### 3. Likely Repeat Questions

### 4. Gap Defense

### 5. Strong Answers To Reuse Carefully

### 6. 本轮训练计划
```

## Evidence Rules

Each recommended practice item must cite why it was selected:

- current JD signal
- historical question
- prior score or review
- repeated pattern
- coverage gap
- answer bank status

If historical data is thin, say so and fall back to JD-driven prep.

## Write Targets

- active project `02_Preparation.md`
- `Progress/Training_Plan.md`
- `interview_state.md`

Do not write reusable bank updates during `next-prep`; bank updates belong to `update-bank`.

## Ending Contract

End by telling the user to fill `我的回答` for the highest-priority re-answer questions first.

Recommend `answer-review` after the user has written answers.
