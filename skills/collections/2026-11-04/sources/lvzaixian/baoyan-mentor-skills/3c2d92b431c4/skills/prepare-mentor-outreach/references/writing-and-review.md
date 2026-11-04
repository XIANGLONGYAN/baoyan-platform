# 写作与复核

只使用当前用户主动提供或允许读取的私有事实、当前导师来源和个人语气样本。不得读取其他申请人的草稿、真实发送样本、付费课程、来源未闭合模板或过去邮件。

核心经历按“真实难点—关键行动—可观察结果”写一个当前用户选定的故事。导师连接只能使用当前 `screening.yaml` 中同一 `mentor_key` 的有来源 `claims[]` 事实；正文和 notes 记录所用 `claim_key` 与 `source_key`。导师连接可对该 claim 的 `value` 作忠实自然改写，仍须保留键闭合；机器只核对这些键，不做原文子串比对或语义评分，是否忠实由事实复核的 `ACCEPT` 决定。关联较弱时如实换题，不补造契合度；不得创建或读取 candidate 级 `research_connection`。将材料事实、选用标记、路径、SHA-256 和支持范围仅链接到 `.meta/source-notes.md`，不另建事实台账。

## 邮件

文件名固定为 `套磁信-<mentor>老师.md`。前两个非空行精确为：

```text
收件人：<同导师 source 的 official_email.value；未知时写待核实>
主题：<由当前 profile、target 和 preferences 渲染的主题>
```

只有 `official_email.status: verified` 的同导师来源可写真实收件人，并在 notes 正文记录 `official_email_source_key`；否则邮件头写“待核实”，且不满足 READY。正文依次为：身份与目标；一个核心研究故事及导师工作连接；本科事实；实际附件；一次正式招生或入组请求；一组自然收束。不要把附件称为已发送，也不要把 `READY_FOR_USER_REVIEW` 写成已联系。

## 两阶段复核

同一 reviewer 先盲读邮件，再核对事实、导师来源、附件、notes 和 blocker。事实复核必须确认收件人、`official_email_source_key`、claim 的 `source_keys` 与同一 `mentor_key` 闭合。每阶段只返回 `ACCEPT` 或 `REWRITE`，并列至多三项必要问题。连接润色仅改开头两段的连接、指代、标点、语序和拆句；不得借此增加未经支持的事实。

用户要求发送时，仍只交付 package；最终状态声明必须精确为“材料未发送，由用户自行发送。”若任一阶段仍需 `REWRITE`，或邮箱、证明范围、附件、简历差异无法核验，停止并保持 `DRAFT`。
