"""Stage the exact immutable-source paths referenced by staged acquisition records."""
import json
from pathlib import Path
import subprocess

ROOT = Path(__file__).resolve().parents[2]
PREFIX = "skills/collections/2026-11-04/"
entries = []
for item in subprocess.check_output(["git", "ls-files", "--stage", "-z", PREFIX + "records/"], cwd=ROOT).split(b"\0"):
    if item:
        fields, path = item.split(b"\t", 1)
        if path.endswith(b".json"):
            entries.append((path.decode(), fields.split()[1].decode()))
request = "".join(oid + "\n" for _, oid in entries).encode()
data = subprocess.run(["git", "cat-file", "--batch"], input=request, capture_output=True, check=True, cwd=ROOT).stdout
offset = 0
paths = set()
missing = []
for filename, _ in entries:
    newline = data.index(b"\n", offset)
    size = int(data[offset:newline].split()[2])
    r = json.loads(data[newline+1:newline+1+size])
    offset = newline + size + 2
    if r["status"] not in ("collected", "partial") or not r.get("path"):
        continue
    required = [r["path"]]
    if r.get("source_archive"):
        required.append(r["source_archive"])
    unit = r.get("source_root") or r["path"][:-len(r["source_path"])]
    if r.get("source_license_path"):
        required.append(unit + r["source_license_path"])
    if (ROOT / (unit + "NOTICE")).is_file():
        required.append(unit + "NOTICE")
    for resource in r.get("resource_files", []):
        required.append(resource.get("path") or unit + resource["source_path"])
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
subprocess.run(["git", "--literal-pathspecs", "add", "-f", "--pathspec-from-file=" + str(spec), "--pathspec-file-nul"], cwd=ROOT, check=True)
print(json.dumps({"staged_record_snapshot": len(entries), "source_paths_staged": len(paths)}, ensure_ascii=False))
