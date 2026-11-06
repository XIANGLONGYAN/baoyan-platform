"""Expand path-only discovery using Skill names/descriptions; no source execution."""
import concurrent.futures
import json
from pathlib import Path
import subprocess

import collect


def scan(path):
    manifest = json.loads(path.read_text())
    pending = manifest.get("unprocessed_paths", [])
    if not pending or manifest.get("status") != "processed":
        return
    repo = manifest["repository"]
    if repo.startswith("gitee.com/"):
        return
    key = collect.sha((repo + "@" + manifest["commit"]).encode())
    dest = collect.OUT / "scope-scans" / (key + ".json")
    previous = json.loads(dest.read_text()) if dest.exists() else {"repository": repo, "commit": manifest["commit"], "items": []}
    already = {r["source_path"] for r in previous["items"] if r.get("status") != "scan-failed"
               and (previous.get("scope_mapping_version") == "v2" or r.get("candidate_categories"))}
    try:
        m = collect.metadata(repo, manifest["commit"])
        tree = {e["path"]: e for e in m["tree"]}
        for source_path in pending:
            if source_path in already:
                continue
            row = {"source_path": source_path}
            try:
                data = collect.raw(repo, manifest["commit"], source_path, expected_blob=tree[source_path]["sha"])
                collect.verify_blob(data, tree[source_path]["sha"])
                fm = collect.frontmatter(data.decode("utf-8-sig"))
                categories = collect.classify(source_path, fm.get("name", "") + " " + fm.get("description", ""))
                row.update(name=fm.get("name"), candidate_categories=categories,
                           description_excerpt=collect.short_metadata_excerpt(fm.get("description", "")),
                           sha256=collect.sha(data), mapping_method="path plus existing frontmatter; no rewriting or quality ranking")
                if categories:
                    record = collect.snapshot(m, tree[source_path], ["scope-expansion:existing-frontmatter"])
                    record["candidate_categories"] = sorted(set(record.get("candidate_categories", []) + categories))
                    record_key = record["repository"] + "@" + record["source_commit"] + "/" + record["source_path"]
                    collect.write_json(collect.OUT / "records" / (collect.sha(record_key.encode()) + ".json"), record)
                    row.update(status=record["status"], record_id=record["id"])
                else:
                    row["status"] = "no_task_mapping_from_path_or_frontmatter"
            except (KeyError, ValueError, RuntimeError, UnicodeError) as error:
                row.update(status="scan-failed", error=str(error)[:180])
            previous["items"].append(row)
            previous["scope_mapping_version"] = "v2"
            previous["updated_at"] = collect.now()
            # Original files/records are saved per item. Large source manifests
            # should not rewrite a growing JSON array after every descriptor.
            if len(previous["items"]) % 200 == 0:
                collect.write_json(dest, previous)
        collect.write_json(dest, previous)
        latest = {row["source_path"]: row for row in previous["items"]}
        collect.report({"scope_scan_repository": repo, "unique_paths_checked": len(latest),
                        "attempts_retained": len(previous["items"]),
                        "mapped_unique_paths": sum(bool(row.get("candidate_categories")) for row in latest.values())})
    except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
        previous["error"] = str(error)[:180]
        collect.write_json(dest, previous)


paths = sorted((collect.OUT / "repositories").glob("*.json"))
with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(scan, paths))
collect.summarize()
