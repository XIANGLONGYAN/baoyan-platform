"""Collect a pre-partitioned, multi-institution cohort for model comparisons."""

import argparse
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

import comment_agent_loop as core
from judge_cached_comments import atomic_json
from xhs_replay_dataset import digest, read_lines, sanitize, write_lines


def make_plan(roster, frozen_cases):
    old_targets = {(case["input"]["target"]["school"], case["input"]["target"]["name"]) for case in frozen_cases}
    rows = list(json.loads(roster.read_text(encoding="utf-8"))["mentors"].values())[27:]
    terms = ("求评", "评价", "怎么样", "毕业", "组里", "指导", "避雷")
    def score(row):
        text = " ".join(source.get("text_excerpt", "") for source in row.get("sources", []))
        return sum(term in text for term in terms)
    rows.sort(key=lambda row: (-score(row), row["id"]))
    selected = []
    schools = set()
    aliases = {"中国科学技术大学": "中科大", "中国科学院大连化学物理研究所": "大化所",
               "上海科技大学": "上科大", "南方科技大学": "南科大", "北京大学": "北大",
               "华中科技大学": "华科", "华南理工大学": "华南理工", "厦门大学": "厦大"}
    for row in rows:
        school, name = row["institution"], row["name"]
        if school in schools or (school, name) in old_targets:
            continue
        schools.add(school)
        base = aliases.get(school, school) + " " + name
        selected.append({"id": row["id"], "school": school, "name": name,
            "department": row.get("department", ""), "directions": row.get("directions", ""),
            "official_profile": row.get("official_profile", ""),
            "split": "development" if len(selected) % 2 == 0 else "prospective",
            "queries": [base, base + " 评价"]})
        if len(selected) == 8:
            break
    return {"targets": selected, "excluded_note_ids": sorted({case["note_id"] for case in frozen_cases}),
            "max_notes_per_target": 2, "comments_per_note": 10, "gap_seconds": 10,
            "selection": "discussion_type_with_identity_and_news_downranking",
            "created_at": datetime.now(timezone.utc).isoformat(), "schema": "expanded-cohort-v1"}


def ranked_cards(cards, name, identity_first=False):
    specific = ("求评", "评价", "怎么样", "避雷", "指导", "组内", "读研", "实验室")
    general = ("导师", "推荐", "课题组", "毕业")
    news = ("论文", "发表", "招聘", "招生", "学术大咖", "喜事")
    def rank(pair):
        index, card = pair
        title = card["title"]
        score = 3 * sum(term in title for term in specific) + sum(term in title for term in general)
        score += 2 * (name in title) - 3 * sum(term in title for term in news)
        return (-(name in title), -score, index) if identity_first else (-score, index)
    return [card for _, card in sorted(enumerate(cards), key=rank)]


def failure_reason(reason, log_path, log_offset):
    if reason != "collector_error":
        return reason
    with log_path.open("rb") as log:
        log.seek(log_offset)
        lines = log.read().decode("utf-8", errors="replace").splitlines()
    errors = [line for line in lines if 'level=error msg="服务器内部错误: ' in line]
    if not errors:
        return reason
    last_error = errors[-1]
    if '服务器内部错误: context deadline exceeded, path: /api/v1/' in last_error:
        return "collector_request_timeout"
    if '服务器内部错误: navigation failed: net::ERR_NAME_NOT_RESOLVED, path: /api/v1/' in last_error:
        return "collector_unreachable"
    return reason


