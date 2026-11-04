"""Turn observed public code-search hits into pinned source tasks, retaining origins."""
import json
import re
import urllib.parse

import collect

base = collect.OUT / "searches/github-size-partitions"
tasks = {}
pages = 0
unresolved_urls = []
for file in base.glob("*.json"):
    row = json.loads(file.read_text())
    if "public_results" not in row:
        continue
    pages += 1
    for item in row["public_results"]:
        if item["repository"].get("isPrivate") is not False:
            continue
        repo = item["repository"]["nameWithOwner"]
        parts = urllib.parse.urlsplit(item["url"]).path.strip("/").split("/")
        if len(parts) < 5 or parts[2] != "blob" or not re.fullmatch("[a-f0-9]{40}", parts[3]):
            unresolved_urls.append(item["url"])
            continue
        ref = parts[3]
        key = (repo.lower(), ref)
        task = tasks.setdefault(key, {"repository": repo, "ref": ref, "origins": [], "requested_paths": []})
        task["requested_paths"].append(item["path"])
        task["origins"].append("github-code-size-partition:" + row["query"] + ":page" + str(row["page"]))
for task in tasks.values():
    task["requested_paths"] = sorted(set(task["requested_paths"]))
    task["origins"] = sorted(set(task["origins"]))
tool = collect.Path(__file__).parent
known = {}
for name in ("remaining-all-sources-v3.json", "skillsmp-next-new-repositories.json"):
    for task in json.loads((tool / name).read_text()):
        key = (task["repository"].lower(), task.get("ref", "HEAD"))
        known.setdefault(key, set()).update(task.get("requested_paths", []))
new, supplements = [], []
for key, task in tasks.items():
    if key not in known:
        new.append(task)
    elif set(task["requested_paths"]) - known[key]:
        supplements.append(task)
collect.write_json(tool / "github-partition-repositories.json", list(tasks.values()))
collect.write_json(tool / "github-partition-new-repositories.json", new)
collect.write_json(tool / "github-partition-existing-path-supplements.json", supplements)
progress = [json.loads(f.read_text()) for f in base.glob("*-progress.json")]
collect.write_json(base / "queue-checkpoint.json", {
    "built_at": collect.now(), "observed_pages": pages, "source_version_tasks": len(tasks),
    "new_execution_tasks": len(new), "existing_source_path_supplements": len(supplements),
    "unresolved_hit_urls": unresolved_urls,
    "search_still_pending": any(p.get("pending_ranges") for p in progress) or len(progress) < 6,
    "goal_complete": False,
})
collect.report({"pages": pages, "tasks": len(tasks), "new": len(new), "path_supplements": len(supplements)})
