"""Original questionnaire round-trip and five assistance paths with synthetic model output."""
from copy import deepcopy
import json
import sqlite3
from types import SimpleNamespace
from uuid import uuid4

import pytest

from test_web import HEADERS, signup, web
from test_profile_intake import sample
from baoyan.modules.profile_intake import assist
from baoyan.modules.profile_intake.store import ProfileStore

BASE = "/web-api/profile-intake"


def original_student():
    student = sample()
    for key in ("skills", "guidance", "materials", "supplement"):
        student[key] = {}
    student["background"].update(entry_year="2027", grade_value="88", grade_scale="100分制", rank="", cohort="")
    student["interests"].update(custom_topic=None, future_goal={"priority_domains": ["计算机与软件 / 机器学习"]},
                                direction_conversation={"messages": [{"role": "user", "text": "希望研究开放环境学习。"}]})
    student["transition"]["target_discipline"] = None
    student["english"]["exams"] = {"托福": {"status": "已出成绩", "score": "5", "scale": "6分制"}}
    student["experience"]["projects"] = [{"name": "合成课程项目", "topic": "原始研究内容", "contribution": "本人训练基线并完成12次实验", "outcomes": []}]
    student["priorities"]["ranking"] = ["研究契合"]
    return student


def confirmation(revision=0):
    return {"profile": {"schema_version": "baoyan_student_profile.v1.0", "student_profile": original_student(),
                        "raw_answers": {"interests": {"custom": "未来原话"}},
                        "intelligent_portrait": {"sections": {"goals": {"analysis": "由用户编辑后的建议"}}}},
            "state": {"v": 6, "data": {"interests": {"custom": "未来原话"}}, "analysis": {"edited_sections": ["goals"]},
                      "collection": {"token": "legacy-bearer-must-not-persist"}, "collection_confirmation": "old-signature"},
            "expected_revision": revision, "request_id": str(uuid4()), "confirmed": True, "data_processing_consent": True}


def test_original_round_trip_preserves_questions_analysis_and_history(web):
    client, *_ = web
    initial = client.get(BASE + "/original/state", headers=HEADERS)
    assert initial.status_code == 200 and initial.json()["state"] is None
    request = confirmation()
    first = client.post(BASE + "/original/confirm", headers=HEADERS, json=request)
    assert first.status_code == 200, first.text
    record = first.json()
    assert record["student_profile"]["background"]["entry_year"] == 2027
    assert record["original_profile"] == request["profile"]
    assert record["questionnaire_state"]["data"] == request["state"]["data"]
    assert "collection" not in record["questionnaire_state"]
    assert "legacy-bearer" not in first.text
    assert record["questionnaire_state"]["analysis"]["edited_sections"] == ["goals"]
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=request).json() == record
    state = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert state["profile_revision"] == 1 and state["state"]["data"] == request["state"]["data"]
    second = confirmation(1)
    second["state"]["data"]["interests"]["custom"] = "新目标"
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=second).status_code == 200
    snapshot = client.get(BASE + "/original/revisions/1", headers=HEADERS).json()
    assert snapshot["profile"] == request["profile"] and snapshot["state"]["data"]["interests"]["custom"] == "未来原话"


def test_original_draft_is_account_scoped_and_not_confirmation(web):
    client, _, _, _, account_dir, _ = web
    body = {"state": {"v": 6, "data": {"background": {"school": "合成未完成资料"}}}, "expected_revision": 0}
    first = client.post(BASE + "/original/draft", headers=HEADERS, json=body)
    assert first.status_code == 200 and first.json()["draft_revision"] == 1
    assert client.post(BASE + "/original/draft", headers=HEADERS, json=body).status_code == 409
    state = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert state["latest"] is None and state["profile_revision"] == 0
    assert state["state"]["data"] == body["state"]["data"]
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, account_dir, "original-other@example.com")
    assert client.get(BASE + "/original/state", headers=HEADERS).json()["state"] is None
    assert client.get(BASE + "/original/revisions/1", headers=HEADERS).status_code == 404


