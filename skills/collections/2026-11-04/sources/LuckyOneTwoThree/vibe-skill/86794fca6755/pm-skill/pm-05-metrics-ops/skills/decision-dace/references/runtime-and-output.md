# 运行机制与输出

## DACE 状态追踪

```yaml
dace_status:
  cycle_id: "dace_2024_Q1"
  current_phase: "Execute"

  phase_history:
    - phase: "Define"
      started: "2024-01-01"
      completed: "2024-01-05"
      output: "Q1 OKR体系"

    - phase: "Analyze"
      started: "2024-01-05"
      completed: "2024-01-15"
      output: "综合分析报告 + 故事化洞察"

    - phase: "Conclude"
      started: "2024-01-15"
      completed: "2024-01-18"
      output: "决策建议 + 审批"

    - phase: "Execute"
      started: "2024-01-18"
      status: "in_progress"
      output: "追踪结果"

  insights:
    total_insights: 12
    actionable: 8
    implemented: 3
    pending: 5

  action_taken:
    total_actions: 3
    completed: 1
    in_progress: 1
    pending: 1

  results_tracked:
    active_tracking: 2
    target_achieved: 0
    target_at_risk: 0
    target_on_track: 2
```

## 自动触发机制

| 触发条件 | DACE响应 |
|---------|---------|
| OKR更新 | 重新Define |
| 异常检测 | 优先Analyze，触发Conclude |
| 实验完成 | Analyze结果，触发Conclude |
| 决策执行 | 进入Execute追踪 |
| 周期结束 | 完成当前循环，准备下一周期 |

## OKR追踪配置

```yaml
okr_tracking:
  cycle: "quarterly"
  current_cycle: "2024_Q1"

  update_frequency:
    progress: "daily"
    review: "weekly"
    recalibration: "monthly"

  alert_rules:
    - condition: "KR进度落后 > 20%"
      severity: "high"
      action: "触发Conclude"

    - condition: "KR无法完成"
      severity: "critical"
      action: "升级 + OKR调整"
```

## 洞察类型处理

### 异常洞察

```yaml
anomaly_insight:
  type: "anomaly"

  narrative: |
    ## 异常检测洞察

    今日发现：注册转化率从35%下降到32%。
    异常开始时间：今日9:00。
    影响用户数：约1.5万。

    最可能原因：v2.5.0版本中注册流程改动。
    置信度：85%。

    建议：立即检查新版本实现，准备回滚方案。

  action_options:
    - "立即回滚到上一版本"
    - "紧急修复后发布热更新"
    - "继续监控24小时"

  decision_boundary:
    type: "data_decision"
    auto_execute_eligible: true
    condition: "转化率继续下降超过5%"
```

### 漏斗洞察

```yaml
funnel_insight:
  type: "funnel_analysis"

  narrative: |
    ## 购买转化漏斗洞察

    漏斗整体转化率7.2%，较上周下降0.5个百分点。

    最大流失点：从浏览到加购，流失84%用户。
    流失主要集中在：价格敏感用户、Android端用户。

    建议优化方向：价格展示策略、加购引导话术。

  action_options:
    - "优化价格展示（显示折扣、对比）"
    - "增强加购引导（浮层、提示）"
    - "针对流失用户做调研"
```

**存储路径**：`output/pm-metrics-ops/decision-dace/`

### 输出深度分级

| 深度级别 | 输出范围 | 说明 |
|----------|----------|------|
| quick | 决策建议 + 关键依据 | 核心结论 + 最小可行产物，仅输出Define结论和Conclude推荐选项 |
| standard | 完整决策分析（当前默认） | 完整产物，包含DACE四阶段全部输出 |
| deep | 完整分析 + 扩展分析 | 完整产物 + 决策树 + 敏感性分析 + 反事实推理 + 决策记录 + 风险评估 |

**输出文件**：dace_status.json、okr_tracking.json、action_log.json、dace_cycle_report.md、decision_insight.json、insight_library.json

**输出Schema**：

