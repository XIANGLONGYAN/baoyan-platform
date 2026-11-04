"""Expand saved market search pages to actual-source checks, without popularity filters."""
import json
import re
import argparse

import collect

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--output", type=collect.Path, default=collect.OUT / "market-all-candidate-queue.json")
args = parser.parse_args()
tasks = {}
for file in (collect.OUT / "searches/tencent-skillhub").glob("*.json"):
    row = json.loads(file.read_text())
    for skill in row.get("response", {}).get("data", {}).get("skills", []):
        ns = (skill.get("namespace") or {}).get("handle")
        slug = skill.get("slug")
        name = skill.get("name") or ""
        description = skill.get("description") or ""
        if not ns or not slug:
            continue
        categories = collect.classify(name, name + " " + description)
        if not categories:
            continue
        key = ns + "/" + slug + "@" + str(skill.get("version") or "unknown")
        task = tasks.setdefault(key, {"namespace": ns, "slug": slug, "name": name,
                                "observed_version": skill.get("version"), "source_url": skill.get("upstream_url"),
                                "channel_pricing": skill.get("channelPricing"), "discovery_queries": [],
                                "preliminary_categories": [], "state": "listing only, actual SKILL.md/permission pending"})
        task["discovery_queries"].append(row["query"])
        task["preliminary_categories"].extend(categories)
for task in tasks.values():
    task["discovery_queries"] = sorted(set(task["discovery_queries"]))
    task["preliminary_categories"] = sorted(set(task["preliminary_categories"]))
collect.write_json(args.output, list(tasks.values()))
collect.report({"public_search_candidate_tasks": len(tasks), "actual_SKILL_existence_unverified_at_this_stage": True,
                "duplicate_publishers_and_versions_retained_in_source_records": True})
