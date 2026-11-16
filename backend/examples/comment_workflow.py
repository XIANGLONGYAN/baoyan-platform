"""Local bounded collection and cached review workflow, with per-note checkpoints."""

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import HTTPError, URLError

import comment_agent_loop as review
from model_session_config import prompt_config


def candidates(roster_path, captures, limit):
    roster = json.loads(roster_path.read_text(encoding="utf-8"))
    notes = {}
    for mentor in roster["mentors"].values():
        for post in mentor.get("posts", []):
            note_id = post.get("note_id", "")
            if len(note_id) != 24 or note_id in notes:
                continue
            if (captures / f"{note_id}.json").exists():
                continue
            if post.get("status") not in {"evaluated", "target_identity_unconfirmed"}:
                continue
            notes[note_id] = {
                "note_id": note_id, "query": post.get("query") or
                mentor["school"] + " " + mentor["name"],
                "title": post.get("title", ""), "school": mentor["school"],
                "name": mentor["name"],
                "prior_status": post.get("status"),
            }
    return sorted(notes.values(), key=lambda note: note["prior_status"] != "evaluated")[:limit]


def worker(args):
    import fcntl
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from baoyan.modules.xiaohongshu.connector.comment_batch import (
        Collector, atomic_json, collect,
    )
    config = {} if args.collect_only else json.loads(sys.stdin.readline())
    os.umask(0o077)
    session = args.session_dir
    captures = session / "comment-batch"
    captures.mkdir(exist_ok=True, mode=0o700)
    output = session / "overnight-workflow"
    output.mkdir(exist_ok=True, mode=0o700)
    targets_path = output / "targets.json"
    if targets_path.exists():
        targets = json.loads(targets_path.read_text())
    else:
        targets = candidates(args.roster, captures, args.limit)
        atomic_json(targets_path, targets)
    report_path = output / "status.json"
    review.PRIVATE = session
    started = time.monotonic()
    client = Collector(18173, (session / "token").read_text().strip(), 10)

    def save():
        report["requests_this_run"] = client.requests
        report["seconds_this_run"] = round(time.monotonic() - started, 2)
        atomic_json(report_path, report)

    with (captures / "batch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX if args.wait_lock else fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print("batch_already_running", flush=True)
            return 2
        report = json.loads(report_path.read_text()) if report_path.exists() else {"jobs": {}}
        evaluation_only = bool(config) and len(report["jobs"]) >= len(targets)
        if "requests_this_run" in report:
            report.setdefault("run_history", []).append({
                "status": report.get("status"), "requests": report["requests_this_run"],
                "seconds": report.get("seconds_this_run"),
            })
        report.update(status="running", target_count=len(targets))
        if config:
            report.update(model=config["model"], provider=config["provider"])
        environment = os.environ.copy()
        environment["AUTH_TOKEN"] = (session / "token").read_text().strip()
        environment["LD_LIBRARY_PATH"] = ":".join(
            str(session / directory / "usr/lib/x86_64-linux-gnu")
            for directory in ("browser-libs", "libs"))
        with (output / "collector.log").open("a") as log:
            process = subprocess.Popen(
                [str(session / "collector"), "-port", "127.0.0.1:18173"],
                cwd=session, env=environment, stdout=log, stderr=subprocess.STDOUT)
            try:
                import urllib.request
                for attempt in range(15):
                    if process.poll() is not None:
                        raise RuntimeError("collector_start_failed")
                    try:
                        with urllib.request.urlopen("http://127.0.0.1:18173/health", timeout=2):
                            break
                    except (URLError, TimeoutError):
                        time.sleep(1)
                for index, target in enumerate(targets):
                    if index and index % 10 == 0:
                        time.sleep(60)
                    note_id = target["note_id"]
                    job = report["jobs"].setdefault(note_id, {})
                    if job.get("status") == "complete" or (
                        args.collect_only and job.get("status") == "awaiting_evaluation"):
                        continue
                    if evaluation_only:
                        capture_path = captures / f"{note_id}.json"
                        if not capture_path.exists():
                            continue
                        cached = json.loads(capture_path.read_text())
                        if cached.get("result", {}).get("status") != "complete":
                            continue
                    report["active_note"] = note_id
                    save()
                    result = collect([target], client, captures, 1)
                    job["collection"] = result
                    if result["status"] == "collector_request_timeout":
                        job["status"] = "collection_timeout"
                        save()
                        continue
                    if result["status"] != "batch_finished":
                        report["status"] = result["status"]
                        save()
                        break
                    if result["pending"] and target["title"]:
                        fallback = {**target, "query": target["title"][:50]}
                        result = collect([fallback], client, captures, 1)
                        job["title_followup"] = result
                        if result["status"] != "batch_finished":
                            report["status"] = result["status"]
                            save()
                            break
                    if result["pending"]:
                        job["status"] = "collection_incomplete"
                        save()
                        continue
                    detail = json.loads((captures / f"{note_id}.json").read_text())["detail"]
                    if args.collect_only:
                        job["status"] = "awaiting_evaluation"
                        save()
                        print(json.dumps({"job": index + 1, "note_id": note_id,
                                          "status": job["status"]}), flush=True)
                        continue
                    threads = review.select_comments(detail["comments"]["list"] or [])
                    try:
                        if threads:
                            evaluation, usage = review.evaluate(
                                threads, detail["note"]["desc"], target["name"],
                                target["school"], config)
                            checked = review.audit(evaluation, threads)
                            job.update(evaluation=checked, usage=usage,
                                       evaluated_comments=len(threads), scope="first10_including_replies")
                        else:
                            job.update(evaluated_comments=0, usage={}, scope="no_comments")
                        job["status"] = "complete"
                    except HTTPError as exc:
                        job.update(status="model_api_error", http_status=exc.code)
                        report["status"] = "model_api_error"
                        save()
                        break
                    except (URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
                        job["status"] = "model_evaluation_failed"
                        job["error_type"] = type(exc).__name__
                        if hasattr(exc, "usage"):
                            job["usage"] = exc.usage
                            job["finish_reason"] = exc.finish_reason
                        # Continue collecting independent notes and leave this review pending.
                        save()
                        continue
                    save()
                    print(json.dumps({"job": index + 1, "note_id": note_id,
                                      "status": job["status"],
                                      "tokens": job["usage"].get("total_tokens", 0)}), flush=True)
                else:
                    report["status"] = "finished_with_gaps" if any(
                        job.get("status") != "complete" for job in report["jobs"].values()
                    ) else "complete"
                save()
            finally:
                config.clear()
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    print(json.dumps({"status": report["status"], "jobs": len(report["jobs"]),
                      "requests": client.requests}), flush=True)
    return 0 if report["status"] == "complete" else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--collect-only", action="store_true")
    parser.add_argument("--wait-lock", action="store_true")
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--limit", type=int, default=30)
    args = parser.parse_args()
    if args.worker:
        if not args.session_dir or not args.roster or not 1 <= args.limit <= 30:
            parser.error("worker needs session-dir, roster and limit in 1..30")
        return worker(args)
    config = prompt_config(
        "确认并启动今晚批次", provider="DeepSeek", model="deepseek-v4-pro",
        notice="最多30篇新帖，逐帖评估前10条，遇验证暂停。")
    linux_root = "/mnt/c/Users/13910/Documents/ChatGPT/保研agent/outputs/mentor-xhs"
    command = [
        "wsl", "--", "/home/guo/.cache/xhs-pilot-tools/test-venv/bin/python",
        linux_root + "/baoyan-platform-comment-pr/backend/examples/comment_workflow.py",
        "--worker", "--wait-lock", "--session-dir", "/home/guo/.local/share/xhs-comment-pilot",
        "--roster", linux_root + "/mentor-comment-collection.json",
    ]
    try:
        return subprocess.run(command, input=json.dumps(config) + "\n",
                              encoding="utf-8").returncode
    finally:
        config.clear()


if __name__ == "__main__":
    raise SystemExit(main())
