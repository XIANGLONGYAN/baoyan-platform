"""Reclaim local collection storage without deleting source paths or bytes.

macOS clonefile creates independent copy-on-write files, not hard links. Cache
JSON compaction preserves all fields and an exact gzipped pre-compaction copy.
"""
import ctypes
import gzip
import hashlib
import json
import os
import tempfile
from collections import Counter
from pathlib import Path

import collect

lib = ctypes.CDLL("/usr/lib/libSystem.B.dylib", use_errno=True)
clone = lib.clonefile
clone.argtypes = (ctypes.c_char_p, ctypes.c_char_p, ctypes.c_int)
clone.restype = ctypes.c_int
with tempfile.TemporaryDirectory(prefix="skill-cow-check-") as folder:
    source, copy = Path(folder) / "source", Path(folder) / "copy"
    source.write_bytes(b"original")
    assert clone(os.fsencode(source), os.fsencode(copy), 0) == 0
    source.write_bytes(b"changed")
    assert copy.read_bytes() == b"original", "Storage clone must isolate later edits"

counts = Counter()
before = os.statvfs(collect.ROOT).f_bavail * os.statvfs(collect.ROOT).f_frsize
backup = collect.CACHE / "original-json-gzip"
for file in sorted((collect.CACHE / "repos").glob("*.json")):
    if file.stat().st_size < 1024 * 1024:
        continue
    raw = file.read_bytes()
    parsed = json.loads(raw)
    compact = json.dumps(parsed, ensure_ascii=False, separators=(",", ":")).encode() + b"\n"
    if len(compact) >= len(raw):
        continue
    backup.mkdir(exist_ok=True)
    digest = hashlib.sha256(raw).hexdigest()
    original = backup / (digest + ".json.gz")
    if not original.exists():
        with gzip.open(original, "wb", compresslevel=1) as stream:
            stream.write(raw)
    assert json.loads(compact) == parsed
    temporary = file.with_suffix(".compact.tmp")
    temporary.write_bytes(compact)
    temporary.replace(file)
    counts["cache_json_files_compacted"] += 1
    counts["cache_json_whitespace_bytes_removed"] += len(raw) - len(compact)
    collect.report({"cache_json_compacted": file.name, "saved_bytes_before_backup": len(raw) - len(compact)})

canonical = {}
visited = set()
receipt_file = collect.CACHE / "cow-storage-receipts.json"
receipts = json.loads(receipt_file.read_text()) if receipt_file.exists() else {}


def add(file, digest):
    if not digest or str(file) in visited:
        return
    visited.add(str(file))
    if not file.is_file() or file.is_symlink() or file.stat().st_size < 4096:
        return
    stat = file.stat()
    signature = [stat.st_ino, stat.st_size, stat.st_mtime_ns]
    if digest not in canonical:
        if collect.sha(file.read_bytes()) == digest:
            canonical[digest] = file
        return
    if receipts.get(str(file)) == signature:
        return
    source = canonical[digest]
    if file == source or collect.sha(file.read_bytes()) != digest:
        return
    temporary = file.with_name(file.name + f".cow-{os.getpid()}.tmp")
    if clone(os.fsencode(source), os.fsencode(temporary), 0):
        counts["clone_unavailable_for_file"] += 1
        return
    if collect.sha(temporary.read_bytes()) != digest:
        temporary.unlink()
        counts["clone_source_changed_skipped"] += 1
        return
    temporary.replace(file)
    final = file.stat()
    receipts[str(file)] = [final.st_ino, final.st_size, final.st_mtime_ns]
    counts["independent_cow_files"] += 1
    counts["logical_duplicate_bytes_shared"] += final.st_size


for number, metadata in enumerate(sorted((collect.OUT / "records").glob("*.json")), 1):
    row = json.loads(metadata.read_text())
    if row.get("path"):
        add(collect.ROOT / row["path"], row.get("sha256"))
        key = row["repository"] + "@" + row["source_commit"] + "/" + row["source_path"]
        add(collect.CACHE / "blobs" / collect.sha(key.encode()), row.get("sha256"))
        root = row.get("source_root") or row["path"][:-len(row["source_path"])]
        for resource in row.get("resource_files", []):
            add(collect.ROOT / (resource.get("path") or root + resource["source_path"]), resource.get("sha256"))
            key = row["repository"] + "@" + row["source_commit"] + "/" + resource["source_path"]
            add(collect.CACHE / "blobs" / collect.sha(key.encode()), resource.get("sha256"))
    if number % 5000 == 0:
        collect.write_json(receipt_file, receipts)
        collect.report({"storage_records_checked": number, **dict(counts)})
collect.write_json(receipt_file, receipts)
after = os.statvfs(collect.ROOT).f_bavail * os.statvfs(collect.ROOT).f_frsize
report = {"checked_at": collect.now(), "counts": dict(counts), "free_bytes_before": before,
          "free_bytes_after": after, "source_paths_deleted": 0, "source_bytes_modified": 0,
          "storage_semantics": "Independent APFS copy-on-write files; edit isolation verified. Not hard links.",
          "cache_original_json_backups": "Ignored collection-cache/original-json-gzip, original content SHA256 in filename"}
collect.write_json(collect.OUT / "STORAGE-COMPACTION.json", report)
collect.report(report)
