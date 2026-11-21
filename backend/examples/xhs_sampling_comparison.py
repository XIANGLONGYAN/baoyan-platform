"""Compare chronological and entity-focused samples from the same full cached posts."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
from pathlib import Path
import re

from gpt_comment_explorer import SCREEN, confirmed_useful
from judge_cached_comments import atomic_json
from local_model_credentials import config_path, load_config
from xhs_model_comparison import call_model
from xhs_replay_dataset import digest, read_json, sanitize


def flatten(comments):
    rows = []
    for parent_index, parent in enumerate(comments):
        rows.append({"id": len(rows), "texts": [parent.get("content", "")], "parent_context": "", "thread": parent_index})
        for reply in parent.get("subComments", []) or []:
            rows.append({"id": len(rows), "texts": [reply.get("content", "")],
                         "parent_context": parent.get("content", ""), "thread": parent_index})
    return rows


def dual_judge_ids(records):
    passed = []
    for arm in ("teacher", "student"):
        result = records.get(arm, {})
        passed.append({row["id"] for row in result.get("audited", {}).get("items", [])
                       if result.get("status") == "complete" and confirmed_useful(row)})
    return passed[0] & passed[1]


def focused_sample(rows, target, body, roster, limit=10):
    aliases = [target["name"]] + [row["value"] for row in target.get("variants", []) if len(row.get("value", "")) >= 2]
    aliases = {alias.lower() for alias in aliases}
    surname = target["name"][0]
    mentioned = {row["name"] for row in roster if row.get("name") and row["name"] in body and row["name"].startswith(surname)}
    short_reference_allowed = mentioned == {target["name"]}
    surname_pattern = re.compile(r"(?<![\u4e00-\u9fffA-Za-z0-9])" + re.escape(surname) + r"(?=老师|导|组|不建议|建议|不推荐|怎么样)")
    def anchored(text):
        return any(alias in text.lower() for alias in aliases) or (short_reference_allowed and bool(surname_pattern.search(text)))
    anchored_threads = {row["thread"] for row in rows if anchored(row["texts"][0])}
    information = ("经费", "补助", "指导", "毕业", "组会", "实验", "文章", "项目", "工资", "工作", "横向", "周末")
    questions = ("请问", "怎么样", "如何", "可以问", "谢谢", "求私", "求问")
    ranked = []
    for row in rows:
        text = row["texts"][0]
        score = 8 * anchored(text) + 5 * (row["thread"] in anchored_threads)
        score += 2 * sum(word in text for word in information) - sum(word in text for word in questions)
        ranked.append((score, row))
    ranked.sort(key=lambda pair: (-pair[0], pair[1]["id"]))
    chosen = sorted((row for _, row in ranked[:limit]), key=lambda row: row["id"])
    return chosen, {str(row["id"]): score for score, row in ranked}, short_reference_allowed


def make_cases(session, project, output):
    roster = list(read_json(project / "state.json")["mentors"].values())
    by_id = {row["id"]: row for row in roster}
    historical = read_json(session / "overnight-workflow" / "targets.json")
    selected = []
    for target_id in ("M012", "M001", "M007"):
        target = by_id[target_id]
        paths = []
        if target_id == "M012":
            paths = [session / "comment-batch" / "6a0041820000000007011b8d.json"]
        paths += [session / "comment-batch" / (row["note_id"] + ".json") for row in historical
                  if row["name"] == target["name"] and row["school"] == target["institution"]]
        for path in paths:
            if not path.exists():
                continue
            raw = read_json(path)
            detail = raw.get("detail")
            if not detail or len(flatten(detail.get("comments", {}).get("list", []) or [])) <= 10:
                continue
            note_id = detail["note"]["noteId"]
            rows = flatten(detail["comments"]["list"])
            focused, scores, surname_allowed = focused_sample(rows, target, detail["note"]["desc"], roster)
            canonical = {"id": target_id, "name": target["name"], "school": target["institution"],
                "department": target.get("department", ""), "directions": target.get("directions", "")}
            variants = {}
            for mode, chosen in (("chronological", rows[:10]), ("focused", focused)):
                threads = [{key: row[key] for key in ("id", "texts", "parent_context")} for row in chosen]
                variants[mode] = sanitize({"target": canonical, "note_id": note_id,
                    "title": detail["note"].get("title", ""), "body": detail["note"]["desc"], "threads": threads})
            selected.append({"id": target_id + ":" + note_id, "target": canonical, "note_id": note_id,
                "source_comment_count": len(rows), "input": variants, "focus_scores": scores,
                "conditional_surname_anchor": surname_allowed, "source_sha256": digest(sanitize(detail))})
            atomic_json(output / "evidence" / (note_id + ".json"), sanitize(detail))
            break
    return selected


def run(session, project, output):
    output.mkdir(parents=True, exist_ok=True)
    plan_path = output / "抽样计划.json"
    if not plan_path.exists():
        atomic_json(plan_path, {"schema": "sampling-ab-v1", "scope": "development_exploration",
            "created_at": datetime.now(timezone.utc).isoformat(), "xhs_requests": 0,
            "model_input_limit": 10, "cases": make_cases(session, project, output)})
    plan = read_json(plan_path)
    path = output / "对照状态.json"
    report = read_json(path) if path.exists() else {"plan_sha256": digest(plan), "records": {}, "status": "running"}
    if report["plan_sha256"] != digest(plan):
        raise ValueError("Sampling plan changed")
    teacher = load_config(config_path().with_name("xhs-gpt-judge.dpapi"))
    student = load_config()
    if not teacher or not student or teacher["model"] != "gpt-6.1-sol" or student["model"] != "deepseek-v4-pro":
        raise ValueError("Configure both models first")
    teacher["max_output_tokens"] = 8192
    student.update(max_output_tokens=8192, reasoning_effort="medium")
    protocol_path = output / "运行协议.json"
    if not protocol_path.exists():
        (output / "筛选提示词.txt").write_text(SCREEN, encoding="utf-8")
        atomic_json(protocol_path, {"plan_sha256": digest(plan), "prompt_sha256": digest(SCREEN),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "recording_phase": "post_run_reconstruction" if report["records"] else "before_model_calls",
            "teacher_model": teacher["model"], "student_model": student["model"],
            "max_output_tokens": 8192, "teacher_reasoning": "medium", "student_requested_reasoning": "medium",
            "student_documented_mapping": "high", "human_gold_count": 0,
            "independent_judge_prompt": SCREEN + "\n请独立核对原文归属和具体信息，保留明确的待核实状态。"})
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            for index, case in enumerate(plan["cases"]):
                modes = ["chronological", "focused"] if index % 2 == 0 else ["focused", "chronological"]
                for mode in modes:
                    key = case["id"] + ":" + mode
                    saved = report["records"].setdefault(key, {})
                    payload = case["input"][mode]
                    request_case = {"input": payload}
                    pending = {arm: executor.submit(call_model, dict(config), SCREEN, request_case)
                        for arm, config in (("teacher", teacher), ("student", student))
                        if saved.get(arm, {}).get("status") != "complete"}
                    for arm, future in pending.items():
                        saved[arm] = future.result()
                        atomic_json(path, report)
                    print(json.dumps({"sampling_pairs_started": len(report["records"]), "planned_pairs": len(plan["cases"]) * 2}), flush=True)
        candidates = []
        for case in plan["cases"]:
            key = case["id"] + ":focused"
            proposed = dual_judge_ids(report["records"].get(key, {}))
            if not proposed:
                continue
            if "independent_judge" not in report["records"][key]:
                report["records"][key]["independent_judge"] = call_model(teacher,
                    SCREEN + "\n请独立核对原文归属和具体信息，保留明确的待核实状态。", {"input": case["input"]["focused"]})
                atomic_json(path, report)
            reviewed = report["records"][key]["independent_judge"]
            approved = {row["id"] for row in reviewed.get("audited", {}).get("items", []) if confirmed_useful(row)}
            for row in case["input"]["focused"]["threads"]:
                if row["id"] in proposed & approved:
                    candidates.append({"target": case["target"], "note_id": case["note_id"], "thread": row,
                                       "source_url": "https://www.xiaohongshu.com/explore/" + case["note_id"],
                                       "human_status": "pending", "judges": {
                                           arm: report["records"][key][arm] for arm in ("teacher", "student", "independent_judge")}})
        atomic_json(output / "通过复核候选.json", {"policy": "gpt_and_deepseek_and_gpt_recheck", "items": candidates})
        metrics = {}
        for mode in ("chronological", "focused"):
            metrics[mode] = {}
            for arm in ("teacher", "student"):
                rows = [report["records"].get(case["id"] + ":" + mode, {}).get(arm, {}) for case in plan["cases"]]
                metrics[mode][arm] = {"completed_cases": sum(row.get("status") == "complete" for row in rows),
                    "retained": sum(confirmed_useful(item) for row in rows for item in row.get("audited", {}).get("items", [])),
                    "recorded_tokens": sum(attempt.get("usage", {}).get("total_tokens", 0) for row in rows for attempt in row.get("attempts", []))}
        report.update(status="complete" if all(row.get("status") == "complete" for saved in report["records"].values()
            for arm, row in saved.items() if arm in {"teacher", "student"}) else "partial",
            metrics=metrics, reviewed_candidate_count=len(candidates), xhs_requests=0)
        atomic_json(path, report)
        lines = ["# 缓存评论抽样对照", "", f"固定原帖 {len(plan['cases'])} 篇，两种抽样每帖最多10条，实际小红书访问0次。", "",
            "本轮为开发探索样本，具体导师及缓存根据已有线索选择。模型判断保留待人工核实状态。", "",
            "| 抽样 | GPT通过条数 | DeepSeek通过条数 |", "| --- | --- | --- |"]
        for mode, values in metrics.items():
            lines.append(f"| {mode} | {values['teacher']['retained']} | {values['student']['retained']} |")
        lines.extend(["", f"GPT与DeepSeek双重Judge及额外GPT复核共同通过的候选共 {len(candidates)} 条，保留原文与链接，人工金标状态待确认。"])
        (output / "抽样对照报告.md").write_text("\n".join(lines), encoding="utf-8")
        print(json.dumps({"status": report["status"], "metrics": metrics, "reviewed_candidates": len(candidates)}), flush=True)
        return 0 if report["status"] == "complete" else 1
    finally:
        teacher.clear()
        student.clear()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--session-dir", type=Path, required=True)
    parser.add_argument("--project-dir", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    return run(args.session_dir, args.project_dir, args.output)


if __name__ == "__main__":
    raise SystemExit(main())
