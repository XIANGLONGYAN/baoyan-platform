"""Review available descriptors outside name-based selection without a new crawl.

This finite closure pass states its boundary explicitly: an unrelated unit name
with no locally captured body is unreviewed, never evidence of global absence.
It does not fetch the entire unrelated software ecosystem or rank its quality.
"""
import concurrent.futures
import json
from collections import Counter

import collect


def scan(file):
    manifest = json.loads(file.read_text())
    if manifest.get("status") != "processed" or not manifest.get("unprocessed_paths"):
        return None
    repo, commit = manifest["repository"], manifest["commit"]
    if repo.startswith("gitee.com/"):
        return None
    counts = Counter()
    discovered = []
    m = None
    for path in manifest["unprocessed_paths"]:
        body_file = collect.CACHE / "blobs" / collect.sha((repo + "@" + commit + "/" + path).encode())
        if not body_file.is_file():
            counts["no-name-signal-body-not-captured"] += 1
            continue
        try:
            fm = collect.frontmatter(body_file.read_bytes().decode("utf-8-sig"))
            categories = collect.classify(path, fm.get("name", "") + " " + fm.get("description", ""))
            if not categories:
                counts["cached-name-and-description-no-task-signal"] += 1
                continue
            if m is None:
                m = collect.metadata(repo, commit)
            item = collect.tree_index(m)["by_path"][path]
            row = collect.snapshot(m, item, ["closure:cached-descriptor-review"])
            counts[row["status"]] += 1
            discovered.append({"id": row["id"], "status": row["status"]})
        except (OSError, RuntimeError, ValueError, KeyError, UnicodeError) as error:
            counts["descriptor-review-failed"] += 1
            discovered.append({"source_path": path, "error": str(error)[:180]})
    result = {"repository": repo, "source_commit": commit, "checked_at": collect.now(),
              "source_manifest": str(file.relative_to(collect.ROOT)), "counts": dict(counts),
              "new_candidate_records": discovered,
              "boundary": "All listed unit names covered by selection; only locally captured unmatched bodies receive this extra description check. Uncaptured unrelated names remain unreviewed bodies, not proof of irrelevance.",
              "third_party_execution": False}
    key = collect.sha((repo + "@" + commit).encode())
    collect.write_json(collect.OUT / "descriptor-closure" / (key + ".json"), result)
    return result


files = sorted((collect.OUT / "repositories").glob("*.json"))
with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
    results = [r for r in pool.map(scan, files) if r]
counts = Counter()
for r in results:
    counts.update(r["counts"])
collect.write_json(collect.OUT / "DESCRIPTOR-CLOSURE.json", {
    "checked_at": collect.now(), "source_version_receipts": len(results), "occurrence_counts": dict(counts),
    "not_a_full_body_crawl": True, "unreviewed_body_boundary_explicit": True,
    "source_originals_deleted": 0, "scope": "Candidate query and name selection plus available descriptor review"})
collect.report({"source_versions": len(results), "counts": dict(counts)})
