"""Resumable GPT-led collection across a wider, pre-registered mentor cohort."""

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path

from judge_cached_comments import atomic_json
from local_model_credentials import config_path, load_config
from xhs_blind_comparison import cost_rows, estimate
from xhs_category_preview import render
from xhs_replay_dataset import digest, read_json, read_lines, sanitize
from xhs_search_brain_comparison import (
    PLAN, SELECT, EXTRACT, collect, invoke, validate_plan, validate_selection, validate_extraction,
)

BULK_PLAN = PLAN + """
已有实测发现堆叠学院、研究方向、招生等多个词容易泛化。
每位目标第一条优先学校常用简称加姓名，第二条再加入一个必要鉴别词。
学校简称不确定时用学校全称，禁止创造导师身份。"""


def make_protocol(roster, assets, count, new_only=False):
    rows = list(read_json(roster)["mentors"].values())
    seen = set()
    for path in assets.rglob("cases.jsonl"):
        for case in read_lines(path):
            target = case.get("input", {}).get("target", {})
            if target.get("name") and target.get("school"):
                seen.add((target["school"], target["name"]))
    if new_only:
        for path in assets.rglob("实验协议.json"):
            seen.update((target['school'], target['name']) for target in read_json(path).get('targets', [])
                if 'school' in target and 'name' in target)
    controls = [] if new_only else [next(row for row in rows if row["name"] == name) for name in ("王成威", "杜鹏", "宋红健")]
    selected = list(controls)
    used = {(row["institution"], row["name"]) for row in selected}
    pending = [row for row in rows if (row["institution"], row["name"]) not in seen | used]
    schools = set()
    while pending and len(selected) < count:
        for row in list(pending):
            school = row["institution"]
            if school in schools:
                continue
            pending.remove(row)
            selected.append(row)
            schools.add(school)
            if len(selected) == count:
                break
        schools.clear()
    if len(selected) != count:
        raise ValueError("Not enough distinct roster targets")
    targets = [{"id": row["id"], "name": row["name"], "school": row["institution"],
        "department": row.get("department", ""), "directions": row.get("directions", "")} for row in selected]
    return {"created_at": datetime.now(timezone.utc).isoformat(), "targets": targets,
        "control_ids": [row["id"] for row in controls], "batch_size": 3, "queries_per_target": 2,
        "notes_per_target": 2, "comments_per_note": 20, "comment_sampling": "target_thread_priority",
        "model": "gpt-6.1-sol", "reasoning": "medium", "max_output_tokens": 8192,
        "prompts": {"plan": BULK_PLAN, "select": SELECT, "extract": EXTRACT},
        "identity_policy": "exploratory_keep_gossip_remove_known_conflicts", "human_labels": "pending"}


def cached_metadata(assets):
    result = {}
    for path in assets.rglob("cases.jsonl"):
        for case in read_lines(path):
            payload = case.get("input", {})
            note = payload.get("note_id")
            if note and payload.get("body"):
                result[note] = {"body_excerpt": payload["body"][:600], "source": str(path)}
    preview = assets / "分类检索展示/展示输入.json"
    if preview.exists():
        for post in read_json(preview)["posts"]:
            result[post["note_id"]] = {"body_excerpt": post["body"][:600], "source": str(preview)}
    return result


def seed_evidence(assets, root):
    folder = root / "帖子缓存"
    folder.mkdir(exist_ok=True)
    manifest_path = folder / "来源.json"
    manifest = read_json(manifest_path) if manifest_path.exists() else {}
    # Seed from existing private, sanitized evidence. Preserve the copy with the
    # widest observed comment coverage for each real source ID.
    for source in assets.rglob("evidence/*.json"):
        data = read_json(source)
        detail = data.get("detail", data)
        note_id = detail.get("note", {}).get("noteId") if isinstance(detail, dict) else None
        if not note_id or "comments" not in detail:
            continue
        comments = detail["comments"].get("list", []) or []
        coverage = sum(1 + len(row.get("subComments") or []) for row in comments)
        if note_id in manifest and manifest[note_id]["coverage"] >= coverage:
            continue
        atomic_json(folder / (note_id + ".json"), sanitize(detail))
        manifest[note_id] = {"source": str(source), "source_sha256": digest(detail), "coverage": coverage,
            "freshness": "historical_cached_evidence"}
    atomic_json(manifest_path, manifest)


