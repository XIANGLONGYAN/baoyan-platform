"""Read-only, resumable source acquisition for the 2026-11-04 Skill collection.

Only this collector and the existing Skills CLI run. Downloaded skill scripts
are data; none are imported, installed, or executed. No model API is used.
"""
from __future__ import annotations

import argparse
import bisect
import concurrent.futures
from datetime import datetime, timezone
import hashlib
import itertools
import json
import os
from pathlib import Path, PurePosixPath
import posixpath
import re
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "skills/collections/2026-11-04"
CACHE = ROOT / "var/research/2026-11-04/collection-cache"
PRINT_LOCK = threading.Lock()
VERIFIED_BLOBS = None

CATEGORIES = {
    "information": r"保研|推免|通知|公告|search|monitor|scrap|crawl|web-research|news|fetch|browse|information",
    "profile": r"档案|画像|extraction|extract|knowledge|memory|notes|note-taking|profile|document-pars",
    "mentor": r"导师|院校|保研|推免|professor|mentor|advisor|admission|graduate|university",
    "outreach": r"套磁|邮件|outreach|taoci|email|mail-merge",
    "resume": r"简历|resume|curriculum-vitae|academic-cv|cv-writ",
    "application_writing": r"文书|写作|润色|陈述|研究计划|推荐信|personal-statement|research-proposal|application-(?:essay|letter|material|tracking)|recommendation|writing|coauthor|cover-letter|scholarship",
    "language": r"自我介绍|翻译|英语口语|英语面试|口语|translation|translat|english[ -](?:coach|speaking|practice|learning|interview)|language[ -]learn|speaking|presentation-coach|self-introduction",
    "interview": r"面试|interview|question-bank|oral-exam|mock-exam",
    "research": r"文献|论文|科研|数据分析|数据清洗|research|literature|paper|academic|scholar|scientific|statistics|statistical|causal|survey|citation|arxiv|pubmed|openalex|bibliograph|experiment|qualitative|quantitative|data[ -](?:analy|visual|clean|explor)|pandas|numpy|scipy|spss|stata",
    "documents": r"文档|排版|课件|幻灯片|文字识别|pdf|docx|pptx|xlsx|excel|powerpoint|msword|wps|spreadsheet|presentation|ocr|word-document|document-convert|document-process|slide|markdown|latex|typst",
    "planning": r"学习|计划|时间|备考|复习|study|learning|learn-|tutor|flashcard|quiz|exam-prep|exam-plan|planning|planner|time-manage|schedule|task-manage|project-manage|productivity|calendar",
    "decision": r"选择|比较|决策|decision|comparison|compare|offer|pros-cons|trade-off",
}
DOMAIN_REPOS = {
    "chanke17/baoyan-mail-skills", "xoomitlxh/baoyan-radar-skill",
    "jielosc/taoci-letter", "yumenomajo/professor-outreach-skill",
    "malorenn/advisor-selection-skill", "cunqiuqingling/resume-interview-agent",
    "paramchoudhary/resumeskills",
}
OPEN_LICENSES = {"MIT", "MIT-0", "Apache-2.0", "BSD-2-Clause", "BSD-3-Clause", "ISC",
                 "CC0-1.0", "CC-BY-4.0", "CC-BY-SA-4.0", "Unlicense",
                 "GPL-3.0", "GPL-3.0-only", "GPL-3.0-or-later", "GPL-2.0",
                 "AGPL-3.0", "AGPL-3.0-only", "MPL-2.0", "LGPL-3.0"}
LICENSE_NAMES = {"license", "license.md", "license.txt", "copying", "copying.md"}


def normalize_declared_license(value):
    """Recognize explicit names/IDs only; retain the literal source declaration."""
    cleaned = " ".join(str(value or "").strip().split()).casefold()
    for identity in OPEN_LICENSES:
        if cleaned in (identity.casefold(), identity.casefold() + " license"):
            return identity
    return {"mit no attribution": "MIT-0", "apache license 2.0": "Apache-2.0"}.get(cleaned)


def now():
    return datetime.now(timezone.utc).isoformat()


def sha(data):
    return hashlib.sha256(data).hexdigest()


def short_metadata_excerpt(text, units=16):
    tokens = list(re.finditer(r"[\u3400-\u9fff]|[^\W\d_]+(?:[-'][^\W\d_]+)*|\d+", text))
    return text[:tokens[units-1].end()] if len(tokens) > units else text


def verify_blob(data, expected):
    value = hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()
    if value != expected:
        raise ValueError("git_blob_integrity_mismatch")


def write_json(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + f".{os.getpid()}.{threading.get_ident()}.tmp")
    temporary.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
    temporary.replace(path)


