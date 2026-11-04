"""Recover large public source trees with bare, blob-filtered Git metadata only."""
import json
import os
from pathlib import Path
import subprocess

import collect

ENV = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
PREFIX = ["git", "-c", "credential.helper=", "-c", "core.hooksPath=/dev/null",
          "-c", "protocol.file.allow=never"]


def git(args, timeout=300, check=True):
    p = subprocess.run(PREFIX + args, env=ENV, capture_output=True, timeout=timeout)
    if check and p.returncode:
        raise RuntimeError("public_git_metadata_operation_failed:" + str(p.returncode))
    return p


pending = []
for file in (collect.CACHE / "repos").glob("*.json"):
    m = json.loads(file.read_text())
    if m.get("tree_truncated") and not m["repository"].startswith("gitee.com/"):
        pending.append((file, m))

for file, m in pending:
    repo = m["repository"]
    target = collect.CACHE / "git-metadata" / (repo.lower().replace("/", "--") + ".git")
    url = "https://github.com/" + repo + ".git"
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            git(["clone", "--bare", "--filter=blob:none", "--depth=1", "--single-branch",
                 "--no-tags", "--no-recurse-submodules", "--template=", url, str(target)], timeout=600)
        assert git(["-C", str(target), "rev-parse", "--is-bare-repository"]).stdout.strip() == b"true"
        origin = git(["-C", str(target), "remote", "get-url", "origin"]).stdout.decode().strip()
        assert origin.lower() == url.lower()
        present = git(["-C", str(target), "cat-file", "-t", m["commit"]], check=False)
        if present.returncode:
            git(["-C", str(target), "fetch", "--depth=1", "--filter=blob:none", "--no-tags", "origin", m["commit"]], timeout=600)
        # No -l option: blob size lookup would lazily fetch actual blobs.
        output = git(["-C", str(target), "ls-tree", "-r", "-t", "-z", "--full-tree", m["commit"]], timeout=300).stdout
        entries = []
        for row in output.split(b"\0"):
            if not row:
                continue
            fields, path = row.split(b"\t", 1)
            mode, kind, object_sha = fields.decode().split()
            name = path.decode("utf-8")
            collect.safe_path(name)
            entries.append({"path": name, "mode": mode, "type": kind, "sha": object_sha})
        before = len(m["tree"])
        m.update(tree=entries, tree_truncated=False, tree_originally_truncated=True,
                 tree_completion={"method": "bare blob-filtered public Git metadata; no checkout or source execution",
                                  "source_commit": m["commit"], "original_entries": before,
                                  "complete_entries": len(entries), "completed_at": collect.now()})
        m.pop("_tree_index", None)
        collect.write_json(file, m)
        result = {"repository": repo, "commit": m["commit"], "status": "tree-recovered",
                  "original_entries": before, "complete_entries": len(entries),
                  "skill_paths_found": sum(e["type"] == "blob" and Path(e["path"]).name.lower() == "skill.md" for e in entries),
                  "source_code_executed": False, "checked_out": False}
    except (AssertionError, RuntimeError, ValueError, UnicodeError, subprocess.SubprocessError) as error:
        result = {"repository": repo, "commit": m["commit"], "status": "tree-recovery-incomplete",
                  "error_type": type(error).__name__, "error": str(error)[:180]}
    collect.write_json(collect.OUT / "tree-recovery" / (collect.sha((repo + m["commit"]).encode()) + ".json"), result)
    collect.report(result)