def test_partial_questionnaire_save_records_gaps_and_keeps_three_way_merge(web):
    client, *_ = web
    body = confirmation()
    body.update(allow_incomplete=True)
    body["profile"] = {"student_profile": {"background": {"school": "部分填写的学校"}}}
    first = client.post(BASE + "/original/confirm", headers=HEADERS, json=body)
    assert first.status_code == 200, first.text
    first = first.json()
    assert first["student_profile"]["background"]["school"] == "部分填写的学校"
    assert any(gap.endswith("未填写") for gap in first["gaps"])
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=body).json() == first
    edited = deepcopy(first["student_profile"])
    edited["background"]["major"] = "个人资料里新填的专业"
    edited["career"]["routes"] = ["读博"]
    page_save = section_save(client, 1, edited)
    assert page_save.status_code == 200, page_save.text
    second = deepcopy(body)
    second.update(expected_revision=2, request_id=str(uuid4()))
    second["profile"]["student_profile"]["supplement"] = {"text": "问卷补充"}
    saved = client.post(BASE + "/original/confirm", headers=HEADERS, json=second)
    assert saved.status_code == 200, saved.text
    assert saved.json()["student_profile"]["background"]["major"] == "个人资料里新填的专业"
    assert saved.json()["student_profile"]["career"]["routes"] == ["读博"]
    assert saved.json()["student_profile"]["supplement"]["text"] == "问卷补充"
    assert saved.json()["gaps"]
    status = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert status["last_saved_at"] == saved.json()["created_at"]
    assert status["questionnaire_complete"] is False


def test_questionnaire_status_uses_latest_draft_and_clear_preserves_profile(web):
    client, *_ = web
    saved = client.post(BASE + "/original/confirm", headers=HEADERS, json=confirmation()).json()
    assert client.get(BASE + "/original/state", headers=HEADERS).json()["questionnaire_complete"] is True
    cleared = {"questionnaire": {"v": 6, "data": {}, "resume": {}}, "page": -1,
               "completion": {"is_complete": False}}
    draft = client.post(BASE + "/original/draft", headers=HEADERS, json={"state": cleared, "expected_revision": 0})
    assert draft.status_code == 200
    status = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert status["last_saved_at"] == draft.json()["updated_at"]
    assert status["questionnaire_complete"] is False and status["state"]["questionnaire"]["data"] == {}
    assert status["latest"] == saved
    # Old snapshots did not report completion; newer unconfirmed work must still offer Continue.
    legacy = client.post(BASE + "/original/draft", headers=HEADERS, json={
        "state": {"v": 6, "data": {"background": {"school": "旧草稿"}}}, "expected_revision": 1})
    assert legacy.status_code == 200
    assert client.get(BASE + "/original/state", headers=HEADERS).json()["questionnaire_complete"] is False
    # Even a fully answered draft must be resumed until the user confirms saving it to the profile.
    ready = client.post(BASE + "/original/draft", headers=HEADERS, json={
        "state": {**cleared, "completion": {"is_complete": True}}, "expected_revision": 2})
    assert ready.status_code == 200
    assert client.get(BASE + "/original/state", headers=HEADERS).json()["questionnaire_complete"] is False


def test_original_exams_constraints_and_canonical_owner_are_checked(web):
    client, *_ = web
    body = confirmation()
    body["profile"]["student_profile"]["english"]["exams"]["托福"]["score"] = "99"
    response = client.post(BASE + "/original/confirm", headers=HEADERS, json=body)
    assert response.status_code == 422 and response.json()["detail"]["issues"][0]["field"] == "english"
    body = confirmation()
    body["profile"]["student_profile"]["constraints"] = {"mode": "有必须满足的条件", "hard_constraints": {"资助": True}}
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=body).status_code == 422
    body = confirmation()
    body["owner"] = "another-user"
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=body).status_code == 422


def test_schema_one_migration_keeps_existing_profiles(tmp_path):
    path = tmp_path / "profiles.sqlite3"
    store = ProfileStore(path)
    store.init()
    with sqlite3.connect(path) as c:
        c.execute("DROP TABLE questionnaire_drafts")
        c.execute("DROP TABLE assist_calls")
        c.execute("DROP TABLE questionnaire_visits")
        c.execute("PRAGMA user_version=1")
    store.init()
    with sqlite3.connect(path) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 4
        assert c.execute("SELECT count(*) FROM profiles").fetchone()[0] == 0


