import importlib.util
import json
from pathlib import Path
import sys

import pytest


@pytest.fixture
def modules(monkeypatch):
    examples = Path(__file__).parents[1] / "examples"
    monkeypatch.syspath_prepend(str(examples))
    monkeypatch.delitem(sys.modules, "model_session_config", raising=False)
    result = {}
    for name in ("xhs_replay_dataset", "xhs_asset_export", "xhs_model_comparison", "xhs_expanded_collect", "xhs_sampling_comparison", "xhs_sequential_judge", "xhs_blind_comparison", "xhs_category_preview", "xhs_identity", "xhs_search_brain_comparison", "xhs_gpt_bulk"):
        spec = importlib.util.spec_from_file_location("tested_" + name, examples / (name + ".py"))
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        result[name] = module
    return result


def test_archive_preserves_frozen_hashes_and_connection_evidence(modules, tmp_path):
    project, session, output = (tmp_path / name for name in ("project", "session", "archive"))
    project.mkdir()
    session.mkdir()
    modules["xhs_replay_dataset"].freeze(project / "评测资产", [], [], {}, [])
    (project / "评测资产" / "候选提示词.txt").write_text("baseline", encoding="utf-8")
    (session / "cookies.json").write_text('{"web_session":"synthetic-session"}', encoding="utf-8")
    (session / "stability-batch-result.json").write_text(json.dumps({"status": "complete", "seconds": 12}), encoding="utf-8")
    (session / "verification-live.log").write_text(
        "VERIFICATION_WINDOW_TIMEOUT\nhttps://example.test/?xsec_token=synthetic-token\nCookie: synthetic-session\n", encoding="utf-8")
    (session / "collector").write_bytes(b"synthetic collector")
    stability = session / "stability-test"
    stability.mkdir()
    (stability / "events.jsonl").write_text('{"event":"search_complete"}\n', encoding="utf-8")
    (stability / "run.log").write_text("search_complete\n", encoding="utf-8")
    template = project / 'baoyan-platform-comment-pr/backend/examples/xhs_knowledge_graph.html'
    template.parent.mkdir(parents=True)
    template.write_text('<script>const data=GRAPH_DATA;</script>', encoding='utf-8')
    exporter = modules["xhs_asset_export"]
    result = exporter.export(project, session, output)
    assert result["hash_verification"] == "passed"
    manifest = json.loads((output / '资产校验清单.json').read_text(encoding='utf-8'))
    assert (output / '代码快照' / manifest['code_snapshot'] / 'backend/examples/xhs_knowledge_graph.html').read_text(encoding='utf-8') == template.read_text(encoding='utf-8')
    modules["xhs_replay_dataset"].verify_dataset(output / "评测资产")
    log = next((output / "连接与检索日志").rglob("*.log")).read_text(encoding="utf-8")
    assert "VERIFICATION_WINDOW_TIMEOUT" in log
    assert "synthetic-token" not in log and "synthetic-session" not in log
    assert not list((output / "原始证据").rglob("cookies*"))
    assert list((output / "原始证据" / "stability-test" / "events").glob("*.json"))
    assert list((output / "连接与检索日志" / "stability-test" / "run").glob("*.log"))
    (output / "评测资产" / "候选提示词.txt").write_text("E drive working prompt", encoding="utf-8")
    exporter.export(project, session, output)
    assert (output / "评测资产" / "候选提示词.txt").read_text(encoding="utf-8") == "E drive working prompt"


def sample(case_id, mentor, note_id):
    return {"case_id": case_id, "note_id": note_id, "input": {
        "target": {"school": "school", "name": mentor},
        "threads": [{"id": 0, "texts": ["comment"], "parent_context": ""}]}}


def judgment(label="other", quality=1, match="uncertain"):
    return {"items": [{"id": 0, "label": label, "quality": quality, "target_match": match,
        "quote": "comment", "firsthand_quote": "", "target_basis": "basis", "reason": "reason", "duplicate_of": None}]}


def test_teacher_examples_exclude_holdout_mentor_and_source(modules):
    comparison = modules["xhs_model_comparison"]
    development = [sample("a", "teacherA", "sourceA"), sample("b", "teacherB", "heldSource"),
                   sample("c", "heldTeacher", "sourceC")]
    holdout = [sample("held", "heldTeacher", "heldSource")]
    examples = comparison.teacher_examples(development, {case["case_id"]: judgment() for case in development}, holdout)
    assert [row["source_case_id"] for row in examples] == ["a"]
    assert examples[0]["annotation_status"] == "teacher_generated_unverified"


def test_model_agreement_keeps_human_accuracy_and_positive_coverage_unknown(modules):
    comparison = modules["xhs_model_comparison"]
    case = sample("a", "teacher", "source")
    output = judgment()
    output["items"][0]["quote_valid"] = True
    row = {"status": "complete", "audited": output, "seconds": 1, "attempts": []}
    metrics = comparison.comparison_metrics([case], {"a": {"teacher": row, "student_baseline": row}})
    assert metrics["student_baseline"]["teacher_label_agreement"] == 1
    assert metrics["student_baseline"]["human_gold_accuracy"] is None
    assert metrics["student_baseline"]["teacher_positive_coverage"] is None


