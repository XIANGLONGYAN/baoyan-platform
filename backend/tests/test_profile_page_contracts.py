"""Profile-page contracts: questionnaire visit flag, section saves and schema v2 → v3."""
import hashlib
import json
import sqlite3

from mentor_contract import disciplines, mentor_intake
from test_web import HEADERS, signup, web
from test_profile_intake import sample, submission
from test_profile_intake_original import confirmation
from baoyan.modules.mentor_matching.api import Gateway
from baoyan.modules.profile_intake.schemas import ProfileWrite
from baoyan.modules.profile_intake.store import ProfileStore, canonical

BASE = "/web-api/profile-intake"


def started(client):
    return client.get(BASE, headers=HEADERS).json()["questionnaire_started"]


def test_visit_is_idempotent_and_owner_scoped(web):
    client, _, _, _, account_dir, _ = web
    assert started(client) is False
    for _ in range(2):
        response = client.post(BASE + "/original/visit", headers=HEADERS)
        assert response.status_code == 204 and response.content == b""
    assert started(client) is True
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, account_dir, "visit-other@example.com")
    assert started(client) is False
    client.cookies.clear()
    assert client.post(BASE + "/original/visit", headers=HEADERS).status_code == 401


def test_questionnaire_draft_or_confirmed_profile_counts_as_started(web):
    client, _, _, _, account_dir, _ = web
    draft = {"state": {"v": 6, "data": {"background": {"school": "合成未完成资料"}}}, "expected_revision": 0}
    assert client.post(BASE + "/original/draft", headers=HEADERS, json=draft).status_code == 200
    assert started(client) is True
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, account_dir, "started-confirmed@example.com")
    assert client.post(BASE + "/confirm", json=submission(), headers=HEADERS).status_code == 200
    assert started(client) is True


def test_partial_save_is_opt_in_and_records_gaps(web):
    client, *_ = web
    partial = {"background": {"school": "合成测试大学", "major": "新闻传播学"}}
    strict = client.post(BASE + "/confirm", json=submission(profile=partial), headers=HEADERS)
    assert strict.status_code == 422 and strict.json()["detail"]["code"] == "PROFILE_INCOMPLETE"
    response = client.post(BASE + "/confirm", json=submission(profile=partial, allow_incomplete=True), headers=HEADERS)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["profile_revision"] == 1 and record["student_profile"]["background"]["school"] == "合成测试大学"
    assert "本科背景未填写" in record["gaps"] and "申请进度未填写" in record["gaps"]
    assert len(record["gaps"]) == len(set(record["gaps"]))
    # Format rules still apply to a partial save.
    invalid = {"background": {"rank": 5, "cohort": 4}}
    response = client.post(BASE + "/confirm", json=submission(1, profile=invalid, allow_incomplete=True), headers=HEADERS)
    assert response.status_code == 422
    assert client.post(BASE + "/confirm", json=submission(profile=partial, allow_incomplete="yes"), headers=HEADERS).status_code == 422
    # A complete profile saved with the flag carries no missing-section gaps.
    full = client.post(BASE + "/confirm", json=submission(1, allow_incomplete=True), headers=HEADERS).json()
    assert not any(gap.endswith("未填写") for gap in full["gaps"])


def test_profile_page_save_keeps_questionnaire_answers(web):
    client, *_ = web
    questionnaire = client.post(BASE + "/original/confirm", headers=HEADERS, json=confirmation()).json()
    edited = questionnaire["student_profile"]
    edited["background"]["major"] = "页面修改后的专业"
    page = client.post(BASE + "/confirm", json=submission(1, profile=edited, allow_incomplete=True), headers=HEADERS)
    assert page.status_code == 200, page.text
    assert page.json()["questionnaire_state"] is None and page.json()["original_profile"] == questionnaire["original_profile"]
    state = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert state["profile_revision"] == 2 and state["latest"]["profile_revision"] == 2
    assert state["state"]["data"] == questionnaire["questionnaire_state"]["data"]


