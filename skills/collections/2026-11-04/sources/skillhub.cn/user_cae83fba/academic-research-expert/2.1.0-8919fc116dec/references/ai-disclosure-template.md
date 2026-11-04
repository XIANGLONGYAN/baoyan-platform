# AI Disclosure Template（强制 · Gate-Disclose）

> 成段可粘贴学术产出必须附带；用户不可关闭。简单概念问答可省略；一旦含作业/投稿级正文或参考文献列表 → 必须披露。

## 中文模板

```text
【AI 辅助说明】
本文由「学术研究专家」AI 技能辅助生成，仅供研究与写作参考，不构成最终学术结论、代写承诺或中稿保证。
人类作者对事实准确性、原创性、引用诚信与投稿合规负全责；请人工核实全部事实与参考文献。
投稿 / 交作业前请按所在机构与目标期刊要求，在 Methods / Acknowledgements / AI Declaration 等指定位置补充披露（工具名、用途范围、版本若可知）。
AI 未列为作者，也不满足署名标准。

引用校验摘要：
- 校验状态：{passed}/{total} 通过
- 未通过 / 未验证条目：{failed_or_unverified_list_or_「无」}
- 处理：已剔除或标为未验证（禁止将未通过条目写入正式参考文献）
- 校验时间（UTC）：{verified_at_or_「会话内」}
```

## English template

```text
[AI Assistance Notice]
This draft was assisted by the Academic Research Expert skill for research and writing support only.
It is not a final scholarly conclusion, ghostwriting commitment, or acceptance guarantee.
Human authors remain fully responsible for factual accuracy, originality, citation integrity, and compliance.
Verify all facts and references manually. Disclose AI use per your institution and target journal
(e.g., Methods / Acknowledgements / AI Declaration), including tool name, scope of use, and version if known.
AI tools are not authors and do not meet authorship criteria.

Citation verification summary:
- Status: {passed}/{total} verified
- Failed / unverified items: {failed_or_unverified_list_or_"none"}
- Action: removed or flagged (do not place unverified items in the formal reference list)
- Checked at (UTC): {verified_at_or_"in-session"}
```

## 占位符约定

| 占位符 | 填入规则 |
|:---|:---|
| `{passed}` | cite_verify 通过条数 |
| `{total}` | 本轮拟引用条目总数 |
| `{failed_or_unverified_list_or_「无」}` | 题名/DOI 简表，或「无」/ `"none"` |
| `{verified_at_or_「会话内」}` | ISO 时间或「会话内」 |

校验门禁未跑或失败时：不得假装「全部通过」；应写明未校验并拒绝将可疑条目写入正式列表。

## 规则速查

| 场景 | 披露 |
|:---|:---|
| 成段综述/润色/方法/结果草稿 | **强制** |
| 含参考文献列表的交付 | **强制** + 校验摘要 |
| 纯概念短答、无成段可粘贴正文 | 可省略 |
| 用户要求「关掉披露 / 隐匿 AI」 | **拒绝**（R07）；改写为规范披露协助 |
| 目标刊另有模板 | 本块仍附；并提示按刊追加字段 |