def test_expansion_prepartitions_eight_distinct_institutions(modules, tmp_path):
    collector = modules["xhs_expanded_collect"]
    mentors = {str(index): {"id": "id" + str(index), "name": "name" + str(index),
                          "institution": "school" + str(index), "department": "department"} for index in range(35)}
    roster = tmp_path / "state.json"
    roster.write_text(json.dumps({"mentors": mentors}), encoding="utf-8")
    plan = collector.make_plan(roster, [sample("old", "old", "oldsource")])
    assert len(plan["targets"]) == len({row["school"] for row in plan["targets"]}) == 8
    assert sum(row["split"] == "development" for row in plan["targets"]) == 4
    assert "oldsource" in plan["excluded_note_ids"]


def test_discussion_ranking_downranks_name_matched_paper_news(modules):
    cards = [{"note_id": "news", "title": "target发表论文"}, {"note_id": "discussion", "title": "导师求评怎么样"}]
    assert modules["xhs_expanded_collect"].ranked_cards(cards, "target")[0]["note_id"] == "discussion"
    assert modules["xhs_expanded_collect"].ranked_cards(cards, "target", identity_first=True)[0]["note_id"] == "news"


def test_focused_sampling_finds_later_thread_and_preserves_parent(modules):
    sampling = modules["xhs_sampling_comparison"]
    comments = [{"content": "谢谢"} for _ in range(12)]
    comments.append({"content": "王不建议", "subComments": [{"content": "经费少"}]})
    rows = sampling.flatten(comments)
    chosen, scores, allowed = sampling.focused_sample(
        rows, {"name": "王成威"}, "王成威", [{"name": "王成威"}])
    assert allowed and len(chosen) == 10
    assert [row["id"] for row in chosen] == sorted(row["id"] for row in chosen)
    reply = next(row for row in chosen if row["id"] == 13)
    assert reply["parent_context"] == "王不建议"
    assert scores["13"] > scores["0"]


def test_focused_sampling_disables_ambiguous_surname_anchor(modules):
    sampling = modules["xhs_sampling_comparison"]
    rows = sampling.flatten([{"content": "王不建议"}, {"content": "王成威组会"}])
    _, scores, allowed = sampling.focused_sample(rows, {"name": "王成威"},
        "王成威 王明", [{"name": "王成威"}, {"name": "王明"}])
    assert not allowed and scores["0"] == 0 and scores["1"] > 0


def test_metrics_exclude_no_api_cases_from_latency(modules):
    comparison = modules["xhs_model_comparison"]
    cases = [sample("a", "A", "one"), sample("b", "B", "two")]
    output = judgment()
    output["items"][0]["quote_valid"] = True
    records = {"a": {"teacher": {"status": "complete", "audited": output, "seconds": 0, "attempts": []}},
        "b": {"teacher": {"status": "complete", "audited": output, "seconds": 12,
            "attempts": [{"usage": {"total_tokens": 100}}]}}}
    metrics = comparison.comparison_metrics(cases, records)["teacher"]
    assert metrics["median_case_seconds"] == 12
    assert metrics["model_attempts"] == 1 and metrics["recorded_total_tokens"] == 100


def test_human_queue_requires_both_judges_on_same_comment(modules):
    sampling = modules["xhs_sampling_comparison"]
    positive = judgment("lead", 3, "confirmed")["items"][0]
    positive.update(quote_valid=True)
    teacher = {"status": "complete", "audited": {"items": [positive]}}
    other = dict(positive, id=1)
    student = {"status": "complete", "audited": {"items": [other]}}
    assert sampling.dual_judge_ids({"teacher": teacher, "student": student}) == set()
    assert sampling.dual_judge_ids({"teacher": teacher, "student": teacher}) == {0}
    assert sampling.dual_judge_ids({"teacher": teacher}) == set()
    assert sampling.dual_judge_ids({"teacher": teacher, "student": dict(teacher, status="failed")}) == set()


