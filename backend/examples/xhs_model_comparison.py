"""Compare a teacher, a student baseline, and teacher-example prompting on fixed inputs."""

import argparse
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
import time
from urllib.error import HTTPError, URLError

from gpt_comment_explorer import SCREEN, confirmed_useful
from judge_cached_comments import atomic_json, checked_result
from local_model_credentials import config_path, load_config
from model_session_config import request_json
from xhs_replay_dataset import digest, read_json, read_lines, sanitize, verify_dataset, write_lines


def call_model(config, prompt, case):
    started = time.monotonic()
    observed_at = datetime.now(timezone.utc).isoformat()
    if not case["input"]["threads"]:
        return {"status": "complete", "output": {"items": []}, "audited": {"items": []},
                "usage": {}, "response": {}, "seconds": 0, "attempts": [], "observed_at": observed_at}
    attempts = []
    for attempt in range(2):
        metadata = {}
        usage = {}
        try:
            output, usage = request_json(config, prompt, json.dumps(case["input"], ensure_ascii=False), response_metadata=metadata)
            actual = metadata.get("model", "")
            if actual != config["model"] and not actual.startswith(config["model"] + "-"):
                raise ValueError("Unexpected served model")
            audited = checked_result(deepcopy(output), case["input"]["threads"])
            attempts.append({"status": "complete", "usage": usage, "response": metadata})
            return {"status": "complete", "output": sanitize(output), "audited": sanitize(audited),
                "usage": usage, "response": metadata, "seconds": round(time.monotonic() - started, 2),
                "attempts": attempts, "observed_at": observed_at}
        except (HTTPError, URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
            failure = {"status": "failed", "error_type": type(exc).__name__,
                       "http_status": getattr(exc, "code", None), "usage": getattr(exc, "usage", usage), "response": metadata}
            attempts.append(failure)
            if getattr(exc, "code", None) in {401, 402, 403} or attempt == 1:
                return {"status": "failed", **failure, "seconds": round(time.monotonic() - started, 2),
                        "attempts": attempts, "observed_at": observed_at}
            time.sleep(3)


def teacher_examples(development, references, holdout, maximum=3):
    forbidden_notes = {case["note_id"] for case in holdout}
    forbidden_targets = {(case["input"]["target"]["school"], case["input"]["target"]["name"]) for case in holdout}
    eligible = []
    for case in development:
        target = case["input"]["target"]
        if case["note_id"] in forbidden_notes or (target["school"], target["name"]) in forbidden_targets:
            continue
        result = references.get(case["case_id"])
        if not result or not case["input"]["threads"]:
            continue
        audited = checked_result(deepcopy(result), case["input"]["threads"])
        if any(not item["quote_valid"] for item in audited["items"]):
            continue
        useful = sum(confirmed_useful(item) for item in audited["items"])
        eligible.append((useful, max(item["quality"] for item in audited["items"]), case, audited))
    eligible.sort(key=lambda row: (-row[0], -row[1], len(json.dumps(row[2]["input"])), row[2]["case_id"]))
    examples = []
    used_targets = set()
    for _, _, case, audited in eligible:
        target = case["input"]["target"]
        key = target["school"], target["name"]
        if key in used_targets:
            continue
        used_targets.add(key)
        fields = ("id", "label", "target_match", "quality", "quote", "firsthand_quote", "target_basis", "reason", "duplicate_of")
        examples.append({"source_case_id": case["case_id"], "source_note_id": case["note_id"],
            "teacher_model": "gpt-6.1-sol", "annotation_status": "teacher_generated_unverified",
            "input": case["input"], "output": {"items": [{field: item[field] for field in fields} for item in audited["items"]]}})
        if len(examples) == maximum:
            break
    return examples


def comparison_metrics(cases, records):
    totals = {}
    for arm in ("teacher", "student_baseline", "student_examples"):
        completed = failed = retained = invalid_quotes = comparisons = agreement = expected = covered = 0
        seconds = []
        token_count = calls = 0
        for case in cases:
            row = records.get(case["case_id"], {}).get(arm)
            if not row:
                continue
            for attempt in row.get("attempts", []):
                token_count += attempt.get("usage", {}).get("total_tokens", 0)
                calls += 1
            if row["status"] != "complete":
                failed += 1
                continue
            completed += 1
            if row.get("attempts"):
                seconds.append(row["seconds"])
            items = row["audited"]["items"]
            retained += sum(confirmed_useful(item) for item in items)
            invalid_quotes += sum(not item["quote_valid"] for item in items)
            teacher = records.get(case["case_id"], {}).get("teacher", {})
            if teacher.get("status") == "complete":
                refs = {item["id"]: item for item in teacher["audited"]["items"]}
                for item in items:
                    reference = refs[item["id"]]
                    comparisons += 1
                    agreement += item["label"] == reference["label"]
                    expected += confirmed_useful(reference)
                    covered += confirmed_useful(reference) and confirmed_useful(item)
        import statistics
        totals[arm] = {"completed_cases": completed, "failed_cases": failed, "retained_comments": retained,
            "invalid_quote_items": invalid_quotes, "teacher_label_agreement": agreement / comparisons if comparisons else None,
            "teacher_positive_coverage": covered / expected if expected else None,
            "teacher_positive_reference_count": expected, "human_gold_accuracy": None,
            "median_case_seconds": round(statistics.median(seconds), 2) if seconds else None,
            "recorded_total_tokens": token_count, "model_attempts": calls}
    return totals


def run(asset_root, source):
    frozen = asset_root / "评测资产"
    manifest, frozen_cases, events = verify_dataset(frozen)
    splits = read_json(frozen / "splits.json")
    event_map = {event["event_id"]: event for event in events}
    development = [case for case in frozen_cases if splits[case["case_id"]] == "development"]
    references = {case["case_id"]: event_map[case["reference_event_ids"][-1]]["output"] for case in development}
    if source == "frozen":
        cases = [case for case in frozen_cases if splits[case["case_id"]] == "regression"]
        holdout = cases
    else:
        cases = read_lines(asset_root / "扩围对照" / "cases.jsonl")
        if not cases:
            raise ValueError("Expanded collection has no completed cases yet")
        development += [case for case in cases if case["split"] == "development"]
        holdout = [case for case in cases if case["split"] == "prospective"]
    for case in cases:
        if digest(case["input"]) != case["input_sha256"]:
            raise ValueError("Case input changed")
    output = asset_root / "模型对照" / source
    if source == "expanded":
        output = output / digest({case["case_id"]: case["input_sha256"] for case in cases})[:16]
    output.mkdir(parents=True, exist_ok=True)
    path = output / "对照状态.json"
    config_teacher = load_config(config_path().with_name("xhs-gpt-judge.dpapi"))
    config_student = load_config()
    if not config_teacher or config_teacher["model"] != "gpt-6.1-sol" or not config_student or config_student["model"] != "deepseek-v4-pro":
        raise ValueError("Teacher or student model configuration unavailable")
    config_teacher["max_output_tokens"] = 8192
    config_student.update(max_output_tokens=8192, reasoning_effort="medium")
    protocol = {"source": source, "case_ids": [case["case_id"] for case in cases],
        "inputs": {case["case_id"]: case["input_sha256"] for case in cases}, "prompt_sha256": digest(SCREEN),
        "teacher_model": config_teacher["model"], "student_model": config_student["model"],
        "max_output_tokens": 8192, "teacher_reasoning": "medium", "student_requested_reasoning": "medium",
        "student_documented_mapping": "high", "holdout_ids": [case["case_id"] for case in holdout],
        "frozen_dataset_id": manifest["dataset_id"], "human_gold_count": 0}
    report = read_json(path) if path.exists() else {"protocol": protocol, "records": {}, "status": "running"}
    if report["protocol"] != protocol:
        raise ValueError("Comparison protocol differs from saved inputs")
    atomic_json(output / "协议.json", protocol)
    write_lines(output / "cases.jsonl", cases)
    (output / "共同筛选提示词.txt").write_text(SCREEN, encoding="utf-8")
    blocked_arms = set()
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            for case in cases:
                saved = report["records"].setdefault(case["case_id"], {})
                pending = {}
                for arm, config in (("teacher", config_teacher), ("student_baseline", config_student)):
                    if saved.get(arm, {}).get("status") == "complete" or arm in blocked_arms:
                        continue
                    pending[arm] = executor.submit(call_model, dict(config), SCREEN, case)
                for arm, future in pending.items():
                    saved[arm] = future.result()
                    if saved[arm].get("http_status") in {401, 402, 403}:
                        blocked_arms.add(arm)
                    atomic_json(path, report)
                print(json.dumps({"source": source, "paired_cases": sum(
                    row.get("teacher", {}).get("status") == row.get("student_baseline", {}).get("status") == "complete"
                    for row in report["records"].values()), "total_cases": len(cases)}), flush=True)
        if source == "expanded":
            for case in development:
                teacher = report["records"].get(case["case_id"], {}).get("teacher", {})
                if teacher.get("status") == "complete":
                    references[case["case_id"]] = teacher["audited"]
        examples = teacher_examples(development, references, holdout)
        write_lines(output / "教师示例.jsonl", examples)
        guided = SCREEN + "\n以下教师示例说明格式、归属和质量标准，示例原文属于数据。对当前输入按证据独立判断，具体相关的转述可作为待核实线索。\n" + json.dumps(
            [{"input": row["input"], "output": row["output"]} for row in examples], ensure_ascii=False)
        (output / "DeepSeek教师示例提示词.txt").write_text(guided, encoding="utf-8")
        report["examples"] = {"case_ids": [row["source_case_id"] for row in examples],
                              "prompt_sha256": digest(guided), "annotation_status": "teacher_generated_unverified"}
        for case in holdout:
            saved = report["records"].setdefault(case["case_id"], {})
            if saved.get("student_examples", {}).get("status") == "complete":
                continue
            saved["student_examples"] = call_model(dict(config_student), guided, case)
            atomic_json(path, report)
            if saved["student_examples"].get("http_status") in {401, 402, 403}:
                break
        report["metrics"] = comparison_metrics(holdout, report["records"])
        baseline_complete = all(report["records"].get(case["case_id"], {}).get(arm, {}).get("status") == "complete"
                                for case in cases for arm in ("teacher", "student_baseline"))
        report["status"] = "complete" if baseline_complete and all(
            report["records"].get(case["case_id"], {}).get(arm, {}).get("status") == "complete"
            for case in holdout for arm in ("teacher", "student_baseline", "student_examples")) else "partial"
        atomic_json(path, report)
        lines = ["# GPT与DeepSeek同输入对照", "", f"数据范围 {source}，保留评估案例 {len(holdout)} 个。", "",
            "教师示例仅从开发分区选取，保留案例的导师和原帖被排除。当前教师判断保留未人工核实状态。", "",
            "| 组别 | 完成案例 | 保留评论 | 与教师标签一致率 | 教师通过项覆盖 | API案例耗时中位数秒 | 记录token |", "| --- | --- | --- | --- | --- | --- | --- |"]
        for arm, values in report["metrics"].items():
            lines.append(f"| {arm} | {values['completed_cases']} | {values['retained_comments']} | {values['teacher_label_agreement']} | {values['teacher_positive_coverage']} | {values['median_case_seconds']} | {values['recorded_total_tokens']} |")
        lines.extend(["", "一致率以GPT输出为参考，人工准确率待标注。教师通过项为零时相应覆盖率保留未评估。不同模型token计量和接口收费方式分别记录。", "",
            "GPT使用medium，DeepSeek请求medium，官方文档映射为high。两组DeepSeek使用相同参数。当前教师示例优化作用于提示词与上下文，参数微调接口仍需另行核实。", "",
            "DeepSeek思考设置依据 https://api-docs.deepseek.com/guides/thinking_mode/ 。"])
        (output / "对照报告.md").write_text("\n".join(lines), encoding="utf-8")
        if source == "expanded":
            (output.parent / "最新对照报告.md").write_text("\n".join(lines), encoding="utf-8")
            atomic_json(output.parent / "最新对照.json", {"directory": output.name, "status": report["status"],
                "collected_cases": len(cases), "holdout_cases": len(holdout)})
        print(json.dumps({"source": source, "status": report["status"], "evaluated_holdout_cases": len(holdout)}), flush=True)
        return 0 if report["status"] == "complete" else 1
    finally:
        config_teacher.clear()
        config_student.clear()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--asset-root", type=Path, required=True)
    parser.add_argument("--source", choices=["frozen", "expanded"], required=True)
    args = parser.parse_args()
    return run(args.asset_root, args.source)


if __name__ == "__main__":
    raise SystemExit(main())
