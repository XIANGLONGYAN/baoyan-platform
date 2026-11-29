"""Profile migration checks use real cookie sessions and SQLite; no external services."""
from concurrent.futures import ThreadPoolExecutor
import copy
from uuid import uuid4

import pytest

from test_web import HEADERS, signup, web  # Reuse the workspace's real account fixture.
from baoyan.modules.profile_intake.schemas import ProfileWrite
from baoyan.modules.profile_intake.store import ProfileStore, RevisionConflict

BASE = "/web-api/profile-intake"


def sample():
    return {
        "application": {"progress": ["提前了解与准备"]},
        "path": {"accepted_paths": ["学术硕士"]},
        "goal": {"goals": ["发现适合的导师"]},
        "background": {"school": "合成测试大学", "major": "计算机", "entry_year": 2027, "qualification": "尚未确认，较有把握"},
        "english": {"languages": ["暂无可补充信息"]},
        "experience": {"status": "有相关经历或成果", "manual_story": "本人负责合成数据整理与基线实验，比较不同设置的结果。"},
        "interests": {"clarity": "有大致兴趣", "custom_topic": "开放环境中的机器学习"},
        "methods": {"accepted_methods": ["编程与算法"]},
        "transition": {"cross_scope": "接受相近或交叉领域"},
        "career": {"routes": ["尚不确定"]},
        "priorities": {"selected": ["研究契合"]},
        "location": {"mode": "地区不限"},
        "strategy": {"strategy": "尚不确定"},
        "constraints": {"mode": "暂无限制"},
    }


def submission(revision=0, profile=None, **overrides):
    return {"student_profile": profile if profile is not None else sample(), "expected_revision": revision,
            "request_id": str(uuid4()), "confirmed": True, "data_processing_consent": True, **overrides}


def test_empty_state_draft_is_not_confirmed_and_survives_reopen(web):
    client, _, _, _, _, user = web
    assert client.get(BASE, headers=HEADERS).json() == {"latest": None, "draft": None, "revisions": [], "questionnaire_started": False}
    body = {"student_profile": {"background": {"school": "尚未填完的合成资料"}}, "expected_revision": 0}
    response = client.post(BASE + "/draft", json=body, headers=HEADERS)
    assert response.status_code == 200
    assert response.json()["revision"] == 1
    profiles = client.app.state.profiles
    reopened = ProfileStore(profiles.path)
    reopened.init()
    state = reopened.status(user["id"])
    assert state.latest is None and state.draft.revision == 1 and state.revisions == []
    assert client.post(BASE + "/draft", json=body, headers=HEADERS).status_code == 409


def test_confirm_deduplicates_retries_and_versions_remain_immutable(web):
    client, *_ = web
    body = submission()
    first = client.post(BASE + "/confirm", json=body, headers=HEADERS)
    assert first.status_code == 200, first.text
    record = first.json()
    assert record["profile_revision"] == 1 and record["model_requests"] == record["search_requests"] == 0
    assert len(record["profile_hash"]) == 64
    assert all(not e["independently_verified"] for e in record["evidence"])
    assert client.post(BASE + "/confirm", json=body, headers=HEADERS).json() == record
    changed = copy.deepcopy(body)
    changed["student_profile"]["interests"]["custom_topic"] = "黑盒优化"
    assert client.post(BASE + "/confirm", json=changed, headers=HEADERS).status_code == 409
    changed["expected_revision"], changed["request_id"] = 1, str(uuid4())
    new = client.post(BASE + "/confirm", json=changed, headers=HEADERS).json()
    assert new["profile_revision"] == 2 and new["submission_id"] == record["submission_id"]
    assert new["profile_hash"] != record["profile_hash"]
    assert client.get(BASE + "/revisions/1", headers=HEADERS).json() == record
    assert [r["profile_revision"] for r in client.get(BASE, headers=HEADERS).json()["revisions"]] == [2, 1]