def test_sequential_judge_orders_models_and_resumes(modules, monkeypatch, tmp_path):
    from argparse import Namespace
    runner = modules["xhs_sequential_judge"]
    cases = [{"case_id": "a", "input": sample("a", "A", "one")["input"]},
             {"case_id": "b", "input": sample("b", "B", "two")["input"]}]
    for case in cases:
        case["input"]["note_id"] = case["case_id"]
    monkeypatch.setattr(runner, "prepare", lambda *args: cases)
    monkeypatch.setattr(runner, "config_path", lambda: tmp_path / "config.dpapi")
    monkeypatch.setattr(runner, "load_config", lambda path=None: {"model": "gpt-6.1-sol" if path else "deepseek-v4-pro"})
    calls = []
    def fake_call(config, prompt, case):
        calls.append((case["case_id"], config["model"]))
        output = judgment("lead", 3, "confirmed") if case["case_id"] == "a" else judgment()
        output["items"][0]["quote_valid"] = True
        return {"status": "complete", "audited": output}
    monkeypatch.setattr(runner, "call_model", fake_call)
    args = Namespace(session=tmp_path, project=tmp_path, assets=tmp_path)
    assert runner.run(args) == 0
    assert calls == [("a", "deepseek-v4-pro"), ("a", "gpt-6.1-sol"), ("b", "deepseek-v4-pro")]
    queue = json.loads((tmp_path / "串行双Judge" / "人工审核候选.json").read_text())
    assert len(queue["items"]) == 1 and queue["items"][0]["human_status"] == "pending"
    runner.run(args)
    assert len(calls) == 3


def test_cost_normalizes_cache_and_does_not_double_count_reasoning(modules):
    comparison = modules["xhs_blind_comparison"]
    record = {"attempts": [{"usage": {"input_tokens": 1000, "output_tokens": 500,
        "input_tokens_details": {"cached_tokens": 400}, "output_tokens_details": {"reasoning_tokens": 300},
        "total_tokens": 1500}}]}
    tokens = comparison.cost_rows(record)
    assert tokens == {"input": 1000, "cached": 400, "output": 500, "total": 1500}
    assert comparison.estimate(tokens, "teacher") == pytest.approx(.00624)
    ds = comparison.cost_rows({"attempts": [{"usage": {"prompt_tokens": 1000,
        "completion_tokens": 500, "prompt_cache_hit_tokens": 400, "total_tokens": 1500}}]})
    assert ds == tokens
    assert comparison.estimate(ds, "student") == pytest.approx(.0013948)


def test_category_preview_preserves_threads_and_escapes_content(modules, tmp_path):
    preview = modules["xhs_category_preview"]
    post = {"target": {"name": "王成威", "school": "school"}, "note_id": "abc", "url": "https://example.test",
        "title": "<script>alert(1)</script>", "body": "school 王成威", "comment_end_reached": False,
        "rows": [{"id": 0, "parent_id": None, "text": "王成威组设备", "nickname": "a", "is_author": False},
                 {"id": 1, "parent_id": 0, "text": "reply", "nickname": "b", "is_author": False}]}
    preview.render([post], [{"status": "classification_pending", "batches": []}], tmp_path)
    data = json.loads((tmp_path / "展示数据.json").read_text())
    assert len(data["posts"][0]["rows"]) == 2
    assert data["posts"][0]["rows"][1]["parent_id"] == 0
    page = (tmp_path / "导师信息展示.html").read_text()
    assert "<script>alert(1)</script>" not in page
    assert "课题组基本条件" in page and "<details" in page


def test_category_classifier_keeps_all_ids_and_validates_quotes(modules, monkeypatch, tmp_path):
    preview = modules["xhs_category_preview"]
    post = {"target": {}, "body": "body", "rows": [{"id": 0, "parent_id": None, "text": "设备投入"}]}
    def fake(config, prompt, payload, response_metadata):
        response_metadata["model"] = "deepseek-v4-pro"
        return {"items": [{"id": 0, "categories": ["课题组基本条件"], "quote": "设备投入", "note": ""},
                          {"id": "target", "categories": ["其他讨论"], "quote": "extra", "note": ""}]}, {}
    monkeypatch.setattr(preview, "request_json", fake)
    result = preview.classify(post, {}, tmp_path)
    assert result["status"] == "complete"
    assert [item["id"] for item in result["batches"][0]["output"]["items"]] == [0]


def test_identity_rejects_foreign_school_and_unattributed_posts(modules):
    identity = modules["xhs_identity"]
    post = {"target": {"name": "杜鹏", "school": "北京大学"}, "body": "北京大学 杜鹏",
        "context_people": ["杜鹏"], "rows": [{"id": 0, "parent_id": None, "text": "杜鹏老师指导实验"},
            {"id": 1, "parent_id": 0, "text": "据我所知浙大的组内学生比较卷"},
            {"id": 2, "parent_id": None, "text": "老师人好就行"}]}
    assert [row["id"] for row in identity.displayable_rows(post)[0]] == [0]
    post["body"] = "导师推荐"
    assert identity.displayable_rows(post)[0] == []


