---
name: track-mentor-outreach
description: 维护中国推免导师联系计划、实际发送、回复、考核和学院内等待队列。用户要求新增套磁计划、记录已发送或回复、计算等待节点、更新导师套磁状态表时使用；不负责筛选、写邮件或执行发送。
---

# Track Mentor Outreach

只读 `workspace.yaml`、筛选和材料事实，只写 `targets/导师套磁状态表.md`。先读 [状态表契约](references/status-table-contract.md)。

1. 确认工作区 `no_send: true`，读取正整数 `outreach.default_wait_hours`；不得把它当成发送授权。
2. 以不可变的 `target_id + mentor_key` 定位行，不按姓名、邮箱或目录猜测关联。
3. 筛选或材料完成只可建立或更新未发送行。进入已发送、回复或考核前，必须取得用户明确确认，或用户指定的可读取外部记录。
4. 按用户给出的发送时间写等待节点；时刻未知时写 `MM-DD 具体时刻待补`，不从文件元数据猜测。学院之间独立并行；同学院按未发送表顺序串行。未回复满等待时长、官方回复、拒绝或无名额解锁下一位。积极回复或考核机会只暂停当前学院。检查器不计算等待时长或推断队列解锁。
5. 原子改写同一 Markdown 文件后运行：`python3 <skill-dir>/scripts/validate_status_table.py targets/导师套磁状态表.md`。只有 `STATUS_TABLE=PASS` 才交付结构结果。

不得创建通信 YAML、JSON、数据库、manifest 或 receipt；不得修改 `screening.yaml`、导师材料或 `targets/index.md`。不得登录邮箱、发送、回复、上传、提交或签署。结构通过不证明通信事实真实，所有外部动作均由用户在系统外自行完成。