def test_nested_original_state_cannot_restore_old_bearer_or_confirmation(web):
    client, *_ = web
    body = confirmation()
    body["state"] = {"questionnaire": {"state": body["state"]}, "page": 18, "remember": True}
    result = client.post(BASE + "/original/confirm", headers=HEADERS, json=body)
    assert result.status_code == 200
    state = result.json()["questionnaire_state"]["questionnaire"]["state"]
    assert "collection" not in state and "collection_confirmation" not in state
    assert state["collection_consent"] is False
    assert "legacy-bearer" not in result.text


@pytest.fixture
def model(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-never-sent-key")
    monkeypatch.setenv("DEEPSEEK_MODEL", "synthetic-model")
    monkeypatch.setenv("DAILY_AI_CALL_LIMIT", "200")
    calls = []
    responses = {}

    async def fake(settings, operation, content):
        assert settings.base == "https://api.deepseek.com/v1"
        calls.append((operation, content))
        value = responses[operation]
        if isinstance(value, Exception):
            raise value
        return deepcopy(value), {"provider": "deepseek", "requested_model": "synthetic-model", "token_usage": {"total_tokens": 10}}

    monkeypatch.setattr(assist, "call_model", fake)
    return calls, responses


def post_assist(client, operation, payload, request_id=None, **overrides):
    return client.post(BASE + "/assist/" + operation, headers=HEADERS, json={
        "payload": payload, "consent": True, "request_id": request_id or str(uuid4()), **overrides})


def test_assist_missing_configuration_and_consent_do_not_call_model(web, monkeypatch):
    client, *_ = web
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    state = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert state["ai"]["ready"] is False
    assert post_assist(client, "suggest-fields", {"major": "化学"}).status_code == 503
    assert post_assist(client, "suggest-fields", {"major": "化学"}, consent=False).status_code == 422


def test_parse_resume_returns_confirmable_facts_and_reuses_same_paid_request(web, model):
    client, *_ = web
    calls, results = model
    facts = {key: "" for key in ("name", "phone", "email", "school", "major", "rank", "cohort", "rank_basis", "grade_value", "grade_scale")}
    facts.update(school="合成大学", english=[], experiences=[])
    results["parse-resume"] = facts
    request_id = str(uuid4())
    first = post_assist(client, "parse-resume", {"files": [{"filename": "合成材料.txt", "text": "合成学生材料"}]}, request_id)
    assert first.status_code == 200 and first.json()["facts"]["school"] == "合成大学"
    assert post_assist(client, "parse-resume", {"files": [{"filename": "合成材料.txt", "text": "合成学生材料"}]}, request_id).json() == first.json()
    assert len(calls) == 1
    assert post_assist(client, "parse-resume", {"text": "不同内容"}, request_id).status_code == 409
    assert client.get(BASE + "/original/state", headers=HEADERS).json()["latest"] is None


def test_resume_contact_and_identity_values_never_reach_model(web, model):
    client, *_ = web
    calls, results = model
    facts = {key: "" for key in ("name", "phone", "email", "school", "major", "rank", "cohort", "rank_basis", "grade_value", "grade_scale")}
    facts.update(school="合成大学", english=[], experiences=[])
    results["parse-resume"] = facts
    private = ["lin@example.org", "+86 138-1234-5678", "11010120000101123X", "+852 2123 4567", "010-12345678"]
    facts.update(phone="模型编造的电话", email="invented@example.org")
    response = post_assist(client, "parse-resume", {"files": [{"filename": "lin@example.org.txt", "text": "合成大学\n" + "\n".join(private)}]})
    assert response.status_code == 200, response.text
    # Invented model values are discarded; phone and email are read locally from the resume text.
    assert response.json()["facts"]["phone"] == "+86 138-1234-5678"
    assert response.json()["facts"]["email"] == "lin@example.org"
    # Synthetic model sees the exact server-bound content, without any of these values.
    content = calls[-1][1]
    assert "合成大学" in content and not any(value in content for value in private)
    structured = assist.model_content(json.dumps({"phone": "私密值", "contact": {"email": "邮箱值", "id_number": "证件值"}, "school": "合成大学"}))
    assert "合成大学" in structured and not any(value in structured for value in ("私密值", "邮箱值", "证件值"))


def test_suggest_and_direction_finish_obey_catalog_and_round_boundaries(web, model):
    client, *_ = web
    calls, results = model
    results["suggest-fields"] = {"field_ids": ["invented", "field_18", "field_18", "field_29"]}
    result = post_assist(client, "suggest-fields", {"major": "AI与化学"})
    assert result.status_code == 200 and result.json()["field_ids"] == ["field_18", "field_29"]
    assert result.json()["requires_user_confirmation"] is True
    results["clarify-direction"] = {"done": True, "question": "", "summary": {key: "尚不确定" for key in ("domain", "methods", "strengths", "scope", "unknowns")}}
    result = post_assist(client, "clarify-direction", {"context": {}, "messages": [{"role": "user", "text": "不确定"}], "finish": True})
    assert result.status_code == 200 and result.json()["done"] is True
    before = len(calls)
    assert post_assist(client, "clarify-direction", {"context": {}, "messages": [{"role": "user", "text": "x"}] * 4}).status_code == 422
    assert len(calls) == before


def test_profile_analysis_and_polish_keep_facts_separate_and_reject_added_numbers(web, model):
    client, *_ = web
    _, results = model
    results["analyze-profile"] = {key: {"analysis": "合成分析，信息不足保留未知。", "evidence": ["student_profile.background.school"]} for key in assist.SECTIONS}
    response = post_assist(client, "analyze-profile", {"student_profile": original_student()})
    assert response.status_code == 200 and response.json()["admissions_data_verified"] is False
    assert response.json()["framework_version"] == "admissions-portrait.v1.1"
    results["polish-resume"] = {"rewrites": [{"index": 0, "topic": "更清楚的研究内容", "contribution": "本人完成99次实验"}]}
    response = post_assist(client, "polish-resume", {"profile": original_student(), "contact": {"name": "合成学生"}})
    assert response.status_code == 200 and response.json()["requires_user_review"] is True
    project = response.json()["profile"]["experience"]["projects"][0]
    assert project["topic"] == "更清楚的研究内容" and project["contribution"] == "本人训练基线并完成12次实验"


def test_failed_calls_are_cached_and_budget_counts_attempts(web, model, monkeypatch):
    client, *_ = web
    calls, results = model
    monkeypatch.setenv("DAILY_AI_CALL_LIMIT", "1")
    results["suggest-fields"] = RuntimeError("synthetic-secret-must-not-leak")
    request_id = str(uuid4())
    first = post_assist(client, "suggest-fields", {"major": "化学"}, request_id)
    assert first.status_code == 503 and "synthetic-secret" not in first.text
    assert post_assist(client, "suggest-fields", {"major": "化学"}, request_id).status_code == 503
    assert len(calls) == 1
    assert post_assist(client, "suggest-fields", {"major": "化学"}).status_code == 429
    assert len(calls) == 1


def test_assist_input_limits_do_not_consume_budget_or_echo_material(web, model):
    client, *_ = web
    calls, _ = model
    result = post_assist(client, "parse-resume", {"text": "private-material-" + "x" * 45001})
    assert result.status_code == 422 and "private-material" not in result.text
    result = post_assist(client, "parse-resume", {"files": [{"filename": "sample.pdf", "base64": "private-material"}]})
    assert result.status_code == 422 and "private-material" not in result.text
    result = post_assist(client, "suggest-fields", {"major": {"not": "text"}})
    assert result.status_code == 422 and not calls


def test_original_and_assist_routes_require_cookie_identity(web, model):
    client, *_ = web
    client.cookies.clear()
    assert client.get(BASE + "/original/state", headers=HEADERS).status_code == 401
    assert client.get(BASE + "/original/revisions/1", headers=HEADERS).status_code == 401
    assert client.post(BASE + "/original/draft", headers=HEADERS, json={"state": {}, "expected_revision": 0}).status_code == 401
    assert post_assist(client, "suggest-fields", {"major": "化学"}).status_code == 401


@pytest.mark.asyncio
async def test_model_adapter_supplies_original_json_example_and_validates_response(monkeypatch):
    import openai
    captured = {}
    result = {key: {"analysis": "合成分析：资料不足，保留未知。", "evidence": []} for key in assist.SECTIONS}

    class SyntheticClient:
        def __init__(self, **kwargs):
            captured["client"] = kwargs
            self.chat = SimpleNamespace(completions=SimpleNamespace(create=self.create))

        async def __aenter__(self):
            return self

        async def __aexit__(self, *_):
            pass

        async def create(self, **kwargs):
            captured["request"] = kwargs
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason="stop", message=SimpleNamespace(content=json.dumps(result, ensure_ascii=False)))],
                                   model="synthetic-model", usage=SimpleNamespace(prompt_tokens=10, completion_tokens=10, total_tokens=20))

    monkeypatch.setattr(openai, "AsyncOpenAI", SyntheticClient)
    parsed, usage = await assist.call_model(assist.DeepSeekSettings("synthetic-secret-not-in-prompt", "synthetic-model"), "analyze-profile", "合成学生材料")
    assert parsed == result and usage["token_usage"]["total_tokens"] == 20
    assert captured["client"]["max_retries"] == 0
    system = captured["request"]["messages"][0]["content"]
    assert "JSON格式示例" in system and all(key in system for key in assist.SECTIONS)
    assert "synthetic-secret" not in system


