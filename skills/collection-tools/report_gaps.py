"""Inventory actual acquisition gaps, preserving uncertainty and per-source evidence."""
import json
from collections import Counter, defaultdict

import collect

records = [json.loads(f.read_text()) for f in (collect.OUT / "records").glob("*.json")]
metadata = Counter()
failures = Counter()
resources = Counter()
examples = defaultdict(list)
for r in records:
    if r["status"] == "metadata-only":
        metadata[r.get("snapshot_limit", "unspecified-metadata-only-reason")] += 1
    if r["status"] == "acquisition-failed":
        failures[r.get("error", "unspecified-error")] += 1
    for item in r.get("missing_resources", []):
        reason = item.get("reason", "unspecified-resource-gap")
        resources[reason] += 1
        if len(examples[reason]) < 5:
            examples[reason].append({"record_id": r["id"], "source_url": r["source_url"], "path": item.get("path")})
repositories = [json.loads(f.read_text()) for f in (collect.OUT / "repositories").glob("*.json")]
unavailable = [r for r in repositories if r.get("status") == "repository-unavailable"]
market = [json.loads(f.read_text()) for f in (collect.OUT / "market-source-resolution").glob("*.json")]
report = {"checked_at": collect.now(), "statistics_scope": "Live local snapshot, not a frozen final report",
          "records_checked": len(records), "record_status_counts": dict(Counter(r["status"] for r in records)),
          "metadata_only_reasons": dict(metadata), "acquisition_failure_reasons": dict(failures),
          "resource_gap_occurrences_by_reason": dict(resources), "resource_gap_examples": dict(examples),
          "repository_unavailable_attempts": [{k: r.get(k) for k in ("repository", "retrieved_at", "error")} for r in unavailable],
          "market_source_resolution_states": dict(Counter(r["state"] for r in market)),
          "new_unprocessed_source_queues_remain": True, "goal_complete": False}
collect.write_json(collect.OUT / "GAPS-CHECKPOINT.json", report)
lines = ["# 获取缺口检查点", "", "核对时间：" + report["checked_at"], "",
         "这是仍在增长的本地集合快照。没有把未知许可、市场介绍页、失败请求或未完成来源计作原文取得。完整逐项证据在records、repositories、market-source-resolution及查询日志。", "",
         "## 原文与来源", "", "| 原因 | 条目数 |", "| --- | ---: |"]
for reason, count in metadata.most_common():
    lines.append("| " + reason + " | " + str(count) + " |")
lines += ["", "原文获取失败：" + str(sum(failures.values())) + "条；仓库不可用尝试：" + str(len(unavailable)) + "份记录。错误码只按实际记录解释，curl exit22不能单独证明404，未找到固定提交也不等于整个仓库不存在。", "",
          "## 引用资源", "", "| 记录的原因 | 发生次数 |", "| --- | ---: |"]
for reason, count in resources.most_common():
    lines.append("| " + reason.replace("|", "\\|") + " | " + str(count) + " |")
lines += ["", "发生次数按来源记录保留重复，不能当成独立缺失附件数量。不存在的源链接、网络失败、许可待核对与未下载大文件分别保留原因；不会生成替代原文补齐数量。", "",
          "4个先前确认的Git LFS图片/动画：原仓库Batch接口返回对象404；已从其他固定MIT来源找到完全相同SHA256与字节长度的文件，作为补充载荷另存，原指针不改。证据见LFS-CROSS-SOURCE-RESOLUTION.json。", "",
          "## 还需继续", "",
          "- 完成主源、SkillsMP后续页源、GitHub分区新增源及显式路径补充。",
          "- 完成腾讯通用来源包与发现版本核对、目录名称无法判定用途的说明扫描。",
          "- 处理剩余市场专有入口、必要外部资源、子模块/裸路径指向及有限重试。",
          "- 冻结完整原文与索引后，逐项核对用途证据、来源许可、依赖、资源与查询覆盖，再执行剩余扩展检查。",
          "", "本轮没有安装或运行第三方Skill，也未调用其中的收费服务。"]
(collect.OUT / "GAPS.md").write_text("\n".join(lines) + "\n")
collect.report({"records": len(records), "metadata_only": sum(metadata.values()), "failed": sum(failures.values()),
                "resource_gap_occurrences": sum(resources.values()), "repository_unavailable_attempts": len(unavailable)})
