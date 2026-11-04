# 端到端示例：整条链怎么复跑

示例说明和每一步的结论见上一级的 `端到端示例.md`。这里只讲怎么在一台新机器上把整条链从头跑一遍。

## 1. 目录怎么放

把本包和 5 个子技能放在**同一个技能目录**下（目录名就是技能 slug）：

```
<技能目录>/
├── new-hire-30day-pack/     ← 本包
├── rule-evidence-checker/
├── cited-faq-builder/
├── sop-drill-trainer/
├── task-followup-ledger/
└── rule-score-calculator/
```

缺子技能时，在 SkillHub 搜索 `@luluyouweiai` 安装。只需要 Python 3（3.9 及以上），全部只用标准库，不用装包、不联网。

## 2. 一条命令跑完

```
cd "<技能目录>/new-hire-30day-pack/examples/端到端"
python3 run_chain.py --out "<一个还不存在的新目录>"
```

Windows 用 `python`。脚本按第 3 节的顺序调用各子技能自己的脚本，每一步核对一两个关键结论，最后一行是“全部步骤符合期望”且退出码 0 才算通过。它只调用子技能、拷贝宿主写好的中间文件，不替子技能算任何东西。

## 3. 逐步命令和期望

命令都在 `<技能目录>/new-hire-30day-pack/examples/端到端` 下运行，`$K` 指 `<技能目录>`，`$O` 指新输出目录。“宿主写好的文件”是 AI 在真实使用中要自己写的中间文件，示例里已经写好放在 `实跑/` 下。

| 步 | 阶段 / 子技能 | 命令 | 期望 |
|---|---|---|---|
| 1a | P0 到岗前材料 / rule-evidence-checker | `python3 $K/rule-evidence-checker/scripts/rules_to_items.py $O/01-材料工作目录 材料/入职规则/入职材料清单.md` | 条款 8 条：要求 5 |
| 1b | 同上 | `python3 $K/rule-evidence-checker/scripts/evidence_index.py build $O/01-材料工作目录 材料/新人甲-入职材料` | 材料 4 个，共 16 段 |
| 1c | 宿主写好的文件 | 把 `实跑/01-材料工作目录/` 下的 `检查项清单.csv`、`比对.json`、`判定.json` 拷进 `$O/01-材料工作目录/` | — |
| 1d | 同上 | `python3 $K/rule-evidence-checker/scripts/cross_check.py $O/01-材料工作目录`，再 `python3 $K/rule-evidence-checker/scripts/matrix_export.py export $O/01-材料工作目录 $O/01-材料核对结果` | 比对 2 项（不成立 1：体检日期差 24 天）；检查项 5：不符合 1、缺证据 1、符合 3 |
| 2a | P1 首日制度问答 / cited-faq-builder | `python3 $K/cited-faq-builder/scripts/faqkit.py chunk 材料/首日制度 -o $O/02-首日问答 --meta 实跑/02-文件信息.csv`，再 `faqkit.py check $O/02-首日问答/知识条.csv -o $O/02-首日问答` | 12 条知识条；2024 考勤补充通知按用户标注为废止，涉及 2 条 |
| 2b | 同上（第 1 轮草稿） | `python3 $K/cited-faq-builder/scripts/faqkit.py cite 实跑/02-FAQ草稿-第1轮.md --kb $O/02-首日问答/知识条-已标注.csv -o $O/02-首日问答/引用核查-第1轮` | **退出码 1**，错误 2：答案里写了旧通知的数字，引文里没有 |
| 2c | 同上（改好的草稿） | `faqkit.py cite 实跑/02-FAQ草稿.md --kb $O/02-首日问答/知识条-已标注.csv -o $O/02-首日问答/引用核查`，再 `faqkit.py export 实跑/02-FAQ草稿.md --kb $O/02-首日问答/知识条-已标注.csv -o $O/02-首日问答/FAQ.md --docx $O/02-首日问答/FAQ.docx --title "示例智能装备 新员工首日问答"` | 错误 0；导出 7 问：已答 5、仅引原文 1、资料里没有 1 |
| 3 | P4 岗位测评 / sop-drill-trainer | `python3 $K/sop-drill-trainer/scripts/trainer.py extract --source 材料/岗位SOP/售后上门服务SOP.md --out $O/03-考练-原文整理`；`trainer.py check --source 材料/岗位SOP/售后上门服务SOP.md --points 实跑/03-知识点.json --quiz 实跑/03-题库.json --out $O/03-题库检查.json`；`trainer.py build …（同上 source/points/quiz）--out $O/03-考练包`；`trainer.py grade …（同上）--answers 材料/测评作答-第14天.csv --students 材料/测评名单.json --out $O/03-成绩包` | 检查 `ok: true`、覆盖 100%；成绩：新人甲 85/100，新人乙 0/100（考练脚本把没交卷记 0，第 6 步会拦） |
| 4 | P2 带教督办 / task-followup-ledger | `python3 $K/task-followup-ledger/scripts/ledger.py run --updates 实跑/04-本期更新.json --as-of 2026-10-21 --days natural --title "示例智能装备 9 月入职带教督办" --output $O/04-带教督办台账` | 5 项，销号 3；T-004 “自报完成·缺证据”、逾期 12 天 |
| 5 | P5 复盘评分 / rule-score-calculator | `python3 $K/rule-score-calculator/scripts/calc.py --rules 实跑/05-复盘评分规则.json --data 材料/三十天复盘实绩.csv --output $O/05-复盘评分` | 新人甲 84.2；新人乙 BLOCKED（缺测评得分率） |
| 6 | 带教门禁 / 本包 onboard_gate.py | `python3 $K/new-hire-30day-pack/scripts/onboard_gate.py --matrix 材料/带教矩阵-2026-10-21.csv --roster 材料/新人名单.csv --as-of 2026-10-21 --ledger $O/04-带教督办台账/督办台账.csv --answers 材料/测评作答-第14天.csv --scores $O/03-成绩包/成绩.csv --detail $O/03-成绩包/逐题得分.csv --drill-check $O/03-考练包/检查报告.json --pass-pct 80 --output $O/06-带教门禁` | 两人都是“带教进行中”；新人甲测评 85 分、P2 缺跟岗记录；新人乙测评“未考”、P2 串档、P3 非本人导师代评、P5 跳关 |

每一步的输出目录都必须是新的，子技能会拒绝覆盖已有目录。第 6 步用的是第 3、4 步刚复跑出来的成绩和台账。

## 4. 自测

```
python3 $K/new-hire-30day-pack/scripts/onboard_gate.py --selftest
```

最后一行 `SELFTEST OK`。各子技能的自测见它们自己的 SKILL.md。
