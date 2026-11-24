"""Profile-page contracts: questionnaire visit flag, section saves and schema v2 → v3."""
import hashlib
import sqlite3

from test_web import HEADERS, signup, web
from test_profile_intake import sample, submission
from test_profile_intake_original import confirmation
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
    assert page.json()["questionnaire_state"] is None and page.json()["original_profile"] is None
    state = client.get(BASE + "/original/state", headers=HEADERS).json()
    assert state["profile_revision"] == 2 and state["latest"]["profile_revision"] == 2
    assert state["state"]["data"] == questionnaire["questionnaire_state"]["data"]


def test_stored_fingerprint_ignores_default_flag(tmp_path):
    store = ProfileStore(tmp_path / "profile-intake.sqlite3")
    store.init()
    payload = ProfileWrite.model_validate(submission())
    store.confirm("synthetic-owner", payload)
    legacy = payload.model_dump(mode="json", exclude={"allow_incomplete"})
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
        assert c.execute("PRAGMA user_version").fetchone()[0] == 3
    status = reopened.status("synthetic-owner")
    assert status.latest.profile_revision == 1 and status.questionnaire_started is True
    assert reopened.status("someone-else").questionnaire_started is False
    reopened.record_visit("someone-else")
    reopened.record_visit("someone-else")
    assert reopened.status("someone-else").questionnaire_started is True
