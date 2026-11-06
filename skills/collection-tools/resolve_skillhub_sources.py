"""Resolve discovered public SkillHub entries, preserving permission/access gaps.

Only GET public metadata/files/packages. Never purchase, authenticate, install,
or execute source code. An accessible ZIP is not itself permission to archive it.
"""
import concurrent.futures
import argparse
import io
import json
import re
import subprocess
import sys
import threading
import time
import urllib.parse
import zipfile

import collect

BASE = "https://api.skillhub.cn"
STOP = threading.Event()
CACHE = collect.ROOT / "var/research/2026-11-04/market-pages"
PROGRESS = collect.OUT / "market-source-resolution"
LICENSE_RULES = "2026-11-05-explicit-license-name-v2"


def get(url):
    cache = CACHE / (collect.sha(url.encode()) + ".public-response")
    if cache.exists():
        return cache.read_bytes()
    if STOP.is_set():
        raise RuntimeError("provider-limit-stop")
    for attempt in range(2):
        p = subprocess.run(["curl", "--silent", "--show-error", "--location", "--connect-timeout", "8", "--max-time", "20",
                            "--max-filesize", str(8 * 1024 * 1024), "--write-out", "\n%{http_code}", url],
                           capture_output=True, timeout=28)
        body, _, status = p.stdout.rpartition(b"\n")
        if attempt == 0 and (p.returncode in (6, 7, 28, 35, 52, 56) or status.startswith(b"5")):
            time.sleep(1)
            continue
        break
    if status == b"429":
        STOP.set()
    if p.returncode or status != b"200":
        raise RuntimeError("public-http-" + status.decode(errors="replace") + ":curl" + str(p.returncode))
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_bytes(body)
    time.sleep(1)
    return body


def permission(archive, skill_paths):
    for path in skill_paths:
        declaration = collect.frontmatter(archive.read(path).decode("utf-8-sig")).get("license", "")
        if re.search("proprietary|all rights reserved", declaration, re.I):
            return None, None
    for path in archive.namelist():
        if collect.PurePosixPath(path).name.lower() not in collect.LICENSE_NAMES:
            continue
        text = archive.read(path).decode(errors="replace")
        if "Permission is hereby granted, free of charge" in text:
            return "MIT", path
        if "Apache License" in text and "Version 2.0" in text:
            return "Apache-2.0", path
    if len(skill_paths) == 1:
        declaration = collect.frontmatter(archive.read(skill_paths[0]).decode("utf-8-sig")).get("license", "")
        normalized = collect.normalize_declared_license(declaration)
        if normalized:
            return normalized, skill_paths[0]
    return None, None