def worker(args):
    import fcntl
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from baoyan.modules.xiaohongshu.connector.comment_batch import Collector, Paused
    os.umask(0o077)
    plan = json.loads((args.output / "采集计划.json").read_text(encoding="utf-8"))
    path = args.output / "采集状态.json"
    report = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "plan_sha256": digest(plan), "searches": {}, "notes": {}, "xhs_requests": 0, "events": []}
    if report["plan_sha256"] != digest(plan):
        raise ValueError("Cohort plan changed")
    private = args.session_dir / "expanded-collection"
    if plan.get("private_namespace"):
        private = private / digest(plan)[:16]
    private.mkdir(parents=True, exist_ok=True, mode=0o700)
    previous = report["xhs_requests"]
    client = Collector(18173, (args.session_dir / "token").read_text().strip(), plan["gap_seconds"])

    def save():
        report["xhs_requests"] = previous + client.requests
        atomic_json(path, report)
        cases = [job["case"] for job in report["notes"].values() if job.get("status") == "complete"]
        write_lines(args.output / "cases.jsonl", cases)

    with (args.session_dir / "comment-batch" / "batch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "account_busy"}), flush=True)
            return 2
        environment = os.environ.copy()
        environment["AUTH_TOKEN"] = (args.session_dir / "token").read_text().strip()
        environment["LD_LIBRARY_PATH"] = ":".join(str(args.session_dir / name / "usr/lib/x86_64-linux-gnu")
            for name in ("browser-libs", "libs"))
        with (private / "collector.log").open("a") as log:
            log_offset = log.tell()
            process = subprocess.Popen([str(args.session_dir / "collector"), "-port", "127.0.0.1:18173"],
                cwd=args.session_dir, env=environment, stdout=log, stderr=subprocess.STDOUT)
            try:
                report["status"] = "running"
                save()
                for attempt in range(15):
                    if process.poll() is not None:
                        raise Paused("collector_start_failed")
                    try:
                        with urlopen("http://127.0.0.1:18173/health", timeout=2):
                            break
                    except (URLError, TimeoutError):
                        time.sleep(1)
                if client("login/status").get("is_logged_in") is not True:
                    raise Paused("login_required")
                for target in plan["targets"]:
                    pool = {}
                    for index, query in enumerate(target["queries"]):
                        query_id = target["id"] + ":" + str(index)
                        raw_path = private / (target["id"] + "-search-" + str(index) + ".json")
                        if query_id not in report["searches"]:
                            started = time.monotonic()
                            data = client("feeds/search", {"keyword": query})
                            atomic_json(raw_path, data)
                            report["searches"][query_id] = {"query": query,
                                "observed_at": datetime.now(timezone.utc).isoformat(),
                                "seconds_including_pacing": round(time.monotonic() - started, 2)}
                            save()
                        data = json.loads(raw_path.read_text(encoding="utf-8"))
                        for feed in (data.get("feeds") or [])[:20]:
                            note_id = feed.get("id", "")
                            if len(note_id) != 24 or not feed.get("xsecToken") or note_id in plan["excluded_note_ids"]:
                                continue
                            pool.setdefault(note_id, {"note_id": note_id, "title": feed.get("noteCard", {}).get("displayTitle", ""),
                                                       "xsec_token": feed["xsecToken"]})
                    atomic_json(args.output / "候选池" / (target["id"] + ".json"), sanitize(list(pool.values())))
                    if args.search_only:
                        continue
                    selected = []
                    candidates = ranked_cards(list(pool.values()), target["name"], plan.get("identity_first", False))
                    if plan.get("selection_mode") == "model":
                        selection_path = args.output / "模型选帖.json"
                        if not selection_path.exists():
                            raise Paused("awaiting_model_selection")
                        selection = json.loads(selection_path.read_text(encoding="utf-8"))[target["id"]]
                        if len(selection) > plan["max_notes_per_target"] or len(selection) != len(set(selection)) or any(note not in pool for note in selection):
                            raise ValueError("Invalid model source selection")
                        candidates = [pool[note] for note in selection]
                    for card in candidates:
                        shared_splits = {job["split"] for job in report["notes"].values() if job["note_id"] == card["note_id"]}
                        if shared_splits and target["split"] not in shared_splits:
                            continue
                        selected.append(card)
                        if len(selected) == plan["max_notes_per_target"]:
                            break
                    for card in selected:
                        note_id = card["note_id"]
                        key = target["id"] + ":" + note_id
                        job = report["notes"].setdefault(key, {"note_id": note_id, "split": target["split"]})
                        if job.get("status") == "complete":
                            continue
                        detail_path = private / (note_id + ".json")
                        shared_path = None
                        if plan.get("shared_evidence_relative"):
                            shared_path = args.output / plan["shared_evidence_relative"] / (note_id + ".json")
                        read_origin = "live"
                        if detail_path.exists():
                            detail = json.loads(detail_path.read_text(encoding="utf-8"))
                            read_origin = "private_cache"
                        elif shared_path and shared_path.exists():
                            detail = json.loads(shared_path.read_text(encoding="utf-8"))
                            read_origin = "shared_cache"
                        else:
                            detail = client("feeds/detail", {"feed_id": note_id, "xsec_token": card["xsec_token"],
                                                             "load_all_comments": False}).get("data")
                            if not isinstance(detail, dict) or detail.get("note", {}).get("noteId") != note_id:
                                raise ValueError("Wrong note returned")
                            atomic_json(detail_path, detail)
                        if not isinstance(detail, dict) or detail.get("note", {}).get("noteId") != note_id:
                            raise ValueError("Wrong cached note returned")
                        if shared_path and not shared_path.exists():
                            atomic_json(shared_path, sanitize(detail))
                        limit = plan.get("comments_per_note", 10)
                        if plan.get("comment_sampling") == "target_thread_priority":
                            from xhs_sampling_comparison import flatten, focused_sample
                            roster_path = Path(__file__).resolve().parents[3] / "state.json"
                            roster = list(json.loads(roster_path.read_text(encoding="utf-8"))["mentors"].values())
                            rows = flatten(detail.get("comments", {}).get("list", []) or [])
                            chosen, _, _ = focused_sample(rows, target, detail["note"].get("desc", ""), roster, limit=limit)
                            threads = [{key: row[key] for key in ("id", "texts", "parent_context")} for row in chosen]
                        else:
                            threads = core.select_comments(detail.get("comments", {}).get("list", []) or [], limit=limit)
                        clean_target = {key: target[key] for key in ("id", "school", "name", "department", "directions")}
                        payload = sanitize({"target": clean_target, "note_id": note_id,
                            "title": detail["note"].get("title", ""), "body": detail["note"]["desc"], "threads": threads})
                        case = {"case_id": "new_" + digest(payload)[:24], "note_id": note_id,
                            "input": payload, "input_sha256": digest(payload), "split": target["split"],
                            "source_url": "https://www.xiaohongshu.com/explore/" + note_id,
                            "scope": plan.get("comment_sampling", "first") + str(limit) + "_including_replies", "human_status": "unreviewed",
                            "read_origin": read_origin,
                            "collected_at": datetime.now(timezone.utc).isoformat() if read_origin == "live" else None,
                            "assembled_at": datetime.now(timezone.utc).isoformat(),
                            "evidence_freshness": "live" if read_origin == "live" else "cached_capture_time_unknown"}
                        job.update(status="complete", case=case)
                        atomic_json(args.output / "evidence" / (note_id + ".json"), sanitize(detail))
                        save()
                        print(json.dumps({"targets_searched": sum(all(candidate["id"] + ":" + str(index) in report["searches"]
                            for index in range(len(candidate["queries"]))) for candidate in plan["targets"]),
                            "cases": len(report["notes"]), "comments": sum(len(row.get("case", {}).get("input", {}).get("threads", []))
                            for row in report["notes"].values())}), flush=True)
                report["status"] = "search_complete" if args.search_only else "complete"
            except Paused as exc:
                reason = failure_reason(str(exc), private / "collector.log", log_offset)
                report["status"] = reason
                event = {"at": datetime.now(timezone.utc).isoformat(), "status": reason}
                if reason != str(exc):
                    event.update(original_status=str(exc), diagnostic_source="collector_log_current_attempt")
                report["events"].append(event)
            except (ValueError, KeyError, TypeError) as exc:
                report.update(status="invalid_response", error_type=type(exc).__name__)
            finally:
                save()
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    print(json.dumps({"status": report["status"], "requests": report["xhs_requests"], "cases": len(report["notes"])}), flush=True)
    return 0 if report["status"] in {"complete", "search_complete"} else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--search-only", action="store_true")
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--frozen", type=Path)
    args = parser.parse_args()
    if args.worker:
        return worker(args)
    args.output.mkdir(parents=True, exist_ok=True)
    if not (args.output / "采集计划.json").exists():
        if not args.roster or not args.frozen:
            parser.error("New cohort needs roster and frozen cases")
        atomic_json(args.output / "采集计划.json", make_plan(args.roster, read_lines(args.frozen / "cases.jsonl")))
    linux_output = "/mnt/" + args.output.drive[0].lower() + str(args.output)[2:].replace("\\", "/")
    examples = Path(__file__).resolve().parent
    root = "/mnt/" + examples.drive[0].lower() + str(examples)[2:].replace("\\", "/")
    command = ["wsl", "-d", "Ubuntu-24.04", "-u", "guo", "--",
        "/home/guo/.cache/xhs-pilot-tools/test-venv/bin/python", root + "/xhs_expanded_collect.py",
        "--worker", "--session-dir", "/home/guo/.local/share/xhs-comment-pilot", "--output", linux_output]
    if args.search_only:
        command.append("--search-only")
    return subprocess.run(command).returncode


if __name__ == "__main__":
    raise SystemExit(main())