def section_save(client, revision, student, contact=None):
    body = {"student_profile": student, "expected_revision": revision, "request_id": str(uuid4()), "confirmed": True,
            "data_processing_consent": True, "allow_incomplete": True}
    if contact is not None:
        body["contact"] = contact
    return client.post(BASE + "/confirm", headers=HEADERS, json=body)


def with_contact(request, **contact):
    request["profile"]["contact"] = {"name": "", "phone": "", "email": "", **contact}
    return request


def test_section_save_carries_original_profile_and_updates_contact(web):
    client, *_ = web
    request = with_contact(confirmation(), name="林同学", phone="13800000000", email="lin@example.com")
    first = client.post(BASE + "/original/confirm", headers=HEADERS, json=request).json()
    student = deepcopy(first["student_profile"])
    student["background"]["major"] = "软件工程"
    saved = section_save(client, 1, student)
    assert saved.status_code == 200, saved.text
    record = saved.json()
    assert record["original_profile"] == request["profile"] and record["questionnaire_state"] is None
    edited = section_save(client, 2, student, {"name": "林小同", "phone": "+86 138-0000", "email": ""}).json()
    assert edited["original_profile"]["contact"] == {"name": "林小同", "phone": "+86 138-0000", "email": ""}
    assert edited["original_profile"]["student_profile"] == request["profile"]["student_profile"]
    for bad in ({"phone": "abc"}, {"email": "no-at"}, {"name": "x" * 41}):
        assert section_save(client, 3, student, {"name": "", "phone": "", "email": "", **bad}).status_code == 422
    # Old-style rows without original_profile read fine and gain one only when contact is saved.
    fresh = section_save(client, 3, student, {"name": "新", "phone": "", "email": ""})
    assert fresh.json()["original_profile"]["contact"]["name"] == "新"


