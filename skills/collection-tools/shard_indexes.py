"""Split complete generated frozen indexes into GitHub-sized searchable parts.

All rows, order and duplicate source versions remain present. Individual record
objects remain the authoritative full metadata. No source original is removed.
"""
import csv
import hashlib
import io
import json

import collect

LIMIT = 20 * 1024 * 1024
destination = collect.OUT / "indexes/frozen"
destination.mkdir(parents=True, exist_ok=True)
entries = []


def emit(kind, number, body, count):
    name = f"{number:04d}.{kind}"
    target = destination / name
    target.write_bytes(body)
    entries.append({"format": kind, "path": str(target.relative_to(collect.OUT)),
                    "rows": count, "bytes": len(body), "sha256": hashlib.sha256(body).hexdigest()})


for kind, filename in (("jsonl", "STAGED-INDEX.jsonl"), ("csv", "STAGED-INDEX.csv")):
    number, count, buffer = 1, 0, bytearray()
    source = collect.OUT / filename
    if kind == "jsonl":
        with source.open("rb") as stream:
            for line in stream:
                if count and len(buffer) + len(line) > LIMIT:
                    emit(kind, number, buffer, count)
                    number, count, buffer = number + 1, 0, bytearray()
                buffer.extend(line)
                count += 1
    else:
        def csv_line(values):
            text = io.StringIO(newline="")
            csv.writer(text).writerow(values)
            return text.getvalue().encode("utf-8")
        with source.open(encoding="utf-8-sig", newline="") as stream:
            reader = csv.reader(stream)
            header = b"\xef\xbb\xbf" + csv_line(next(reader))
            buffer.extend(header)
            for row in reader:
                line = csv_line(row)
                if count and len(buffer) + len(line) > LIMIT:
                    emit(kind, number, buffer, count)
                    number, count, buffer = number + 1, 0, bytearray(header)
                buffer.extend(line)
                count += 1
    if count:
        emit(kind, number, buffer, count)
summary = json.loads((collect.OUT / "STAGED-SUMMARY.json").read_text())
for kind in ("jsonl", "csv"):
    assert sum(e["rows"] for e in entries if e["format"] == kind) == summary["staged_record_count"]
manifest = {"generated_at": collect.now(), "record_count": summary["staged_record_count"],
            "input_record_object_ids_sha256": summary["input_record_object_ids_sha256"],
            "shards": entries, "duplicates_retained": True, "source_originals_deleted": 0}
collect.write_json(collect.OUT / "INDEX-MANIFEST.json", manifest)
lines = ["# 完整固定索引", "", f"共 {manifest['record_count']} 条来源记录。CSV和JSONL为同一份完整索引的两种格式；每种格式的所有分片合起来才是完整集合，行顺序、来源与重复项全部保留。", "",
         "每片不超过约20MiB，避免GitHub单文件限制。完整元数据在record_file对应的records文件中。", "",
         "| 文件 | 记录行数 | 字节数 |", "| --- | ---: | ---: |"]
for e in entries:
    lines.append(f"| [{e['path']}]({e['path']}) | {e['rows']} | {e['bytes']} |")
lines += ["", "[清单和SHA256](INDEX-MANIFEST.json) · [按保研操作浏览](BROWSE.md) · [保研专用入口](BAOYAN-DIRECT.md)", "",
          "本地单文件INDEX.csv、index.jsonl、STAGED-INDEX系列仅为可再生的便捷导出；Git归档使用本清单中的完整分片，二者不计作额外Skill。"]
(collect.OUT / "INDEX.md").write_text("\n".join(lines) + "\n")
collect.report({"frozen_records": manifest["record_count"], "shards": len(entries), "source_originals_deleted": 0})
