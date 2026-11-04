# 证据与评分

先记录来源和 claim，再决定是否可以评分。未知是合法结论，不以中性分补齐。

## 评分准入

一个 claim 只有同时满足下列条件时才能进入 0--5 点估计：

- `claim_type` 是 `fact` 或 `inference`；
- `confidence` 是 `high` 或 `medium`，`freshness` 是 `current`；
- 身份已确认，且 `application_level` 等于目标层次；
- `scope` 是 `exact`，`evidence_type` 是 `direct` 或 `triangulated`；
- `score_eligible: true`，并有同一导师的来源闭环。

`rumor`、`unknown`、`absence`、`indirect`、`stale`、`possibly_stale`、`limited`、`none` 以及匿名风险来源都不得评分。相同转载链共享一个 `independence_group`，不能伪装成多个独立观察。渠道风险雷达只能提示核实，不能成为分数依据。

## 指标

对一个导师：

```text
known_weighted_score = Σ(weight × score / 5)
known_coverage = Σ(有合格分数的维度权重)
normalized_score = known_weighted_score / (known_coverage / 100)
```

只有 `freedom`、`graduation`、`internship`、`communication`、`guidance` 五个核心维度全部闭合，才显示 `normalized_score`；否则保持 `null` 并列出缺口。`reputation` 或资源信息不能替代核心培养维度。分数仅表示已记录证据下的匹配判断，不是名额、培养质量、申请资格或联系顺序。

## 人工复核

结构验证不能保证候选全集完整、网页仍然有效、信息适用于当前年度，或传闻为真。对关键 claim 复核原始页面、日期、层次和身份；没有证据时保留 `unverified` 和 `unknown_dimensions`。
