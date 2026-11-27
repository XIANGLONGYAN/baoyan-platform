from fastapi import FastAPI, Header
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api, topic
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

    official_urls = [OFFICIAL]

    async def official(owner, query):
        calls.append(("official", owner, query))
        return [{"title": "示例大学夏令营通知", "url": url,
                 "excerpt": "示例大学已公布夏令营申请条件。", "read_status": "readable"} for url in official_urls]

    async def wechat(query):
        calls.append(("wechat", query))
        return []

    monkeypatch.setattr(api, "official_sources", official)
    monkeypatch.setattr(api, "wechat_sources", wechat)
    monkeypatch.setattr(api.ZhihuSearch, "from_environment", lambda *, quota_lock: None)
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

        # Both a plain saved URL and a tracked saved URL must exclude their aliases.
        library.capture("first", link_data(LinkInput(url=OFFICIAL, title="官方通知")))
        library.capture("first", link_data(LinkInput(url=OFFICIAL + "?id=42&utm_medium=email", title="第二篇通知")))
        official_urls[:] = [OFFICIAL + "?utm_source=search#notice", OFFICIAL + "?id=42",
                            OFFICIAL + "?utm_campaign=summer&id=43"]
        query = {"query": "示例大学夏令营通知和往届面试经验", "sources": ["official"]}
        for user, exclude, expected in [("first", True, official_urls[2:]),
                                        ("second", True, official_urls), ("first", False, official_urls)]:
            result = send("POST", "/topic-source", user, json={**query, "exclude_saved": exclude})
            assert result.is_success, result.text
            assert [s["url"] for s in result.json()["blocks"][0]["sources"]] == expected
        mixed = find(query=query["query"])
        assert {item["url"] for item in mixed} == {official_urls[2], INTERVIEW}

    assert not (tmp_path / "information-follows.sqlite3").exists()

def test_recommendation_school_scope_and_zhihu_identities(tmp_path, monkeypatch):
    library = LibraryStore(tmp_path / "library.db")
    library.init()
    folder = "f6619cdc-7914-4dfe-a4dc-cf3425688124"
    with library.db() as db:
        db.execute("INSERT INTO library_folders VALUES (?,?,?)", (folder, "owner", "厦门大学夏令营"))

    schools = ["北京大学", "武汉大学", "南京大学", "厦门大学"]
    async def notes(owner, query):
        return [dict(title=s + "面试经验", excerpt=s + "夏令营面试复盘", read_status="readable",
                     url=f"https://www.xiaohongshu.com/explore/{i:024x}") for i,s in enumerate(schools)]

    urls = ["https://www.zhihu.com/question/1/answer/2",
            "https://www.zhihu.com/question/1", "https://zhuanlan.zhihu.com/p/2",
            "https://www.zhihu.com/question/1/answer/3"]
    snippets = [("往届面试经验", "面试复盘")] * len(urls)
    async def zhihu(searcher, query):
        return [dict(title=title, url=url, excerpt=excerpt, read_status="excerpt_only")
                for url, (title, excerpt) in zip(urls, snippets, strict=True)]

    async def wechat(query):
        return []

    monkeypatch.setattr(api, "wechat_sources", wechat)
    monkeypatch.setattr(api, "zhihu_sources", zhihu)
    app = FastAPI()
    app.include_router(api.create_router(tmp_path / "messages.db", None, lambda user=Header(default="owner"): user,
                                        source_stores=(None, None, library), xhs_search=notes))
    with TestClient(app) as client:
        assert client.patch(BASE + "/experience-preferences", json={"schools":schools[:3]}).is_success
        def items(**payload):
            response = client.post(BASE + "/experience-recommendations", json=payload)
            assert response.is_success, response.text
            return response.json()["items"]
        def titles(rows):
            return {r["title"] for r in rows if r["platform"] == "xiaohongshu"}
        assert titles(items(folder_id=folder)) == {"厦门大学面试经验"}
        assert titles(items()) == {s + "面试经验" for s in schools[:3]}
        snippets[:] = [("武汉大学夏令营面试经验", "申请复盘"),
                       ("往届面试经验", "厦门大学夏令营面试复盘"),
                       ("武汉大学与厦门大学面经对比", "往届面试复盘"),
                       ("往届申请经验", "面试复盘")]
        def excerpt_urls(rows):
            return {r["url"] for r in rows if r["platform"] == "zhihu"}
        assert excerpt_urls(items(folder_id=folder)) == set(urls[1:])
        assert excerpt_urls(items()) == {urls[0], urls[2], urls[3]}
        general = client.post(BASE + "/topic-source", json={"query":"厦门大学面试经验","sources":["zhihu"]})
        assert general.is_success and {r["url"] for r in general.json()["blocks"][0]["sources"]} == set(urls)
        snippets[:] = [("【武汉大学】夏令营面试经验", "申请复盘"),
                       ("【厦门大学】夏令营面试经验", "申请复盘"),
                       ("【面试经验】夏令营复盘", "申请复盘"),
                       ("【面试经验】【武汉大学】夏令营复盘", "申请复盘")]
        assert excerpt_urls(items(folder_id=folder)) == {urls[1], urls[2]}
        snippets[:] = [("往届面试经验", "面试复盘")] * len(urls)
        for index, url in enumerate(urls[:3]):
            alias = url.replace("www.zhihu.com", "zhihu.com") + "/?utm_source=old#note"
            library.capture("owner", link_data(LinkInput(url=alias, title="旧收藏")), folder=folder)
            assert [r["url"] for r in items() if r["platform"] == "zhihu"] == urls[index + 1:]

        query = {"query": "面试经验", "sources": ["zhihu"]}
        for fresh, owner, expected in [(False, "owner", urls), (True, "owner", urls[3:]), (True, "other", urls)]:
            payload = {**query, "exclude_saved": fresh}
            plan = client.post(BASE + "/topic-plan", json=payload, headers={"user":owner}).json()
            assert plan["online"] == ["zhihu"]
            result = client.post(BASE + "/topic-source", json=payload, headers={"user":owner}).json()
            assert [r["url"] for r in result["blocks"][0]["sources"]] == expected

        cached = "https://mp.weixin.qq.com/s/example"
        library.capture("owner", link_data(LinkInput(url=cached, title="面试经验", text="面试经验")))
        readable = api.Source(platform="wechat", title="面试经验", excerpt="面试经验",
                              url=cached, read_status="readable")
        topic.record(tmp_path / "topic-evidence.sqlite3", "owner", "面试经验", "wechat",
                     api.SearchResponse(blocks=[api.SearchBlock(status="evidence", sources=[readable],
                                                               points=[], blocked_sources=[])]), 0.1)
        query = {"query": "面试经验", "sources": ["wechat"]}
        for fresh in [False, True, False]:
            plan = client.post(BASE + "/topic-plan", json={**query, "exclude_saved":fresh}).json()
            assert [hit["source"]["url"] for hit in plan["cached"]] == ([] if fresh else [cached])
            assert plan["online"] == (["wechat"] if fresh else [])
