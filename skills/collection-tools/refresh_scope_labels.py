"""Correct task labels without deleting any acquired source or ranking quality."""
import json

import collect

counts = {"refreshed": 0, "no_task_mapping_yet": 0, "original_files_deleted": 0}
for path in (collect.OUT / "records").glob("*.json"):
    r = json.loads(path.read_text())
    if r.get("source_git_mode") == "120000":
        continue
    try:
        cache = collect.CACHE / 'blobs' / collect.sha((r['repository'] + '@' + r['source_commit'] + '/' + r['source_path']).encode())
        source = collect.ROOT / r['path'] if r.get('path') else cache
        if not source.is_file():
            continue
        data = source.read_bytes()
        fm = collect.frontmatter(data.decode("utf-8-sig"))
        categories = collect.classify(r["source_path"], fm.get("name", "") + " " + fm.get("description", ""),
                                      r["repository"].lower() in collect.DOMAIN_REPOS)
        r["candidate_categories"] = categories
        r["scope_label_version"] = "unit-name-and-description-v3"
        r["scope_relation"] = "task-mapped-candidate" if categories else "unmapped-candidate-retained"
        r["scope_mapping_evidence"] = "Existing Skill unit name and frontmatter; archive wrapper directories excluded."
        collect.write_json(path, r)
        counts["refreshed"] += 1
        counts["no_task_mapping_yet"] += not bool(categories)
    except (RuntimeError, ValueError, UnicodeError):
        pass
collect.write_json(collect.OUT / "scope-label-refresh.json", counts)
collect.report(counts)
