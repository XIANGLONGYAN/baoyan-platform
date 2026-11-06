"""Export all acquisition records by candidate student operation, without dedup."""
import csv
import json
from collections import Counter

import collect

labels = {r["id"]: r["label"] for r in json.loads(collect.Path(__file__).with_name("queries.json").read_text())["categories"]}
rows = [json.loads(f.read_text()) for f in sorted((collect.OUT / "records").glob("*.json"))]
destination = collect.OUT / "browse"
destination.mkdir(exist_ok=True)


def safe(value):
    text = str(value or "")
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


lines = ["# 按保研操作查看原始资料", "", "每个CSV保留该方向的全部候选来源、版本和重复项，含原文与未取得原文的线索。一个来源可以出现在多个方向；分类属于初步用途提示，未评测效果。", "",
         "状态：collected为原文及本轮收集资源已保存；partial为原文已保存但有资源缺口；metadata-only为仅元数据；acquisition-failed为本次获取失败。", "",
         "| 操作方向 | 全部候选记录 | 已有原文（含partial） | CSV |", "| --- | ---: | ---: | --- |"]
for category, label in labels.items():
    selected = [r for r in rows if category in r.get("candidate_categories", [])]
    with (destination / (category + ".csv")).open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.writer(file)
        writer.writerow(["名称", "状态", "来源", "固定版本", "许可声明", "原文文件", "原始网址", "引用缺口数", "完整元数据"])
        for r in selected:
            key = collect.sha((r["repository"] + "@" + r["source_commit"] + "/" + r["source_path"]).encode())
            writer.writerow([safe(v) for v in [r.get("name") or r["source_path"], r["status"], r["repository"], r["source_commit"], r.get("license"), r.get("path"), r["source_url"], len(r.get("missing_resources", [])), "records/" + key + ".json"]])
    saved = sum(r["status"] in ("collected", "partial") for r in selected)
    lines.append(f"| {label} | {len(selected)} | {saved} | [{category}.csv](browse/{category}.csv) |")
lines += ["", "优先查看国内保研的具体入口见[保研来源清单](BAOYAN-DIRECT.md)。查看完整范围与未映射的已取原文，请使用总索引及records。", "",
          "这些文件只用于浏览资料，未自动安装到Agent，也未接入网站。"]
(collect.OUT / "BROWSE.md").write_text("\n".join(lines) + "\n")
collect.report({"records_indexed": len(rows), "directions": len(labels), "records_deleted": 0})