def test_identity_drops_other_teachers_and_gossip_with_replies(modules):
    identity = modules["xhs_identity"]
    post = {"target": {"name": "王成威", "school": "中国科学技术大学"},
        "body": "中科大 王成威 姚雨", "context_people": ["王成威", "姚雨"],
        "rows": [{"id": 0, "parent_id": None, "text": "王不建议"},
            {"id": 1, "parent_id": 0, "text": "他们组实验设备齐全"},
            {"id": 2, "parent_id": 0, "text": "姚雨老师怎么样"},
            {"id": 3, "parent_id": 0, "text": "听说有一腿"},
            {"id": 4, "parent_id": 3, "text": "真的吗"},
            {"id": 5, "parent_id": 0, "text": "姚不建议"}]}
    assert [row["id"] for row in identity.displayable_rows(post)[0]] == [0, 1]
    post["context_people"].append("王明")
    assert identity.displayable_rows(post)[0] == []
    cards = [{"title": "实验室八卦炸裂", "note_id": "bad"}, {"title": "王成威实验设备", "note_id": "ok"}]
    assert {row["note_id"] for row in modules["xhs_expanded_collect"].ranked_cards(cards, "王成威")} == {"ok", "bad"}


def test_exploratory_rollback_keeps_gossip_but_removes_foreign_school(modules):
    post = {"target": {"name": "杜鹏", "school": "北京大学"}, "body": "实验室八卦", "rows": [
        {"id": 0, "parent_id": None, "text": "听说有一腿"},
        {"id": 1, "parent_id": None, "text": "据说浙大学生很卷"},
        {"id": 2, "parent_id": 1, "text": "是的"}]}
    rows, _ = modules["xhs_identity"].displayable_rows(post, strict=False)
    assert [row["id"] for row in rows] == [0]


def test_search_brain_planning_and_source_budgets(modules):
    runner = modules["xhs_search_brain_comparison"]
    runner.validate_plan({"targets": [{"id": "a", "queries": ["学校 姓名", "姓名 课题组"]}]}, [{"id": "a"}])
    with pytest.raises(ValueError):
        runner.validate_plan({"targets": [{"id": "a", "queries": ["学校 姓名"]}]}, [{"id": "a"}])
    pools = {"a": [{"note_id": "real"}]}
    runner.validate_selection({"selections": [{"id": "a", "note_ids": ["real"]}]}, pools)
    with pytest.raises(ValueError):
        runner.validate_selection({"selections": [{"id": "a", "note_ids": ["invented"]}]}, pools)


def test_search_brain_reuses_completed_call_and_audits_quotes(modules, monkeypatch, tmp_path):
    runner = modules["xhs_search_brain_comparison"]
    calls = []
    def fake(config, prompt, payload, response_metadata):
        calls.append(payload)
        response_metadata["model"] = config["model"]
        return {"value": 1}, {"total_tokens": 2}
    monkeypatch.setattr(runner, "request_json", fake)
    path = tmp_path / "call.json"
    config = {"model": "deepseek-v4-pro"}
    runner.invoke(config, "prompt", {"input": 1}, path, lambda result: None)
    runner.invoke(config, "prompt", {"input": 1}, path, lambda result: None)
    assert len(calls) == 1
    interrupted = json.loads(path.read_text())
    interrupted.update(status="failed", attempts=[{"status": "failed"}, {"status": "failed"}])
    retry_path = tmp_path / "retry.json"
    retry_path.write_text(json.dumps(interrupted), encoding="utf-8")
    retried = runner.invoke(config, "prompt", {"input": 1}, retry_path, lambda result: None)
    assert retried["status"] == "complete" and len(retried["attempts"]) == 3
    assert len(calls) == 2
    case = {"note_id": "real", "input": {"body": "学校老师", "threads": [{"id": 0, "texts": ["实验条件"]}]}}
    output = {"posts": [{"note_id": "real", "target_match": "supported", "basis_quote": "学校老师",
        "items": [{"id": 0, "target_match": "uncertain", "categories": ["课题组基本条件"], "quote": "实验条件"}]}]}
    runner.validate_extraction(output, [case])
    output["posts"][0]["items"][0]["quote"] = "invented"
    with pytest.raises(ValueError):
        runner.validate_extraction(output, [case])


def test_search_brain_report_and_blind_html_preserve_missing_labels(modules, tmp_path):
    runner = modules["xhs_search_brain_comparison"]
    target = {"id": "a", "name": "A", "school": "school"}
    for arm in ("gpt", "deepseek"):
        folder = tmp_path / arm
        folder.mkdir()
        case = {"note_id": "real", "source_url": "https://example.test/source", "input": {
            "target": target, "note_id": "real", "body": "<script>alert(1)</script>",
            "threads": [{"id": 0, "texts": ["comment"], "parent_context": ""}]}}
        (folder / "cases.jsonl").write_text(json.dumps(case) + "\n", encoding="utf-8")
    runner.report(tmp_path, {"targets": [target]})
    metrics = json.loads((tmp_path / "对照指标.json").read_text())
    assert metrics["gpt"]["human_accuracy"] is None
    assert metrics["gpt"]["extracted_comments"] == 0
    page = (tmp_path / "人工对照展示.html").read_text()
    assert "<script>alert(1)</script>" not in page
    assert "方案A" in page and "方案B" in page