def test_questionnaire_save_merges_instead_of_overwriting_profile_page_edits(web):
    client, *_ = web
    first = with_contact(confirmation(), name="林同学", phone="1", email="a@b.co")
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=first).status_code == 200
    student = client.get(BASE, headers=HEADERS).json()["latest"]["student_profile"]
    student["background"]["major"] = "软件工程"
    assert section_save(client, 1, student, {"name": "林同学", "phone": "2", "email": "a@b.co"}).status_code == 200
    # Questionnaire resumed from revision 1 answers (stale), changes only career.
    second = with_contact(confirmation(2), name="林同学", phone="1", email="a@b.co")
    second["profile"]["student_profile"]["career"]["routes"] = ["读博"]
    record = client.post(BASE + "/original/confirm", headers=HEADERS, json=second)
    assert record.status_code == 200, record.text
    record = record.json()
    assert record["student_profile"]["background"]["major"] == "软件工程"
    assert record["student_profile"]["career"]["routes"] == ["读博"]
    assert record["original_profile"]["contact"]["phone"] == "2"
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=second).json() == record
    # The next session's base is what the questionnaire produced, not the merged result.
    third = with_contact(confirmation(3), name="林同学", phone="1", email="a@b.co")
    third["profile"]["student_profile"]["career"]["routes"] = ["读博"]
    third["profile"]["student_profile"]["goal"]["goals"] = ["了解导师"]
    merged = client.post(BASE + "/original/confirm", headers=HEADERS, json=third).json()
    assert merged["student_profile"]["background"]["major"] == "软件工程"
    assert merged["student_profile"]["goal"]["goals"] == ["了解导师"]


