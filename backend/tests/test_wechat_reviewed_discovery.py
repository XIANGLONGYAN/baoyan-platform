"""An exact publisher may have current public originals but no search-index hit."""
import json
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.message_sources import wechat_search as ws
from test_wechat_optional_name import BASE, NAME, SITE, lookup, page, reviewed, source


@pytest.mark.parametrize("index", ["empty", "unrelated", "full", "challenge", "mismatched", "removed"])
def test_reviewed_publication_after_empty_name_search(source, monkeypatch, index):
    client, state, store = source
    config = {"sample001": [page()]}
    monkeypatch.setenv("BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES", json.dumps(config))
    state.pages[SITE + "one"] = [(NAME, "101")]
    state.publishers["101"] = (NAME if index != "mismatched" else "另一所院校", "sample001")
    state.publishers["102"] = (NAME if index == "full" else "其他机构", "sample002")
    if index == "challenge":
        state.blocked.add(BASE + "102")
    if index == "removed":
        state.pages.clear()
        monkeypatch.setenv("BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES", "{}")

    async def index_search(self, method, payload):
        state.searches.append(self.domains)
        rows = []
        if self.domains == (ws.WECHAT_DOMAIN,) and index in ("full", "unrelated", "challenge"):
            rows = [{"url": BASE + "102"}]
        return {"results": rows}

    monkeypatch.setattr(ws.NativeWeb, "post", index_search)
    result = lookup(client)
    assert not store.list("alice")
    if index == "challenge":
        assert result.status_code == 422 and result.json()["detail"]["code"] == "VERIFICATION_REQUIRED"
        assert not state.visits
    elif index == "full":
        hit, = result.json()
        assert hit["publisher_id"] == "sample002" and not state.visits
    elif index == "removed":
        assert result.status_code == 200 and not result.json() and not state.visits
    elif index == "mismatched":
        assert result.status_code == 422 and result.json()["detail"]["code"] == "FOLLOW_TARGET_INVALID"
        assert not store.lookup_receipt("alice", BASE + "101", "sample001")
    else:
        assert result.status_code == 200
        match, = result.json()
        assert match["publisher_id"] == "sample001"
        assert match["discovery_url"] == SITE + "one"
        assert state.searches == [(ws.WECHAT_DOMAIN,)]
        assert state.visits == [SITE + "one"] and state.originals.count(BASE + "101") == 1
        assert store.lookup_receipt("alice", BASE + "101", "sample001")
        assert not store.lookup_receipt("alice", BASE + "102", "sample002")


@pytest.mark.parametrize("change", ["known", "empty", "renamed", "other", "login", "wrong_host"])
def test_only_complete_checked_history_can_report_partial_availability(reviewed, change, monkeypatch):
    client, state, store, configure = reviewed
    state.failure = "MODEL_INSUFFICIENT_BALANCE"
    match, = lookup(client).json()
    submit = dict(url=match["url"], expected_publisher_id=match["publisher_id"], recurring_on_create=True)
    assert client.post("/wechat-article-follows", json=submit).status_code == 200
    if change == "empty":
        state.pages[SITE + "one"] = []
    if change == "renamed":
        state.config["sample001"][0]["publisher_name"] = "别的学院"
        configure()
    if change == "other":
        state.pages[SITE + "one"].append(("其他账号", "103"))
    if change == "login":
        state.failure = "LOGIN_REQUIRED"
    if change == "wrong_host":
        monkeypatch.setattr(ws, "download", lambda *a, **k: ("https://other.example.edu.cn/one", "text/html",
                                                            f'<p><a href="{BASE}101">公开原文</a></p>'))
    now = int(time.time()) + 90

    def tick():
        return follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                     clock=lambda: now, wechat_only=True)

    assert tick()
    record, = store.list("alice")
    assert not client.get("/wechat-inbox").json()
    if change == "login":
        assert record["error"] == "LOGIN_REQUIRED" and not record["enabled"]
        return
    if change != "known":
        assert record["error"] == "FOLLOW_TEMPORARILY_UNAVAILABLE"
        return
    assert record["enabled"] and record["error"] == "FOLLOW_REVIEWED_HISTORY_ONLY"
    assert record["due"] > now and not tick()
    now = record["due"]
    state.pages[SITE + "one"] = [(NAME, "104")]
    state.publishers["104"] = (NAME, "sample001")
    state.stamp = now - 1
    assert tick()
    record, = store.list("alice")
    assert not record["error"] and record["enabled"]
    assert [row["url"] for row in client.get("/wechat-inbox").json()] == [BASE + "104"]
