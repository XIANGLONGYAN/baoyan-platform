from concurrent.futures import ThreadPoolExecutor
from threading import Event

from test_information_library import BASE, HEADERS, seed, signup, web
from baoyan.modules.xiaohongshu.library import organization

ARTICLE = "https://mp.weixin.qq.com/s/synthetic_pub"


def test_late_fetch_preserves_archive(web, monkeypatch):
    client = web[0]
    def save():
        return client.post(BASE + "/links", json={"url": ARTICLE}, headers=HEADERS)
    monkeypatch.setattr(organization, "read_public_link", lambda snapshot: snapshot)
    first = save().json()
    path = BASE + "/items/" + first["id"]
    started, release = Event(), Event()
    def slow(snapshot):
        started.set()
        assert release.wait(10)
        return organization.with_public_body(snapshot, "title", "body")
    monkeypatch.setattr(organization, "read_public_link", slow)
    with ThreadPoolExecutor() as pool:
        pending = pool.submit(save)
        assert started.wait(10)
        archived = client.patch(path, headers=HEADERS, json={
            "expected_revision": 1, "tags": [], "note": "archive", "active": False,
        })
        release.set()
        assert archived.status_code == 200 and pending.result().status_code == 409
    assert client.get(path, headers=HEADERS).json() == archived.json()


def test_browser_import_requires_same_active_article_and_owner(web, monkeypatch):
    client, _, _, _, accounts, _ = web
    monkeypatch.setattr(organization, "read_public_link", lambda snapshot: snapshot)
    url = "https://www.zhihu.com/question/15/answer/27"
    entry = client.post(BASE + "/links", json={"url": url}, headers=HEADERS).json()
    path = BASE + "/items/" + entry["id"] + "/body"
    def complete(source):
        return client.patch(path, headers=HEADERS, json={
            "expected_revision": 1, "text": "browser text", "browser_source": source,
        })
    assert complete(url.replace("/27", "/28")).status_code == 409
    updated = complete(url + "?utm_source=shared").json()
    assert updated["snapshot"]["warnings"] == ["个人浏览器读取的正文"]
    assert complete(url).status_code == 409
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, accounts, "other-owner@example.com")
    assert complete(url).status_code == 404


def test_xhs_saved_detail_is_owner_scoped_and_skips_network(web, monkeypatch):
    from baoyan.modules.xiaohongshu.library import xhs_link_body
    client = web[0]
    note = "ab" * 12
    seed(web, note_id=note, text="private sample")
    visited = []
    monkeypatch.setattr(xhs_link_body, "read_public_xhs", lambda url, **kwargs: visited.append(url))
    url = "https://www.xiaohongshu.com/explore/" + note
    def save():
        return client.post(BASE + "/links", headers=HEADERS, json={"url": url}).json()
    assert save()["snapshot"]["text"] == "private sample"
    assert not visited
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, web[-2], "second-owner@example.com")
    assert not save()["snapshot"]["text"]
    assert visited == [url]

def test_overlapping_first_saves_of_unreadable_link_are_idempotent(web, monkeypatch):
    client = web[0]
    started, waiting, release = Event(), Event(), Event()
    calls = []

    class ObservedFuture(organization.Future):
        def result(self, timeout=None):
            waiting.set()
            return super().result(timeout)

    def slow(snapshot):
        calls.append(snapshot.url)
        started.set()
        assert release.wait(10)
        return snapshot

    def save():
        return client.post(BASE + "/links", json={"url": ARTICLE}, headers=HEADERS)

    monkeypatch.setattr(organization, "Future", ObservedFuture)
    monkeypatch.setattr(organization, "read_public_link", slow)
    with ThreadPoolExecutor() as pool:
        first = pool.submit(save)
        assert started.wait(10)
        second = pool.submit(save)
        try:
            assert waiting.wait(10)
        finally:
            release.set()
        one, two = first.result(), second.result()
    assert one.status_code == two.status_code == 200
    assert one.json()["id"] == two.json()["id"]
    assert calls == [ARTICLE]