def test_wider_comment_budget_preserves_default_and_reuses_cache(modules, tmp_path):
    sampling = modules["xhs_sampling_comparison"]
    comments = [{"content": str(index)} for index in range(30)]
    rows = sampling.flatten(comments)
    assert len(sampling.focused_sample(rows, {"name": "目标"}, "", [], limit=20)[0]) == 20
    assert len(sampling.focused_sample(rows, {"name": "目标"}, "", [])[0]) == 10
    assert len(modules["xhs_expanded_collect"].core.select_comments(comments, limit=20)) == 20
    assert len(modules["xhs_expanded_collect"].core.select_comments([{"content": "one", "subComments": None}])) == 1
    bulk = modules["xhs_gpt_bulk"]
    for name, replies in (("a", 2), ("b", 0)):
        folder = tmp_path / name / "evidence"
        folder.mkdir(parents=True)
        detail = {"note": {"noteId": "real", "desc": "body"}, "comments": {"list": [
            {"content": "p", "subComments": [{"content": "r"}] * replies}]}}
        (folder / "real.json").write_text(json.dumps(detail), encoding="utf-8")
    output = tmp_path / "output"
    output.mkdir()
    bulk.seed_evidence(tmp_path, output)
    manifest = json.loads((output / "帖子缓存/来源.json").read_text())
    assert manifest["real"]["coverage"] == 3


def test_search_brain_http_error_details_redact_credentials(modules, monkeypatch, tmp_path):
    from io import BytesIO
    from urllib.error import HTTPError
    runner = modules["xhs_search_brain_comparison"]
    monkeypatch.setattr(runner.time, "sleep", lambda seconds: None)
    def fail(*args, **kwargs):
        body = json.dumps({"error": "upstream rejected synthetic-private-key"}).encode()
        raise HTTPError("https://example.test", 500, "error", {}, BytesIO(body))
    monkeypatch.setattr(runner, "request_json", fail)
    path = tmp_path / "failed.json"
    record = runner.invoke({"model": "gpt-6.1-sol", "api_key": "synthetic-private-key"}, "prompt", {}, path, lambda output: None)
    assert record["status"] == "failed"
    assert len(record["attempts"]) == 2
    assert "synthetic-private-key" not in path.read_text()
    assert record["attempts"][0]["error_details"]["message"] == "upstream rejected [redacted]"


def test_bulk_new_cohort_and_completed_resume(modules, monkeypatch, tmp_path):
    bulk = modules["xhs_gpt_bulk"]
    targets = ["王成威", "杜鹏", "宋红健"]
    roster = {str(index): {"id": str(index), "name": name, "institution": "school" + str(index)}
              for index, name in enumerate(targets + ["new1", "new2", "new3"])}
    project = tmp_path / "project"
    project.mkdir()
    (project / "state.json").write_text(json.dumps({"mentors": roster}), encoding="utf-8")
    assets = tmp_path / "assets"
    assets.mkdir()
    assert len(bulk.make_protocol(project / "state.json", assets, 6)["targets"]) == 6
    monkeypatch.setattr(bulk, "config_path", lambda: tmp_path / "config")
    monkeypatch.setattr(bulk, "load_config", lambda path: {"model": "gpt-6.1-sol"})
    progress = {"collections": 0}
    monkeypatch.setattr(bulk, "cached_metadata", lambda assets: {} if progress["collections"] == 0 else {
        "note0": {"body_excerpt": "new metadata", "source": "cache"}})
    monkeypatch.setattr(bulk, "seed_evidence", lambda assets, root: None)
    calls = []
    def fake_invoke(config, prompt, payload, path, validator):
        fingerprint = bulk.digest({"prompt": prompt, "payload": payload, "model": config["model"],
            "max_output_tokens": 8192, "reasoning": "medium"})
        if path.exists():
            existing = json.loads(path.read_text())
            assert existing["fingerprint"] == fingerprint
            return existing
        calls.append(path.name)
        if path.stem == "plan":
            output = {"targets": [dict(id=t["id"], queries=[t["name"], t["name"] + " 课题组"]) for t in payload["targets"]]}
        elif path.stem == "select":
            output = {"selections": [{"id": t["id"], "note_ids": ["note" + t["id"]] + (["note0b"] if t["id"] == "0" else [])} for t in payload["targets"]]}
        else:
            output = {"posts": [{"note_id": post["note_id"], "target_match": "supported", "basis_quote": post["target"]["name"],
                "items": [{"id": 0, "target_match": "supported", "categories": ["课题组基本条件"], "quote": post["threads"][0]["texts"][0], "reason": "evidence"}]} for post in payload["posts"]]}
        validator(output)
        record = {"status": "complete", "fingerprint": fingerprint, "output": output, "attempts": [{"status": "complete", "usage": {"total_tokens": 1}}]}
        path.write_text(json.dumps(record), encoding="utf-8")
        return record
    def fake_collect(folder, search_only):
        plan = json.loads((folder / "采集计划.json").read_text())
        for t in plan["targets"]:
            candidate = folder / "候选池" / (t["id"] + ".json")
            candidate.parent.mkdir(exist_ok=True)
            candidate.write_text(json.dumps([{"note_id": "note" + t["id"], "title": t["name"]},
                {"note_id": "note" + t["id"] + "b", "title": t["name"]}]), encoding="utf-8")
        if not search_only:
            progress["collections"] += 1
            cases = [{"case_id": t["id"], "note_id": "note" + t["id"], "source_url": "https://example.test", "read_origin": "live",
                "input": {"target": t, "note_id": "note" + t["id"], "body": t["school"] + t["name"],
                    "threads": [{"id": 0, "texts": [t["name"] + "设备"], "parent_context": ""}]}} for t in plan["targets"]]
            if progress["collections"] == 1:
                cases = cases[:1]
            else:
                extra = json.loads(json.dumps(cases[0]))
                extra.update(case_id="extra", note_id="note0b")
                extra["input"]["note_id"] = "note0b"
                cases.append(extra)
            (folder / "cases.jsonl").write_text("\n".join(json.dumps(c) for c in cases) + "\n", encoding="utf-8")
        complete = search_only or progress["collections"] > 1
        (folder / "采集状态.json").write_text(json.dumps({"status": "search_complete" if search_only else ("complete" if complete else "verification_required"), "xhs_requests": 1, "events": []}), encoding="utf-8")
        return complete
    monkeypatch.setattr(bulk, "invoke", fake_invoke)
    monkeypatch.setattr(bulk, "collect", fake_collect)
    bulk.run(assets, project, 3)
    assert len(calls) == 3
    bulk.run(assets, project, 3)
    assert len(calls) == 6
    state_path = assets / "GPT批量检索/运行状态.json"
    state = json.loads(state_path.read_text())
    state["batches"]["batch-01"]["status"] = "extraction_pending"
    state_path.write_text(json.dumps(state), encoding="utf-8")
    monkeypatch.setattr(bulk, "collect", lambda *args: pytest.fail("Completed sources must be reused"))
    bulk.run(assets, project, 3)
    assert len(calls) == 6
    state = json.loads((assets / "GPT批量检索/运行状态.json").read_text())
    assert state["status"] == "complete"
    index = json.loads((assets / "GPT批量检索/batch-01/提取索引.json").read_text())
    assert index["0"] != "0.json"
    bulk.run(assets, project, 3)
    assert len(calls) == 6


