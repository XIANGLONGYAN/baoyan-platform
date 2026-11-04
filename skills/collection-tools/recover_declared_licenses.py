"""Recover files with an explicit standard Skill license but no bundled license file."""
import concurrent.futures
import json

import collect

rows = []
for p in (collect.OUT / "records").glob("*.json"):
    r = json.loads(p.read_text())
    if r["status"] == "metadata-only" and collect.normalize_declared_license(r.get("declared_skill_license")) and not r.get("source_license_path"):
        rows.append(r)


def recover(r):
    try:
        m = collect.metadata(r["repository"], r["source_commit"])
        m = collect.ensure_requested_paths(m, [r["source_path"]])
        item = next(e for e in m["tree"] if e["path"] == r["source_path"])
        result = collect.snapshot(m, item, r.get("discovery_origins", []) + ["license-evidence-review:explicit-skill-frontmatter"])
        collect.report({"license_recovery": result["id"], "status": result["status"], "evidence": result.get("license_evidence")})
    except (RuntimeError, ValueError, StopIteration, collect.subprocess.SubprocessError) as error:
        collect.report({"license_recovery": r["id"], "error": str(error)[:140]})


with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
    list(pool.map(recover, rows))
collect.summarize()
