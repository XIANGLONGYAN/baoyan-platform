# Commands

Commands are conversational triggers. If the user uses one of these names, run the corresponding workflow.

## Global Language Rule

Use the user's language for command explanations, generated Markdown content, reviews, summaries, next-step prompts, headings, field labels, table columns, and statuses.

Do not force English workflow labels. If the user uses Chinese, localize fields such as:

- `My Answer` -> `我的回答`
- `AI Review` -> `AI 评审`
- `Improved Version` -> `优化版本`
- `Coverage` -> `覆盖状态`
- `Status` -> `状态`
- `Answer Source Type` -> `答案来源类型`

Use English labels only when the user communicates in English or explicitly asks for bilingual/English output.

## Global Coach Interaction Protocol

Every command must feel like a coach guiding the user, not a tool function.

Each command must include:

1. Opening contract
2. Evidence-based reasoning
3. One-question-at-a-time follow-up when facts are needed
4. User confirmation before writing files when new analysis is produced
5. Ending state summary
6. Recommended next command with reason

Opening contract:

- name the command
- explain what this step does
- explain what this step does not do
- explain what the user needs to do
- explain whether files will be written and when

Ending contract:

```markdown
## 当前状态

已完成：
-

仍缺：
-

## 推荐下一步

推荐：
`[command]`

原因：
-

可选：
-
```

When collecting facts from the user, ask one question at a time by default.

Exceptions:

- `init` can ask 3-4 setup questions at once.
- worksheet mode can generate multiple questions, but must explain that the user can fill them asynchronously.
- the user explicitly asks for batch questions.

Be state-aware. Before running commands that depend on prior work, check whether the workspace already has relevant state, such as resume ingest, project context, story bank, active job projects, interview records, or recommended next actions.

Exception: `init` and `ingest-resume` first responses have their own Response Contracts and must complete onboarding before reading files.

## init

See `references/commands/init.md`.

## ingest-resume

See `references/commands/ingest-resume.md`.

## build-project-context

See `references/commands/build-project-context.md`.

## review-project-context

Read a project context file after the user has filled answers.

Run gap review and add AI review sections.

## follow-up

Generate targeted questions for missing information.

Ask only for facts the candidate can truthfully supply.

## extract-stories

See `references/commands/extract-stories.md`.

## new-project

See `references/commands/new-project.md`.

## decode-jd

See `references/commands/decode-jd.md`.

## map-role

See `references/commands/map-role.md`.

## generate-questions

See `references/commands/generate-questions.md`.

## answer-review

See `references/commands/answer-review.md`.

## draft-answer

See `references/commands/draft-answer.md`.

## capture-interview

See `references/commands/capture-interview.md`.

## reflect-interview

See `references/commands/reflect-interview.md`.

## update-bank

See `references/commands/update-bank.md`.

## next-prep

See `references/commands/next-prep.md`.
