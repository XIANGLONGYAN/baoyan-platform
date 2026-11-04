"""Resolve small public reference payloads by their source Git LFS OID.

Keep original pointer bytes, save payloads separately, and do not use a checkout,
LFS hooks, source helpers, model weights, or third-party executables.
"""
import json
import re
import subprocess
import urllib.parse

import collect

audit = json.loads((collect.OUT / "FORMAT-AUDIT.json").read_text())
result = []
records = {r["id"]: (f, r) for f in (collect.OUT / "records").glob("*.json")
           if (r := json.loads(f.read_text())).get("resource_files")}
for item in audit["resource_pointer_findings"]:
    file, record = records[item["record_id"]]
    pointer = (collect.ROOT / item["path"]).read_text()
    digest = re.search(r"^oid sha256:([a-f0-9]{64})$", pointer, re.M).group(1)
    size = int(re.search(r"^size (\d+)$", pointer, re.M).group(1))
    row = {"record_id": item["record_id"], "source_path": item["source_path"], "oid_sha256": digest, "size": size}
    resource = next(r for r in record["resource_files"] if r["source_path"] == item["source_path"])
    resource.update(content_kind="git-lfs-pointer", lfs_oid_sha256=digest, lfs_payload_bytes=size)
    if size > 8 * 1024 * 1024 or re.search(r"\.(?:safetensors|ckpt|pth|pt|gguf|onnx|bin)$", item["source_path"], re.I):
        row["status"] = "large-or-model-resource-not-downloaded"
    else:
        url = "https://media.githubusercontent.com/media/" + record["repository"] + "/" + record["source_commit"] + "/" + urllib.parse.quote(item["source_path"])
        payload = collect.OUT / "lfs-payloads" / digest / collect.PurePosixPath(item["source_path"]).name
        try:
            if payload.exists():
                data = payload.read_bytes()
            else:
                p = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location", "--max-time", "35",
                                    "--max-filesize", str(8 * 1024 * 1024), url], capture_output=True, timeout=42)
                if p.returncode:
                    raise ValueError("public_lfs_download_failed:" + str(p.returncode))
                data = p.stdout
            assert len(data) == size and collect.sha(data) == digest, "Git LFS OID mismatch"
            payload.parent.mkdir(parents=True, exist_ok=True)
            payload.write_bytes(data)
            resource.update(payload_path=str(payload.relative_to(collect.ROOT)), payload_url=url,
                            payload_integrity_basis="source Git LFS pointer SHA256 and exact byte length")
            row["status"] = "payload-collected-and-oid-verified"
        except (ValueError, AssertionError, OSError, subprocess.SubprocessError) as error:
            row.update(status="payload-pending", reason=str(error)[:160])
    if not resource.get("payload_path"):
        record["status"] = "partial"
        record["missing_resources"].append({"path": item["source_path"], "reason": "git_lfs_payload_pending"})
    collect.write_json(file, record)
    result.append(row)
collect.write_json(collect.OUT / "LFS-RESOLUTION.json", {"updated_at": collect.now(), "items": result,
                   "pointer_files_preserved": True, "third_party_execution": False})
collect.report(result)
