"""Screen cached inputs with DeepSeek before GPT review, with resumable evidence."""

import argparse
from pathlib import Path

from gpt_comment_explorer import SCREEN, confirmed_useful
from judge_cached_comments import atomic_json
from local_model_credentials import config_path, load_config
from xhs_model_comparison import call_model
from xhs_replay_dataset import digest, read_json, read_lines, sanitize
from xhs_sampling_comparison import flatten, focused_sample, dual_judge_ids


def prepare(session, project, assets):
    roster = list(read_json(project / "state.json")["mentors"].values())
    cases = {}
    for target in read_json(session / "overnight-workflow" / "targets.json"):
        source = session / "comment-batch" / (target["note_id"] + ".json")
        if not source.exists():
            continue
        detail = read_json(source).get("detail")
        profile = next((row for row in roster if row["name"] == target["name"]
                        and row["institution"] == target["school"]), None)
        if not detail or not profile:
            continue
        note = detail["note"]
        rows = flatten(detail.get("comments", {}).get("list", []) or [])
        chosen, _, _ = focused_sample(rows, profile, note.get("desc", ""), roster)
        payload = sanitize({"target": {"id": profile["id"], "name": profile["name"],
            "school": profile["institution"], "department": profile.get("department", ""),
            "directions": profile.get("directions", "")}, "note_id": target["note_id"],
            "title": note.get("title", ""), "body": note.get("desc", ""),
            "threads": [{key: row[key] for key in ("id", "texts", "parent_context")} for row in chosen]})
        cases[digest(payload)] = {"input": payload, "source_sha256": digest(sanitize(detail)),
                                  "selection": "focused_max10_cached_full_comments"}
    for case in read_lines(assets / "扩围对照" / "cases.jsonl"):
        cases.setdefault(digest(case["input"]), {"input": case["input"], "selection": case["scope"]})
    sampling = assets / "抽样策略对照" / "抽样计划.json"
    if sampling.exists():
        for case in read_json(sampling)["cases"]:
            payload = case["input"]["focused"]
            cases.setdefault(digest(payload), {"input": payload, "selection": "previous_development_focused"})
    return [{"case_id": key, **value} for key, value in cases.items()]


def run(args):
    output = getattr(args, "output", None) or args.assets / "串行双Judge"
    output.mkdir(exist_ok=True)
    plan_path = output / "协议.json"
    if not plan_path.exists():
        input_cases = getattr(args, "cases", None)
        if input_cases:
            cases = [{"case_id": digest(case["input"]), "input": case["input"], "selection": case["scope"]}
                     for case in read_lines(input_cases)]
        else:
            cases = prepare(args.session, args.project, args.assets)
        excluded = getattr(args, "exclude_plan", None)
        if excluded:
            prior = {case["case_id"] for case in read_json(excluded)["cases"]}
            cases = [case for case in cases if case["case_id"] not in prior]
        atomic_json(plan_path, {"cases": cases,
            "prompt": SCREEN, "prompt_sha256": digest(SCREEN),
            "order": ["deepseek-v4-pro", "gpt-6.1-sol"], "max_output_tokens": 8192,
            "reasoning_requested": "medium", "deepseek_mapping": "high",
            "standard_status": "provisional_candidate_A_pending_human_label", "xhs_requests": 0})
    plan = read_json(plan_path)
    path = output / "运行状态.json"
    report = read_json(path) if path.exists() else {"plan_sha256": digest(plan), "records": {}}
    if report["plan_sha256"] != digest(plan):
        raise ValueError("Saved protocol changed")
    student = load_config()
    teacher = load_config(config_path().with_name("xhs-gpt-judge.dpapi"))
    if not student or not teacher or student["model"] != "deepseek-v4-pro" or teacher["model"] != "gpt-6.1-sol":
        raise ValueError("Expected model configuration unavailable")
    student.update(max_output_tokens=8192, reasoning_effort="medium")
    teacher["max_output_tokens"] = 8192
    try:
        for case in plan["cases"]:
            saved = report["records"].setdefault(case["case_id"], {})
            if saved.get("student", {}).get("status") != "complete":
                saved["student"] = call_model(student, plan["prompt"], case)
                atomic_json(path, report)
            result = saved["student"]
            if result.get("status") != "complete":
                report["status"] = "model_error"
                break
            selected = {item["id"] for item in result["audited"]["items"] if confirmed_useful(item)}
            saved["deepseek_candidate_ids"] = sorted(selected)
            if selected and saved.get("teacher", {}).get("status") != "complete":
                # Keep all selected input context, hide the first judge's decisions.
                saved["teacher"] = call_model(teacher, plan["prompt"], case)
            saved["human_queue_ids"] = sorted(dual_judge_ids(saved))
            atomic_json(path, report)
            print(str({"completed": len(report["records"]), "planned": len(plan["cases"]),
                       "candidates": len(saved["human_queue_ids"])}), flush=True)
            if selected and saved.get("teacher", {}).get("status") != "complete":
                report["status"] = "model_error"
                break
        else:
            report["status"] = "complete"
        queue = []
        for case in plan["cases"]:
            saved = report["records"].get(case["case_id"], {})
            for thread in case["input"]["threads"]:
                if thread["id"] in saved.get("human_queue_ids", []):
                    queue.append({"case_id": case["case_id"], "target": case["input"]["target"],
                        "thread": thread, "source_url": "https://www.xiaohongshu.com/explore/" + case["input"]["note_id"],
                        "human_status": "pending"})
        atomic_json(output / "人工审核候选.json", {"items": queue})
        report["human_queue_count"] = len(queue)
        stats = {}
        for arm in ("student", "teacher"):
            rows = [record[arm] for record in report["records"].values() if arm in record]
            stats[arm] = {"completed": sum(row["status"] == "complete" for row in rows),
                "api_attempts": sum(len(row.get("attempts", [])) for row in rows),
                "tokens": sum(attempt.get("usage", {}).get("total_tokens", 0)
                              for row in rows for attempt in row.get("attempts", []))}
        report["metrics"] = stats
        atomic_json(path, report)
        (output / "批次报告.md").write_text("\n".join([
            "# 串行双Judge批次", "", f"状态 {report['status']}，固定输入 {len(plan['cases'])} 个案例。",
            "", "先DeepSeek筛选，出现候选后再由GPT独立读取同一输入，人工队列取同一评论ID交集。",
            "", f"DeepSeek完成 {stats['student']['completed']} 例，记录token {stats['student']['tokens']}。",
            f"GPT完成 {stats['teacher']['completed']} 例，记录token {stats['teacher']['tokens']}。",
            f"实际请求次数DeepSeek {stats['student']['api_attempts']}，GPT {stats['teacher']['api_attempts']}，含重试。空评论案例直接完成。",
            f"双Judge候选 {len(queue)} 条，人工标签待确认。",
            "", "当前采用候选A的暂行标准。两模型通过代表筛选判断，事实核实状态继续保留。",
            "DeepSeek排除项尚未逐条交GPT或人工审核，整体召回率未知。",
            "来源、输入、提示词、模型响应和参数分别保存在协议.json及运行状态.json。"
        ]), encoding="utf-8")
        return 0 if report["status"] == "complete" else 1
    finally:
        student.clear()
        teacher.clear()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--exclude-plan", type=Path)
    parser.add_argument("--cases", type=Path)
    raise SystemExit(run(parser.parse_args()))
