"""Export indexes from the exact staged record objects, separate from live acquisition."""
import csv
import hashlib
import json
import subprocess

import collect

base = str(collect.OUT.relative_to(collect.ROOT)) + "/"
entries = []
for item in subprocess.check_output(["git", "ls-files", "--stage", "-z", base + "records/"]).split(b"\0"):
    if item:
        fields, path = item.split(b"\t", 1)
        if path.endswith(b".json"):
            entries.append((path.decode(), fields.split()[1].decode()))
payload = "".join(oid + "\n" for _, oid in entries).encode()
raw = subprocess.run(["git", "cat-file", "--batch"], input=payload, capture_output=True, check=True).stdout
offset = 0
records = []
for _, oid in entries:
    newline = raw.index(b"\n", offset)
    size = int(raw[offset:newline].split()[2])
    r = json.loads(raw[newline+1:newline+1+size])
    offset = newline + size + 2
    r["checkpoint_record_object"] = oid
    r["record_file"] = entries[len(records)][0]
    r["checkpoint_candidate_categories"] = collect.classify(r["source_path"], (r.get("name") or "") + " " + r.get("description", ""), r["repository"].lower() in collect.DOMAIN_REPOS)
    records.append(r)
index_fields = ("id", "name", "description", "status", "repository", "source_commit", "source_path",
                "source_url", "source_type", "license", "license_evidence", "path", "sha256",
                "checkpoint_candidate_categories", "checkpoint_record_object", "record_file")
(collect.OUT / "STAGED-INDEX.jsonl").write_text("".join(json.dumps({k: r[k] for k in index_fields if k in r}, ensure_ascii=False) + "\n" for r in records))


def cell(value):
    text = str(value if value is not None else "")
    return "'" + text if text.lstrip().startswith(("=", "+", "-", "@")) else text


with (collect.OUT / "STAGED-INDEX.csv").open("w", encoding="utf-8-sig", newline="") as file:
    writer = csv.writer(file)
    writer.writerow(["名称", "用途提示v3", "状态", "来源", "版本", "许可声明", "原文文件", "原始网址", "引用缺失", "备注"])
    for r in records:
        writer.writerow([cell(v) for v in [r.get("name") or r["source_path"], "; ".join(r["checkpoint_candidate_categories"]), r["status"], r["repository"], r["source_commit"], r.get("license"), r.get("path"), r["source_url"], len(r.get("missing_resources", [])), "用途仅粗提示，原始资料未去重或质量筛选"]])
summary = {"exported_at": collect.now(), "staged_record_count": len(records),
           "input_record_object_ids_sha256": hashlib.sha256(payload).hexdigest(),
           "saved_skill_originals": sum(r["status"] in ("collected", "partial") for r in records),
           "metadata_only": sum(r["status"] == "metadata-only" for r in records),
           "failed": sum(r["status"] == "acquisition-failed" for r in records),
           "index_layout": "Compact searchable fields; exact full metadata in record_file, pinned by checkpoint_record_object",
           "scope": "This staged snapshot only; live acquisition is larger and continues.", "goal_complete": False}
collect.write_json(collect.OUT / "STAGED-SUMMARY.json", summary)
collect.report(summary)
