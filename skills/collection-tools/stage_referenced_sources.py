"""Stage the exact immutable-source paths referenced by staged acquisition records."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "skills/collections/2026-11-04/"
entries = []
staged_objects = {}
for item in subprocess.check_output(["git", "ls-files", "--stage", "-z"], cwd=ROOT).split(b"\0"):
    if item:
        fields, path = item.split(b"\t", 1)
        staged_objects[path.decode()] = (fields.split()[0].decode(), fields.split()[1].decode())
        if path.startswith((PREFIX + "records/").encode()) and path.endswith(b".json"):
            entries.append((path.decode(), fields.split()[1].decode()))
request = "".join(oid + "\n" for _, oid in entries).encode()
data = subprocess.run(["git", "cat-file", "--batch"], input=request, capture_output=True, check=True, cwd=ROOT).stdout
offset = 0
paths = set()
missing = []
expected = {}
for filename, _ in entries:
    newline = data.index(b"\n", offset)
    size = int(data[offset:newline].split()[2])
    r = json.loads(data[newline+1:newline+1+size])
    offset = newline + size + 2
    if r["status"] not in ("collected", "partial") or not r.get("path"):
        continue
    required = [r["path"]]
    expected[r["path"]] = r.get("source_git_blob_sha")
    if r.get("source_archive"):
        required.append(r["source_archive"])
    if r.get("case_variant_archive"):
        required.append(r["case_variant_archive"])
    unit = r.get("source_root") or r["path"][:-len(r["source_path"])]
    if r.get("source_license_path"):
        required.append(unit + r["source_license_path"])
    if (ROOT / (unit + "NOTICE")).is_file():
        required.append(unit + "NOTICE")
    for resource in r.get("resource_files", []):
        local = resource.get("path") or unit + resource["source_path"]
        required.append(local)
        expected[local] = resource.get("source_git_blob_sha")
        if resource.get("payload_path"):
            required.append(resource["payload_path"])
        if resource.get("source_archive"):
            required.append(resource["source_archive"])
    for path in required:
        assert path.startswith(PREFIX), "Acquired source path escaped collection"
        if (ROOT / path).is_file():
            paths.add(path)
        else:
            missing.append(path)
if missing:
    print(json.dumps({"missing_source_files": missing[:20], "missing_count": len(missing)}, ensure_ascii=False))
    raise SystemExit(1)
spec = ROOT / "var/research/2026-11-04/staged-source-paths.bin"
spec.write_bytes(b"".join(p.encode() + b"\0" for p in sorted(paths)))
# Passing ~100k literal pathspecs to git add repeatedly spends minutes matching
# every path against the index. Reuse verified immutable entries and add only
# missing/different source objects. --no-filters also prevents source attributes
# from changing archived bytes. The independent staged audit verifies results.
pending = [p for p in sorted(paths) if p not in staged_objects or expected.get(p) is None or staged_objects[p][1] != expected[p]]
updates = []
for start in range(0, len(pending), 256):
    batch = pending[start:start+256]
    ids = subprocess.check_output(["git", "hash-object", "-w", "--no-filters", "--", *batch], cwd=ROOT).decode().splitlines()
    assert len(ids) == len(batch)
    for path, oid in zip(batch, ids):
        assert expected.get(path) in (None, oid), "Source bytes mismatch before staging: " + path
        mode = staged_objects.get(path, ("100644", None))[0]
        if staged_objects.get(path) != (mode, oid):
            updates.append((mode + " " + oid + "\t" + path).encode() + b"\0")
if updates:
    subprocess.run(["git", "update-index", "--add", "-z", "--index-info"], input=b"".join(updates), cwd=ROOT, check=True)
print(json.dumps({"staged_record_snapshot": len(entries), "source_paths_verified_or_staged": len(paths),
                  "source_objects_added_or_updated": len(pending)}, ensure_ascii=False))
