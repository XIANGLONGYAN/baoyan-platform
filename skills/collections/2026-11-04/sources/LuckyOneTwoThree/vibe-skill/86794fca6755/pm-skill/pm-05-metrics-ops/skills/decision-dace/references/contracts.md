# 校验规则与降级

## 输出校验规则

| 字段路径 | 类型 | 必填 | 说明 |
|----------|------|------|------|
| dace_status | object | 是 | DACE循环状态 |
| dace_status.cycle_id | string | 是 | 循环ID |
| dace_status.current_phase | string | 是 | 当前阶段，枚举值：Define/Analyze/Conclude/Execute |
| dace_status.phase_history | array | 是 | 阶段历史 |
| okr_tracking | object | 是 | OKR追踪数据 |
| okr_tracking.objectives | array | 是 | 目标列表 |
| okr_tracking.objectives[].id | string | 是 | 目标ID |
| okr_tracking.objectives[].progress | number | 是 | 进度百分比 |
| okr_tracking.objectives[].status | string | 是 | 状态，枚举值：on_track/at_risk/behind |
| action_log | array | 是 | 行动日志 |
| action_log[].action_id | string | 是 | 行动ID |
| action_log[].action | string | 是 | 行动描述 |
| action_log[].status | string | 是 | 状态，枚举值：approved/in_progress/completed |
| data_insight | object | 否 | 数据洞察根对象（Analyze阶段产出） |
| data_insight.insight_id | string | 是 | 洞察唯一标识 |
| data_insight.created_at | string | 是 | 创建时间 |
| data_insight.source | object | 是 | 洞察来源 |
| data_insight.source.type | string | 是 | 来源类型，枚举值：experiment_result/anomaly/funnel_analysis/retention_analysis |
| data_insight.source.confidence | string | 是 | 来源置信度 |
| data_insight.narrative | string | 是 | 故事化叙述 |
| data_insight.action_options | array | 是 | 决策选项列表，至少2个 |
| data_insight.action_options[].option_id | string | 是 | 选项ID |
| data_insight.action_options[].expected_effect | object | 是 | 预期效果 |
| data_insight.action_options[].risk | string | 是 | 风险等级 |
| data_insight.action_options[].confidence | string | 是 | 置信度 |
| data_insight.decision_boundary | object | 是 | 决策边界 |
| data_insight.decision_boundary.type | string | 是 | 边界类型，枚举值：data_decision/data_reference/human_decision |
| data_insight.decision_boundary.auto_execute_eligible | boolean | 是 | 是否可自动执行 |
| data_insight.recommended_action | object | 是 | 推荐行动 |
| data_insight.recommended_action.action | string | 是 | 行动描述 |
| data_insight.recommended_action.priority | string | 是 | 优先级 |

## 上游变更响应

当上游输入发生变更时，本Skill的响应策略：

| 上游变更 | 影响范围 | 响应策略 |
|----------|----------|----------|
| OKR数据变更 | Define阶段目标定义 | 重新定义目标，更新KR基线和目标值 |
| KR进度变更 | Analyze阶段数据分析 | 更新偏差分析，重新评估Conclude选项 |
| 实验结果变更 | Analyze和Conclude阶段 | 更新实验数据，重新评估决策选项 |
| 分析结果更新 | 洞察叙述和决策选项 | 更新洞察叙述，重新评估决策选项 |
| 业务上下文变更 | 行动建议和优先级 | 重新评估行动建议，更新优先级 |
| 历史洞察库更新 | 重复洞察检测 | 执行去重检查，合并相似洞察 |

当DACE状态/洞察自身变更时，对下游的通知机制：

| 状态/洞察变更类型 | 通知范围 | 通知方式 |
|-------------------|----------|----------|
| Conclude阶段决策完成 | decision-culture | 标记决策完成，触发报告更新 |
| Execute阶段执行效果 | decision-culture | 标记执行效果，触发文化报告更新 |
| KR进度落后>20% | decision-culture | 标记进度风险，触发周报风险标注 |
| data_decision类型洞察 | decision-culture | 标记可自动执行，触发报告更新 |
| data_reference类型洞察 | decision-culture | 标记需人类确认，触发报告更新 |
| 洞察合并/置信度提升 | decision-culture | 标记洞察更新，触发报告更新 |

