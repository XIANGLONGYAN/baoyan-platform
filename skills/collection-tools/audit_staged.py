"""Check committed-candidate snapshots against original Git blobs, without execution."""
import hashlib
import json
from pathlib import Path
import subprocess
import io
import zipfile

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
package_skills = 0
lfs_payloads = 0
known_missing_lfs_payloads = 0


def staged_bytes(path):
    oid = staged.get(path)
    return subprocess.check_output(["git", "cat-file", "blob", oid], cwd=ROOT) if oid else None


for r in records:
    if r["status"] not in ("collected", "partial"):
        continue
    if r.get("source_type") == "https-snapshot":
        checked_skills += 1
        body = staged_bytes(r["path"])
        if body is None or hashlib.sha256(body).hexdigest() != r["sha256"]:
            issues.append({"id": r["id"], "issue": "https_snapshot_missing_or_changed"})
        continue
    if r.get("source_type") == "marketplace-package":
        package_skills += 1
        checked_skills += 1
        blob = staged_bytes(r["source_archive"])
        if blob is None or hashlib.sha256(blob).hexdigest() != r["source_package_sha256"]:
            issues.append({"id": r["id"], "issue": "original_package_not_staged_or_changed"})
            continue
        archive = zipfile.ZipFile(io.BytesIO(blob))
        for difference in r.get("provider_metadata_discrepancies", []):
            content = archive.read(difference["path"])
            if (difference["path"] != "_meta.json" or r["status"] != "partial"
                    or hashlib.sha256(content).hexdigest() != difference["archive_sha256"]
                    or str(json.loads(content).get("version")) != r["source_version"]):
                issues.append({"id": r["id"], "issue": "undeclared_or_invalid_distribution_metadata_discrepancy"})
        expected = archive.read(r["source_archive_member"])
        if staged_bytes(r["path"]) != expected or hashlib.sha256(expected).hexdigest() != r["sha256"]:
            issues.append({"id": r["id"], "issue": "package_skill_not_staged_or_changed"})
        if r.get("provider_sha256") and hashlib.sha256(expected).hexdigest() != r["provider_sha256"]:
            issues.append({"id": r["id"], "issue": "provider_skill_hash_mismatch"})
        for resource in r.get("resource_files", []):
            checked_resources += 1
            content = archive.read(resource["source_path"])
            local = resource.get("path") or r["source_root"] + resource["source_path"]
            digest = hashlib.sha256(content).hexdigest()
            if staged_bytes(local) != content or digest != resource["sha256"]:
                issues.append({"id": r["id"], "resource": resource["source_path"], "issue": "package_resource_changed_or_missing"})
            if resource.get("provider_sha256") and digest != resource["provider_sha256"]:
                issues.append({"id": r["id"], "resource": resource["source_path"], "issue": "provider_resource_hash_mismatch"})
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
        if resource.get("content_kind") == "git-lfs-pointer":
            payload = staged_bytes(resource.get("payload_path")) if resource.get("payload_path") else None
            declared_gap = r["status"] == "partial" and any(gap.get("path") == resource["source_path"] and gap.get("reason") == "git_lfs_payload_pending" for gap in r.get("missing_resources", []))
            if payload is None and declared_gap:
                known_missing_lfs_payloads += 1
            elif payload is None or hashlib.sha256(payload).hexdigest() != resource.get("lfs_oid_sha256"):
                issues.append({"id": r["id"], "resource": resource["source_path"], "issue": "lfs_payload_missing_or_changed"})
            else:
                lfs_payloads += 1

result = {"staged_records": len(records), "staged_skill_originals_checked": checked_skills,
          "marketplace_package_skills_checked": package_skills,
          "lfs_payloads_checked": lfs_payloads,
          "declared_missing_lfs_payloads": known_missing_lfs_payloads,
          "staged_resource_originals_checked": checked_resources, "issues": issues,
          "meaning": "Original-byte and presence check only; not a suitability or execution test.",
          "goal_complete": False}
print(json.dumps(result, ensure_ascii=False, indent=2))
if issues:
    raise SystemExit(1)