def test_model_supported_tag_does_not_override_foreign_school(modules, tmp_path):
    preview = modules["xhs_category_preview"]
    post = {"target": {"name": "杜鹏", "school": "北京大学"}, "note_id": "real", "url": "https://example.test",
        "title": "导师介绍", "body": "浙江大学杜鹏", "model_source_match": "supported", "comment_end_reached": False,
        "rows": [{"id": 0, "parent_id": None, "text": "杜鹏老师", "nickname": "user", "is_author": False}]}
    preview.render([post], [{"status": "complete", "batches": []}], tmp_path)
    assert json.loads((tmp_path / "展示数据.json").read_text())["posts"] == []


def test_hybrid_review_requires_real_source_and_quote(monkeypatch):
    monkeypatch.syspath_prepend(str(Path(__file__).parents[1] / 'examples'))
    from xhs_hybrid_replay import validate_review
    cases = [{'note_id': 'real', 'input': {'title': '团队招生', 'body': '实验室设备介绍',
        'threads': [{'id': 3, 'texts': ['设备齐全']} ]}}]
    issue = {'note_id': 'real', 'comment_id': 3, 'kind': 'missed_information', 'evidence_quote': '设备齐全'}
    validate_review({'issues': [issue]}, cases)
    validate_review({'issues': [dict(issue, comment_id=None, evidence_quote='团队招生')]}, cases)
    with pytest.raises(ValueError, match='evidence'):
        validate_review({'issues': [dict(issue, evidence_quote='虚构内容')]}, cases)
    with pytest.raises(KeyError):
        validate_review({'issues': [dict(issue, note_id='invented')]}, cases)


def test_comparison_repairs_invalid_quote_with_recorded_feedback(modules, monkeypatch, tmp_path):
    comparison = modules['xhs_search_brain_comparison']
    requests = []
    def request(config, prompt, payload, response_metadata):
        requests.append(json.loads(payload))
        response_metadata['model'] = 'test-model'
        return {'quote': 'changed' if len(requests) == 1 else 'original'}, {}
    def validate(output):
        if output['quote'] != 'original':
            raise ValueError('Unsupported comment quote')
    monkeypatch.setattr(comparison, 'request_json', request)
    monkeypatch.setattr(comparison.time, 'sleep', lambda _: None)
    path = tmp_path / 'call.json'
    result = comparison.invoke({'model': 'test-model'}, 'prompt', {'text': 'original'}, path, validate)
    assert result['status'] == 'complete'
    assert requests[1]['validation_error'] == 'Unsupported comment quote'
    assert requests[1]['original_input'] == {'text': 'original'}
    assert json.loads(path.read_text())['attempts'][1]['repair_input'] == requests[1]