def test_section_save_accepts_a_profile_the_questionnaire_saved_over_64_kib(web):
    client, *_ = web
    request = confirmation()
    student = request["profile"]["student_profile"]
    long_text = "【示例】" + "长" * 5990  # within each field's 6000-character limit
    student["experience"]["manual_story"] = long_text
    student["interests"]["custom_topic"] = long_text
    student["application"]["notes"] = long_text
    student["english"]["notes"] = long_text
    assert len(json.dumps(request, ensure_ascii=False).encode()) > 65_536
    saved = client.post(BASE + "/original/confirm", headers=HEADERS, json=request)
    assert saved.status_code == 200, saved.text
    edited = saved.json()["student_profile"]
    edited["background"]["major"] = "【示例】改一个短字段"
    body = submission(1, profile=edited, allow_incomplete=True)
    assert len(json.dumps(body, ensure_ascii=False).encode()) > 65_536
    response = client.post(BASE + "/confirm", json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    record = response.json()
    assert record["profile_revision"] == 2 and record["student_profile"]["background"]["major"] == "【示例】改一个短字段"
    assert record["student_profile"]["experience"]["manual_story"] == long_text
    # The raised limit is the questionnaire's, not unbounded.
    huge = submission(2, profile={**edited, "supplement": {"notes": "x", "blob": "长" * 300_000}}, allow_incomplete=True)
    assert client.post(BASE + "/confirm", json=huge, headers=HEADERS).status_code == 413


def for_mentor(client, revision):
    """What mentor matching hands its Node intake for this account's revision."""
    owner = client.get("/web-api/auth/me", headers=HEADERS).json()["id"]
    return Gateway(client.app.state.profiles, lambda: "").profile(owner, revision)


def save(client, profile, strict=False):
    latest = client.get(BASE, headers=HEADERS).json()["latest"]
    return client.post(BASE + "/confirm", headers=HEADERS, json=submission(
        latest["profile_revision"] if latest else 0, profile=profile, **({} if strict else {"allow_incomplete": True})))


def test_cross_discipline_target_meets_the_mentor_contract(web):
    client, *_ = web
    first, second = disciplines()[0], disciplines()[51]
    assert first["group"] != second["group"]
    record = save(client, sample()).json()
    assert mentor_intake(for_mentor(client, 1))["accepted"]
    # What 个人资料 writes for a new target: the questionnaire's own structure with a catalog id.
    profile = sample()
    profile["transition"] = {"cross_scope": "想跨到其他学科", "target_discipline": {**first, "selection_source": "user_selected"}}
    record = save(client, profile, strict=True).json()
    assert record["profile_revision"] == 2 and not any(g.endswith("未填写") for g in record["gaps"])
    assert mentor_intake(for_mentor(client, 2)) == {"accepted": True, "status": "complete"}
    # An edited target replaces the whole object: no id or name of the earlier discipline remains.
    profile["transition"]["target_discipline"] = {**second, "selection_source": "user_selected"}
    record = save(client, profile, strict=True).json()
    assert record["student_profile"]["transition"]["target_discipline"] == {**second, "selection_source": "user_selected"}
    assert mentor_intake(for_mentor(client, 3))["accepted"]
    # A typed name alone (what the page used to write) is refused on both sides alike.
    profile["transition"] = {"cross_scope": "想跨到其他学科", "target_name": second["name"]}
    strict = save(client, profile, strict=True)
    assert strict.status_code == 422 and [i["field"] for i in strict.json()["detail"]["issues"]] == ["transition"]
    record = save(client, profile).json()
    assert "跨方向意向未填写" in record["gaps"]
    refused = mentor_intake(for_mentor(client, record["profile_revision"]))
    assert not refused["accepted"] and refused["status"] == 400 and "请确认想转向的学科" in refused["message"]


def test_written_hard_condition_meets_the_mentor_contract(web):
    client, *_ = web
    profile = sample()
    assert profile["constraints"] == {"mode": "暂无限制"}
    save(client, profile, strict=True)
    # What 个人资料 writes when switching from no condition to a written one.
    profile["constraints"] = {"mode": "有必须满足的条件", "hard_constraints": {"其他条件稍后补充": {"description": "【示例】必须有明确资助"}}}
    record = save(client, profile, strict=True).json()
    assert record["profile_revision"] == 2 and not any(g.endswith("未填写") for g in record["gaps"])
    assert mentor_intake(for_mentor(client, 2)) == {"accepted": True, "status": "complete"}
    # A top-level description without an entry, or an entry that says nothing, is refused on both sides alike.
    for constraints in ({"mode": "有必须满足的条件", "description": "【示例】必须有明确资助"},
                        {"mode": "有必须满足的条件", "hard_constraints": {"资助": {"description": " "}}},
                        {"mode": "暂无硬性条件", "hard_constraints": {"资助": True}}):
        profile["constraints"] = constraints
        strict = save(client, profile, strict=True)
        assert strict.status_code == 422 and {i["field"] for i in strict.json()["detail"]["issues"]} == {"constraints"}, constraints
        record = save(client, profile).json()
        assert "本人限制条件未填写" in record["gaps"]
        refused = mentor_intake(for_mentor(client, record["profile_revision"]))
        assert not refused["accepted"] and refused["status"] == 400, (constraints, refused)


def test_stored_fingerprint_ignores_default_flag(tmp_path):
    store = ProfileStore(tmp_path / "profile-intake.sqlite3")
    store.init()
    payload = ProfileWrite.model_validate(submission())
    store.confirm("synthetic-owner", payload)
    legacy = payload.model_dump(mode="json", exclude={"allow_incomplete", "contact", "basic", "resume_records", "review_changes"})
    with sqlite3.connect(store.path) as c:
        stored = c.execute("SELECT request_hash FROM profiles").fetchone()[0]
    assert stored == hashlib.sha256(canonical(legacy).encode()).hexdigest()


def test_schema_two_database_migrates_without_losing_profiles(tmp_path):
    path = tmp_path / "profile-intake.sqlite3"
    store = ProfileStore(path)
    store.init()
    store.confirm("synthetic-owner", ProfileWrite.model_validate(submission()))
    with sqlite3.connect(path) as c:
        c.execute("DROP TABLE questionnaire_visits")
        c.execute("PRAGMA user_version=2")
    reopened = ProfileStore(path)
    reopened.init()
    reopened.init()
    with sqlite3.connect(path) as c:
        assert c.execute("PRAGMA user_version").fetchone()[0] == 4
    status = reopened.status("synthetic-owner")
    assert status.latest.profile_revision == 1 and status.questionnaire_started is True
    assert reopened.status("someone-else").questionnaire_started is False
    reopened.record_visit("someone-else")
    reopened.record_visit("someone-else")
    assert reopened.status("someone-else").questionnaire_started is True


def test_mentor_matching_sees_whether_sections_are_missing(web, monkeypatch):
    from baoyan.modules.mentor_matching.api import Gateway
    client, *_ = web
    sent = []
    def call(self, action, body):
        sent.append(body["profile"]["completion"])
        return {"id": "00000000-0000-4000-8000-000000000001", "token": "t", "duplicate": False}
    monkeypatch.setattr(Gateway, "call", call)
    partial = {"background": {"school": "合成测试大学", "major": "新闻传播学"}}
    assert client.post(BASE + "/confirm", json=submission(profile=partial, allow_incomplete=True), headers=HEADERS).status_code == 200
    assert client.post("/web-api/mentor-matching/start", headers=HEADERS, json={"profile_revision": 1}).status_code == 200
    assert sent[-1] == {"is_complete": False, "portrait_confirmed": True}
    # A complete profile stays complete even with answer-level gaps such as no rank yet.
    full = client.post(BASE + "/confirm", json=submission(1), headers=HEADERS)
    assert full.status_code == 200, full.text
    assert client.post("/web-api/mentor-matching/start", headers=HEADERS, json={"profile_revision": 2}).status_code == 200
    assert sent[-1] == {"is_complete": True, "portrait_confirmed": True}


def test_mentor_payload_carries_the_confirmed_profile_and_no_contact(web):
    from test_profile_intake_original import confirmation, section_save, with_contact
    client, *_ = web
    request = with_contact(confirmation(), name="林同学", phone="13800000000", email="lin@example.com")
    first = client.post(BASE + "/original/confirm", headers=HEADERS, json=request).json()
    student = first["student_profile"]
    student["background"]["major"] = "软件工程"
    assert section_save(client, 1, student, {"name": "林同学", "phone": "13900000000", "email": "lin@example.com"}).status_code == 200
    payload = for_mentor(client, 2)
    assert payload["profile"]["student_profile"]["background"]["major"] == "软件工程"
    assert mentor_intake(payload)["accepted"]
    # A merged questionnaire save sends the merged profile.
    second = with_contact(confirmation(2), name="林同学", phone="1", email="a@b.co")
    second["profile"]["student_profile"]["career"]["routes"] = ["读博"]
    merged = client.post(BASE + "/original/confirm", headers=HEADERS, json=second).json()
    payload = for_mentor(client, merged["profile_revision"])
    assert payload["profile"]["student_profile"]["background"]["major"] == "软件工程"
    assert payload["profile"]["student_profile"]["career"]["routes"] == ["读博"]
    assert mentor_intake(payload)["accepted"]
    text = json.dumps(payload, ensure_ascii=False)
    for leaked in ("13800000000", "13900000000", "lin@example.com", "a@b.co", "questionnaire_contact", '"contact"'):
        assert leaked not in text, leaked


def test_mentor_payload_for_a_profile_page_only_user_with_contact_is_valid(web):
    client, *_ = web
    assert save(client, sample()).status_code == 200
    page = submission(1, profile=sample(), allow_incomplete=True, contact={"name": "林", "phone": "138", "email": "a@b.co"})
    assert client.post(BASE + "/confirm", headers=HEADERS, json=page).status_code == 200
    payload = for_mentor(client, 2)
    assert payload["profile"]["student_profile"]["background"]["major"] == "计算机"
    assert mentor_intake(payload)["accepted"]
    assert "contact" not in payload["profile"] and "questionnaire_contact" not in payload["profile"]
    def leaves(value):
        if isinstance(value, dict):
            return [leaf for item in value.values() for leaf in leaves(item)]
        if isinstance(value, list):
            return [leaf for item in value for leaf in leaves(item)]
        return [value]
    # Compare complete values: a random submission UUID or timestamp may contain "138".
    assert "138" not in leaves(payload) and "a@b.co" not in leaves(payload)