def write_original(path, data):
    """Atomic byte-preserving writes also support shared license/resource files."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + f".{os.getpid()}.{threading.get_ident()}.tmp")
    temporary.write_bytes(data)
    temporary.replace(path)


def report(data):
    with PRINT_LOCK:
        print(json.dumps(data, ensure_ascii=False), flush=True)


def api(endpoint):
    for attempt in range(3):
        result = subprocess.run(["gh", "api", endpoint], capture_output=True, timeout=90)
        if not result.returncode:
            return json.loads(result.stdout)
        try:
            error = json.loads(result.stdout)
            code = error.get("status")
            message = error.get("message", "").lower()
        except (ValueError, AttributeError):
            code, message = None, ""
        if "rate limit" not in message and str(code) != "429":
            if (not code or str(code).startswith("5")) and attempt < 2:
                time.sleep(attempt + 1)
                continue
            raise RuntimeError("github_api_unavailable" + (":" + str(code) if code else ":network-or-cli"))
        if attempt == 2:
            raise RuntimeError("github_api_temporarily_rate_limited")
        limit = subprocess.run(["gh", "api", "rate_limit"], capture_output=True, timeout=30)
        delay = 60
        try:
            resources = json.loads(limit.stdout)["resources"]
            bucket = resources["search" if endpoint.startswith("search/") else "core"]
            if bucket["remaining"] == 0:
                delay = max(1, int(bucket["reset"] - time.time()) + 2)
        except (ValueError, KeyError, TypeError):
            pass
        until = time.time() + delay
        write_json(OUT / "access-limits" / (sha(endpoint.encode())[:20] + ".json"),
                   {"channel": "github-api", "endpoint": endpoint, "wait_started_at": now(),
                    "resume_at_epoch": until, "reason": "provider_rate_limit", "credentials_logged": False})
        report({"provider_rate_wait_seconds": delay, "endpoint_kind": endpoint.split("/", 1)[0]})
        while time.time() < until:
            time.sleep(min(30, max(0, until - time.time())))
    raise RuntimeError("github_api_temporarily_rate_limited")


def safe_path(name):
    p = PurePosixPath(name)
    if p.is_absolute() or ".." in p.parts or ".git" in p.parts or not p.parts:
        raise ValueError("unsafe_source_path")
    return p


def raw(repo, commit, path, max_bytes=8 * 1024 * 1024, expected_blob=None):
    global VERIFIED_BLOBS
    safe_path(path)
    cache = CACHE / "blobs" / sha((repo + "@" + commit + "/" + path).encode())
    if cache.exists():
        return cache.read_bytes()
    if expected_blob:
        if VERIFIED_BLOBS is None:
            lookup = CACHE / "verified-blob-locations.json"
            VERIFIED_BLOBS = json.loads(lookup.read_text()) if lookup.exists() else {}
        location = VERIFIED_BLOBS.get(expected_blob)
        if location and Path(location).is_file():
            data = Path(location).read_bytes()
            if len(data) <= max_bytes:
                try:
                    verify_blob(data, expected_blob)
                    return data
                except ValueError:
                    pass
    if repo.startswith("gitee.com/"):
        url = "https://gitee.com/" + repo.removeprefix("gitee.com/") + "/raw/" + commit + "/" + urllib.parse.quote(path)
    else:
        url = "https://raw.githubusercontent.com/" + repo + "/" + commit + "/" + urllib.parse.quote(path)
    # macOS curl uses the working system trust store. Do not disable TLS checks
    # when a standalone Python installation has no configured CA bundle.
    try:
        p = subprocess.run(["curl", "--fail", "--silent", "--show-error", "--location",
                            "--connect-timeout", "10", "--max-time", "35", "--retry", "2",
                            "--retry-delay", "1", "--retry-all-errors", "--retry-max-time", "85",
                            "--max-filesize", str(max_bytes), url],
                           capture_output=True, timeout=125)
    except subprocess.SubprocessError:
        raise RuntimeError("source_network_error") from None
    if p.returncode:
        raise RuntimeError("source_curl_exit_" + str(p.returncode))
    data = p.stdout
    if len(data) > max_bytes:
        raise ValueError("resource_size_limit")
    cache.parent.mkdir(parents=True, exist_ok=True)
    temporary = cache.with_suffix(f".{os.getpid()}.{threading.get_ident()}.tmp")
    temporary.write_bytes(data)
    temporary.replace(cache)
    if expected_blob:
        verify_blob(data, expected_blob)
        VERIFIED_BLOBS[expected_blob] = str(cache)
    return data


def metadata(repo, ref=None):
    suffix = "--ref-" + sha(ref.encode())[:16] if ref else ""
    cache = CACHE / "repos" / (repo.lower().replace("/", "--") + suffix + ".json")
    if cache.exists():
        return json.loads(cache.read_text())
    if ref:
        base = metadata(repo)
        if ref in (base["commit"], base["default_branch"]):
            return base
        commit = api("repos/" + repo + "/commits/" + urllib.parse.quote(ref, safe=""))["sha"]
        if commit == base["commit"]:
            return base
        tree = api("repos/" + repo + "/git/trees/" + commit + "?recursive=1")
        data = {**base, "commit": commit, "requested_ref": ref, "license": None,
                "retrieved_at": now(), "tree_truncated": tree.get("truncated", False), "tree": tree["tree"]}
        write_json(cache, data)
        return data
    head = CACHE / "heads" / (repo.lower().replace("/", "--") + ".json")
    if head.exists():
        h = json.loads(head.read_text())
        if h.get("is_private"):
            raise RuntimeError("private_repository_not_collected")
        if h.get("status") == "unavailable":
            if h.get("rest_verification_error"):
                raise RuntimeError(h["rest_verification_error"])
            try:
                fallback = api("repos/" + repo)
                if fallback.get("private"):
                    raise RuntimeError("private_repository_not_collected")
                commit = api("repos/" + repo + "/commits/" + fallback["default_branch"])["sha"]
                h.update(repository=fallback["full_name"], url=fallback["html_url"],
                         stars=fallback["stargazers_count"], license=(fallback.get("license") or {}).get("spdx_id"),
                         default_branch=fallback["default_branch"], commit=commit, status="available",
                         rest_verified_at=now(), is_private=False)
                write_json(head, h)
            except (RuntimeError, ValueError, subprocess.SubprocessError) as error:
                field = "rest_transient_error" if "rate_limited" in str(error) else "rest_verification_error"
                h.update({field: str(error)[:160], "rest_verified_at": now()})
                write_json(head, h)
                raise
        m = {"full_name": h["repository"], "html_url": h["url"], "default_branch": h["default_branch"],
             "stargazers_count": h["stars"], "license": {"spdx_id": h["license"]}}
        commit = h["commit"]
    else:
        m = api("repos/" + repo)
        if m.get("private"):
            raise RuntimeError("private_repository_not_collected")
        commit = api("repos/" + repo + "/commits/" + m["default_branch"])["sha"]
    tree = api("repos/" + repo + "/git/trees/" + commit + "?recursive=1")
    data = {"repository": m["full_name"], "url": m["html_url"], "commit": commit,
            "default_branch": m["default_branch"], "stars": m["stargazers_count"],
            "license": (m.get("license") or {}).get("spdx_id"),
            "retrieved_at": now(), "tree_truncated": tree.get("truncated", False),
            "tree": tree["tree"]}
    write_json(cache, data)
    return data


def prefetch_heads(values):
    pending = []
    for value in values:
        repo = value["repository"]
        if not re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", repo):
            continue
        key = repo.lower().replace("/", "--") + ".json"
        if not (CACHE / "heads" / key).exists() and not (CACHE / "repos" / key).exists():
            pending.append(repo)
    for offset in range(0, len(pending), 30):
        batch = pending[offset:offset + 30]
        parts = []
        for i, repo in enumerate(batch):
            owner, name = repo.split("/")
            parts.append(f'r{i}: repository(owner:{json.dumps(owner)},name:{json.dumps(name)})'
                         '{ nameWithOwner url isPrivate stargazerCount licenseInfo { spdxId } defaultBranchRef { name target { oid } } }')
        query = "query { " + " ".join(parts) + " }"
        for attempt in range(3):
            p = subprocess.run(["gh", "api", "graphql", "-f", "query=" + query], capture_output=True, timeout=90)
            try:
                result = json.loads(p.stdout)
            except ValueError:
                result = {}
            if isinstance(result.get("data"), dict):
                break
            if attempt < 2:
                time.sleep(attempt + 1)
        if not isinstance(result.get("data"), dict):
            raise RuntimeError("github_batch_metadata_unavailable_after_three_attempts")
        for i, repo in enumerate(batch):
            entry = result["data"].get("r" + str(i))
            h = {"repository": repo, "status": "unavailable", "retrieved_at": now()}
            if entry and entry.get("defaultBranchRef"):
                branch = entry["defaultBranchRef"]
                h.update(repository=entry["nameWithOwner"], url=entry["url"],
                         is_private=entry.get("isPrivate", False),
                         stars=entry["stargazerCount"], license=(entry.get("licenseInfo") or {}).get("spdxId"),
                         default_branch=branch["name"], commit=branch["target"]["oid"], status="available")
            write_json(CACHE / "heads" / (repo.lower().replace("/", "--") + ".json"), h)
        report({"metadata_batch_completed": offset + len(batch), "metadata_batch_total": len(pending)})


def expand_directory(m, directory):
    """Read an exact Git subtree when a large recursive root listing is incomplete."""
    key = sha((m["repository"] + "@" + m["commit"] + "/" + directory).encode())
    cache = CACHE / "subtrees" / (key + ".json")
    if cache.exists():
        return json.loads(cache.read_text())
    base = "repos/" + m["repository"] + "/git/trees/"
    tree_sha = m["commit"]
    parts = [] if directory == "." else list(safe_path(directory).parts)
    for part in parts:
        response = api(base + tree_sha)
        entry = next((e for e in response["tree"] if e["path"] == part and e["type"] == "tree"), None)
        if entry is None:
            raise RuntimeError("requested_directory_absent")
        tree_sha = entry["sha"]
    response = api(base + tree_sha + ("?recursive=1" if parts else ""))
    prefix = "" if directory == "." else directory.rstrip("/") + "/"
    result = {"directory": directory, "truncated": response.get("truncated", False),
              "entries": [{**e, "path": prefix + e["path"]} for e in response["tree"]]}
    write_json(cache, result)
    return result


def ensure_requested_paths(m, requested_paths):
    present = {e["path"] for e in m["tree"]}
    directories = sorted({str(safe_path(p).parent) for p in requested_paths
                          if p not in present or m.get("tree_truncated")})
    if not directories:
        return m
    merged = {e["path"]: e for e in m["tree"]}
    expanded, errors = [], []
    if m.get("tree_truncated"):
        try:
            root = expand_directory(m, ".")
            merged.update((e["path"], e) for e in root["entries"])
            expanded.append({"directory": ".", "purpose": "restore root license and notice context"})
        except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
            errors.append({"directory": ".", "reason": str(error)[:180]})
    for directory in directories:
        try:
            result = expand_directory(m, directory)
            merged.update((e["path"], e) for e in result["entries"])
            expanded.append({"directory": directory, "truncated": result["truncated"]})
            if directory == ".":
                for e in result["entries"]:
                    if e["type"] == "tree" and e["path"] in {"references", "scripts", "assets", "agents"}:
                        subtree = expand_directory(m, e["path"])
                        merged.update((v["path"], v) for v in subtree["entries"])
        except (ValueError, RuntimeError, subprocess.SubprocessError) as error:
            errors.append({"directory": directory, "reason": str(error)[:180]})
    return {**m, "tree": list(merged.values()), "expanded_directories": expanded,
            "path_expansion_errors": errors}


def frontmatter(text):
    if not text.startswith("---"):
        return {}
    split = text.split("---", 2)
    if len(split) < 3:
        return {}
    fields = {}
    for key in ("name", "description", "license"):
        match = re.search(r"(?m)^" + key + r":\s*([^\n]*)(?:\n((?:[ \t]+[^\n]*\n?)*))?", split[1])
        if match:
            value = match[1].strip()
            if value in (">", "|", ">-", "|-"):
                value = " ".join((match[2] or "").split())
            fields[key] = value.strip("\"'")
    return fields


def classify(path, description="", all_domain=False):
    # Dataset wrappers such as english_gpt3.5_8 are not the Skill's task.
    # Only the actual unit name and its own description carry scope evidence.
    unit = PurePosixPath(path).parent.name if PurePosixPath(path).name.lower() == "skill.md" else PurePosixPath(path).name
    target = unit.lower() + " " + description.lower()
    # Writing application materials differs from writing framework code. Keep
    # acquired originals, but do not turn a code-only title into a student task
    # merely because it contains the word "writing".
    code_title = re.search(r"^writing[-_](?:kea[-_]logics|unit[-_]tests|integration[-_]tests|react[-_]components|database[-_]migrations)(?:[-_]|$)", unit, re.I)
    student_context = re.search(r"保研|推免|学生|简历|面试|admission|academic|student|interview|resume", description, re.I)
    if code_title and not student_context:
        return []
    result = [name for name, pattern in CATEGORIES.items() if re.search(pattern, target, re.I)]
    if all_domain and not result:
        result = ["resume"] if "resume" in target else ["mentor", "application_writing"]
    return result


def tree_index(m):
    if "_tree_index" not in m:
        by_path = {e["path"]: e for e in m["tree"]}
        blobs = sorted(p for p, e in by_path.items() if e["type"] == "blob")
        licenses = {}
        for path in blobs:
            if PurePosixPath(path).name.lower() in LICENSE_NAMES:
                licenses.setdefault(str(PurePosixPath(path).parent), []).append(path)
        m["_tree_index"] = {"by_path": by_path, "blobs": blobs, "licenses": licenses,
                            "skills": {p for p in blobs if PurePosixPath(p).name.lower() == "skill.md"},
                            "notices": [p for p in blobs if p.upper() == "NOTICE"]}
    return m["_tree_index"]


def nearest_license(path, tree, index=None):
    directories = [str(PurePosixPath(path).parent)]
    while directories[-1] != ".":
        directories.append(str(PurePosixPath(directories[-1]).parent))
    for directory in directories:
        found = index["licenses"].get(directory, []) if index is not None else [
            e["path"] for e in tree if e["type"] == "blob"
            and str(PurePosixPath(e["path"]).parent) == directory
            and PurePosixPath(e["path"]).name.lower() in LICENSE_NAMES]
        if found:
            return sorted(found)[0]
    return None


def permit_snapshot(m, path, fm):
    license_path = nearest_license(path, m["tree"], tree_index(m))
    declared = fm.get("license", "")
    normalized = normalize_declared_license(declared)
    data = raw(m["repository"], m["commit"], license_path) if license_path else None
    text = data.decode(errors="replace") if data else ""
    identity = m["license"]
    # A per-skill license can override the repository's generic license.
    if normalized:
        identity = normalized
    elif declared and re.search(r"proprietary|all rights reserved", declared, re.I):
        identity = "custom-review-required"
    if license_path and identity != "custom-review-required":
        if "MIT License" in text or "Permission is hereby granted, free of charge" in text:
            identity = "MIT"
        elif "Apache License" in text and "Version 2.0" in text:
            identity = "Apache-2.0"
        elif str(PurePosixPath(license_path).parent) != ".":
            identity = "custom-review-required"
    # Agent Skills permits a license name directly in frontmatter, not only a
    # reference to a bundled file. Preserve that exact declaration as evidence.
    allowed = identity in OPEN_LICENSES and (data is not None or normalized is not None)
    return allowed, identity, license_path, data, declared


def resources(skill_path, m, text):
    parent = PurePosixPath(skill_path).parent
    root_skill = str(parent) == "."
    explicit = set()
    for link in re.findall(r"\]\(([^)#]+)(?:#[^)]*)?\)", text):
        if "://" not in link and not link.startswith("#"):
            candidate = posixpath.normpath(str(parent / urllib.parse.unquote(link)))
            try:
                safe_path(candidate)
                explicit.add(candidate)
            except ValueError:
                pass
    # Relative helpers are also commonly referenced in backticks rather than links.
    for link in re.findall(r"`([A-Za-z0-9_./-]+\.(?:md|py|js|mjs|json|yaml|yml|toml|sh|txt|csv|html|tex|typ))`", text):
        candidate = posixpath.normpath(str(parent / link))
        try:
            safe_path(candidate)
            explicit.add(candidate)
        except ValueError:
            pass
    index = tree_index(m)
    candidates = set(p for p in explicit if p in index["by_path"] and index["by_path"][p]["type"] == "blob")
    prefixes = [str(parent).rstrip("/") + "/"] if not root_skill else [p + "/" for p in ("references", "scripts", "assets", "agents")]
    for prefix in prefixes:
        start = bisect.bisect_left(index["blobs"], prefix)
        for p in itertools.islice(index["blobs"], start, None):
            if not p.startswith(prefix):
                break
            candidates.add(p)
    if root_skill:
        candidates.update(p for p in index["blobs"] if str(PurePosixPath(p).parent) == "."
                          and (PurePosixPath(p).name.lower() in LICENSE_NAMES or p.upper() == "NOTICE"))
    result = []
    for name in sorted(candidates):
        item = index["by_path"][name]
        if item["path"] == skill_path:
            continue
        p = PurePosixPath(item["path"])
        if item["path"] in explicit and p.name.lower() != "skill.md":
            result.append(item)
            continue
        try:
            rel = p.relative_to(parent)
        except ValueError:
            continue
        if rel.name.lower() == "skill.md":
            continue
        if any(part in {"node_modules", ".git", "__pycache__", ".venv"} for part in rel.parts):
            continue
        if (not root_skill or rel.parts[0] in {"references", "scripts", "assets", "agents"}
                or item["path"] in explicit or rel.name.lower() in LICENSE_NAMES
                or rel.name.upper() == "NOTICE"):
            result.append(item)
    return result


def linked_skills(skill_path, m, text):
    parent = PurePosixPath(skill_path).parent
    paths = tree_index(m)["skills"]
    found = set()
    for link in re.findall(r"[\(`]([^\s)`]*SKILL\.md)[\)`]", text, re.I):
        if "://" in link:
            continue
        candidate = posixpath.normpath(str(parent / link))
        if candidate in paths:
            found.add(candidate)
    return sorted(found)


def missing_links(skill_path, m, text):
    parent = PurePosixPath(skill_path).parent
    available = tree_index(m)["by_path"]
    found = []
    for link in re.findall(r"\]\(<?([^\s)#>]+)", text):
        if link.startswith("#") or urllib.parse.urlsplit(link).scheme:
            continue
        candidate = posixpath.normpath(str(parent / urllib.parse.unquote(link.split("#", 1)[0])))
        try:
            safe_path(candidate)
        except ValueError:
            continue
        if candidate not in available:
            found.append({"path": candidate, "reason": "linked_resource_absent_in_source_tree"})
    return found


def snapshot(m, item, origins):
    repo, commit, path = m["repository"], m["commit"], item["path"]
    unit = OUT / "sources" / repo / commit[:12]
    record_path = OUT / "records" / (sha((repo + "@" + commit + "/" + path).encode()) + ".json")
    if item.get("mode") == "120000":
        previous = json.loads(record_path.read_text()) if record_path.exists() else {}
        origins = sorted(set(previous.get("discovery_origins", []) + origins))
        data = raw(repo, commit, path, max_bytes=8192, expected_blob=item["sha"])
        verify_blob(data, item["sha"])
        target = posixpath.normpath(str(PurePosixPath(path).parent / data.decode().strip()))
        try:
            safe_path(target)
        except ValueError:
            target = None
        known = {e["path"] for e in m["tree"] if e["type"] == "blob"
                 and PurePosixPath(e["path"]).name.lower() == "skill.md"}
        linked = [target] if target in known else []
        record = {"id": repo + "@" + commit + ":" + path, "repository": repo,
                  "source_url": m["url"] + "/blob/" + commit + "/" + path,
                  "source_path": path, "source_commit": commit, "retrieved_at": now(),
                  "source_git_blob_sha": item["sha"], "source_git_mode": "120000",
                  "discovery_origins": origins, "automatic_execution": False,
                  "status": "metadata-only", "snapshot_limit": "source_symlink_alias",
                  "symlink_target_path": target, "linked_skill_paths": linked,
                  "missing_resources": [], "sha256": sha(data),
                  "candidate_categories": classify(path), "raw_source_readable": True}
        old_path = previous.get("path")
        if old_path and (ROOT / old_path).is_file() and (ROOT / old_path).read_bytes() == data:
            archived = (ROOT / old_path).with_name(PurePosixPath(old_path).name + ".symlink-target.txt")
            (ROOT / old_path).replace(archived)
            record["alias_text_archive"] = str(archived.relative_to(ROOT))
        write_json(record_path, record)
        return record
    attempts = []
    if record_path.exists():
        previous = json.loads(record_path.read_text())
        origins = sorted(set(previous.get("discovery_origins", []) + origins))
        existing = previous.get("path")
        intact = not existing or ((ROOT / existing).is_file()
                                  and sha((ROOT / existing).read_bytes()) == previous.get("sha256"))
        new_declaration = normalize_declared_license(previous.get("declared_skill_license"))
        refresh_declaration = bool(new_declaration and not previous.get("source_license_path") and previous.get("normalized_skill_license") != new_declaration)
        refresh_policy = previous["status"] == "metadata-only" and (previous.get("snapshot_policy_version") != "2026-11-04-v3" or refresh_declaration)
        if previous["status"] not in ("acquisition-failed", "partial") and intact and not refresh_policy:
            previous["discovery_origins"] = origins
            if existing:
                verify_blob((ROOT / existing).read_bytes(), item["sha"])
                previous["source_git_blob_sha"] = item["sha"]
            write_json(record_path, previous)
            return previous
        attempts = previous.get("prior_attempts", []) + [{k: previous.get(k) for k in ("retrieved_at", "status", "error")}]
    record = {"id": repo + "@" + commit + ":" + path, "repository": repo,
              "source_url": m["url"] + "/blob/" + commit + "/" + path,
              "source_path": path, "source_commit": commit, "retrieved_at": now(),
              "source_git_blob_sha": item["sha"], "source_git_mode": item.get("mode"),
              "snapshot_policy_version": "2026-11-04-v3",
              "stars_at_collection": m["stars"], "discovery_origins": origins,
              "automatic_execution": False, "status": "metadata-only", "missing_resources": [],
              "prior_attempts": attempts}
    try:
        data = raw(repo, commit, path, expected_blob=item["sha"])
        verify_blob(data, item["sha"])
        text = data.decode("utf-8-sig")
        fm = frontmatter(text)
        record.update(name=fm.get("name") or PurePosixPath(path).parent.name or repo,
                      description=fm.get("description", "")[:1200], sha256=sha(data),
                      candidate_categories=classify(path, fm.get("description", ""), repo.lower() in DOMAIN_REPOS),
                      relevance_review="preliminary_task_mapping", raw_source_readable=True)
        record["linked_skill_paths"] = linked_skills(path, m, text)
        allowed, identity, lp, ld, declared = permit_snapshot(m, path, fm)
        record.update(license=identity, source_license_path=lp, declared_skill_license=declared)
        normalized = normalize_declared_license(declared)
        record["normalized_skill_license"] = normalized
        record["license_evidence"] = "bundled-source-license" if lp else "skill-frontmatter" if normalized else "unconfirmed"
        if not lp and normalized:
            record["license_reference_url"] = "https://spdx.org/licenses/" + urllib.parse.quote(normalized) + ".html"
        if not allowed:
            record["snapshot_limit"] = "license_requires_review"
            record["description"] = short_metadata_excerpt(record["description"])
            record["description_is_short_metadata_excerpt"] = True
        else:
            target = unit.joinpath(*safe_path(path).parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            write_original(target, data)
            record.update(path=str(target.relative_to(ROOT)), status="collected", resource_files=[])
            record["missing_resources"].extend(missing_links(path, m, text))
            for license_item in [p for p in [lp] + tree_index(m)["notices"] if p is not None]:
                content = ld if license_item == lp else raw(repo, commit, license_item)
                dest = unit.joinpath(*safe_path(license_item).parts)
                dest.parent.mkdir(parents=True, exist_ok=True)
                write_original(dest, content)
            for resource in resources(path, m, text):
                name = resource["path"]
                try:
                    if resource.get("mode") == "120000":
                        raise ValueError("source_symlink_not_followed")
                    if resource.get("size", 0) > 8 * 1024 * 1024:
                        raise ValueError("large_resource_not_downloaded")
                    rp = nearest_license(name, m["tree"], tree_index(m))
                    within_skill = PurePosixPath(name).is_relative_to(PurePosixPath(path).parent)
                    if rp != lp or (lp is None and not within_skill):
                        ok, _, _, _, _ = permit_snapshot(m, name, {})
                        if not ok:
                            raise ValueError("resource_license_requires_review")
                    content = raw(repo, commit, name, expected_blob=resource["sha"])
                    verify_blob(content, resource["sha"])
                    dest = unit.joinpath(*safe_path(name).parts)
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    write_original(dest, content)
                    record["resource_files"].append({"source_path": name, "sha256": sha(content),
                                                     "source_git_blob_sha": resource["sha"],
                                                     "source_git_mode": resource.get("mode"), "bytes": len(content)})
                    if content.startswith(b"version https://git-lfs.github.com/spec/v1\n"):
                        pointer = content.decode("ascii")
                        oid = re.search(r"^oid sha256:([a-f0-9]{64})$", pointer, re.M).group(1)
                        size = int(re.search(r"^size (\d+)$", pointer, re.M).group(1))
                        record["resource_files"][-1].update(content_kind="git-lfs-pointer", lfs_oid_sha256=oid, lfs_payload_bytes=size)
                        payload = OUT / "lfs-payloads" / oid / PurePosixPath(name).name
                        if payload.is_file() and payload.stat().st_size == size and sha(payload.read_bytes()) == oid:
                            record["resource_files"][-1].update(payload_path=str(payload.relative_to(ROOT)),
                                payload_integrity_basis="Previously acquired payload verified against source Git LFS OID and byte length")
                        else:
                            record["missing_resources"].append({"path": name, "reason": "git_lfs_payload_pending"})
                except (OSError, ValueError, RuntimeError) as error:
                    record["missing_resources"].append({"path": name, "reason": str(error)[:160]})
            if record["missing_resources"]:
                record["status"] = "partial"
    except (OSError, ValueError, RuntimeError, UnicodeError) as error:
        record.update(status="acquisition-failed", error=str(error)[:180])
    write_json(record_path, record)
    return record


def collect_repo(repo, origins, all_skills=False, requested_slugs=None, ref=None, requested_paths=None):
    try:
        m = metadata(repo, ref)
        m = ensure_requested_paths(m, requested_paths or [])
        all_domain = m["repository"].lower() in DOMAIN_REPOS
        skills = [e for e in m["tree"] if e["type"] == "blob" and PurePosixPath(e["path"]).name.lower() == "skill.md"]
        requested = {s.lower().replace("_", "-") for s in requested_slugs or []}
        selected = [e for e in skills if all_skills or all_domain or classify(e["path"])
                    or str(PurePosixPath(e["path"]).parent) == "."
                    or e["path"] in (requested_paths or [])
                    or PurePosixPath(e["path"]).parent.name.lower().replace("_", "-") in requested]
        records = []
        processed = set()
        by_path = {item["path"]: item for item in skills}
        tree_index(m)
        queue = list(selected)
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as source_pool:
            while queue:
                batch, queue = queue[:16], queue[16:]
                batch = list({item["path"]: item for item in batch if item["path"] not in processed}.values())
                processed.update(item["path"] for item in batch)
                for record in source_pool.map(lambda item: snapshot(m, item, origins), batch):
                    records.append(record)
                    queue.extend(by_path[p] for p in record.get("linked_skill_paths", []) if p not in processed)
        result = {k: m[k] for k in ("repository", "url", "commit", "license", "stars", "retrieved_at", "tree_truncated")}
        result.update(status="processed", discovery_origins=origins, skill_paths_found=[e["path"] for e in skills],
                      requested_paths=requested_paths or [],
                      requested_paths_missing=[p for p in requested_paths or [] if p not in by_path],
                      expanded_directories=m.get("expanded_directories", []),
                      path_expansion_errors=m.get("path_expansion_errors", []),
                      selected_paths=sorted(processed),
                      unprocessed_paths=[e["path"] for e in skills if e["path"] not in processed],
                      snapshots=sum(r["status"] in ("collected", "partial") for r in records),
                      metadata_only=sum(r["status"] == "metadata-only" for r in records),
                      failed=sum(r["status"] == "acquisition-failed" for r in records))
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as error:
        result = {"repository": repo, "status": "repository-unavailable", "retrieved_at": now(), "error": str(error)[:180], "discovery_origins": origins}
    suffix = "--ref-" + sha(ref.encode())[:16] if ref else ""
    write_json(OUT / "repositories" / (repo.lower().replace("/", "--") + suffix + ".json"), result)
    report({k: result[k] for k in ("repository", "status", "snapshots", "metadata_only", "failed") if k in result})


def search(query, category, round_name):
    name = sha((round_name + "|" + category + "|" + query).encode())[:20]
    target = OUT / "searches/skills-sh" / (name + ".json")
    if target.exists():
        return
    started = now()
    try:
        p = subprocess.run(["npx", "--yes", "skills", "find", query], capture_output=True, text=True, timeout=100)
        output = re.sub(r"\x1b\[[0-9;]*m", "", p.stdout)
        result = {"channel": "skills.sh-cli", "query": query, "category": category, "round": round_name,
                  "started_at": started, "finished_at": now(), "exit_code": p.returncode,
                  "pagination_scope": "CLI returned result list; not a complete market export",
                  "results": [], "raw_output": output}
        lines = output.splitlines()
        for i, line in enumerate(lines):
            if "https://skills.sh/" not in line:
                continue
            url = re.search(r"https://skills\.sh/[^\s]+", line)[0]
            parts = urllib.parse.urlsplit(url).path.strip("/").split("/")
            entry = {"url": url, "listing": lines[i-1].strip() if i else "", "category": category}
            if len(parts) >= 3:
                entry.update(repository="/".join(parts[:2]), market_slug="/".join(parts[2:]))
            result["results"].append(entry)
    except subprocess.SubprocessError as error:
        result = {"channel": "skills.sh-cli", "query": query, "category": category, "round": round_name,
                  "started_at": started, "finished_at": now(), "error": type(error).__name__, "results": []}
    write_json(target, result)
    report({"query": query, "category": category, "results": len(result["results"]), "error": result.get("error")})


def summarize():
    files = sorted((OUT / "records").glob("*.json"))
    records = [json.loads(p.read_text()) for p in files]
    target = OUT / "index.jsonl"
    target.parent.mkdir(parents=True, exist_ok=True)
    fields = ("id", "name", "status", "repository", "source_commit", "source_path", "source_url",
              "source_type", "license", "path", "sha256", "candidate_categories")
    target.write_text("".join(json.dumps({k: r[k] for k in fields if k in r} |
                                       {"record_file": str(p.relative_to(ROOT))}, ensure_ascii=False) + "\n"
                              for p, r in zip(files, records)))
    groups = {}
    for r in records:
        if r.get("sha256"):
            groups.setdefault(r["sha256"], []).append(r["id"])
    result = {"updated_at": now(), "records": len(records),
              "snapshots": sum(r["status"] in ("collected", "partial") for r in records),
              "complete_folders": sum(r["status"] == "collected" for r in records),
              "partial_folders": sum(r["status"] == "partial" for r in records),
              "metadata_only": sum(r["status"] == "metadata-only" for r in records),
              "failed": sum(r["status"] == "acquisition-failed" for r in records),
              "repositories_processed": len(list((OUT / "repositories").glob("*.json"))),
              "same_content_source_groups": sum(len(v) > 1 for v in groups.values()),
              "duplicates_retained": True, "resource_audit_complete": False,
              "scope_mapping_review": "preliminary; collection is intentionally broad",
              "goal_complete": False}
    write_json(OUT / "summary.json", result)
    report(result)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    find = commands.add_parser("search")
    find.add_argument("--plan", type=Path, default=Path(__file__).with_name("queries.json"))
    collect = commands.add_parser("collect")
    collect.add_argument("--repositories", type=Path, required=True)
    collect.add_argument("--all-skills", action="store_true")
    collect.add_argument("--workers", type=int, choices=range(1, 9), default=4)
    heads = commands.add_parser("prefetch-heads")
    heads.add_argument("--repositories", type=Path, required=True)
    commands.add_parser("summarize")
    args = parser.parse_args()
    if args.command == "search":
        plan = json.loads(args.plan.read_text())
        tasks = [(q, c["id"], plan["round"]) for c in plan["categories"] for q in c["queries"]]
        with concurrent.futures.ThreadPoolExecutor(max_workers=3) as pool:
            list(pool.map(lambda task: search(*task), tasks))
    elif args.command == "prefetch-heads":
        prefetch_heads(json.loads(args.repositories.read_text()))
    elif args.command == "collect":
        values = json.loads(args.repositories.read_text())
        with concurrent.futures.ThreadPoolExecutor(max_workers=args.workers) as pool:
            list(pool.map(lambda value: collect_repo(value["repository"], value.get("origins", ["explicit-seed"]),
                                                   value.get("all_skills", args.all_skills), value.get("requested_slugs"), value.get("ref"), value.get("requested_paths")), values))
        summarize()
    else:
        summarize()


if __name__ == "__main__":
    main()