def compare_judgments(root):
    summary = {'paired_sources': 0, 'paired_comments': 0, 'source_match_changes': 0,
        'comment_match_changes': 0, 'category_changes': 0, 'both_supported_comments': 0,
        'human_accuracy': None}
    review_cases = []
    for folder in sorted(root.glob('batch-*')):
        case_path, index_path = folder / 'cases.jsonl', folder / '提取索引.json'
        if not case_path.exists() or not index_path.exists():
            continue
        cases, index = read_lines(case_path), read_json(index_path)
        records = [read_json(path) for path in (folder / '模型调用').glob('*.json')]
        for target_id in sorted({case['input']['target']['id'] for case in cases}):
            selected = [case for case in cases if case['input']['target']['id'] == target_id]
            expected_posts = [case['input'] for case in selected]
            student = next((record for record in reversed(records) if record.get('status') == 'complete'
                and record.get('request_snapshot', {}).get('model') == 'deepseek-v4-pro'
                and record['request_snapshot']['payload'].get('posts') == expected_posts), None)
            judge_path = folder / '模型调用' / index.get(target_id, 'missing.json')
            judge = read_json(judge_path) if judge_path.exists() else {}
            if not student or judge.get('status') != 'complete' or judge.get('request_snapshot', {}).get('model') != 'gpt-6.1-sol':
                continue
            student_posts = {post['note_id']: post for post in student['output']['posts']}
            judge_posts = {post['note_id']: post for post in judge['output']['posts']}
            for case in selected:
                first, second = student_posts[case['note_id']], judge_posts[case['note_id']]
                summary['paired_sources'] += 1
                summary['source_match_changes'] += first['target_match'] != second['target_match']
                first_items = {item['id']: item for item in first['items']}
                for item in second['items']:
                    previous = first_items[item['id']]
                    summary['paired_comments'] += 1
                    summary['comment_match_changes'] += previous['target_match'] != item['target_match']
                    summary['category_changes'] += set(previous['categories']) != set(item['categories'])
                    summary['both_supported_comments'] += previous['target_match'] == item['target_match'] == 'supported'
                review_cases.append({'case_id': case['case_id'], 'input': case['input'], 'source_url': case['source_url'],
                    'deepseek': first, 'gpt_judge': second, 'human_label': None})
    atomic_json(root / '双模型复核对照.json', summary)
    atomic_json(root / '人工审查输入.json', {'scope': 'paired model outputs; human labels pending', 'cases': review_cases})
    return summary


def presentation_rows(payload, labels, evidence):
    detail = evidence.get('detail', evidence)
    original = []
    for parent in detail.get('comments', {}).get('list', []) or []:
        parent_id = len(original)
        for position, comment in enumerate([parent] + (parent.get('subComments') or [])):
            user = comment.get('userInfo') or {}
            original.append({'id': len(original), 'parent_id': None if position == 0 else parent_id,
                'text': comment.get('content') or '', 'source_comment_id': comment.get('id'),
                'nickname': user.get('nickname') or user.get('nickName') or '小红书用户',
                'is_author': 'is_author' in (comment.get('showTags') or [])})
    threads = payload['threads']
    aligned = bool(original) and all(type(thread['id']) is int and 0 <= thread['id'] < len(original)
        and original[thread['id']]['text'] == ' '.join(thread['texts']) for thread in threads)
    selected_ids = {thread['id'] for thread in threads}
    rows = []
    for thread in threads:
        if aligned:
            row = dict(original[thread['id']])
            if row['parent_id'] not in selected_ids:
                row['parent_id'] = None
        else:
            context = thread.get('parent_context')
            parent = next((row['id'] for row in reversed(rows)
                if context and row['text'] == context and row['parent_id'] is None), None)
            row = {'id': thread['id'], 'parent_id': parent, 'text': ' '.join(thread['texts']),
                'nickname': '小红书用户', 'is_author': False}
        item = labels.get(thread['id'], {})
        row.update(target_match=item.get('target_match'), categories=item.get('categories', ['其他讨论']),
            quote=item.get('quote', ''), note=item.get('reason', '主题整理待完成'))
        rows.append(row)
    return rows


