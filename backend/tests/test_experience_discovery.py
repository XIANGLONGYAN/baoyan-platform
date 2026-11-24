from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api
from baoyan.modules.xiaohongshu.library.organization import LinkInput, link_data
from baoyan.modules.xiaohongshu.library.store import LibraryStore

BASE = "/web-api/information-search"
OFFICIAL = "https://admissions.example.edu.cn/info/1"
INTERVIEW = "https://www.xiaohongshu.com/explore/0123456789abcdef01234567"
BACKGROUND = "https://www.xiaohongshu.com/explore/1234567890abcdef12345678"


def test_discovery_preferences_feedback_mixed_and_folder_scope(tmp_path, monkeypatch):
    library = LibraryStore(tmp_path / "library.db")
    library.init()
    calls = []

    async def notes(owner, query):
        calls.append(("xiaohongshu", owner, query))
        return [
            {"title": "示例大学面试经验", "url": INTERVIEW, "excerpt": "示例大学夏令营面试复盘。", "read_status": "readable"},
            {"title": "示例大学申请背景", "url": BACKGROUND, "excerpt": "示例大学夏令营绩点排名。", "read_status": "readable"},
        ]

    async def official(owner, query):
        calls.append(("official", owner, query))
        return [{"title": "示例大学夏令营通知", "url": OFFICIAL,
                 "excerpt": "示例大学已公布夏令营申请条件。", "read_status": "readable"}]

    async def wechat(query):
        calls.append(("wechat", query))
        return []

    monkeypatch.setattr(api, "official_sources", official)
    monkeypatch.setattr(api, "wechat_sources", wechat)
    monkeypatch.setattr(api.ZhihuSearch, "from_environment", lambda: None)
    app = FastAPI()
    app.include_router(api.create_router(
        tmp_path / "messages.db", None, lambda user=Header(...): user,
        source_stores=(None, None, library), xhs_search=notes,
    ))
    folder = "f6619cdc-7914-4dfe-a4dc-cf3425688124"
    with library.db() as conn:
        conn.execute("INSERT INTO library_folders VALUES (?,?,?)", (folder, "first", "示例大学夏令营"))

    with TestClient(app) as client:
        def send(method, endpoint, user="first", **kwargs):
            return client.request(method, BASE + endpoint, headers={"user": user}, **kwargs)

        def find(user="first", **fields):
            response = send("POST", "/experience-recommendations", user, json=fields)
            assert response.status_code == 200, response.text
            return response.json()["items"]

        assert send("GET", "/experience-preferences").json()["schools"] == []
        assert send("POST", "/experience-recommendations").json()["needs_preferences"]
        assert not calls
        assert send("PATCH", "/experience-preferences", json={"schools": ["示例大学"], "interests": ["面试经验"]}).status_code == 200
        updated = send("PATCH", "/experience-preferences", json={"majors": ["化学"]}).json()
        assert updated["schools"] == ["示例大学"] and updated["interests"] == ["面试经验"]
        assert send("GET", "/experience-preferences", "other").json()["schools"] == []
        first = find()
        assert first[0]["url"] == INTERVIEW
        assert any("示例大学" in entry[-1] and "化学" in entry[-1] for entry in calls)

        feedback = "/experience-feedback/" + first[0]["id"]
        assert send("PUT", feedback, "other", json={"preference": "less"}).status_code == 404
        for _ in range(2):
            assert send("PUT", feedback, json={"preference": "less"}).status_code == 200
        assert [item["url"] for item in find()] == [BACKGROUND]
        assert send("PUT", feedback, json={"preference": "neutral"}).status_code == 200
        background_id = next(item["id"] for item in find(query="示例大学申请背景") if item["url"] == BACKGROUND)
        assert send("PUT", "/experience-feedback/" + background_id, json={"preference": "more"}).status_code == 200
        assert find()[0]["id"] == background_id
        assert any(entry[0] == "xiaohongshu" and "申请背景" in entry[-1] for entry in calls)

        library.capture("first", link_data(LinkInput(url=BACKGROUND.replace("www.xiaohongshu.com/explore/", "www.xiaohongshu.com/discovery/item/") + "?utm_source=stored", title="申请背景")), folder=folder)
        assert [item["url"] for item in find(folder_id=folder)] == [INTERVIEW]
        assert send("POST", "/experience-recommendations", "other", json={"folder_id": folder}).status_code == 404
        assert find("other", query="示例大学夏令营面经")
        mixed = find(query="示例大学夏令营通知和往届面试经验")
        assert {item["category"] for item in mixed} == {"official_notice", "experience"}
        assert {item["url"] for item in mixed} == {OFFICIAL, INTERVIEW}

    assert not (tmp_path / "information-follows.sqlite3").exists()
