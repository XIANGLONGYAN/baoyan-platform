# 来源渠道与审计台账

渠道注册表可以是独立 YAML 的顶层 `channels`，也可以嵌入私有 `preferences.yaml` 的 `screening_channels`。两种形态都使用相同的渠道项；加载器只接受其中一个非空集合。公开默认注册表和测试配置不含真实站点。

```yaml
schema_version: "1.0"
registry_version: "synthetic-test"
channels:
  - channel_id: official-faculty
    default_applicability: required # required | conditional
    category: official
    risk_radar: false
    allowed_hosts: [faculty.example.invalid]
```

渠道台账绑定筛选原始字节哈希和按 Unicode 排序后的 `mentor_key` canonical JSON 哈希。适用渠道的 `coverage` 必须逐导师记录访问结果和 observation；带理由的渠道级 `not_applicable` 可使用空 `coverage`，也可逐导师记录同一结论（每项均为 `not_applicable` 并带理由）。不要通过编辑阅读视图补写台账。

```yaml
schema_version: "1.0"
screening: {sha256: "<screening raw-byte sha256>"}
candidate_universe: {sha256: "<sha256 of canonical sorted mentor keys>"}
channels:
  - channel_id: official-faculty
    applicability: required
    status: completed
    coverage:
      - mentor_key: synthetic-m-001
        status: completed
        observations:
          - url: https://faculty.example.invalid/people/synthetic-a
            disposition: evidence_candidate
            scope: faculty
            independence_group: official-profile-a
            score_eligible: false
```

访问状态为 `completed|partial|blocked|login_required|not_applicable|unscanned`。`not_applicable` 必须有非空 `not_applicable_reason`；`completed` 或 `partial` 渠道不能以空 coverage 冒充完成。observation 处置为 `evidence_candidate|discovery_only|duplicate|noise`。`duplicate` 必须给出规范化后的 `duplicate_of` URL；`discovery_only`、`duplicate`、`noise` 和任一风险雷达渠道的 observation 必须 `score_eligible: false`。

`--require-complete` 在存在未完成的适用渠道时输出 `INCOMPLETE` 并以 exit 3 结束；不改变任何文件。它不是联网重试，也不代表招生事实。