def resolve(item):
    key = item["namespace"] + "/" + item["slug"]
    observed = item.get("observed_version")
    legacy = PROGRESS / (collect.sha(key.encode()) + ".json")
    if legacy.exists():
        old = json.loads(legacy.read_text())
        terminal = old.get("state") in ("original-archived", "paid-listing-only") or old.get("state") == "metadata-only-permission-gap" and old.get("license_rules") == LICENSE_RULES
        if old.get("version") == observed and terminal:
            return
    checkpoint = PROGRESS / (collect.sha((key + "@" + str(observed or "latest")).encode()) + ".json")
    if checkpoint.exists():
        old = json.loads(checkpoint.read_text())
        if old.get("state") in ("original-archived", "paid-listing-only") or old.get("state") == "metadata-only-permission-gap" and old.get("license_rules") == LICENSE_RULES:
            return
    row = {"source": key, "checked_at": collect.now(), "automatic_execution": False, "license_rules": LICENSE_RULES}
    try:
        ns = urllib.parse.urlencode({"namespace": item["namespace"]})
        root = BASE + "/api/v1/skills/" + urllib.parse.quote(item["slug"], safe="")
        detail = json.loads(get(root + "?" + ns))
        version = observed or detail.get("latestVersion", {}).get("version")
        assert version, "No published version"
        row["version"] = version
        pricing = item.get("channel_pricing") or detail.get("pricing")
        if pricing and str(pricing.get("price", "0")) not in ("0", "0.00", "0.0", "", "None"):
            row.update(state="paid-listing-only", pricing=pricing)
            collect.write_json(checkpoint, row)
            return
        params = urllib.parse.urlencode({"namespace": item["namespace"], "version": version})
        files = json.loads(get(root + "/files?" + params)).get("files", [])
        paths = [f["path"] for f in files if collect.PurePosixPath(f["path"]).name.lower() == "skill.md"]
        row["confirmed_skill_paths"] = paths
        if not paths:
            row["state"] = "no-public-SKILL.md-confirmed"
            collect.write_json(checkpoint, row)
            return
        download = BASE + "/api/v1/download?" + urllib.parse.urlencode({"slug": item["slug"], "namespace": item["namespace"], "version": version})
        data = get(download)
        archive = zipfile.ZipFile(io.BytesIO(data))
        assert sum(i.file_size for i in archive.infolist()) <= 64 * 1024 * 1024
        for info in archive.infolist():
            collect.safe_path(info.filename)
            assert info.file_size <= 8 * 1024 * 1024
        identity, evidence = permission(archive, paths)
        if identity:
            package = CACHE / (collect.sha(data) + ".zip")
            package.write_bytes(data)
            descriptor = {"repository": "skillhub.cn/" + key, "publisher": item["namespace"],
                          "name": item["name"], "version": version,
                          "source_url": "https://skillhub.cn/skills/" + item["slug"] + "?" + ns,
                          "download_url": download, "archive_cache": str(package.relative_to(collect.ROOT)),
                          "license": identity, "license_evidence": "source-package-license-or-frontmatter",
                          "license_evidence_url": root + "/file?" + urllib.parse.urlencode({"path": evidence, "version": version, "namespace": item["namespace"]}),
                          "provider_files": [{"path": f["path"], "sha256": f["sha256"], "size": f["size"]} for f in files if f.get("sha256")],
                          "discovery_origins": ["tencent-skillhub:" + q for q in item["discovery_queries"]]}
            descriptor_path = CACHE / (collect.sha(key.encode()) + ".descriptor.json")
            collect.write_json(descriptor_path, descriptor)
            subprocess.run([sys.executable, str(collect.Path(__file__).with_name("collect_market_package.py")), str(descriptor_path)], check=True)
            row.update(state="original-archived", license=identity)
        else:
            for path in paths:
                body = archive.read(path)
                fm = collect.frontmatter(body.decode("utf-8-sig"))
                repo = "skillhub.cn/" + key
                pinned = version + "@sha256:" + collect.sha(body)
                record_key = repo + "@" + pinned + "/" + path
                record = {"id": repo + "@" + pinned + ":" + path, "repository": repo,
                          "source_type": "marketplace-listing", "source_commit": pinned, "source_version": version,
                          "source_path": path, "source_url": "https://skillhub.cn/skills/" + item["slug"] + "?" + ns,
                          "name": fm.get("name") or item["name"], "description": collect.short_metadata_excerpt(fm.get("description", "")),
                          "description_is_short_metadata_excerpt": True, "retrieved_at": collect.now(),
                          "status": "metadata-only", "snapshot_limit": "license_requires_review", "license": None,
                          "license_evidence": "unconfirmed", "raw_source_readable": True, "sha256": collect.sha(body),
                          "declared_skill_license": fm.get("license"), "normalized_skill_license": collect.normalize_declared_license(fm.get("license")),
                          "candidate_categories": collect.classify(path, fm.get("name", "") + " " + fm.get("description", "")),
                          "missing_resources": [], "automatic_execution": False,
                          "discovery_origins": ["tencent-skillhub:" + q for q in item["discovery_queries"]]}
                collect.write_json(collect.OUT / "records" / (collect.sha(record_key.encode()) + ".json"), record)
            row["state"] = "metadata-only-permission-gap"
    except (OSError, ValueError, RuntimeError, AssertionError, KeyError, UnicodeError, zipfile.BadZipFile, subprocess.SubprocessError) as error:
        row.update(state="resolution-pending", reason=str(error)[:180])
    collect.write_json(checkpoint, row)
    collect.report({"market_source": key, "state": row["state"]})


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--queue", type=collect.Path, default=collect.OUT / "market-direct-candidate-queue.json")
parser.add_argument("--workers", type=int, default=2)
args = parser.parse_args()
items = json.loads(args.queue.read_text())
items.sort(key=lambda r: (not any(w in (r.get("name") or "") + r["slug"] for w in ("保研", "推免", "套磁", "baoyan", "taoci", "professor")), r["slug"]))
with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
    list(pool.map(resolve, items))