def refresh_outputs(root, protocol, state):
    batch_size = protocol.get('batch_size', 3)
    records = [read_json(path) for path in root.glob("batch-*/模型调用/*.json")]
    tokens = {key: 0 for key in ("input", "cached", "output", "total")}
    for record in records:
        for key, value in cost_rows(record).items():
            tokens[key] += value
    cases, posts, results = [], [], []
    completed_ids = set()
    collection_completed_ids = set()
    requests = verification_events = 0
    for folder in sorted(root.glob("batch-*")):
        if not folder.is_dir():
            continue
        path = folder / "采集状态.json"
        collection = read_json(path) if path.exists() else {}
        if collection.get("status") == "complete":
            collection_completed_ids.update(target["id"] for target in read_json(folder / "采集计划.json")["targets"])
        requests += collection.get("xhs_requests", 0)
        verification_events += sum(event["status"] == "verification_required" for event in collection.get("events", []))
        path = folder / "cases.jsonl"
        batch_cases = read_lines(path) if path.exists() else []
        cases.extend(batch_cases)
        if state.get("batches", {}).get(folder.name, {}).get("status") == "complete":
            plan = read_json(folder / "采集计划.json")
            completed_ids.update(row["id"] for row in plan["targets"])
        for case in batch_cases:
            payload = case["input"]
            result_path = folder / "模型调用" / (payload["target"]["id"] + ".json")
            extraction_index_path = folder / "提取索引.json"
            if extraction_index_path.exists():
                indexed = read_json(extraction_index_path).get(payload["target"]["id"])
                if indexed:
                    result_path = folder / "模型调用" / indexed
            result = read_json(result_path) if result_path.exists() else {}
            classification = next((post for post in result.get("output", {}).get("posts", []) if post["note_id"] == case["note_id"]), {})
            labels = {item["id"]: item for item in classification.get("items", [])}
            evidence_path = folder / 'evidence' / (case['note_id'] + '.json')
            evidence = read_json(evidence_path) if evidence_path.exists() else {}
            rows = presentation_rows(payload, labels, evidence)
            posts.append({"key": case["case_id"], "target": payload["target"], "note_id": case["note_id"],
                "url": case["source_url"], "title": payload.get("title") or "导师与课题组讨论", "body": payload["body"],
                "model_source_match": classification.get("target_match"),
                "rows": rows, "comment_end_reached": False})
            results.append({"status": "complete" if result.get("status") == "complete" else "classification_pending",
                "batches": [{"output": {"items": [{"id": row["id"], "categories": row["categories"],
                    "quote": row["quote"], "note": row["note"]} for row in rows]}}]})
    attempts = [attempt for record in records for attempt in record.get("attempts", [])]
    model_tokens = {}
    for record in records:
        model = record.get('request_snapshot', {}).get('model', protocol['model'])
        total = model_tokens.setdefault(model, {key: 0 for key in tokens})
        for key, value in cost_rows(record).items():
            total[key] += value
    low_cost = sum(estimate(value, 'teacher' if model.startswith('gpt') else 'student')
        for model, value in model_tokens.items())
    high_cost = sum(estimate(value, 'teacher') if model.startswith('gpt') else 2 * estimate(value, 'student')
        for model, value in model_tokens.items())
    price_unconfirmed = protocol.get('price_status') == 'gateway_tariff_unconfirmed'
    metrics = {"planned_targets": len(protocol["targets"]), "completed_targets": len(completed_ids),
        "collection_completed_targets": len(collection_completed_ids),
        "targets_with_sources": len({case["input"]["target"]["id"] for case in cases}),
        "collected_target_note_pairs": len(cases), "unique_notes": len({case["note_id"] for case in cases}),
        "sampled_comments": sum(len(case["input"]["threads"]) for case in cases),
        "cache_reuses": sum(case.get("read_origin") in {"private_cache", "shared_cache"} for case in cases),
        "live_reads": sum(case.get("read_origin") == "live" for case in cases),
        "xhs_requests": requests, "verification_events": verification_events, "tokens": tokens,
        "estimated_usd": None if price_unconfirmed else low_cost,
        "estimated_usd_peak_bound": None if price_unconfirmed else high_cost, "tokens_by_model": model_tokens,
        "failed_attempts": sum(attempt["status"] == "failed" for attempt in attempts),
        "unmetered_failed_attempts": sum(attempt["status"] == "failed" and not attempt.get("usage") for attempt in attempts),
        "human_accuracy": None}
    metrics["model_supported_sources"] = sum(post.get("model_source_match") == "supported" for post in posts)
    metrics["model_uncertain_sources"] = sum(post.get("model_source_match") == "uncertain" for post in posts)
    metrics["model_other_sources"] = sum(post.get("model_source_match") == "other" for post in posts)
    atomic_json(root / "批次指标.json", metrics)
    profiles = [target for target in protocol["targets"] if target["id"] in completed_ids or any(post["target"]["id"] == target["id"] for post in posts)]
    if profiles:
        render(posts, results, root, target_profiles=profiles)
    hybrid = protocol.get('review_model') is not None
    cost_text = "网关费率待核对" if price_unconfirmed else f"估算{low_cost:.6f}美元"
    lines = ["# 批量导师检索进展", "", f"当前状态 {state.get('status', 'running')}。每批最多{batch_size}位。", "",
        f"预登记{metrics['planned_targets']}位导师，搜索采集完成{metrics['collection_completed_targets']}位，全流程整理完成{metrics['completed_targets']}位，其中{metrics['targets_with_sources']}位取得帖子来源。采集{metrics['collected_target_note_pairs']}个导师—帖子组合、{metrics['unique_notes']}篇不同原帖、{metrics['sampled_comments']}条次采样评论。", "",
        f"原帖缓存复用{metrics['cache_reuses']}次，实际新增读取{metrics['live_reads']}次。外层调用{requests}次，验证事件{verification_events}次。", "",
        f"已知usage {tokens['total']} token，{cost_text}。失败尝试{metrics['failed_attempts']}次，其中{metrics['unmetered_failed_attempts']}次未返回用量，实际账单待核对。", "",
        f"模型自标支持归属来源{metrics['model_supported_sources']}个，未确认{metrics['model_uncertain_sources']}个，其他对象{metrics['model_other_sources']}个；这些判断尚待人工审查。", "",
        "目标范围见实验协议。每位2查询、最多2帖，每帖最多20条，优先目标相关线程。", "",
        "模型候选池加入已有缓存的正文摘要，原始搜索卡片另存。复用来源保留历史缓存属性，内容新鲜度仍以原帖为准。本轮同时改变查询提示、候选元数据和采样范围，收益需后续单因素对照。", "",
        f"协议主模型为{protocol['model']}。" + ("GPT复核全部已采集输入，包含DeepSeek排除项。" if hybrid else "") + "已知错校与其他导师冲突按展示规则处理。模型判断及来源原话仍待人工核验。", "",
        "| 导师 | 机构 | 所在批次 | 状态 |", "| --- | --- | --- | --- |"]
    for index, target in enumerate(protocol["targets"]):
        batch = f"batch-{index // batch_size + 1:02d}"
        status = "complete" if target["id"] in completed_ids else state.get("batches", {}).get(batch, {}).get("status", "pending")
        lines.append(f"| {target['name']} | {target['school']} | {batch} | {status} |")
    if hybrid:
        comparison = compare_judgments(root)
        lines.extend(['', f"混合调用已知用量费用范围{low_cost:.6f}至{high_cost:.6f}美元，DeepSeek按谷时至峰时边界估算，实际时段与账单待核对。",
            'DeepSeek百万输入未命中0.66至1.32美元、缓存读0.022至0.044美元、输出1.98至3.96美元。GPT沿用用户提供费率。',
            '[DeepSeek费率来源](https://api-docs.deepseek.com/quick_start/pricing/)。核对日期2026-11-16。'])
        lines.extend(['', f"已有{comparison['paired_sources']}篇来源、{comparison['paired_comments']}条评论完成双模型配对。GPT修改来源归属{comparison['source_match_changes']}篇、评论归属{comparison['comment_match_changes']}条、分类{comparison['category_changes']}条。两模型归属均支持的评论{comparison['both_supported_comments']}条，人工质量与事实标签待确认。"])
    (root / "批量检索报告.md").write_text("\n".join(lines), encoding="utf-8")
    return metrics


