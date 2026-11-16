"""Freeze historical evidence, replay decisions, and compare API prompts on fixed cases."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import time
import uuid
from urllib.error import URLError
from urllib.parse import urlsplit


SCHEMA = "xhs-replay-v1"
SECRET_FIELDS = {"api_key", "authorization", "cookie", "cookies", "token", "xsectoken",
                 "xsec_token", "access_token", "refresh_token", "auth_token", "password", "client_secret"}


def digest(value):
    raw = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def sanitize(value):
    if isinstance(value, dict):
        return {key: sanitize(item) for key, item in value.items()
                if key.lower().replace("-", "_") not in SECRET_FIELDS}
    if isinstance(value, list):
        return [sanitize(item) for item in value]
    if isinstance(value, str):
        value = re.sub(r"(?i)([?&](?:xsec_token|token|api_key|access_token)=)[^&#\s]+", r"\1[redacted]", value)
        return re.sub(r"\bsk-[A-Za-z0-9_-]{12,}\b", "[redacted]", value)
    return value


def read_json(path):
    return json.loads(path.read_text(encoding="utf-8"))


def read_lines(path):
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_lines(path, rows):
    temporary = path.with_suffix(".tmp")
    temporary.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    temporary.replace(path)


def grouped_splits(cases):
    """Keep linked mentors and source notes in one retrospective partition."""
    parents = {case["case_id"]: case["case_id"] for case in cases}

    def root(key):
        while parents[key] != key:
            parents[key] = parents[parents[key]]
            key = parents[key]
        return key

    seen = {}
    for case in cases:
        target = case["input"]["target"]
        keys = [("mentor", target["school"], target["name"]), ("note", case["note_id"])]
        for key in keys:
            if key in seen:
                left, right = root(case["case_id"]), root(seen[key])
                parents[max(left, right)] = min(left, right)
            else:
                seen[key] = case["case_id"]
    groups = {}
    for case in cases:
        groups.setdefault(root(case["case_id"]), []).append(case["case_id"])
    ordered = sorted(groups.values(), key=lambda ids: digest(sorted(ids)))
    held_count = max(1, len(ordered) // 4) if len(ordered) > 1 else 0
    held = {case_id for group in ordered[:held_count] for case_id in group}
    return {case["case_id"]: "regression" if case["case_id"] in held else "development" for case in cases}


def verify_dataset(folder):
    manifest = read_json(folder / "manifest.json")
    for name, expected in manifest["file_sha256"].items():
        actual = hashlib.sha256((folder / name).read_bytes()).hexdigest()
        if actual != expected:
            raise ValueError(f"Frozen file changed: {name}")
    cases = read_lines(folder / "cases.jsonl")
    events = read_lines(folder / "events.jsonl")
    event_ids = {event["event_id"] for event in events}
    if len(event_ids) != len(events) or len({case["case_id"] for case in cases}) != len(cases):
        raise ValueError("Duplicate case or event identity")
    for case in cases:
        if digest(case["input"]) != case["input_sha256"]:
            raise ValueError("Case input hash mismatch")
        if not case["reference_event_ids"] or not set(case["reference_event_ids"]).issubset(event_ids):
            raise ValueError("Missing case reference event")
    for event in events:
        if digest(event["input"]) != event["input_sha256"] or digest(event["output"]) != event["output_sha256"]:
            raise ValueError("Event content hash mismatch")
        if not set(event.get("parent_event_ids", [])).issubset(event_ids):
            raise ValueError("Missing parent event")
    return manifest, cases, events


def freeze(folder, cases, events, prompts, sources):
    from judge_cached_comments import atomic_json
    cases = sorted(cases, key=lambda case: case["case_id"])
    events = sorted(events, key=lambda event: event["event_id"])
    dataset_id = digest({"schema": SCHEMA, "cases": cases, "events": events, "prompts": prompts})
    if (folder / "manifest.json").exists():
        manifest, _, _ = verify_dataset(folder)
        if manifest["dataset_id"] != dataset_id:
            raise ValueError("New source evidence differs from the frozen set; preserve it as a separate candidate batch")
        return manifest
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "prompts").mkdir(exist_ok=True)
    for prompt_id, text in prompts.items():
        (folder / "prompts" / (prompt_id + ".txt")).write_text(text, encoding="utf-8")
    write_lines(folder / "cases.jsonl", cases)
    write_lines(folder / "events.jsonl", events)
    splits = grouped_splits(cases)
    atomic_json(folder / "splits.json", splits)
    files = ["cases.jsonl", "events.jsonl", "splits.json"] + ["prompts/" + key + ".txt" for key in sorted(prompts)]
    manifest = {"schema": SCHEMA, "dataset_id": dataset_id,
        "created_at": datetime.now(timezone.utc).isoformat(), "source_reports": sources,
        "case_count": len(cases), "comment_count": sum(len(case["input"]["threads"]) for case in cases),
        "event_count": len(events), "split_counts": dict(Counter(splits.values())),
        "annotation_status": "model_references_only", "human_gold_count": 0,
        "split_status": "retrospective_regression_partition",
        "prospective_holdout_status": "not_collected",
        "historical_timestamp_policy": "null_when_unrecorded",
        "file_sha256": {name: hashlib.sha256((folder / name).read_bytes()).hexdigest() for name in files}}
    atomic_json(folder / "manifest.json", manifest)
    return manifest


def build(session, project, folder):
    import judge_cached_comments as judge
    from gpt_comment_explorer import SCREEN
    sources = []
    cases = {}
    events = []
    prompts = {}
    roster = read_json(project / "state.json")
    profiles = {(row["institution"], row["name"]): {
        "id": row["id"], "school": row["institution"], "name": row["name"],
        "department": row.get("department", ""), "directions": row.get("directions", "")}
        for row in roster["mentors"].values()}

    def register_prompt(text):
        key = hashlib.sha256(text.encode()).hexdigest()
        prompts[key] = text
        return key

    def load(path, name):
        sources.append({"name": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        return read_json(path)

    def event(stage, source, input_data, output, **metadata):
        cleaned_input, cleaned_output = sanitize(input_data), sanitize(output)
        row = {"schema": SCHEMA, "stage": stage, "source": source,
               "input": cleaned_input, "output": cleaned_output,
               "input_sha256": digest(cleaned_input), "output_sha256": digest(cleaned_output),
               "observed_at": None, "parent_event_ids": [], **metadata}
        row["event_id"] = "event_" + digest(row)[:24]
        events.append(row)
        return row["event_id"]

    def sample(target, note_id, title, body, threads):
        target = profiles.get((target["school"], target["name"]), target)
        input_data = sanitize({"target": target, "note_id": note_id, "title": title,
                               "body": body, "threads": threads})
        case_id = "case_" + digest(input_data)[:24]
        if case_id not in cases:
            cases[case_id] = {"case_id": case_id, "note_id": note_id, "input": input_data,
                "input_sha256": digest(input_data), "scope": "first10_including_replies",
                "reference_event_ids": [], "human_status": "unreviewed",
                "training_status": "candidate_needs_review",
                "construction": "normalized_existing_evidence_with_roster_context"}
        return cases[case_id]

    historical = load(project / "LLM-Judge复核" / "gpt-judge-status.json", "gpt_judge")
    old_data = [job["sample"] for job in historical["jobs"].values() if job.get("status") == "complete"]
    legacy_hash = hashlib.sha256(json.dumps({"prompt": judge.PROMPT, "data": old_data},
                                          ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    if legacy_hash != historical["dataset_id"]:
        raise ValueError("Historical Judge prompt cannot be verified against its recorded dataset hash")
    judge_prompt = register_prompt(judge.PROMPT)
    for note_id, job in historical["jobs"].items():
        if job.get("status") != "complete":
            continue
        source = job["sample"]
        case = sample({"school": source["school"], "name": source["name"]}, note_id,
                      source["title"], source["body"], source["threads"])
        observed_input = {key: value for key, value in source.items() if key not in {"deepseek", "deepseek_source"}}
        event_id = event("gpt_judge", "gpt_judge", observed_input, job["evaluation"],
            case_id=case["case_id"], model=job.get("response", {}).get("model", historical["requested_model"]),
            prompt_sha256=judge_prompt, prompt_provenance="verified_by_historical_dataset_hash",
            usage=job.get("usage", {}), output_stage="post_audit", chronology="historical_import")
        case["reference_event_ids"].append(event_id)
        if source.get("deepseek", {}).get("items"):
            event("deepseek_reference", source["deepseek_source"], {
                "school": source["school"], "name": source["name"], "body": source["body"], "threads": source["threads"]},
                source["deepseek"], case_id=case["case_id"], model="deepseek-v4-pro",
                prompt_sha256=None, prompt_provenance="historical_full_system_prompt_unrecorded",
                usage=None, output_stage="post_audit", chronology="historical_import")

    experiment = load(session / "query-experiment" / "status.json", "query_experiment")
    search_events = {}
    for query_id, row in experiment["records"].items():
        search_events[query_id] = event("search", "query_experiment", {
            "target": row["target"], "query": row["query"], "strategy": row["strategy"]},
            {"cards": row["cards"]}, observed_at=row["observed_at"],
            elapsed_seconds_including_pacing=row["elapsed_seconds_including_pacing"], query_id=query_id)
    quality = experiment.get("quality", {})
    if quality.get("protocol", {}).get("prompt_sha256") != hashlib.sha256(SCREEN.encode()).hexdigest():
        raise ValueError("Quality prompt snapshot differs from the registered protocol")
    quality_prompt = register_prompt(SCREEN)
    for key, job in quality["jobs"].items():
        if job.get("status") != "complete":
            continue
        case = sample(job["target"], job["note_id"], job["title"], job["body"], job["threads"])
        parent_ids = []
        for selection in quality["selections"]:
            if selection["target"]["id"] + ":" + selection["note_id"] == key:
                parent_ids.append(event("select_note", "query_experiment", {
                    "query_id": selection["query_id"], "rule": quality["protocol"]["rule"]},
                    {"note_id": job["note_id"]}, case_id=case["case_id"],
                    parent_event_ids=[search_events[selection["query_id"]]]))
        event_id = event("query_quality" if job["threads"] else "empty_comment_skip", "query_experiment", {
            "target": job["target"], "title": job["title"], "body": job["body"], "threads": job["threads"]},
            job["evaluation"], case_id=case["case_id"], parent_event_ids=parent_ids,
            model=job.get("response", {}).get("model"), prompt_sha256=quality_prompt,
            prompt_provenance="verified_by_registered_prompt_hash", usage=job.get("usage", {}),
            elapsed_model_seconds=job["model_seconds"], detail_source=job["detail_source"],
            output_stage="post_audit", chronology="historical_import")
        case["reference_event_ids"].append(event_id)
    register_prompt(SCREEN)
    return freeze(folder, list(cases.values()), events, prompts, sources)


def assess(case, output):
    from copy import deepcopy
    from judge_cached_comments import checked_result
    try:
        audited = checked_result(deepcopy(output), case["input"]["threads"])
    except (ValueError, KeyError, TypeError, AttributeError):
        return {"valid": False, "quote_valid": False, "labels": {}}
    return {"valid": True, "quote_valid": all(row["quote_valid"] for row in audited["items"]),
            "labels": {str(row["id"]): row["label"] for row in audited["items"]}}


def replay_selection(events):
    searches = {event["event_id"]: event for event in events if event.get("stage") == "search"}
    selections = [event for event in events if event.get("stage") == "select_note"]
    if not selections:
        return {"recorded_selections": 0, "reproduced_selections": 0}
    from xhs_query_experiment import select_quality_candidates
    matched = 0
    for selection in selections:
        search = searches[selection["parent_event_ids"][0]]
        query_id = selection["input"]["query_id"]
        report = {"protocol": {"queries": [{"id": query_id,
            "target": search["input"]["target"], "strategy": search["input"]["strategy"]}]},
            "records": {query_id: {"status": "complete", "cards": search["output"]["cards"]}}}
        replayed = select_quality_candidates(report)
        matched += bool(replayed) and replayed[0]["note_id"] == selection["output"]["note_id"]
    return {"recorded_selections": len(selections), "reproduced_selections": matched}


def summarize(cases, predictions, events, labels=None):
    event_map = {event["event_id"]: event for event in events}
    gold = {(row["case_id"], str(row["item_id"])): row["label"] for row in (labels or [])}
    if len(gold) != len(labels or []):
        raise ValueError("Duplicate human labels")
    case_map = {case["case_id"]: case for case in cases}
    if any(case_id not in case_map or label not in {"student", "lead", "other"} or
           item_id not in {str(row["id"]) for row in case_map[case_id]["input"]["threads"]}
           for (case_id, item_id), label in gold.items()):
        raise ValueError("Human labels do not match the fixed cases")
    seen = set()
    valid = quote_valid = agreements = references = compared_gold = correct_gold = 0
    true_positive = false_positive = 0
    for prediction in predictions:
        case_id = prediction["case_id"]
        if case_id not in case_map or case_id in seen:
            raise ValueError("Unknown or duplicate prediction case")
        seen.add(case_id)
        case = case_map[case_id]
        if prediction.get("input_sha256") != case["input_sha256"]:
            raise ValueError("Prediction evaluated different input")
        if prediction.get("output_sha256", digest(prediction["output"])) != digest(prediction["output"]):
            raise ValueError("Prediction output hash mismatch")
        result = assess(case, prediction["output"])
        valid += result["valid"]
        quote_valid += result["valid"] and result["quote_valid"]
        baseline = event_map[case["reference_event_ids"][-1]]["output"]
        reference_labels = {str(row["id"]): row["label"] for row in baseline["items"]}
        for item_id in {str(row["id"]) for row in case["input"]["threads"]}:
            observed = result["labels"].get(item_id)
            references += 1
            agreements += observed == reference_labels[item_id]
            if (case_id, item_id) in gold:
                compared_gold += 1
                correct_gold += observed == gold[(case_id, item_id)]
                if observed in {"student", "lead"}:
                    if gold[(case_id, item_id)] in {"student", "lead"}:
                        true_positive += 1
                    else:
                        false_positive += 1
    positive_gold = sum(label in {"student", "lead"} for label in gold.values())
    return {"selected_cases": len(cases), "completed_cases": len(predictions), "missing_cases": len(cases) - len(predictions),
        "valid_case_outputs": valid, "valid_quote_case_outputs": quote_valid,
        "reference_comment_count": references, "baseline_label_agreement": agreements / references if references else None,
        "human_gold_compared": compared_gold, "human_gold_count": len(gold),
        "human_gold_label_accuracy": correct_gold / len(gold) if gold else None,
        "labeled_pool_positive_precision": true_positive / (true_positive + false_positive) if true_positive + false_positive else None,
        "positive_recall": true_positive / positive_gold if positive_gold else None,
        "positive_recall_status": "available_in_labeled_pool" if positive_gold else "requires_a_labeled_positive_reference_pool"}


def replay(folder, split, *, prompt_file=None, limit=None, labels_path=None, resume=None):
    from judge_cached_comments import atomic_json
    manifest, all_cases, events = verify_dataset(folder)
    assignments = read_json(folder / "splits.json")
    cases = [case for case in all_cases if split == "all" or assignments[case["case_id"]] == split]
    if limit is not None:
        cases = cases[:limit]
    if not cases:
        raise ValueError("Selected partition is empty")
    labels = read_lines(labels_path) if labels_path else []
    summarize(all_cases, [], events, labels)
    selected_ids = {case["case_id"] for case in cases}
    labels = [row for row in labels if row["case_id"] in selected_ids]
    event_map = {event["event_id"]: event for event in events}
    mode = "api_prompt_run" if prompt_file else "recorded_replay"
    prompt = prompt_file.read_text(encoding="utf-8") if prompt_file else None
    config = None
    if prompt_file:
        from local_model_credentials import config_path, load_config
        config = load_config(config_path().with_name("xhs-gpt-judge.dpapi"))
        if not config or config["provider"] != "OpenAI" or config["model"] != "gpt-6.1-sol":
            raise ValueError("Configure GPT Judge first")
        config["max_output_tokens"] = 8192
    run_id = resume or uuid.uuid4().hex[:16]
    if not re.fullmatch(r"[0-9a-f]{16}", run_id):
        raise ValueError("Invalid run id")
    run_folder = folder / "runs" / run_id
    run_folder.mkdir(parents=True, exist_ok=True)
    metadata = {"run_id": run_id, "dataset_id": manifest["dataset_id"], "mode": mode, "split": split,
                "runner_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
                "case_ids": [case["case_id"] for case in cases],
                "prompt_sha256": hashlib.sha256(prompt.encode()).hexdigest() if prompt else None,
                "requested_model": config["model"] if config else None,
                "api_host": urlsplit(config["base_url"]).hostname if config else None,
                "request_parameters": {"reasoning_effort": "medium", "max_output_tokens": 8192, "store": False} if config else None,
                "annotation_sha256": hashlib.sha256(labels_path.read_bytes()).hexdigest() if labels_path else None}
    if (run_folder / "run.json").exists():
        previous = read_json(run_folder / "run.json")
        if any(metadata.get(key) != value for key, value in previous.items()):
            raise ValueError("Resume parameters differ from the saved run")
    atomic_json(run_folder / "run.json", metadata)
    if prompt is not None:
        (run_folder / "prompt.txt").write_text(prompt, encoding="utf-8")
    if labels:
        write_lines(run_folder / "annotations.jsonl", labels)
    path = run_folder / "predictions.jsonl"
    predictions = read_lines(path) if path.exists() else []
    summarize(cases, predictions, events)
    completed = {row["case_id"] for row in predictions}
    try:
        for case in cases:
            if case["case_id"] in completed:
                continue
            started = time.monotonic()
            observed_at = datetime.now(timezone.utc).isoformat()
            response = {}
            usage = {}
            if prompt is not None and case["input"]["threads"]:
                from model_session_config import request_json
                try:
                    output, usage = request_json(config, prompt, json.dumps(case["input"], ensure_ascii=False), response_metadata=response)
                    if response.get("model") != config["model"]:
                        raise ValueError("Unexpected served model")
                except (URLError, TimeoutError, ValueError, KeyError, TypeError) as exc:
                    error_path = run_folder / "errors.jsonl"
                    errors = read_lines(error_path) if error_path.exists() else []
                    errors.append({"case_id": case["case_id"], "observed_at": observed_at,
                        "error_type": type(exc).__name__, "http_status": getattr(exc, "code", None),
                        "usage": getattr(exc, "usage", usage), "response": response,
                        "elapsed_seconds": round(time.monotonic() - started, 4)})
                    write_lines(error_path, errors)
                    atomic_json(run_folder / "summary.json", {**metadata, "status": "needs_attention",
                        "completed_cases": len(predictions), "failed_case": case["case_id"],
                        "error_type": type(exc).__name__, "http_status": getattr(exc, "code", None)})
                    raise
            elif prompt is not None:
                output = {"items": []}
            else:
                output = event_map[case["reference_event_ids"][-1]]["output"]
            predictions.append({"case_id": case["case_id"], "input_sha256": case["input_sha256"],
                "output": sanitize(output), "output_sha256": digest(sanitize(output)), "usage": usage,
                "response": response, "observed_at": observed_at, "elapsed_seconds": round(time.monotonic() - started, 4),
                "historical_reference_event": case["reference_event_ids"][-1] if prompt is None else None})
            write_lines(path, predictions)
        summary = summarize(cases, predictions, events, labels)
        summary.update(metadata, status="complete", xhs_requests=0,
            api_calls=sum(bool(row["response"]) for row in predictions),
            total_tokens=sum(row["usage"].get("total_tokens", 0) for row in predictions),
            annotation_sha256=metadata["annotation_sha256"])
        summary["selection_replay"] = replay_selection(events)
        atomic_json(run_folder / "summary.json", summary)
        atomic_json(folder / "latest_run.json", summary)
        return summary
    finally:
        if config is not None:
            config.clear()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["build", "verify", "replay", "run"])
    parser.add_argument("--output-dir", type=Path, required=True)
    parser.add_argument("--session-dir", type=Path)
    parser.add_argument("--project-dir", type=Path)
    parser.add_argument("--split", choices=["development", "regression", "all"], default="development")
    parser.add_argument("--prompt-file", type=Path)
    parser.add_argument("--labels", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--resume")
    args = parser.parse_args()
    if args.limit is not None and args.limit < 1:
        parser.error("Limit must be positive")
    if args.command == "build":
        if not args.session_dir or not args.project_dir:
            parser.error("Build needs session-dir and project-dir")
        result = build(args.session_dir, args.project_dir, args.output_dir)
        print(json.dumps({key: result[key] for key in ("dataset_id", "case_count", "comment_count", "event_count", "split_counts")}))
    elif args.command == "verify":
        result, _, _ = verify_dataset(args.output_dir)
        print(json.dumps({"dataset_id": result["dataset_id"], "verified": True}))
    else:
        if args.command == "run" and args.prompt_file is None:
            parser.error("API run needs prompt-file")
        if args.command == "replay" and args.prompt_file is not None:
            parser.error("Use run for a new API prompt")
        result = replay(args.output_dir, args.split, prompt_file=args.prompt_file,
                        limit=args.limit, labels_path=args.labels, resume=args.resume)
        print(json.dumps({key: result[key] for key in ("run_id", "mode", "split", "completed_cases",
            "valid_case_outputs", "human_gold_compared", "positive_recall", "xhs_requests", "api_calls", "total_tokens")}, ensure_ascii=True))


if __name__ == "__main__":
    main()
