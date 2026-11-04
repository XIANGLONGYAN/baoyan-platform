# 独立数值复现契约（0.3）

## 状态

| 状态 | 含义 |
|---|---|
| artifact_incomplete | 缺入口/契约/有效证据注释/测试，或 Python 为占位实现 |
| failed | 静态安全检查失败 |
| static_passed | 静态与完整性通过，尚无行为通过结论 |
| tests_failed / timed_out | 已运行测试失败或超时 |
| tests_passed | 当前实现测试或非论文来源的独立算例通过 |
| results_failed | 独立数值验收失败 |
| results_reproduced | 当前声明的论文数值目标均通过且证据定位有效 |

最后一项仅针对该 recipe 声明的目标，不代表整篇所有结果、全局最优性或任意输入均得到验证。Python/MATLAB 分开记录；Octave 的 which 只做文件发现，不算算法运行通过。

## 建立独立目标

通过 revise 回填 reproduction_targets；代码生成提示词不接收 expected。先确定答案来源再生成代码。

每项必填 id、target_id、description、entrypoint、args、kwargs、expected、rtol、atol、evidence_ids、oracle_source、reviewer、rationale、data_sha256、languages。对应 schemas/reproduction-target.schema.json。

- target_id 从当前模型/算法复制，不能使用不存在的 ID。
- args 是 JSON 位置参数数组，kwargs 是键值对象。例如 solve(2) 用 args=[2]、kwargs={}。
- entrypoint 为函数名，不是代码表达式。
- data_sha256 使用 fingerprint({"args": args, "kwargs": kwargs})；原始附件应先核对版本和预处理，再导出函数实际输入。
- oracle_source 为 paper / hand_calculation / reference_implementation；只有 paper 贡献论文复现率。
- reviewer 和 rationale 记录独立答案依据，不能让代码生成器自己填写预期答案。
- output_selector 可选，例如 [0] 选择返回元组首项。

```bash
python -m modeling_mastery reproduce "<paper_ir.json>" --output "<workflow/code>" --updated-ir "<paper_ir.with_code.json>" --provider codex
```

Python 数值使用 rtol/atol 比较，拒绝 NaN/Infinity、形状错误和输入哈希不匹配。repetitions>1 时保存各次值，以逐元素平均值对比 expected；seed 非空时第 i 次传 seed+i。它不自动检验方差、置信区间或分布相似度；这些需另设统计目标和审查。

--check-octave 对位置参数样例实际调用 MATLAB 函数。当前 kwargs/output_selector/seed 需 MATLAB 位置参数适配，未适配或未安装 Octave 时标 skipped。

validation.json 保存静态/完整性检查、运行记录、期望值与实际值。总质量报告生成覆盖率、执行通过率、论文结果吻合率；分母包含本次选中目标的 Python/MATLAB 两种配方，生成失败不从分母消失。

不可信代码应在容器或虚拟机执行，静态检查与超时不是 OS 沙箱。--no-run-tests 只生成待运行资产。缺论文数据时交付样例验证，不把参考演示标成论文数值复现。
