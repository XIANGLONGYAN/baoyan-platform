"""Reconstruct observed truncated Git trees using smaller source subtrees."""
import json
from pathlib import Path

import collect


def read_tree(repo, tree_sha, recursive):
    key = collect.sha((repo + "@" + tree_sha + ("/recursive" if recursive else "/direct")).encode())
    file = collect.CACHE / "tree-parts" / (key + ".json")
    if file.exists():
        return json.loads(file.read_text())
    value = collect.api("repos/" + repo + "/git/trees/" + tree_sha + ("?recursive=1" if recursive else ""))
    collect.write_json(file, value)
    return value


queue = []
for file in (collect.CACHE / "repos").glob("*.json"):
    m = json.loads(file.read_text())
    if m.get("tree_truncated") and not m["repository"].startswith("gitee.com/"):
        queue.append((file, m))

for file, m in queue:
    recovered = {}
    parts_read = 0

    def visit(tree_sha, prefix=""):
        global parts_read
        recursive = read_tree(m["repository"], tree_sha, True)
        parts_read += 1
        if not recursive.get("truncated"):
            recovered.update((prefix + item["path"], {**item, "path": prefix + item["path"]}) for item in recursive["tree"])
            return
        direct = read_tree(m["repository"], tree_sha, False)
        parts_read += 1
        if direct.get("truncated"):
            raise RuntimeError("direct_tree_listing_itself_truncated")
        for item in direct["tree"]:
            path = prefix + item["path"]
            recovered[path] = {**item, "path": path}
            if item["type"] == "tree":
                visit(item["sha"], path + "/")

    try:
        visit(m["commit"])
        before = len(m["tree"])
        m.update(tree=list(recovered.values()), tree_truncated=False, tree_originally_truncated=True,
                 tree_completion={"method": "hierarchical public Git tree enumeration", "tree_parts_read": parts_read,
                                  "original_entries": before, "complete_entries": len(recovered), "completed_at": collect.now()})
        m.pop("_tree_index", None)
        collect.write_json(file, m)
        result = {"repository": m["repository"], "commit": m["commit"], "status": "tree-recovered",
                  "original_entries": before, "complete_entries": len(recovered),
                  "skill_paths_found": sum(item["type"] == "blob" and Path(path).name.lower() == "skill.md"
                                           for path, item in recovered.items()), "tree_parts_read": parts_read}
    except (RuntimeError, ValueError) as error:
        result = {"repository": m["repository"], "commit": m["commit"], "status": "tree-recovery-incomplete", "error": str(error)}
    collect.write_json(collect.OUT / "tree-recovery" / (collect.sha((m["repository"] + m["commit"]).encode()) + ".json"), result)
    collect.report(result)
