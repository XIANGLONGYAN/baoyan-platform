"""Paired diagnostic evaluation and model-blind human preference review."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from gpt_comment_explorer import confirmed_useful
from judge_cached_comments import atomic_json
from local_model_credentials import config_path, load_config
from xhs_model_comparison import call_model
from xhs_replay_dataset import digest, read_json, read_lines


def cost_rows(record):
    result = {"input": 0, "cached": 0, "output": 0, "total": 0}
    for attempt in record.get("attempts", []):
        usage = attempt.get("usage", {})
        result["input"] += usage.get("input_tokens", usage.get("prompt_tokens", 0))
        result["output"] += usage.get("output_tokens", usage.get("completion_tokens", 0))
        result["cached"] += usage.get("prompt_cache_hit_tokens", usage.get("input_tokens_details", {}).get(
            "cached_tokens", usage.get("prompt_tokens_details", {}).get("cached_tokens", 0)))
        result["total"] += usage.get("total_tokens", 0)
    return result


def estimate(tokens, arm):
    # User-provided standard GPT rate, official DeepSeek off-peak rate, USD / 1M.
    miss, hit, output = (2, .1, 10) if arm == "teacher" else (.66, .022, 1.98)
    return ((tokens["input"] - tokens["cached"]) * miss + tokens["cached"] * hit
            + tokens["output"] * output) / 1_000_000


def run(assets, summarize_only=False):
    output = assets / "盲审与费用对照"
    output.mkdir(exist_ok=True)
    path = output / "协议.json"
    if not path.exists():
        root = assets / "串行双Judge"
        records, inputs = {}, {}
        for folder in (root, root / "补充批次", root / "第二批扩围"):
            plan = read_json(folder / "协议.json")
            records.update(read_json(folder / "运行状态.json")["records"])
            inputs.update({case["case_id"]: case for case in plan["cases"]})
        selected = [key for key, row in records.items() if row.get("human_queue_ids")]
        for source in (assets / "扩围对照/cases.jsonl", assets / "扩围对照/第二批/cases.jsonl"):
            seen = set()
            for case in read_lines(source):
                target = case["input"]["target"]["id"]
                key = digest(case["input"])
                if case["split"] == "prospective" and target not in seen and case["input"]["threads"]:
                    selected.append(key)
                    seen.add(target)
        selected = list(dict.fromkeys(selected))
        atomic_json(path, {"selection": "diagnostic_all_dual_positive_cases_plus_one_nonempty_post_per_prospective_mentor",
            "cases": [inputs[key] for key in selected], "prompt": plan["prompt"],
            "prompt_sha256": digest(plan["prompt"]), "human_accuracy": None,
            "max_output_tokens": 8192, "reasoning_requested": "medium", "deepseek_mapping": "high",
            "seed_records": {key: records[key] for key in selected}})
    plan = read_json(path)
    state_path = output / "运行状态.json"
    state = read_json(state_path) if state_path.exists() else {"protocol_sha256": digest(plan), "records": plan["seed_records"]}
    if state["protocol_sha256"] != digest(plan):
        raise ValueError("Changed comparison protocol")
    teacher = load_config(config_path().with_name("xhs-gpt-judge.dpapi"))
    if not teacher or teacher["model"] != "gpt-6.1-sol":
        raise ValueError("Expected GPT configuration unavailable")
    teacher["max_output_tokens"] = 8192
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:
            pending = {case["case_id"]: executor.submit(call_model, dict(teacher), plan["prompt"], case)
                       for case in plan["cases"]
                       if not summarize_only and state["records"][case["case_id"]].get("teacher", {}).get("status") != "complete"}
            for key, future in pending.items():
                state["records"][key]["teacher"] = future.result()
                atomic_json(state_path, state)
                print(json.dumps({"paired_complete": sum(row.get("teacher", {}).get("status") == "complete"
                    for row in state["records"].values()), "planned": len(plan["cases"])}), flush=True)
    finally:
        teacher.clear()
    lines = ["# 模型盲审与偏好比较", "", "各案例分别判断X与Y的筛选是否合适，再填写偏好X／Y／相当／均需修改及理由。模型映射独立保存。", "",
        "请结合归属、具体程度、原文依据、重复信息及待核实状态审核。当前样本为诊断对照，含按既有结果选择的候选案例，人工准确率待标注。"]
    mapping, metrics = {}, {}
    for arm in ("student", "teacher"):
        tokens = {key: 0 for key in ("input", "cached", "output", "total")}
        for record in state["records"].values():
            for key, value in cost_rows(record.get(arm, {})).items():
                tokens[key] += value
        metrics[arm] = {"tokens": tokens, "estimated_usd": estimate(tokens, arm),
            "unmetered_failed_attempts": sum(attempt.get("status") == "failed" and not attempt.get("usage")
                for record in state["records"].values() for attempt in record.get(arm, {}).get("attempts", [])),
            "retained": sum(confirmed_useful(item) for record in state["records"].values()
                for item in record.get(arm, {}).get("audited", {}).get("items", []))}
    for index, case in enumerate(plan["cases"], 1):
        payload = case["input"]
        key = case["case_id"]
        arms = ("student", "teacher") if int(key[0], 16) % 2 else ("teacher", "student")
        mapping[str(index)] = dict(zip(("X", "Y"), arms))
        lines.extend(["", f"## 案例{index}　{payload['target']['school']} {payload['target']['name']}", "",
            f"原帖 https://www.xiaohongshu.com/explore/{payload['note_id']}", "", payload.get("body", ""), "",
            "### 待审原始评论", ""])
        for thread in payload["threads"]:
            lines.append(f"- ID {thread['id']}，父评论 {thread.get('parent_context') or '无'}，原文 {' '.join(thread['texts'])}")
        for label, arm in zip(("X", "Y"), arms):
            record = state["records"][key].get(arm, {})
            lines.extend(["", f"### 结果{label}", ""])
            if record.get("status") != "complete":
                lines.extend(["该结果缺失，原因已记入运行状态，本案例暂缓偏好比较。", ""])
            for item in record.get("audited", {}).get("items", []):
                decision = "保留待核实" if confirmed_useful(item) else "排除"
                lines.append(f"- ID {item['id']}，{decision}。{item.get('target_basis', '')} {item.get('reason', '')}")
            lines.extend(["", f"人工判断{label}待填写。"])
        lines.extend(["", "偏好待填写，理由待填写。"])
    review_path = output / "人工盲审与偏好.md"
    if not review_path.exists():
        review_path.write_text("\n".join(lines), encoding="utf-8")
    atomic_json(output / "模型映射.json", mapping)
    compared = disagreements = 0
    for record in state["records"].values():
        if any(record.get(arm, {}).get("status") != "complete" for arm in ("teacher", "student")):
            continue
        student_items = {item["id"]: confirmed_useful(item) for item in record["student"]["audited"]["items"]}
        for item in record["teacher"]["audited"]["items"]:
            compared += 1
            disagreements += student_items[item["id"]] != confirmed_useful(item)
    paired_records = [record for record in state["records"].values()
                      if all(record.get(arm, {}).get("status") == "complete" for arm in ("student", "teacher"))]
    paired_metrics = {}
    for arm in ("student", "teacher"):
        tokens = {key: 0 for key in ("input", "cached", "output", "total")}
        for record in paired_records:
            for key, value in cost_rows(record[arm]).items():
                tokens[key] += value
        paired_metrics[arm] = {"tokens": tokens, "estimated_usd": estimate(tokens, arm),
            "retained": sum(confirmed_useful(item) for record in paired_records for item in record[arm]["audited"]["items"])}
    atomic_json(output / "费用与效果.json", {"metrics": metrics, "paired_metrics": paired_metrics,
        "paired_case_count": len(paired_records), "human_accuracy": None,
        "compared_comments": compared, "retention_disagreements": disagreements,
        "gpt_rates_source": "user_image_2026-11-14", "deepseek_rates_source": "https://api-docs.deepseek.com/quick_start/pricing/",
        "billing_status": "estimated_standard_GPT_and_offpeak_DeepSeek_actual_gateway_bill_pending",
        "cache_write": "separate_count_unavailable_in_recorded_usage",
        "reused_costs": "metrics_include_existing_seed_calls_and_new_comparison_calls"})
    state["status"] = "complete" if all(row.get("teacher", {}).get("status") == "complete" for row in state["records"].values()) else "partial"
    atomic_json(state_path, state)
    print(json.dumps({"status": state["status"], "cases": len(plan["cases"]), "metrics": metrics}), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--summarize-only", action="store_true")
    args = parser.parse_args()
    run(args.assets, args.summarize_only)
