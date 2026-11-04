---
name: prepare-mentor-outreach
description: Prepare or review one complete, unsent first-contact mentor package from a user's private facts, BYO resume, selected attachments, and sourced mentor information. Use when Codex is asked to draft a mentor first-contact email, tailor only a declared LaTeX interests line, pass through a ready resume PDF, assemble truthful attachments, audit an unsent package, or decide DRAFT versus READY_FOR_USER_REVIEW without sending, uploading, submitting, signing, or changing communication state.
---

# 准备导师首封材料

只制作一位导师的一套未发送材料。先读取[材料合同](references/package-contract.md)与[写作及复核](references/writing-and-review.md)；它们定义输入、文件、状态和写作细则。

## 永久边界

- `workspace.yaml` 的 `no_send: true` 不可配置。不得登录邮箱或申请系统，不得发送、回复、跟进、上传、提交或签署。
- 只允许写入 `targets/<target_id>/mentor-outreach/<mentor>/`。不得修改 `screening.yaml`、`targets/index.md`、`targets/导师套磁状态表.md`。
- 材料真源是实际文件与 `.meta/source-notes.md`；`READY_FOR_USER_REVIEW` 永远不等于发送。
- 不创建通信 YAML/JSON、材料 manifest、receipt、数据库或自动化脚本。用户要求发送时，只交付 package 并明确仍未发送。
- 当前执行者顺序完成制作与复核；不得为含私有事实的材料启动子代理或额外任务。

需要建立或更新联系计划时，显式加载并执行 `$track-mentor-outreach`；本 Skill 不直接编辑 `targets/导师套磁状态表.md`。只传递 `target_id`、`mentor_key`、材料状态或已核验外部证据，不把筛选排序或材料完成解释为发送。

## 工作流

1. 预检 workspace、目标、候选的稳定 `mentor_key`、导师来源、私有事实、简历和附件选择。附件只从 `materials.yaml` 已登记条目中推荐预选；显式选择优先，最终选择仍由用户决定。缺失、不可读、路径不安全或纳入权限不清时保持 `DRAFT`，不得扫描未声明目录或补造文件。
2. 在上下文中整理任务卡、事实卡和连接卡；它们只用于本次制作，不落盘为新的运行时状态。
3. 由一个制作角色写邮件、准备允许的简历和附件，并在 `.meta/source-notes.md` 记录每项来源、SHA-256、复核和 blocker。
4. 只对开头两段做一次局部连接润色。随后让同一 reviewer 先盲读邮件，再核对事实与附件。
5. 复核均为 `ACCEPT` 且满足合同的 READY 门槛时才写 `READY_FOR_USER_REVIEW`；否则保留 `DRAFT`。最多完整重写一次；复审仍为 `REWRITE` 时停止并保持 `DRAFT`。

不要从目录存在、材料完成或筛选结果推断任何实际联系、发送或回复。
