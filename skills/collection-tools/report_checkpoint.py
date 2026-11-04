"""Create readable indexes and honest in-progress coverage from acquired records."""
import csv
import json
from collections import Counter
from pathlib import Path

import collect

rows = [json.loads(p.read_text()) for p in sorted((collect.OUT / "records").glob("*.json"))]
labels = {r["id"]: r["label"] for r in json.loads(Path(__file__).with_name("queries.json").read_text())["categories"]}
columns = ["名称", "候选用途", "获取状态", "来源仓库", "来源版本", "许可声明", "许可证据", "原文文件", "原始网址", "引用缺失数", "适用性状态"]


def csv_safe(value):
    value = str(value if value is not None else "")
    return "'" + value if value.lstrip().startswith(("=", "+", "-", "@")) else value


with (collect.OUT / "INDEX.csv").open("w", encoding="utf-8-sig", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(columns)
    for r in rows:
        values = [r.get("name") or r["source_path"], "; ".join(labels.get(c, c) for c in r.get("candidate_categories", [])),
                  r["status"], r["repository"], r["source_commit"], r.get("license"), r.get("license_evidence"),
                  r.get("path"), r["source_url"], len(r.get("missing_resources", [])), r.get("relevance_review", "not-reviewed")]
        writer.writerow([csv_safe(v) for v in values])

market = [json.loads(p.read_text()) for p in (collect.OUT / "searches/skills-sh").glob("*.json")]
mp = [r for p in (collect.OUT / "searches/skillsmp").glob("*.json")
      if (r := json.loads(p.read_text())).get("channel") == "skillsmp-public-api"]
code_artifacts = [json.loads(p.read_text()) for p in (collect.OUT / "searches/github-code").glob("*.json")]
code = [r for r in code_artifacts if r.get("channel") == "github-legacy-code-search" and r.get("page")]
gitee = [json.loads(p.read_text()) for p in (collect.OUT / "searches/gitee").glob("*.json")]
partition = [r for p in (collect.OUT / "searches/github-size-partitions").glob("*.json")
             if (r := json.loads(p.read_text())).get("channel") == "github-public-code-size-partition"]
tencent = [json.loads(p.read_text()) for p in (collect.OUT / "searches/tencent-skillhub").glob("*.json")]
source_groups = Counter(r.get("sha256") for r in rows if r.get("sha256"))
state = Counter(r["status"] for r in rows)
summary = {"updated_at": collect.now(), "records": len(rows), "skill_originals_saved": state["collected"] + state["partial"],
           "task_mapped_original_candidates": sum(r["status"] in ("collected", "partial") and bool(r.get("candidate_categories")) for r in rows),
           "unmapped_original_candidates_retained": sum(r["status"] in ("collected", "partial") and not r.get("candidate_categories") for r in rows),
           "partial_resource_records": state["partial"], "metadata_only": state["metadata-only"], "acquisition_failed": state["acquisition-failed"],
           "same_content_source_groups": sum(n > 1 for n in source_groups.values()), "duplicates_retained": True,
           "scope_mapping_review": "preliminary, not a quality ranking", "goal_complete": False,
           "search_query_counts": dict(Counter(r.get("round", "unspecified") for r in market)),
           "skillsmp_query_pages": len(mp), "github_query_pages": len(code),
           "github_size_partition_query_pages": len(partition), "tencent_public_query_pages": len(tencent),
           "source_repositories_with_saved_originals": len({r["repository"] for r in rows if r["status"] in ("collected", "partial")}),
           "marketplace_package_originals": sum(r.get("source_type") == "marketplace-package" and r["status"] in ("collected", "partial") for r in rows),
           "gitee_query_pages": sum(r.get("channel") == "gitee-public-api" for r in gitee),
           "statistics_scope": "local acquisition checkpoint; draft PR may lag until incremental snapshot push"}
collect.write_json(collect.OUT / "REPORT-CHECKPOINT.json", summary)

lines = ["# 检索覆盖检查点", "", "生成时间：" + summary["updated_at"], "",
         "Goal仍在执行。表中是已执行的查询/分页数，不代表全部结果已取得，也不是全网穷尽证明。", "",
         "| 操作方向 | skills.sh初轮 | 扩展1 | 扩展2 | SkillsMP页 | GitHub代码页 | 腾讯公开页 | 已保存候选原文 |",
         "| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |"]
for category, label in labels.items():
    counts = [sum(r.get("category") == category and r.get("round") == phase for r in market)
              for phase in ("initial", "expansion-1", "expansion-2")]
    counts += [sum(r.get("category") == category for r in mp), sum(r.get("category") == category for r in code),
               sum(r.get("category") == category for r in tencent),
               sum(category in r.get("candidate_categories", []) and r["status"] in ("collected", "partial") for r in rows)]
    lines.append("| " + label + " | " + " | ".join(map(str, counts)) + " |")
caps = [r for r in code if r.get("api_1000_result_cap_reached")]
lines += ["", "## 已知检索边界", "",
          "- skills.sh统计是CLI返回的结果列表；部分查询达到100条，需换词、其他市场或代码检索继续补查。",
          "- SkillsMP使用官方允许的匿名接口，已补读后续页；当前实际返回429，等待供应方额度恢复。原始响应和分页范围保留，不视为市场全量导出。",
          "- GitHub使用legacy索引：默认分支、文件大小、归档和fork索引条件有限制；公开性明确确认后才保存结果。",
          "- GitHub达到1000条公开API分页上限的查询有" + str(len(caps)) + "项；已经执行" + str(len(partition)) + "个大小分区/分页请求。部分分区和新增来源仍在处理，不把请求页数当作覆盖完成。",
          "- 腾讯SkillHub已从静态页面补到网页实际使用的公开GET接口，当前取得" + str(len(tencent)) + "页关键词响应；市场匹配包含噪声，实际包、许可、付费条件与SKILL.md存在性另行核对。",
          "- Gitee公共仓库搜索与网页搜索已执行；未检索到不能推断整个渠道没有相应Skill。",
          "- 其他市场的需登录/付费、来源待解析、读取失败项在external-leads及渠道记录中保留。",
          "", "## 尚未完成", "", "来源队列、潜在相关未匹配目录、引用资源及失败重试仍在处理。两轮关键词扩展执行完不等于其新来源已全部入库。最终需以实际原文与索引对应、覆盖和剩余线索核对后验收。"]
(collect.OUT / "COVERAGE.md").write_text("\n".join(lines) + "\n")
collect.report(summary)
