"""Resume the finite discovered-source batch with per-task receipts.

Only this repository's collector runs. Source Skills remain inert data. Discovery
occurrences and versions are retained; merging requests only avoids repeat HTTP.
"""
import argparse
import concurrent.futures
import json
from pathlib import Path

import collect

RECEIPTS = collect.OUT / "final-source-receipts"


def source_tasks():
    tasks = {}
    refs = {}
    for file in sorted(Path(__file__).parent.glob("*.json")):
        if file.name.startswith("finish-"):
            continue
        data = json.loads(file.read_text())
        if not isinstance(data, list):
            continue
        for original in data:
            if not isinstance(original, dict) or not original.get("repository"):
                continue
            repo = original["repository"]
            if repo.startswith(("gitee.com/", "skillhub.cn/", "clawhub.ai/")):
                continue
            ref = original.get("ref")
            if repo.casefold() not in refs:
                base = collect.CACHE / "repos" / (repo.lower().replace("/", "--") + ".json")
                head = collect.CACHE / "heads" / (repo.lower().replace("/", "--") + ".json")
                cached = json.loads(head.read_text()) if head.exists() else json.loads(base.read_text()) if base.exists() else {}
                refs[repo.casefold()] = {k: cached.get(k) for k in ("default_branch", "commit")}
            cached = refs[repo.casefold()]
            if not ref or ref in (cached.get("default_branch"), "HEAD", cached.get("commit")):
                ref = cached.get("commit") or ref
            key = (repo.casefold(), ref)
            task = tasks.setdefault(key, {"repository": repo, "ref": ref, "origins": [],
                                          "requested_paths": [], "requested_slugs": [], "occurrences": [], "all_skills": False})
            task["origins"] += original.get("origins", ["source-list:" + file.name])
            task["requested_paths"] += original.get("requested_paths", [])
            task["requested_slugs"] += original.get("requested_slugs", [])
            task["all_skills"] |= original.get("all_skills", False)
            task["occurrences"].append({"input": file.name, "observed_ref": original.get("ref")})
    for task in tasks.values():
        for field in ("origins", "requested_paths", "requested_slugs"):
            task[field] = sorted(set(task[field]))
        task["task_id"] = collect.sha(json.dumps(task, sort_keys=True, ensure_ascii=False).encode())
    return sorted(tasks.values(), key=lambda t: (not any(w in t["repository"].lower() for w in ("baoyan", "taoci", "advisor", "professor")), t["repository"].lower(), t["ref"] or ""))


def acquire(task):
    destination = RECEIPTS / (task["task_id"] + ".json")
    if destination.exists():
        return
    repo, ref = task["repository"], task["ref"]
    suffix = "--ref-" + collect.sha(ref.encode())[:16] if ref else ""
    manifest_path = collect.OUT / "repositories" / (repo.lower().replace("/", "--") + suffix + ".json")
    # Any complete manifest for the same pinned version can supply coverage.
    manifest = {}
    for file in (collect.OUT / "repositories").glob(repo.lower().replace("/", "--") + "*.json"):
        row = json.loads(file.read_text())
        if row.get("status") == "processed" and row.get("commit") == ref:
            if len(row.get("selected_paths", [])) > len(manifest.get("selected_paths", [])):
                manifest = row
    requested = set(task["requested_paths"])
    covered = set(manifest.get("selected_paths", [])) | set(manifest.get("requested_paths_missing", []))
    wanted_slugs = {s.lower().replace("_", "-") for s in task["requested_slugs"]}
    slug_paths = {p for p in manifest.get("skill_paths_found", [])
                  if collect.PurePosixPath(p).parent.name.lower().replace("_", "-") in wanted_slugs}
    required = requested | slug_paths
    if task["all_skills"]:
        required |= set(manifest.get("skill_paths_found", []))
    reusable = bool(manifest and required <= covered and not manifest.get("failed") and not manifest.get("tree_truncated"))
    if not reusable:
        collect.collect_repo(repo, task["origins"], task["all_skills"], task["requested_slugs"], ref, task["requested_paths"])
        manifest = json.loads(manifest_path.read_text())
    row = {"task_id": task["task_id"], "repository": repo, "requested_ref": ref,
           "occurrences": task["occurrences"], "discovery_origins": task["origins"],
           "requested_paths": task["requested_paths"], "checked_at": collect.now(),
           "state": manifest.get("status", "unknown"), "reused_fixed_version_coverage": reusable,
           "source_commit": manifest.get("commit"), "selected_paths": manifest.get("selected_paths", []),
           "requested_paths_missing": manifest.get("requested_paths_missing", []),
           "error": manifest.get("error"), "failed_records": manifest.get("failed", 0),
           "tree_truncated": manifest.get("tree_truncated", False),
           "path_expansion_errors": manifest.get("path_expansion_errors", []), "automatic_execution": False}
    collect.write_json(destination, row)
    collect.report({"final_source": repo, "state": row["state"], "reused": reusable})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--build", action="store_true")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--queue", type=Path)
    args = parser.parse_args()
    queue_path = args.queue or Path(__file__).with_name("finish-source-queue.json")
    if args.build:
        tasks = source_tasks()
        collect.write_json(queue_path, tasks)
        collect.report({"discovered_fixed_source_tasks": len(tasks), "input_occurrences": sum(len(t["occurrences"]) for t in tasks)})
        return
    tasks = json.loads(queue_path.read_text())
    with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
        list(pool.map(acquire, tasks))
    collect.report({"finite_queue_finished": True, "tasks": len(tasks)})


if __name__ == "__main__":
    main()
