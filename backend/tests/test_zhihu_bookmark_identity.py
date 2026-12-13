from concurrent.futures import ThreadPoolExecutor
from threading import Barrier, BrokenBarrierError

from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.xiaohongshu.library import organization
from baoyan.modules.xiaohongshu.library.api import create_router
from baoyan.modules.xiaohongshu.library.store import LibraryStore

BASE = '/web-api/information-library'
URL = 'https://www.zhihu.com/question/123/answer/456'
SHARE = 'https://zhihu.com/question/123/answer/456/?utm_source=example'


def test_new_links_share_identity_without_merging_other_answers(tmp_path, monkeypatch):
    store = LibraryStore(tmp_path / 'links.sqlite')
    store.init()
    app = FastAPI()
    app.include_router(create_router(store, None, None, lambda: 'alice'))
    monkeypatch.setattr(organization, 'read_public_link', lambda source: source)
    with TestClient(app) as client:
        def save(url):
            response = client.post(BASE + '/links', json={'url': url})
            assert response.status_code == 200, response.text
            return response.json()
        with ThreadPoolExecutor(max_workers=2) as pool:
            items = list(pool.map(save, (URL, SHARE, URL + '/', URL + '?from=test')))
        assert len({item['id'] for item in items}) == 1
        assert all(item['url'] == URL for item in items)
        article = 'https://zhuanlan.zhihu.com/p/456'
        assert save(article)['id'] == save(article + '/?from=share')['id']
        urls = [URL, URL + '7', URL.replace('123', '124'), URL.split('/answer/')[0],
                article, URL.replace('www.', 'other.'), URL + '//']
        assert len({save(url)['id'] for url in urls}) == len(urls)


def test_library_reuses_old_private_reading_for_the_same_owner_only(tmp_path, monkeypatch):
    store = LibraryStore(tmp_path / 'links.sqlite')
    store.init()
    app = FastAPI()
    owner = ['alice']
    app.include_router(create_router(store, None, None, lambda: owner[0]))
    entry = store.capture('alice', organization.link_data(organization.LinkInput(url=SHARE)))
    fetched = []

    def read(source):
        fetched.append(source.url)
        return source

    monkeypatch.setattr(organization, 'read_public_link', read)
    with TestClient(app) as client:
        result = client.patch(f'{BASE}/items/{entry.id}/body', json={
            'expected_revision': 1, 'browser_source': URL, 'text': '本机已核实的原文',
        })
        assert result.status_code == 200
        original = result.json()
        assert original['revision'] == 2
        check = client.get(BASE + '/saved-link', params={'url': URL})
        assert check.json() and check.json()['id'] == str(entry.id)
        assert client.post(BASE + '/links', json={'url': URL}).json() == original
        assert not fetched
        owner[0] = 'bob'
        assert client.get(BASE + '/saved-link', params={'url': URL}).json() is None
        fresh = client.post(BASE + '/links', json={'url': URL}).json()
        assert fresh['id'] != str(entry.id) and not fresh['snapshot']['text']
        assert fetched == [URL]


def test_two_existing_bookmarks_never_share_the_wrong_snapshot_key(tmp_path, monkeypatch):
    store = LibraryStore(tmp_path / 'links.sqlite')
    store.init()
    urls = [URL, SHARE]
    ids = [str(store.capture('alice', organization.link_data(organization.LinkInput(url=url))).id)
           for url in urls]
    assert ids[0] != ids[1]
    app = FastAPI()
    app.include_router(create_router(store, None, None, lambda: 'alice'))
    both = Barrier(2)

    def read(source):
        try:
            both.wait(timeout=3)
        except BrokenBarrierError:
            pass
        return source

    monkeypatch.setattr(organization, 'read_public_link', read)
    with TestClient(app) as client, ThreadPoolExecutor(max_workers=2) as pool:
        def save(url):
            return client.post(BASE + '/links', json={'url': url}).json()['id']
        assert list(pool.map(save, urls)) == ids
