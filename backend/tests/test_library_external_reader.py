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


def test_public_zhihu_link_reads_exact_document_and_preserves_restricted_link(web, monkeypatch):
    from baoyan.modules.xiaohongshu.library import public_article_body
    from baoyan.web_sources import WebError

    client = web[0]
    article = "https://zhuanlan.zhihu.com/p/27"
    answer = "https://www.zhihu.com/question/15/answer/27"
    restricted = "https://zhuanlan.zhihu.com/p/28"
    calls = []

    def download(kind, url):
        assert kind == "zhihu"
        calls.append(url)
        if url == restricted:
            raise WebError("OFFICIAL_ACCESS_RESTRICTED")
        if url == article:
            return url, "text/html", '<article><h1>公开专栏</h1><div class="Post-RichText">专栏正文</div></article>'
        return url, "text/html", (
            '<h1>公开回答</h1><div class="AnswerItem" data-answer-id="26">'
            '<div class="RichContent-inner">另一条回答</div></div>'
            '<div class="AnswerItem" data-answer-id="27"><div class="RichContent-inner">目标准确正文</div></div>'
        )

    monkeypatch.setattr(public_article_body, "download_public_article", download)
    for url, text in [(article, "专栏正文"), (answer, "目标准确正文"), (restricted, "")]:
        saved = client.post(BASE + "/links", json={"url": url}, headers=HEADERS)
        assert saved.status_code == 200
        item = saved.json()
        assert item["snapshot"]["url"] == url and item["snapshot"]["text"] == text
        assert client.get(BASE + "/items/" + item["id"], headers=HEADERS).json() == item
        if text:
            assert client.post(BASE + "/links", json={"url": url}, headers=HEADERS).json() == item
    assert calls == [article, answer, restricted]


def test_xhs_saved_detail_is_owner_scoped_and_skips_network(web, monkeypatch):
    from baoyan.modules.information_search import xhs_queue
    client = web[0]
    note = "ab" * 12
    seed(web, note_id=note, text="private sample")
    queued = web[2]
    monkeypatch.setattr(xhs_queue, "WAIT_SECONDS", .02)
    url = "https://www.xiaohongshu.com/explore/" + note
    def save():
        return client.post(BASE + "/links", headers=HEADERS, json={"url": url}).json()
    assert save()["snapshot"]["text"] == "private sample"
    assert not queued
    client.post("/web-api/auth/logout", headers=HEADERS)
    signup(client, web[-2], "second-owner@example.com")
    assert not save()["snapshot"]["text"]
    assert len(queued) == 1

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
