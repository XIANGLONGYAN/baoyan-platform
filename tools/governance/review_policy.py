"""Read-only PR inventory and the narrow auto-merge eligibility policy.

The review controller must use a trusted copy from its own installation.
A PR's copy is informational and can never grant itself write permission.
"""
from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import PurePosixPath
import subprocess

REPO = "XIANGLONGYAN/baoyan-platform"
SAFE_STYLES = frozenset({
    "frontend/src/app/landing/cover.css",
    "frontend/src/app/landing/landing.css",
    "frontend/src/app/landing/profile-story.css",
    "frontend/src/app/landing/scenes.css",
})


def risk(files, expected_count):
    """A move, deletion, binary or missing diff always needs a person."""
    if not files or len(files) != expected_count or len(files) > 10:
        return "manual", "文件清单不完整或改动范围较大"
    kinds = set()
    total = 0
    for change in files:
        name = change.get("filename", "")
        path = PurePosixPath(name)
        if (not name or path.is_absolute() or ".." in path.parts or name != str(path)
                or change.get("status") not in {"added", "modified"} or change.get("previous_filename")
                or not change.get("patch") or not isinstance(change.get("changes"), int)):
            return "manual", "存在删除、移动、二进制或无法确认的变更"
        total += change["changes"]
        if (name.startswith(("docs/frontend-review/", "docs/reports/")) and path.suffix == ".md"
                and path.name not in {"AGENTS.md", "SKILL.md"}):
            kinds.add("docs")
        elif name in SAFE_STYLES:
            kinds.add("style")
        else:
            return "manual", "含业务、基础设施、工程规则或未分类文件"
    if total > 200 or len(kinds) != 1 or len({f["filename"] for f in files}) != len(files):
        return "manual", "变更超过 200 行或跨类型"
    return "low", "小范围展示样式" if "style" in kinds else "普通文档"


def automatic(pr, files, verdict):
    """Additional restriction after CI, version, review coverage and peer checks."""
    return (pr.get("state") == "open" and not pr.get("draft", True)
            and pr.get("base", {}).get("ref") == "main"
            and pr.get("rebaseable") is True
            and (pr.get("head", {}).get("repo") or {}).get("full_name") == REPO
            and verdict.get("decision") == "approve" and verdict.get("review_complete") is True
            and verdict.get("needs_runtime_validation") is False and verdict.get("findings") == []
            and risk(files, pr.get("changed_files"))[0] == "low")


def query(endpoint):
    result = subprocess.check_output(["gh", "api", "--paginate", "--slurp", f"repos/{REPO}/{endpoint}"],
                                     text=True, timeout=60)
    return [row for page in json.loads(result) for row in page]


def inventory():
    rows = []
    for item in query("pulls?state=open&per_page=100"):
        number = item["number"]
        pr = json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/pulls/{number}"],
                                                text=True, timeout=30))
        if pr["state"] != "open":
            continue
        sha = pr["head"]["sha"]
        files = query(f"pulls/{number}/files?per_page=100")
        tier, reason = risk(files, pr.get("changed_files"))
        checks = Counter(check["conclusion"] or check["status"]
                         for check in json.loads(subprocess.check_output([
                             "gh", "api", f"repos/{REPO}/commits/{sha}/check-runs?per_page=100"
                         ], text=True, timeout=30))["check_runs"])
        current = json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/pulls/{number}"],
                                                      text=True, timeout=30))
        if current["state"] != "open":
            continue
        if current["head"]["sha"] != sha or current["base"]["sha"] != pr["base"]["sha"]:
            tier, reason = "manual", "提交发生变化，请重新核对"
        rows.append(dict(number=number, title=pr["title"], owner=pr["user"]["login"], head=sha,
                         base=pr["base"]["ref"], draft=pr["draft"], risk=tier, reason=reason,
                         checks=dict(checks), url=pr["html_url"]))
    return rows


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(inventory(), ensure_ascii=False, indent=2))