def test_profiles_drafts_and_history_are_isolated_by_session(web):
    client, _, _, _, account_dir, first_user = web
    first = client.post(BASE + "/confirm", json=submission(), headers=HEADERS).json()
    client.post(BASE + "/draft", json={"student_profile": sample(), "expected_revision": 0}, headers=HEADERS)
    client.post("/web-api/auth/logout", headers=HEADERS)
    other = signup(client, account_dir, "profile-other@example.com")
    assert other["id"] != first_user["id"]
    state = client.get(BASE, headers=HEADERS).json()
    assert state == {"latest": None, "draft": None, "revisions": [], "questionnaire_started": False}
    assert client.get(BASE + "/revisions/1", headers={**HEADERS, "X-User-Id": first_user["id"]}).status_code == 404
    forbidden = submission(owner_id=first_user["id"])
    assert client.post(BASE + "/confirm", json=forbidden, headers=HEADERS).status_code == 422
    second = client.post(BASE + "/confirm", json=submission(), headers=HEADERS).json()
    assert second["submission_id"] != first["submission_id"]


@pytest.mark.parametrize("changed", [{"confirmed": False}, {"data_processing_consent": False}, {"confirmed": None}])
def test_confirmation_and_processing_consent_required(web, changed):
    client, *_ = web
    assert client.post(BASE + "/confirm", json=submission(**changed), headers=HEADERS).status_code == 422
    assert client.get(BASE, headers=HEADERS).json()["latest"] is None


def test_incomplete_profile_cannot_bypass_server_validation(web):
    client, *_ = web
    validation = client.post(BASE + "/validate", json={}, headers=HEADERS).json()
    assert not validation["complete"] and any(i["field"] == "background" for i in validation["issues"])
    response = client.post(BASE + "/confirm", json=submission(profile={}), headers=HEADERS)
    assert response.status_code == 422 and response.json()["detail"]["code"] == "PROFILE_INCOMPLETE"
    assert client.get(BASE, headers=HEADERS).json()["latest"] is None


@pytest.mark.parametrize("background", [{"rank": 5}, {"rank": 5, "cohort": 4}, {"grade_value": 4.1, "grade_scale": "4分制"}, {"entry_year": True}, {"rank": -1}])
def test_scores_and_years_are_checked_and_error_does_not_echo_input(web, background):
    client, *_ = web
    profile = sample()
    profile["background"].update(background)
    response = client.post(BASE + "/confirm", json=submission(profile=profile), headers=HEADERS)
    assert response.status_code == 422
    assert "合成测试大学" not in response.text


def test_unknown_target_is_preserved_and_structured_confirmed_fields_survive(web):
    client, *_ = web
    p = sample()
    p["interests"] = {"clarity": "还没有想法"}
    p["experience"] = {"status": "稍后补充"}
    p["english"]["exams"] = {"六级": {"status": "成绩待出"}}
    result = client.post(BASE + "/confirm", json=submission(profile=p), headers=HEADERS)
    assert result.status_code == 200, result.text
    record = result.json()
    assert record["student_profile"]["interests"]["custom_topic"] == ""
    assert record["student_profile"]["english"]["exams"] == p["english"]["exams"]
    assert any("待探索" in gap for gap in record["gaps"])


def test_session_and_browser_boundary_apply_to_new_routes(web):
    client, *_ = web
    assert client.get("/application-profile").status_code == 200
    assert client.get(BASE, headers={}).status_code == 403
    client.cookies.clear()
    assert client.get(BASE, headers=HEADERS).status_code == 401
    assert client.post(BASE + "/confirm", json=submission(), headers=HEADERS).status_code == 401
    schema = client.get("/openapi.json").json()
    assert schema["paths"][BASE + "/confirm"]["post"]["security"]


def test_two_concurrent_edits_cannot_overwrite_each_other(tmp_path):
    store = ProfileStore(tmp_path / "profile-intake.sqlite3")
    store.init()
    payloads = [ProfileWrite.model_validate(submission()) for _ in range(2)]

    def write(payload):
        try:
            return store.confirm("synthetic-owner", payload).profile_revision
        except RevisionConflict:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(write, payloads))
    assert results.count(1) == results.count("conflict") == 1
    assert len(store.status("synthetic-owner").revisions) == 1
