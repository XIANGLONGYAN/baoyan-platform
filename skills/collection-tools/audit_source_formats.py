"""Describe acquired source formats and unresolved pointers; never execute them.

This is separate from the byte audit: an exact original can still be a pointer,
or lack standard frontmatter. Preserve acquired files and report the distinction.
"""
import json
import re
from collections import Counter

import collect

counts = Counter()
findings = []
resource_findings = []
seen_resources = set()
paths = list((collect.OUT / "records").glob("*.json"))
for path in paths:
    r = json.loads(path.read_text())
    if r["status"] not in ("collected", "partial") or not r.get("path"):
        continue
    file = collect.ROOT / r["path"]
    try:
        raw = file.read_bytes()
        text = raw.decode("utf-8-sig")
        body = text.strip()
        if body.startswith("version https://git-lfs.github.com/spec/v1"):
            kind = "git-lfs-pointer-not-instructions"
        elif len(body) < 4096 and "\n" not in body and re.fullmatch(r"[^\s]+[\\/]SKILL\.md", body, re.I):
            kind = "literal-path-pointer-not-instructions"
        elif not text.startswith("---"):
            kind = "source-without-standard-frontmatter"
        else:
            fm = collect.frontmatter(text)
            kind = "frontmatter-name-and-description" if fm.get("name") and fm.get("description") else "frontmatter-fields-missing"
        counts[kind] += 1
        if "pointer" in kind:
            findings.append({"id": r["id"], "kind": kind, "path": r["path"], "sha256": collect.sha(raw),
                             "source_url": r["source_url"], "next_action": "Resolve real tracked target before treating as instruction content"})
        unit = r.get("source_root") or r["path"][:-len(r["source_path"])]
        for resource in r.get("resource_files", []):
            local = resource.get("path") or unit + resource["source_path"]
            if local in seen_resources:
                continue
            seen_resources.add(local)
            with (collect.ROOT / local).open("rb") as stream:
                head = stream.read(512)
            if head.startswith(b"version https://git-lfs.github.com/spec/v1"):
                resource_findings.append({"record_id": r["id"], "path": local,
                                          "source_path": resource["source_path"], "kind": "git-lfs-pointer-not-resource-payload"})
    except (OSError, UnicodeError, ValueError) as error:
        counts["read-or-decode-failed"] += 1
        findings.append({"id": r["id"], "kind": "format-check-failed", "error": type(error).__name__})
result = {"checked_at": collect.now(), "record_snapshot_count": len(paths), "format_counts": dict(counts),
          "pointer_findings": findings, "resource_pointer_findings": resource_findings,
          "raw_files_preserved": True, "quality_filtering_performed": False, "third_party_execution": False,
          "meaning": "Format evidence only. Missing frontmatter does not erase a source-authored file; pointers require resolution.",
          "goal_complete": False}
collect.write_json(collect.OUT / "FORMAT-AUDIT.json", result)
collect.report({k: v for k, v in result.items() if k not in ("pointer_findings", "resource_pointer_findings")})
collect.report({"skill_pointer_findings": len(findings), "resource_pointer_findings": len(resource_findings)})
