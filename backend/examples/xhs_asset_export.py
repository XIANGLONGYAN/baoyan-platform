"""Copy research assets to a private archive and verify stored content hashes."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import shutil

from judge_cached_comments import atomic_json
from xhs_replay_dataset import sanitize, verify_dataset


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export(project, session, destination):
    destination.mkdir(parents=True, exist_ok=True)
    mappings = []
    preserved = []

    def copy_file(source, target, *, preserve_existing=False):
        target.parent.mkdir(parents=True, exist_ok=True)
        source_hash = sha(source)
        if target.exists() and sha(target) != source_hash and preserve_existing:
            preserved.append(str(target.relative_to(destination)))
            return
        if not target.exists() or sha(target) != source_hash:
            shutil.copy2(source, target)
        if sha(target) != source_hash:
            raise ValueError("Stored copy failed hash verification")
        mappings.append({"source": str(source), "stored": str(target.relative_to(destination)),
                         "source_sha256": source_hash, "stored_sha256": source_hash, "transform": "identity"})

    for name in ("评测资产", "检索实验", "LLM-Judge复核"):
        source_dir = project / name
        if source_dir.exists():
            for source in source_dir.rglob("*"):
                if source.is_file():
                    copy_file(source, destination / name / source.relative_to(source_dir), preserve_existing=True)
    verify_dataset(destination / "评测资产")
    raw_files = []
    for child in session.iterdir():
        if child.is_dir() and (child.name in {"comment-batch", "overnight-workflow", "gpt-exploration", "query-experiment", "expanded-collection"}
                               or child.name.startswith("stability-")):
            raw_files.extend(child.rglob("*.json"))
            raw_files.extend(child.rglob("*.jsonl"))
        elif child.is_file() and child.suffix in {".json", ".jsonl"} and child.name != "cookies.json" and not re.search(
            r"(?i)(credentials?|auth[-_]?state|api[-_]?config|model[-_]?config)", child.name):
            raw_files.append(child)
    for name in ("state.json", "mentor-comment-collection.json", "comment-agent-loop-status.json"):
        if (project / name).exists():
            raw_files.append(project / name)
    for source in raw_files:
        text = source.read_text(encoding="utf-8")
        original = [json.loads(line) for line in text.splitlines() if line.strip()] if source.suffix == ".jsonl" else json.loads(text)
        cleaned = sanitize(original)
        content = json.dumps(cleaned, ensure_ascii=False, sort_keys=True, indent=2)
        stored_hash = hashlib.sha256(content.encode()).hexdigest()
        relative = source.relative_to(session) if source.is_relative_to(session) else Path("project") / source.name
        target = destination / "原始证据" / relative.parent / relative.stem / (stored_hash[:20] + ".json")
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists() or sha(target) != stored_hash:
            target.write_text(content, encoding="utf-8", newline="\n")
        if sha(target) != stored_hash:
            raise ValueError("Sanitized evidence failed hash verification")
        mappings.append({"source": str(source), "stored": str(target.relative_to(destination)),
            "source_sha256": sha(source), "stored_sha256": stored_hash,
            "transform": "credential_fields_and_access_query_parameters_redacted"})
    log_files = list(session.glob("*.log"))
    for child in session.iterdir():
        if child.is_dir() and (child.name in {"comment-batch", "overnight-workflow", "gpt-exploration", "query-experiment", "expanded-collection"}
                               or child.name.startswith("stability-")):
            log_files.extend(child.rglob("*.log"))
    for source in log_files:
        text = sanitize(source.read_text(encoding="utf-8", errors="replace"))
        text = re.sub(r"(?im)^.*(?:authorization|set-cookie|cookie)\s*[:=].*$", "[credential header redacted]", text)
        text = re.sub(r"(?i)([\"']?(?:web_session|auth_token|access_token|api_key)[\"']?\s*[:=]\s*[\"']?)[^\"',;\s}]+", r"\1[redacted]", text)
        text = re.sub(r"(?i)Bearer\s+[A-Za-z0-9._-]{16,}", "Bearer [redacted]", text)
        stored_hash = hashlib.sha256(text.encode()).hexdigest()
        relative = source.relative_to(session)
        target = destination / "连接与检索日志" / relative.parent / relative.stem / (stored_hash[:20] + ".log")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        mappings.append({"source": str(source), "stored": str(target.relative_to(destination)),
            "source_sha256": sha(source), "stored_sha256": sha(target), "transform": "sanitized_operational_log"})
    for name in ("collector", "verify-pilot"):
        source = session / name
        if source.is_file():
            copy_file(source, destination / "运行工具" / sha(source)[:20] / source.name, preserve_existing=True)
    for source in session.glob("*.sh"):
        copy_file(source, destination / "运行工具" / "启动脚本" / source.name)
    repo = project / "baoyan-platform-comment-pr"
    code_files = list((repo / "backend" / "examples").glob("*comment*.py"))
    code_files += list((repo / "backend" / "examples").glob("xhs_*.py"))
    code_files += list((repo / "backend" / "examples").glob("xhs_*.html"))
    code_files += [repo / "backend" / "examples" / name for name in (
        "judge_cached_comments.py", "judge_review_template.html", "model_session_config.py", "local_model_credentials.py")]
    code_files += list((repo / "backend" / "tests").glob("test_*comment*.py"))
    code_files += list((repo / "backend" / "tests").glob("test_xhs_*.py"))
    code_files += [repo / name for name in (
        "backend/tests/test_model_session_config.py", "backend/pyproject.toml", "backend/uv.lock", "uv.lock",
        "backend/src/baoyan/modules/xiaohongshu/connector/comment_batch.py",
        "backend/src/baoyan/modules/xiaohongshu/connector/upstream.json")]
    code_files = sorted({source for source in code_files if source.is_file()})
    snapshot_id = hashlib.sha256(json.dumps({str(source.relative_to(repo)): sha(source) for source in code_files}, sort_keys=True).encode()).hexdigest()[:20]
    for source in code_files:
        copy_file(source, destination / "代码快照" / snapshot_id / source.relative_to(repo), preserve_existing=True)
    for source in project.glob("*.py"):
        text = sanitize(source.read_text(encoding="utf-8"))
        stored_hash = hashlib.sha256(text.encode()).hexdigest()
        target = destination / "代码快照" / "历史试跑工具" / stored_hash[:20] / source.name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
        mappings.append({"source": str(source), "stored": str(target.relative_to(destination)),
            "source_sha256": sha(source), "stored_sha256": sha(target), "transform": "historical_script_credential_redaction"})
    for source in project.glob("*.md"):
        copy_file(source, destination / "方案与交接" / source.name)
    inventory = []
    for path in destination.rglob("*"):
        if path.is_file() and path.name != "资产校验清单.json":
            inventory.append({"path": str(path.relative_to(destination)), "sha256": sha(path), "bytes": path.stat().st_size})
    for row in inventory:
        if sha(destination / row["path"]) != row["sha256"]:
            raise ValueError("Archive changed during verification")
    result = {"verified_at": datetime.now(timezone.utc).isoformat(), "root": str(destination),
              "files": inventory, "source_mappings": mappings, "preserved_authoritative_files": preserved,
              "code_snapshot": snapshot_id, "file_count": len(inventory),
              "bytes": sum(row["bytes"] for row in inventory), "hash_verification": "passed"}
    atomic_json(destination / "资产校验清单.json", result)
    return {key: result[key] for key in ("root", "file_count", "bytes", "hash_verification")}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--destination", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(export(args.project_dir, args.session_dir, args.destination), ensure_ascii=True))


if __name__ == "__main__":
    main()