def run(assets, project, count, defer_pending=False, split_pending_plans=False, hybrid=False, offline_pending=False,
        run_dir=None):
    root = run_dir or assets / ("混合模型批量检索" if hybrid else "GPT批量检索")
    root.mkdir(exist_ok=True)
    protocol_path = root / "实验协议.json"
    if not protocol_path.exists():
        protocol = make_protocol(project / "state.json", assets, count, new_only=hybrid)
        if hybrid:
            protocol.update(model='deepseek-v4-pro', review_model='gpt-6.1-sol', max_output_tokens=16384)
        atomic_json(protocol_path, protocol)
    protocol = read_json(protocol_path)
    batch_size = protocol.get('batch_size', 3)
    if type(batch_size) is not int or batch_size < 1:
        raise ValueError('Saved batch size must be a positive integer')
    if len(protocol["targets"]) != count:
        raise ValueError("Saved cohort size differs")
    state_path = root / "运行状态.json"
    state = read_json(state_path) if state_path.exists() else {"protocol_sha256": digest(protocol), "batches": {}, "status": "running"}
    if state["protocol_sha256"] != digest(protocol):
        raise ValueError("Saved protocol changed")
    config = (load_config() if protocol['model'] == 'deepseek-v4-pro'
        else load_config(config_path().with_name("xhs-gpt-judge.dpapi")))
    if not config or config['model'] != protocol['model']:
        raise ValueError("Expected model configuration unavailable")
    config["max_output_tokens"] = protocol.get('max_output_tokens', 8192)
    teacher = load_config(config_path().with_name('xhs-gpt-judge.dpapi')) if hybrid else None
    if hybrid and (not teacher or teacher['model'] != protocol['review_model']):
        raise ValueError('Expected review configuration unavailable')
    if teacher:
        teacher['max_output_tokens'] = 8192
    metadata = cached_metadata(assets)
    seed_evidence(assets, root)

    def checkpoint(batch_name, status):
        state["batches"].setdefault(batch_name, {}).update(status=status, observed_at=datetime.now(timezone.utc).isoformat())
        atomic_json(state_path, state)
        metrics = refresh_outputs(root, protocol, state)
        print(json.dumps({"batch": batch_name, "stage": status, "completed_targets": metrics["completed_targets"],
            "notes": metrics["collected_target_note_pairs"], "comments": metrics["sampled_comments"]}), flush=True)

    try:
        initial_status = state.get('status', 'running')
        if not offline_pending:
            state["status"] = "running"
        for start in range(0, count, batch_size):
            batch_name = f"batch-{start // batch_size + 1:02d}"
            if state["batches"].get(batch_name, {}).get("status") == "complete":
                continue
            if defer_pending and state["batches"].get(batch_name, {}).get("status") in {
                    "model_error", "planning_pending", "selection_pending", "extraction_pending"}:
                continue
            folder = root / batch_name
            collection_path = folder / '采集状态.json'
            if offline_pending and (not collection_path.exists() or read_json(collection_path).get('status') != 'complete'):
                continue
            calls = folder / "模型调用"
            calls.mkdir(parents=True, exist_ok=True)
            targets = protocol["targets"][start:start + batch_size]
            checkpoint(batch_name, "planning")
            legacy_plan_path = calls / "plan.json"
            previous_plan = read_json(legacy_plan_path) if legacy_plan_path.exists() else {}
            saved_collection_plan = folder / "采集计划.json"
            if saved_collection_plan.exists():
                saved_targets = read_json(saved_collection_plan)["targets"]
                plan = {"status": "complete", "output": {"targets": [
                    {"id": target["id"], "queries": target["queries"]} for target in saved_targets]}}
            elif split_pending_plans and previous_plan.get("status") == "failed":
                individual = []
                for target in targets:
                    individual.append(invoke(config, protocol["prompts"]["plan"], {"targets": [target]},
                        calls / ("plan-" + target["id"] + ".json"),
                        lambda result, target=target: validate_plan(result, [target])))
                plan = {"status": "complete" if all(row.get("status") == "complete" for row in individual) else "failed",
                    "output": {"targets": [target for row in individual for target in row.get("output", {}).get("targets", [])]},
                    "attempts": [attempt for row in individual for attempt in row.get("attempts", [])]}
                atomic_json(folder / "分目标规划.json", {"status": plan["status"], "output": plan["output"],
                    "request_files": ["plan-" + target["id"] + ".json" for target in targets]})
            else:
                plan = invoke(config, protocol["prompts"]["plan"], {"targets": targets}, legacy_plan_path,
                    lambda result: validate_plan(result, targets))
            if plan.get("status") != "complete":
                checkpoint(batch_name, "planning_pending")
                if any(attempt.get("http_status") in {401, 402, 403} for attempt in plan["attempts"][-2:]):
                    state["status"] = "needs_model_access"
                    break
                continue
            query_map = {row["id"]: row["queries"] for row in plan["output"]["targets"]}
            jobs = [dict(target, split="development", queries=query_map[target["id"]]) for target in targets]
            plan_path = folder / "采集计划.json"
            if not plan_path.exists():
                atomic_json(plan_path, {"targets": jobs, "excluded_note_ids": [], "max_notes_per_target": 2,
                    "comments_per_note": 20, "gap_seconds": 10, "private_namespace": True, "selection_mode": "model",
                    "comment_sampling": "target_thread_priority", "shared_evidence_relative": "../帖子缓存",
                    "bulk_batch": batch_name, "created_at": protocol["created_at"]})
            collection_path = folder / "采集状态.json"
            collection_ready = collection_path.exists() and read_json(collection_path).get("status") == "complete"
            checkpoint(batch_name, "searching")
            if not collection_ready and not collect(folder, True):
                state["status"] = read_json(folder / "采集状态.json")["status"]
                checkpoint(batch_name, state["status"])
                break
            model_pool_path = folder / "模型候选池.json"
            if model_pool_path.exists():
                pools = read_json(model_pool_path)
            else:
                pools = {target["id"]: read_json(folder / "候选池" / (target["id"] + ".json")) for target in targets}
                for cards in pools.values():
                    for card in cards:
                        if card["note_id"] in metadata:
                            card["cached_body_excerpt"] = metadata[card["note_id"]]["body_excerpt"]
                            card["cache_origin"] = metadata[card["note_id"]]["source"]
                atomic_json(model_pool_path, pools)
            checkpoint(batch_name, "selecting")
            selection = invoke(config, protocol["prompts"]["select"], {"targets": jobs, "pools": pools}, calls / "select.json",
                lambda result: validate_selection(result, pools))
            if selection.get("status") != "complete":
                checkpoint(batch_name, "selection_pending")
                if any(attempt.get("http_status") in {401, 402, 403} for attempt in selection["attempts"][-2:]):
                    state["status"] = "needs_model_access"
                    break
                continue
            atomic_json(folder / "模型选帖.json", {row["id"]: row["note_ids"] for row in selection["output"]["selections"]})
            checkpoint(batch_name, "collecting")
            complete = collection_ready or collect(folder, False)
            cases = read_lines(folder / "cases.jsonl")
            checkpoint(batch_name, "extracting")
            extraction_failed = False
            index_path = folder / "提取索引.json"
            extraction_index = read_json(index_path) if index_path.exists() else {}
            for target in jobs:
                selected = [case for case in cases if case["input"]["target"]["id"] == target["id"]]
                if not selected:
                    continue
                payload = {"target": target, "posts": [case["input"] for case in selected]}
                call_path = calls / (target["id"] + ".json")
                fingerprint = digest({"prompt": protocol["prompts"]["extract"], "payload": payload,
                    "model": config["model"], "max_output_tokens": config['max_output_tokens'], "reasoning": "medium"})
                if call_path.exists() and read_json(call_path).get("fingerprint") != fingerprint:
                    call_path = calls / (target["id"] + "-" + digest(payload)[:16] + ".json")
                extraction_index[target["id"]] = call_path.name
                atomic_json(index_path, extraction_index)
                result = invoke(config, protocol["prompts"]["extract"], payload, call_path,
                    lambda output: validate_extraction(output, selected))
                extraction_failed |= result.get("status") != "complete"
                if hybrid and result.get('status') == 'complete':
                    review_path = calls / (target['id'] + '-judge-' + digest(payload)[:16] + '.json')
                    review = invoke(teacher, protocol['prompts']['extract'] + '\n复核候选判断，检查被排除信息是否遗漏，结合原文独立作出完整判断。',
                        {'evidence': payload, 'candidate': result['output']}, review_path,
                        lambda output: validate_extraction(output, selected))
                    extraction_failed |= review.get('status') != 'complete'
                    extraction_index[target['id']] = review_path.name
                    atomic_json(index_path, extraction_index)
            if not complete:
                state["status"] = read_json(folder / "采集状态.json")["status"]
                checkpoint(batch_name, state["status"])
                break
            if extraction_failed:
                checkpoint(batch_name, "extraction_pending")
                continue
            checkpoint(batch_name, "complete")
            for case in cases:
                metadata[case["note_id"]] = {"body_excerpt": case["input"]["body"][:600], "source": str(folder / "cases.jsonl")}
        else:
            state["status"] = "complete" if all(state["batches"].get(f"batch-{i // batch_size + 1:02d}", {}).get("status") == "complete"
                for i in range(0, count, batch_size)) else "pending_model_steps"
            if offline_pending and state['status'] != 'complete':
                state['status'] = initial_status
    finally:
        config.clear()
        if teacher:
            teacher.clear()
        atomic_json(state_path, state)
        metrics = refresh_outputs(root, protocol, state)
        print(json.dumps({"status": state["status"], "metrics": metrics}, ensure_ascii=True), flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--assets", type=Path, required=True)
    parser.add_argument("--project", type=Path, required=True)
    parser.add_argument("--count", type=int, default=30)
    parser.add_argument("--defer-pending", action="store_true")
    parser.add_argument("--split-pending-plans", action="store_true")
    parser.add_argument("--hybrid", action="store_true")
    parser.add_argument("--offline-pending", action="store_true")
    parser.add_argument("--run-dir", type=Path, help="Private cohort directory with its own frozen protocol and progress")
    args = parser.parse_args()
    run(args.assets, args.project, args.count, args.defer_pending, args.split_pending_plans, args.hybrid,
        args.offline_pending, args.run_dir)