def test_merge_rules_for_never_saved_questionnaire_and_changed_contact():
    from baoyan.modules.profile_intake.schemas import ProfileRead, StudentProfile
    from baoyan.modules.profile_intake.store import merge_questionnaire_save, record_profile
    page = StudentProfile.model_validate({"background": {"major": "页面专业"}, "career": {"routes": ["就业"]}})
    latest = record_profile(page, str(uuid4()), 1)
    latest.original_profile = {"contact": {"name": "页面", "phone": "", "email": ""}}
    mine = StudentProfile.model_validate({"career": {"routes": ["读博"]}})
    merged, original = merge_questionnaire_save([latest], mine, {"contact": {"name": "问卷", "phone": "9", "email": ""}})
    assert merged.background.major == "页面专业" and merged.career.routes == ["读博"]
    assert original["contact"] == {"name": "问卷", "phone": "9", "email": ""}


def test_profile_facts_drop_phone_and_email_but_keep_name(web):
    from baoyan.modules.profile_intake.context import profile_facts
    from baoyan.modules.profile_intake.schemas import ProfileRead
    client, *_ = web
    request = with_contact(confirmation(), name="林同学", phone="13800000000", email="lin@example.com")
    record = ProfileRead.model_validate(client.post(BASE + "/original/confirm", headers=HEADERS, json=request).json())
    text = " ".join(f.text for f in profile_facts(record))
    assert "林同学" in text and "13800000000" not in text and "lin@example.com" not in text


@pytest.mark.parametrize("background", [
    {"entry_year": "尚未确定", "grade_value": "88", "grade_scale": "", "rank": "5", "cohort": ""},
    {"entry_year": "20", "grade_value": "NaN", "grade_scale": "100分制", "rank": "2.5", "cohort": "10"},
    {"entry_year": "2028", "grade_value": "101", "grade_scale": "100分制", "rank": "20", "cohort": "10"},
])
def test_partial_save_skips_invalid_fields_preserves_answers_merges_and_retries(web, background):
    """New account: answer progress, background with half scores/year, then top Save."""
    client, *_ = web
    body = confirmation()
    body.update(allow_incomplete=True)
    body["profile"] = {"student_profile": {
        "application": {"progress": ["正在准备材料", None, "已联系导师"]},
        "background": {"school": "半填的大学", "major": "新闻学", **background},
    }}
    body["state"] = {"questionnaire": {"v": 6, "data": {"background": background}}, "page": 3}
    response = client.post(BASE + "/original/confirm", headers=HEADERS, json=body)
    assert response.status_code == 200, response.text
    first = response.json()
    b = first["student_profile"]["background"]
    assert b["school"] == "半填的大学" and b["major"] == "新闻学"
    assert b["entry_year"] == (2028 if background["entry_year"] == "2028" else None)
    assert b["grade_value"] is None and b["grade_scale"] == ""
    assert b["rank"] is None and b["cohort"] is None
    assert first["student_profile"]["application"]["progress"] == ["正在准备材料", "已联系导师"]
    assert first["questionnaire_state"]["questionnaire"]["data"] == body["state"]["questionnaire"]["data"]
    assert first["original_profile"] == body["profile"]
    assert client.post(BASE + "/original/confirm", headers=HEADERS, json=body).json() == first
    edited = deepcopy(first["student_profile"])
    edited["career"]["routes"] = ["读博"]
    edited["background"]["major"] = "页面更新的专业"
    assert section_save(client, 1, edited).status_code == 200
    body.update(expected_revision=2, request_id=str(uuid4()))
    body["profile"]["student_profile"]["supplement"] = {"text": "新补充"}
    saved = client.post(BASE + "/original/confirm", headers=HEADERS, json=body)
    assert saved.status_code == 200, saved.text
    assert saved.json()["student_profile"]["career"]["routes"] == ["读博"]
    assert saved.json()["student_profile"]["background"]["major"] == "页面更新的专业"
    assert saved.json()["student_profile"]["supplement"]["text"] == "新补充"
