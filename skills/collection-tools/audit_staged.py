"""Check committed-candidate snapshots against original Git blobs, without execution."""
import hashlib
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
BASE = "skills/collections/2026-11-04/"
staged = {}
for entry in subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=ROOT).split(b"\0"):
    if entry:
        fields, path = entry.split(b"\t", 1)
        staged[path.decode()] = fields.split()[1].decode()
paths = sorted(p for p in staged if p.startswith(BASE + "records/") and p.endswith(".json"))
payload = "".join(staged[p] + "\n" for p in paths).encode()
data = subprocess.run(["git", "cat-file", "--batch"], input=payload, capture_output=True, check=True, cwd=ROOT).stdout
cursor = 0
records = []
for path in paths:
    newline = data.index(b"\n", cursor)
    header = data[cursor:newline].split()
    size = int(header[2])
    start = newline + 1
    records.append(json.loads(data[start:start+size]))
    cursor = start + size + 1

cache = {}
issues = []
checked_skills = 0
checked_resources = 0
for r in records:
    if r["status"] not in ("collected", "partial"):
        continue
    key = r["repository"].lower().replace("/", "--")
    if key not in cache:
        file = ROOT / "var/research/2026-11-04/collection-cache/repos" / (key + ".json")
        meta = json.loads(file.read_text()) if file.exists() else {}
        cache[key] = (meta.get("commit"), {e["path"]: e.get("sha") for e in meta.get("tree", [])})
    commit, tree = cache[key]
    expected = r.get("source_git_blob_sha") or (tree.get(r["source_path"]) if commit == r["source_commit"] else None)
    if not expected or staged.get(r["path"]) != expected:
        issues.append({"id": r["id"], "issue": "skill_blob_not_staged_or_not_original"})
    checked_skills += 1
    unit = r.get("source_root") or r["path"][:-len(r["source_path"])]
    license_path = r.get("source_license_path")
    if license_path and unit + license_path not in staged:
        issues.append({"id": r["id"], "issue": "license_not_staged"})
    for resource in r.get("resource_files", []):
        original = resource.get("source_git_blob_sha") or (tree.get(resource["source_path"]) if commit == r["source_commit"] else None)
        resource_path = resource.get("path") or unit + resource["source_path"]
        if not original or staged.get(resource_path) != original:
            issues.append({"id": r["id"], "resource": resource["source_path"], "issue": "resource_not_staged_or_not_original"})
        checked_resources += 1

result = {"staged_records": len(records), "staged_skill_originals_checked": checked_skills,
          "staged_resource_originals_checked": checked_resources, "issues": issues,
          "meaning": "Original-byte and presence check only; not a suitability or execution test.",
          "goal_complete": False}
print(json.dumps(result, ensure_ascii=False, indent=2))
if issues:
    raise SystemExit(1)
