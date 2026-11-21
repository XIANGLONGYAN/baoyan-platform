"""Paired live query experiment with a fixed protocol and resumable raw evidence."""

import argparse
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from urllib.error import URLError
from urllib.request import urlopen

from judge_cached_comments import atomic_json


def protocol(roster):
    state = json.loads(roster.read_text(encoding="utf-8"))
    targets = state["mentors"]
    selected = ["M001", "M007", "M012"]
    short_names = {"清华大学": "清华", "北京化工大学": "北化", "中国科学技术大学": "中科大"}
    queries = []
    for index, target_id in enumerate(selected):
        mentor = targets[target_id]
        target = {"id": target_id, "name": mentor["name"], "school": mentor["institution"],
                  "department": mentor.get("department", ""), "directions": mentor.get("directions", "")}
        base = short_names.get(target["school"], target["school"]) + " " + target["name"]
        variants = {"short": base, "context": base + " " + target["department"] + " 导师求评"}
        order = ["short", "context"] if index % 2 == 0 else ["context", "short"]
        for strategy in order:
            queries.append({"id": target_id + ":" + strategy, "target": target,
                            "strategy": strategy, "query": variants[strategy]})
    return {"experiment": "paired_query_strategy_pilot", "queries": queries,
            "order": "alternating_AB_BA_AB", "gap_seconds": 10,
            "result_scope": "first20_valid_note_cards_in_returned_order",
            "quality_metric_status": "no_human_positive_reference_set",
            "roster_sha256": hashlib.sha256(roster.read_bytes()).hexdigest(),
            "metrics": ["full_name_in_title_proxy", "unique_note_ids", "paired_overlap",
                        "elapsed_seconds_including_pacing", "verification_events"],
            "stopping": "six_paired_queries_or_first_collector_pause"}


def measure_cards(data, target):
    feeds = data.get("feeds")
    if feeds is None and data.get("count") == 0:
        feeds = []
    if not isinstance(feeds, list):
        raise ValueError("Invalid search result")
    cards = []
    seen = set()
    for feed in feeds:
        if not isinstance(feed, dict):
            continue
        note_id = feed.get("id", "")
        if len(note_id) != 24 or any(char not in "0123456789abcdef" for char in note_id) or note_id in seen:
            continue
        title = feed.get("noteCard", {}).get("displayTitle", "")
        if not isinstance(title, str):
            raise ValueError("Invalid card title")
        seen.add(note_id)
        cards.append({"note_id": note_id, "title": title,
                      "full_name_in_title": target["name"] in title})
        if len(cards) == 20:
            break
    return {"cards": cards, "unique_notes": len(cards),
            "full_name_title_hits": sum(card["full_name_in_title"] for card in cards)}


def metrics(report):
    strategies = {}
    for strategy in ("short", "context"):
        rows = [row for row in report["records"].values()
                if row["strategy"] == strategy and row["status"] == "complete"]
        strategies[strategy] = {
            "completed_queries": len(rows),
            "note_cards": sum(row["unique_notes"] for row in rows),
            "full_name_title_hits": sum(row["full_name_title_hits"] for row in rows),
            "median_elapsed_seconds_including_pacing": round(statistics.median(
                row["elapsed_seconds_including_pacing"] for row in rows), 2) if rows else None,
        }
    pairs = []
    for target_id in dict.fromkeys(row["target"]["id"] for row in report["protocol"]["queries"]):
        short = report["records"].get(target_id + ":short", {})
        context = report["records"].get(target_id + ":context", {})
        if short.get("status") != "complete" or context.get("status") != "complete":
            continue
        left = {card["note_id"] for card in short["cards"]}
        right = {card["note_id"] for card in context["cards"]}
        pairs.append({"target_id": target_id, "shared_note_ids": len(left & right),
                      "short_only_note_ids": len(left - right), "context_only_note_ids": len(right - left)})
    return {"strategies": strategies, "complete_pairs": pairs,
            "verification_events": sum(attempt.get("status") == "verification_required"
                                       for attempt in report["attempts"])}