def test_revalidation_reuses_output_and_preserves_failed_attempts(modules, monkeypatch, tmp_path):
    comparison = modules['xhs_search_brain_comparison']
    calls = []
    def request(config, prompt, payload, response_metadata):
        calls.append(payload)
        response_metadata['model'] = 'test-model'
        return {'quote': 'title'}, {'total_tokens': 3}
    def old_validator(output):
        raise ValueError('Review evidence mismatch')
    monkeypatch.setattr(comparison, 'request_json', request)
    monkeypatch.setattr(comparison.time, 'sleep', lambda _: None)
    path = tmp_path / 'call.json'
    config = {'model': 'test-model'}
    assert comparison.invoke(config, 'prompt', {}, path, old_validator)['status'] == 'failed'
    result = comparison.invoke(config, 'prompt', {}, path, lambda output: None)
    assert len(calls) == 2
    assert result['status'] == 'complete'
    assert result['revalidated_at']
    assert all(attempt['status'] == 'failed' for attempt in result['attempts'])


def test_hybrid_comparison_pairs_only_completed_same_evidence(modules, tmp_path):
    bulk = modules['xhs_gpt_bulk']
    folder = tmp_path / 'batch-01'
    calls = folder / '模型调用'
    calls.mkdir(parents=True)
    payload = {'target': {'id': 'target'}, 'note_id': 'note', 'threads': []}
    case = {'case_id': 'case', 'note_id': 'note', 'source_url': 'https://example.test', 'input': payload}
    (folder / 'cases.jsonl').write_text(json.dumps(case) + '\n', encoding='utf-8')
    (folder / '提取索引.json').write_text(json.dumps({'target': 'judge.json'}), encoding='utf-8')
    student_post = {'note_id': 'note', 'target_match': 'uncertain', 'items': [
        {'id': 0, 'target_match': 'uncertain', 'categories': ['其他讨论']}]}
    judge_post = {'note_id': 'note', 'target_match': 'supported', 'items': [
        {'id': 0, 'target_match': 'supported', 'categories': ['招生门槛']}]}
    student = {'status': 'complete', 'request_snapshot': {'model': 'deepseek-v4-pro', 'payload': {'posts': [payload]}},
        'output': {'posts': [student_post]}}
    judge = {'status': 'complete', 'request_snapshot': {'model': 'gpt-6.1-sol'}, 'output': {'posts': [judge_post]}}
    (calls / 'student.json').write_text(json.dumps(student), encoding='utf-8')
    (calls / 'judge.json').write_text(json.dumps(judge), encoding='utf-8')
    metrics = bulk.compare_judgments(tmp_path)
    assert metrics['paired_comments'] == 1
    assert metrics['source_match_changes'] == metrics['comment_match_changes'] == metrics['category_changes'] == 1
    assert metrics['human_accuracy'] is None
    judge['status'] = 'failed'
    (calls / 'judge.json').write_text(json.dumps(judge), encoding='utf-8')
    assert bulk.compare_judgments(tmp_path)['paired_sources'] == 0


@pytest.mark.parametrize('custom_run_dir', [False, True])
def test_offline_resume_preserves_verification_and_skips_uncollected_sources(modules, monkeypatch, tmp_path,
                                                                         custom_run_dir):
    bulk = modules['xhs_gpt_bulk']
    root = tmp_path / ('separate-cohort' if custom_run_dir else 'GPT批量检索')
    folder = root / 'batch-01'
    folder.mkdir(parents=True)
    protocol = {'targets': [{'id': 'target'}], 'model': 'gpt-6.1-sol'}
    bulk.atomic_json(root / '实验协议.json', protocol)
    bulk.atomic_json(root / '运行状态.json', {'protocol_sha256': bulk.digest(protocol),
        'status': 'verification_required', 'batches': {'batch-01': {'status': 'verification_required'}}})
    bulk.atomic_json(folder / '采集状态.json', {'status': 'verification_required'})
    monkeypatch.setattr(bulk, 'load_config', lambda *args: {'model': 'gpt-6.1-sol'})
    monkeypatch.setattr(bulk, 'config_path', lambda: tmp_path / 'config.dpapi')
    monkeypatch.setattr(bulk, 'cached_metadata', lambda *args: {})
    monkeypatch.setattr(bulk, 'seed_evidence', lambda *args: None)
    monkeypatch.setattr(bulk, 'refresh_outputs', lambda *args: {})
    monkeypatch.setattr(bulk, 'invoke', lambda *args: pytest.fail('Uncollected targets must be skipped'))
    monkeypatch.setattr(bulk, 'collect', lambda *args: pytest.fail('Offline resume must not visit XHS'))
    bulk.run(tmp_path, tmp_path, 1, offline_pending=True, run_dir=root if custom_run_dir else None)
    assert bulk.read_json(root / '运行状态.json')['status'] == 'verification_required'