---

## 决策规则

| 情况 | 处理方式 |
|------|----------|
| KR进度落后>20% | 触发Conclude，生成决策建议 |
| KR无法完成 | 升级+OKR调整建议 |
| 实验结果统计显著 | 自动进入Conclude阶段 |
| 护栏指标被突破 | 暂停Execute，回退至Analyze |
| 洞察置信度≥0.8 + 护栏指标无下降 | 标记auto_execute_eligible，通知执行 |
| 洞察置信度≥0.8 + 护栏指标存在不确定性 | 标记data_reference，需人类确认 |
| 洞察置信度0.5-0.8 | 标记data_reference，需人类确认 |
| 洞察置信度<0.5 | 标记human_decision，人类主导 |
| 洞察涉及战略考量（影响≥3个OKR） | 标记human_decision，人类主导 |
| ≥3个独立洞察指向同一结论 | 合并洞察，置信度提升0.15 |
| 2个洞察指向同一结论 | 合并洞察，置信度提升0.1 |
| 洞察涉及收入影响≥10% | 强制标记human_decision |

## 质量检查

### P0 检查（quick/standard/deep 都必须通过）

- [ ] Define阶段目标可量化、有基线
- [ ] Analyze阶段覆盖所有数据源
- [ ] Conclude阶段提供至少2个决策选项

### P1 检查（standard/deep 必须通过）

- [ ] Execute阶段设置监控和回滚机制
- [ ] 洞察叙述使用业务语言而非数据术语
- [ ] 每个洞察至少提供2个决策选项
- [ ] 推荐行动有明确的下一步和负责人

### P2 检查（仅 deep 必须通过）

- [ ] 决策边界标注正确（auto/reference/human）
- [ ] 决策树已生成（各选项分支及概率评估）
- [ ] 敏感性分析已完成（关键变量对决策结论的影响程度）
- [ ] 反事实推理已完成（若选择其他选项的预期结果推演）

## 降级策略

### 上游文件缺失降级方案

| 缺失范围 | 降级方案 | 输出影响 |
|----------|----------|----------|
| OKR追踪缺失 | 用户提供当前指标数据 → 执行DACE分析 | Define阶段目标定义基于用户描述 |
| 异常检测缺失 | 跳过Analyze阶段的异常触发，基于用户提供的指标数据执行 | 分析维度受限，可能遗漏未关注异常 |
| OKR追踪 + 异常检测均缺失 | 用户提供当前指标数据 → 执行DACE分析 | 输出基于用户数据的DACE分析，Define和Analyze标注"待补充" |
| 分析结果缺失 | 用户提供数据发现 → 转化为洞察 | 洞察基于用户描述，可能缺乏深度归因 |
| 实验结果缺失 | 跳过实验相关洞察转化 | 实验洞察维度缺失 |
| 分析结果 + 实验结果均缺失 | 用户提供数据发现 → 转化为洞察 | 输出基于用户描述的洞察，归因和决策边界标注"待补充" |

### 数据获取说明

当上游文件缺失时，需用户提供以下信息以支撑降级生成：
- **当前指标数据**：关键指标的当前值、基线值和目标值
- **业务目标**（可选）：当前阶段的业务优先级和决策需求
- **已知问题**（可选）：已经发现的异常或待决策问题
- **数据发现**（可选）：观察到的数据变化、趋势或异常
- **期望决策方向**（可选）：希望洞察支持的决策类型

## 执行频率

| Phase | 执行频率 | 触发方式 |
|-------|---------|---------|
| Define | 季度/OKR变更 | 自动 |
| Analyze | 持续 | 定时+事件 |
| Conclude | 按需 | 分析完成 |
| Execute | 持续 | 决策批准 |
