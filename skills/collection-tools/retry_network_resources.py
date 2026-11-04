"""One finite retry of actual network gaps, retaining prior failure evidence.

Only fetch fixed public source blobs. Do not execute downloaded helpers, obtain
model weights, buy services, or replace source-authored missing files.
"""
import concurrent.futures
import json
import re

import collect

tasks = []
for file in (collect.OUT / "records").glob("*.json"):
    record = json.loads(file.read_text())
    gaps = [g for g in record.get("missing_resources", [])
            if re.fullmatch(r"source_curl_exit_(?:16|28|35|56)", g.get("reason", "")) or g.get("reason") == "source_network_error"]
    if gaps and record.get("source_type") != "marketplace-package" and record.get("path"):
        tasks.append((file, record, gaps))


def retry(task):
    file, original, gaps = task
    results = []
    try:
        m = collect.metadata(original["repository"], original["source_commit"])
        m = collect.ensure_requested_paths(m, [g["path"] for g in gaps])
        index = collect.tree_index(m)
        for gap in gaps:
            path = gap["path"]
            result = {"source_path": path, "previous_reason": gap["reason"]}
            try:
                item = index["by_path"][path]
                assert item["type"] == "blob" and item.get("mode") != "120000"
                if item.get("size", 0) > 8 * 1024 * 1024 or re.search(r"\.(?:safetensors|ckpt|pt|pth|gguf|onnx)$", path, re.I):
                    raise ValueError("large-or-model-resource-not-downloaded")
                lp = collect.nearest_license(path, m["tree"], index)
                within = collect.PurePosixPath(path).is_relative_to(collect.PurePosixPath(original["source_path"]).parent)
                if lp != original.get("source_license_path") or lp is None and not within:
                    assert collect.permit_snapshot(m, path, {})[0], "resource-license-review"
                data = collect.raw(m["repository"], m["commit"], path)
                collect.verify_blob(data, item["sha"])
                if data.startswith(b"version https://git-lfs.github.com/spec/v1"):
                    raise ValueError("git-lfs-payload-needs-separate-resolution")
                latest = json.loads(file.read_text())
                unit = latest.get("source_root") or latest["path"][:-len(latest["source_path"])]
                target = collect.ROOT / unit / collect.safe_path(path)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(data)
                entry = {"source_path": path, "sha256": collect.sha(data), "source_git_blob_sha": item["sha"],
                         "source_git_mode": item.get("mode"), "bytes": len(data)}
                latest["resource_files"] = [r for r in latest.get("resource_files", []) if r["source_path"] != path] + [entry]
                latest["missing_resources"] = [r for r in latest["missing_resources"] if r != gap]
                latest.setdefault("resource_retry_history", []).append({"path": path, "previous_reason": gap["reason"], "resolved_at": collect.now()})
                if not latest["missing_resources"]:
                    latest["status"] = "collected"
                collect.write_json(file, latest)
                result.update(state="original-resource-restored", sha256=entry["sha256"])
            except (KeyError, OSError, ValueError, RuntimeError, AssertionError, collect.subprocess.SubprocessError) as error:
                result.update(state="still-pending", reason=str(error)[:150])
            results.append(result)
    except (KeyError, ValueError, RuntimeError, collect.subprocess.SubprocessError) as error:
        results.append({"state": "source-context-unavailable", "reason": str(error)[:150]})
    key = collect.sha(original["id"].encode())
    collect.write_json(collect.OUT / "network-resource-retries" / (key + ".json"),
                       {"record_id": original["id"], "checked_at": collect.now(), "attempts": results, "third_party_execution": False})
    collect.report({"network_retry_source": original["repository"], "restored": sum(r["state"] == "original-resource-restored" for r in results), "attempted": len(results)})


collect.report({"finite_retry_source_records": len(tasks), "resource_gaps": sum(len(t[2]) for t in tasks)})
with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
    list(pool.map(retry, tasks))