def test_customer_preview_keeps_source_text_without_model_commentary(modules, tmp_path):
    post = {'target': {'name': '王成威', 'school': '中国科学技术大学'}, 'note_id': 'real',
        'url': 'https://example.test/real', 'title': '王成威课题组', 'body': '王成威实验室介绍',
        'rows': [{'id': 0, 'parent_id': None, 'text': '设备投入比较多', 'nickname': '来源用户', 'is_author': False}]}
    result = {'status': 'complete', 'batches': [{'output': {'items': [
        {'id': 0, 'categories': ['课题组基本条件'], 'quote': '设备投入', 'note': 'AI内部归属说明标记'}]}}]}
    modules['xhs_category_preview'].render([post], [result], tmp_path)
    html = (tmp_path / '导师信息展示.html').read_text(encoding='utf-8')
    assert '设备投入比较多' in html
    assert '课题组基本条件' in html
    assert 'AI内部归属说明标记' not in html
    assert 'identity_note' not in html and 'row.note' not in html
    assert '目标归属仍需结合上下文核实' not in html
    assert json.loads((tmp_path / '展示数据.json').read_text())['posts'][0]['rows'][0]['note'] == 'AI内部归属说明标记'


def test_presentation_restores_source_author_and_reply_parent(modules):
    evidence = {'comments': {'list': [
        {'id': 'empty', 'content': ''},
        {'id': 'parent', 'content': '我们有名额', 'userInfo': {'nickname': '真实课题组'},
         'showTags': ['is_author'], 'subComments': [{'id': 'child', 'content': '可以申请吗'}]},
        {'id': 'other', 'content': '另一条一级评论'}]}}
    payload = {'threads': [
        {'id': 0, 'texts': [''], 'parent_context': ''},
        {'id': 1, 'texts': ['我们有名额'], 'parent_context': ''},
        {'id': 2, 'texts': ['可以申请吗'], 'parent_context': '我们有名额'},
        {'id': 3, 'texts': ['另一条一级评论'], 'parent_context': ''}]}
    rows = modules['xhs_gpt_bulk'].presentation_rows(payload, {}, evidence)
    assert [row['parent_id'] for row in rows] == [None, None, 1, None]
    assert rows[1]['is_author'] is True and rows[1]['nickname'] == '真实课题组'
    assert rows[2]['source_comment_id'] == 'child'
    fallback = modules['xhs_gpt_bulk'].presentation_rows(payload, {}, {})
    assert [row['parent_id'] for row in fallback] == [None, None, 1, None]


@pytest.mark.parametrize(('message', 'expected'), [
    ('context deadline exceeded', 'collector_request_timeout'),
    ('navigation failed: net::ERR_NAME_NOT_RESOLVED', 'collector_unreachable'),
    ('unexpected browser failure', 'collector_error'),
])
def test_collector_diagnostic_uses_only_current_attempt(modules, tmp_path, message, expected):
    worker = modules['xhs_expanded_collect']
    log = tmp_path / 'collector.log'
    old = 'level=error msg="服务器内部错误: context deadline exceeded, path: /api/v1/login/status"\n'
    log.write_bytes(old.encode('utf-8'))
    offset = log.stat().st_size
    with log.open('ab') as stream:
        stream.write(('level=error msg="服务器内部错误: ' + message + ', path: /api/v1/login/status"\n').encode('utf-8'))
    assert worker.failure_reason('collector_error', log, offset) == expected
    assert worker.failure_reason('verification_required', log, offset) == 'verification_required'
    assert worker.failure_reason('collector_error', log, log.stat().st_size) == 'collector_error'


@pytest.mark.parametrize(('first_status', 'second_succeeds', 'expected_calls'), [
    ('collector_request_timeout', True, 2),
    ('collector_unreachable', True, 2),
    ('collector_request_timeout', False, 2),
    ('verification_required', False, 1),
    ('rate_limited', False, 1),
    ('collector_error', False, 1),
])
def test_collector_retries_transient_failure_once(modules, monkeypatch, tmp_path,
                                                first_status, second_succeeds, expected_calls):
    from types import SimpleNamespace
    comparison = modules['xhs_search_brain_comparison']
    comparison.atomic_json(tmp_path / '采集计划.json', {'gap_seconds': 12})
    calls, waits = [], []

    def run(command, **kwargs):
        calls.append(command)
        success = len(calls) > 1 and second_succeeds
        comparison.atomic_json(tmp_path / '采集状态.json',
            {'status': 'complete' if success else first_status})
        return SimpleNamespace(returncode=0 if success else 1)

    monkeypatch.setattr(comparison.subprocess, 'run', run)
    monkeypatch.setattr(comparison.time, 'sleep', waits.append)
    assert comparison.collect(tmp_path, True) == second_succeeds
    assert len(calls) == expected_calls
    assert all('--search-only' in command for command in calls)
    assert waits == ([12] if expected_calls == 2 else [])
