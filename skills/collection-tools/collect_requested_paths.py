"""Acquire code-search path supplements without repeating whole-repo selection.

These receipts are separate from broad repository manifests, so a narrow request
cannot overwrite the earlier coverage record. Downloaded files remain inert data.
"""
import concurrent.futures
import json
import subprocess

import collect

queue = collect.Path(__file__).with_name("github-requested-path-supplements.json")


def run(task):
    repo, ref = task["repository"], task["ref"]
    requested = task["requested_paths"]
    receipt = {"repository": repo, "requested_ref": ref, "requested_paths": requested,
               "discovery_origins": task["origins"], "selection_mode": "explicit requested SKILL.md plus linked tracked Skill files",
               "started_at": collect.now(), "automatic_execution": False}
    try:
        m = collect.ensure_requested_paths(collect.metadata(repo, ref), requested)
        by_path = {e["path"]: e for e in m["tree"] if e["type"] == "blob"
                   and collect.PurePosixPath(e["path"]).name.lower() == "skill.md"}
        pending = list(requested)
        seen, records = set(), []
        while pending:
            path = pending.pop(0)
            if path in seen or path not in by_path:
                continue
            seen.add(path)
            r = collect.snapshot(m, by_path[path], task["origins"] + ["explicit-path-supplement"])
            records.append({"id": r["id"], "status": r["status"]})
            pending.extend(p for p in r.get("linked_skill_paths", []) if p not in seen)
        receipt.update(source_commit=m["commit"], state="processed", records=records,
                       requested_paths_not_found=[p for p in requested if p not in by_path],
                       source_tree_truncated=m.get("tree_truncated"), path_expansion_errors=m.get("path_expansion_errors", []))
    except (OSError, ValueError, RuntimeError, UnicodeError, subprocess.SubprocessError) as error:
        receipt.update(state="source-unavailable", reason=str(error)[:180])
    receipt["finished_at"] = collect.now()
    key = collect.sha((repo + "@" + ref + "|" + json.dumps(requested, ensure_ascii=False)).encode())
    collect.write_json(collect.OUT / "exact-path-supplements" / (key + ".json"), receipt)
    collect.report({"explicit_path_source": repo, "state": receipt["state"], "records": len(receipt.get("records", []))})


tasks = json.loads(queue.read_text())
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(run, tasks))