def trace_reuse(session):
    path = session / "gpt-exploration" / "status.json"
    if not path.exists():
        return None
    report = json.loads(path.read_text(encoding="utf-8"))
    notes = [note for note in report["notes"].values() if note.get("status") == "complete"]
    unique = {note["note_id"] for note in notes}
    avoided = len(notes) - len(unique)
    return {"mentor_note_evaluations": len(notes), "unique_notes": len(unique),
            "avoidable_duplicate_reads": avoided,
            "avoidable_fraction": avoided / len(notes) if notes else None,
            "measurement": "request_count_projection_from_completed_real_trace",
            "latency_improvement": None}


def select_quality_candidates(report):
    selected = []
    discussion = ("求评", "评价", "导师", "课题组", "指导", "毕业")
    for spec in report["protocol"]["queries"]:
        row = report["records"].get(spec["id"], {})
        if row.get("status") != "complete" or not row["cards"]:
            continue
        ranked = sorted(enumerate(row["cards"]), key=lambda pair: (
            -int(pair[1]["full_name_in_title"]),
            -int(any(word in pair[1]["title"] for word in discussion)), pair[0]))
        card = ranked[0][1]
        selected.append({"query_id": spec["id"], "target": spec["target"], "strategy": spec["strategy"],
                         "note_id": card["note_id"], "title": card["title"]})
    return selected


def quality_metrics(quality):
    output = {}
    for strategy in ("short", "context"):
        exposures = 0
        approved = set()
        completed = 0
        for selection in quality["selections"]:
            if selection["strategy"] != strategy:
                continue
            key = selection["target"]["id"] + ":" + selection["note_id"]
            job = quality["jobs"].get(key, {})
            if job.get("status") != "complete":
                continue
            completed += 1
            exposures += len(job["threads"])
            for item in job["evaluation"]["items"]:
                if item.get("model_approved"):
                    approved.add(key + ":" + str(item["id"]))
        output[strategy] = {"judged_queries": completed, "comment_exposures": exposures,
                            "unique_model_approved_items": len(approved)}
    return output


def review_quality(report, folder, session, client, config, save):
    from gpt_comment_explorer import SCREEN, confirmed_useful
    import comment_agent_loop as core
    from judge_cached_comments import checked_result
    from model_session_config import request_json
    quality = report.setdefault("quality", {
        "protocol": {"rule": "full_name_title_then_discussion_title_then_original_rank",
                     "max_notes_per_query": 1, "comments": "first10_including_replies",
                     "model": config["model"], "reasoning_effort": "medium",
                     "prompt_sha256": hashlib.sha256(SCREEN.encode()).hexdigest(),
                     "stage": "exploratory_followup_registered_before_detail_reads"},
        "selections": select_quality_candidates(report), "jobs": {}})
    if quality["protocol"]["prompt_sha256"] != hashlib.sha256(SCREEN.encode()).hexdigest():
        raise ValueError("Quality protocol changed; preserve the existing evaluations first")
    quality["status"] = "running"
    save()
    for selection in quality["selections"]:
        target = selection["target"]
        note_id = selection["note_id"]
        key = target["id"] + ":" + note_id
        if quality["jobs"].get(key, {}).get("status") == "complete":
            continue
        detail_path = folder / ("quality-" + note_id + ".json")
        cache_kind = "experiment_capture"
        if detail_path.exists():
            detail = json.loads(detail_path.read_text())
        elif (session / "gpt-exploration" / (note_id + ".json")).exists():
            detail = json.loads((session / "gpt-exploration" / (note_id + ".json")).read_text())
            cache_kind = "previous_exploration"
        elif (session / "comment-batch" / (note_id + ".json")).exists():
            cached = json.loads((session / "comment-batch" / (note_id + ".json")).read_text())
            detail = cached.get("detail")
            cache_kind = "previous_batch"
        else:
            detail = None
        if detail is None:
            raw = json.loads((folder / (selection["query_id"].replace(":", "-") + ".json")).read_text())
            feed = next(feed for feed in raw["feeds"] if feed.get("id") == note_id)
            detail = client("feeds/detail", {"feed_id": note_id, "xsec_token": feed["xsecToken"],
                                             "load_all_comments": False}).get("data")
            cache_kind = "live_detail"
        if not isinstance(detail, dict) or detail.get("note", {}).get("noteId") != note_id:
            raise ValueError("Wrong quality sample note")
        atomic_json(detail_path, detail)
        threads = core.select_comments(detail.get("comments", {}).get("list", []) or [])
        metadata = {}
        usage = {}
        started = time.monotonic()
        if threads:
            result, usage = request_json(config, SCREEN, json.dumps({"target": target,
                "title": detail["note"].get("title", ""), "body": detail["note"]["desc"],
                "threads": threads}, ensure_ascii=False), response_metadata=metadata)
            if metadata.get("model") != config["model"]:
                raise ValueError("Unexpected served model")
            evaluation = checked_result(result, threads)
        else:
            evaluation = {"items": []}
        for item in evaluation["items"]:
            item["model_approved"] = confirmed_useful(item)
        quality["jobs"][key] = {"status": "complete", "target": target, "note_id": note_id,
            "title": detail["note"].get("title", ""), "body": detail["note"]["desc"],
            "threads": threads, "evaluation": evaluation, "usage": usage, "response": metadata,
            "model_seconds": round(time.monotonic() - started, 2), "detail_source": cache_kind,
            "content_sha256": hashlib.sha256(json.dumps(detail, sort_keys=True).encode()).hexdigest()}
        save()
        print(json.dumps({"quality_jobs": len(quality["jobs"]), "selected_queries": len(quality["selections"])}), flush=True)
    quality.update(status="complete", metrics=quality_metrics(quality))
    save()