```json
{
  "type": "object",
  "required": ["dace_status", "okr_tracking", "insight_id", "source", "narrative", "action_options"],
  "properties": {
    "dace_status": {"type": "object", "description": "DACE循环状态，包含当前阶段和进度"},
    "okr_tracking": {"type": "object", "description": "OKR追踪数据，包含目标、关键结果和达成率"},
    "action_log": {"type": "array", "description": "行动日志，包含已执行决策和待执行项"},
    "cycle_report": {"type": "object", "description": "周期报告，包含分析结论和执行建议"},
    "insight_id": {"type": "string", "description": "洞察唯一标识"},
    "created_at": {"type": "string", "description": "创建时间"},
    "source": {"type": "object", "description": "洞察来源，包含类型和置信度"},
    "narrative": {"type": "string", "description": "故事化叙述，包含背景、发现、影响和建议"},
    "action_options": {"type": "array", "description": "决策选项列表，包含预期效果、风险和置信度"},
    "decision_boundary": {"type": "object", "description": "决策边界，包含类型和自动执行资格"},
    "decision_maker": {"type": "string", "description": "决策人角色"},
    "deadline": {"type": "string", "description": "决策截止时间"}
  }
}
```

### 洞察输出示例

```yaml
data_insight:
  insight_id: "insight_20240115_001"
  created_at: "2024-01-15T14:30:00Z"

  source:
    type: "experiment_result"
    experiment_id: "exp_20240115_simplified_register"
    confidence: "high"

  narrative: |
    ## 简化注册流程实验洞察

    ### 背景
    产品团队在2024年1月15日启动了简化注册流程实验，
    将5步注册流程缩短为3步。
    实验持续14天，共24830名用户参与。

    ### 发现
    实验组（简化流程）的注册转化率达到38.1%，
    相比对照组（标准流程）的35.2%提升了8.2个百分点。
    这个结论有99.9%的可信度（p=0.001）。

    更重要的是，这个提升是稳定的——
    从实验第1天到第14天，效果没有衰减，
    说明这不是用户的新奇效应，而是真实的体验改善。

    ### 影响
    如果我们全量发布这个功能：
    - 每月预计新增注册用户 **+12%**（约3.6万用户/月）
    - 按照当前转化漏斗，预计带来 **+8%** 的DAU增长

    ### 风险
    我们检查了所有护栏指标：
    - 用户7日留存：42.0% → 41.8%（下降0.2%，可接受）
    - DAU：保持稳定
    - 崩溃率：无变化

    所有护栏指标都在安全范围内。

    ### 建议
    **建议全量发布简化注册流程。**
    这是低风险高回报的改动，数据支持立即执行。

  action_options:
    - option: "全量发布简化注册流程"
      option_id: "opt_001"
      expected_effect:
        primary: "注册转化率 +8.2%"
        secondary: ["DAU +2%", "新用户 +12%"]
      risk: "low"
      confidence: "high"

    - option: "分平台发布（先iOS）"
      option_id: "opt_002"
      expected_effect:
        primary: "iOS转化 +5.2%"
        secondary: ["Android待验证"]
      risk: "medium"
      confidence: "medium"

    - option: "继续实验2周"
      option_id: "opt_003"
      expected_effect:
        primary: "更多数据验证"
        secondary: ["降低不确定性"]
      risk: "low"
      confidence: "low"

  decision_boundary:
    type: "data_decision"
    description: |
      数据明确支持"全量发布"选项：
      - 统计显著（p=0.001）
      - 实际意义显著（+8.2%）
      - 护栏指标全部安全
      - 无新奇效应

    auto_execute_eligible: true

    automation_conditions:
      - condition: "技术团队确认可发布"
        required: true
      - condition: "监控告警已配置"
        required: true
      - condition: "回滚方案已准备"
        required: true

    override_conditions:
      - condition: "业务策略变更"
        action: "暂停自动执行，等待人工确认"

  recommended_action:
    action: "全量发布简化注册流程"
    priority: "high"
    reason: "数据支持充分，风险低，收益显著"

    next_steps:
      - step: 1
        task: "技术评审"
        owner: "engineering"
        deadline: "2024-01-17"
      - step: 2
        task: "配置监控告警"
        owner: "data_team"
        deadline: "2024-01-18"
      - step: 3
        task: "发布部署"
        owner: "engineering"
        deadline: "2024-01-19"
      - step: 4
        task: "发布后监控"
        owner: "data_team"
        duration: "2 weeks"
```

```
output/pm-metrics-ops/decision-dace/
├── dace_status.json
├── okr_tracking.json
├── action_log.json
├── dace_cycle_report.md
├── decision_insight.json
└── insight_library.json
```