def worker(args):
    import fcntl
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))
    from baoyan.modules.xiaohongshu.connector.comment_batch import Collector, Paused
    config = json.loads(sys.stdin.readline()) if args.quality else None
    if config is not None:
        config["max_output_tokens"] = 8192
    os.umask(0o077)
    session = args.session_dir
    folder = session / "query-experiment"
    folder.mkdir(exist_ok=True, mode=0o700)
    path = folder / "status.json"
    design = protocol(args.roster)
    digest = hashlib.sha256(json.dumps(design, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    report = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {
        "protocol": design, "protocol_sha256": digest, "records": {}, "attempts": [],
        "created_at": datetime.now(timezone.utc).isoformat(), "xhs_requests": 0}
    if report["protocol_sha256"] != digest:
        raise ValueError("Protocol changed; preserve and review the existing experiment first")
    report["reuse_trace"] = trace_reuse(session)
    atomic_json(folder / "protocol.json", design)
    previous_requests = report["xhs_requests"]
    client = Collector(18173, (session / "token").read_text().strip(), design["gap_seconds"])

    def save():
        report["xhs_requests"] = previous_requests + client.requests
        report["metrics"] = metrics(report)
        atomic_json(path, report)

    with (session / "comment-batch" / "batch.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            print(json.dumps({"status": "account_busy"}), flush=True)
            return 2
        environment = os.environ.copy()
        environment["AUTH_TOKEN"] = (session / "token").read_text().strip()
        environment["LD_LIBRARY_PATH"] = ":".join(str(session / d / "usr/lib/x86_64-linux-gnu")
                                                 for d in ("browser-libs", "libs"))
        with (folder / "collector.log").open("a") as log:
            process = subprocess.Popen([str(session / "collector"), "-port", "127.0.0.1:18173"],
                cwd=session, env=environment, stdout=log, stderr=subprocess.STDOUT)
            try:
                report["status"] = "running"
                report.pop("active_query", None)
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
                for spec in design["queries"]:
                    if report["records"].get(spec["id"], {}).get("status") == "complete":
                        continue
                    report["active_query"] = spec["id"]
                    save()
                    start = time.monotonic()
                    observed = datetime.now(timezone.utc).isoformat()
                    try:
                        result = client("feeds/search", {"keyword": spec["query"]})
                    except Paused as exc:
                        report["attempts"].append({"query_id": spec["id"], "observed_at": observed,
                            "status": str(exc), "elapsed_seconds_including_pacing": round(time.monotonic() - start, 2)})
                        raise
                    elapsed = round(time.monotonic() - start, 2)
                    atomic_json(folder / (spec["id"].replace(":", "-") + ".json"), result)
                    row = {**spec, **measure_cards(result, spec["target"]), "status": "complete",
                           "observed_at": observed, "elapsed_seconds_including_pacing": elapsed}
                    report["records"][spec["id"]] = row
                    report["attempts"].append({"query_id": spec["id"], "observed_at": observed,
                                               "status": "complete", "elapsed_seconds_including_pacing": elapsed})
                    save()
                    print(json.dumps({"completed_queries": len(report["records"]), "planned_queries": 6}), flush=True)
                report["status"] = "complete"
                report.pop("active_query", None)
                if config is not None:
                    report["status"] = "quality_running"
                    review_quality(report, folder, session, client, config, save)
                    report["status"] = "complete"
            except Paused as exc:
                report["status"] = str(exc)
                if "active_query" not in report:
                    stage = "quality" if report.get("quality", {}).get("status") == "running" else "startup_or_login"
                    report["attempts"].append({"stage": stage, "status": str(exc),
                                                "observed_at": datetime.now(timezone.utc).isoformat()})
            except (ValueError, KeyError, TypeError) as exc:
                report.update(status="invalid_response", error_type=type(exc).__name__)
            except (URLError, TimeoutError) as exc:
                report.update(status="model_or_network_error", error_type=type(exc).__name__,
                              http_status=getattr(exc, "code", None))
            finally:
                if config is not None:
                    config.clear()
                save()
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait()
    print(json.dumps({"status": report["status"], "requests": report["xhs_requests"],
                      "completed_pairs": len(report["metrics"]["complete_pairs"])}), flush=True)
    return 0 if report["status"] == "complete" else 1


def render_report(session, output):
    report = json.loads((session / "query-experiment" / "status.json").read_text(encoding="utf-8"))
    # Publish measurements and public result cards, while leaving access tokens in private captures.
    atomic_json(output / "检索实验记录.json", report)
    lines = ["# 小红书检索实验记录", "", "## 查询策略对照", "",
             f"实验状态 `{report['status']}`，完整配对 {len(report['metrics']['complete_pairs'])}/3。", "",
             "固定三位导师，短查询与增加院系、主题词的查询交替执行。每次统计前二十个有效且不重复的帖子卡片。", "",
             "| 查询策略 | 成功查询 | 帖子卡片条次 | 标题含目标全名条次 | 耗时中位数，秒 |",
             "| --- | --- | --- | --- | --- |"]
    for strategy, values in report["metrics"]["strategies"].items():
        label = "学校简称和姓名" if strategy == "short" else "加入院系和导师求评"
        lines.append(f"| {label} | {values['completed_queries']} | {values['note_cards']} | {values['full_name_title_hits']} | {values['median_elapsed_seconds_including_pacing']} |")
    lines.extend(["", "## 固定查询与顺序", "", "| 顺序 | 导师 | 策略 | 实际查询 |",
                  "| --- | --- | --- | --- |"])
    for index, spec in enumerate(report["protocol"]["queries"], 1):
        lines.append(f"| {index} | {spec['target']['school']} {spec['target']['name']} | {spec['strategy']} | {spec['query']} |")
    lines.extend(["", "耗时包含外层请求间隔、浏览器启动与网络等待。标题含姓名仅作为可观测代理指标，评论相关性、有效信息产出和召回率仍待评估。", "",
                  "三位导师、单轮配对属于先导样本，查询顺序与个性化结果可能影响观察。上下文组同时添加院系与求评词，后续分别检验各因素。当前结果用于提出下一轮假设。", "",
                  "## 每位导师的结果交集", "", "| 导师ID | 共同帖子 | 仅短查询命中 | 仅上下文查询命中 |", "| --- | --- | --- | --- |"])
    for pair in report["metrics"]["complete_pairs"]:
        lines.append(f"| {pair['target_id']} | {pair['shared_note_ids']} | {pair['short_only_note_ids']} | {pair['context_only_note_ids']} |")
    reuse = report.get("reuse_trace")
    quality = report.get("quality")
    if quality:
        lines.extend(["", "## 固定选帖后的评论质量复核", "",
            "每条查询按标题全名、讨论类标题、原排序的固定规则选择一帖。按原顺序最多评估十条评论，回复计入。复用相同原文完成两策略比较。该步骤是搜索结果观察后的探索性补测。", "",
            "| 策略 | 完成复核的查询 | 评论评估条次 | 去重后模型通过项 |", "| --- | --- | --- | --- |"])
        for strategy, values in quality_metrics(quality).items():
            lines.append(f"| {strategy} | {values['judged_queries']} | {values['comment_exposures']} | {values['unique_model_approved_items']} |")
        lines.extend(["", "模型通过项基于归属、具体信息与引用检查，人工金标状态继续保留待确认。没有通过项的来源用于工程分析。"])
        token_count = sum(job.get("usage", {}).get("total_tokens", 0) for job in quality["jobs"].values())
        lines.extend(["", f"本次已完成复核调用记录的 usage 共 {token_count} token。空评论样本跳过模型调用。", "",
            "本轮含目标全名的候选包括招聘、学术介绍和论文新闻，部分没有评论，部分评论属于祝贺或其他缺乏具体导师经历的内容。当前固定选帖规则的有效资料产出需要改进。", "",
            "下一实验在相同搜索结果池中对照姓名优先与具体讨论优先的选帖规则，并检查降权新闻、招聘来源时的正例遗漏。"])
    if reuse:
        lines.extend(["", "## 原帖读取复用的轨迹核算", "",
            f"上一轮真实轨迹共有 {reuse['mentor_note_evaluations']} 次导师与帖子组合评估，对应 {reuse['unique_notes']} 篇不同原帖。按每次评估独立读取计算，可避免的重复读取为 {reuse['avoidable_duplicate_reads']} 次。", "",
            "该数字是基于真实轨迹的请求数量核算，实际耗时收益尚待单独对照测量。"])
    lines.extend(["", "## 后续补测", "",
        "在相同帖子和评论范围下复核对象归属与具体信息质量，统计去重后通过项、人工正负例以及每条有效信息的请求成本。建立多学校、常见名和少见名的独立保留样本，分时段重复对照。", "",
        "保留失败查询、验证事件、模型与规则版本、原始输入和输出。记录人工介入与恢复耗时。新增方案按单因素逐项测试，跨学校与保留样本稳定复现后再提升默认策略。"])
    output.mkdir(parents=True, exist_ok=True)
    (output / "检索实验记录.md").write_text("\n".join(lines), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--worker", action="store_true")
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--roster", type=Path)
    parser.add_argument("--quality", action="store_true")
    args = parser.parse_args()
    if args.worker:
        if not args.session_dir or not args.roster:
            parser.error("Worker requires session-dir and roster")
        return worker(args)
    root = "/mnt/c/Users/13910/Documents/ChatGPT/保研agent/outputs/mentor-xhs"
    command = ["wsl", "-d", "Ubuntu-24.04", "-u", "guo", "--",
        "/home/guo/.cache/xhs-pilot-tools/test-venv/bin/python",
        root + "/baoyan-platform-comment-pr/backend/examples/xhs_query_experiment.py", "--worker",
        "--session-dir", "/home/guo/.local/share/xhs-comment-pilot", "--roster", root + "/state.json"]
    config = None
    if args.quality:
        from local_model_credentials import config_path, load_config
        config = load_config(config_path().with_name("xhs-gpt-judge.dpapi"))
        if not config or config["provider"] != "OpenAI" or config["model"] != "gpt-6.1-sol":
            parser.error("Configure GPT-6.1 Sol Judge first")
        command.append("--quality")
    try:
        result = subprocess.run(command, input=json.dumps(config) + "\n" if config else None,
                                encoding="utf-8").returncode
    finally:
        if config is not None:
            config.clear()
    session = Path(r"\\wsl.localhost\Ubuntu-24.04\home\guo\.local\share\xhs-comment-pilot")
    if (session / "query-experiment" / "status.json").exists():
        render_report(session, Path(__file__).resolve().parents[3] / "检索实验")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
