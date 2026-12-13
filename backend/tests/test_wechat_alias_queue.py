"""A second URL of an already authenticated article must not interrupt its own queue."""
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import NativeSettings, NativeWeb, WebError


@pytest.mark.parametrize('resume', [False, True])
@pytest.mark.parametrize('same_article', [True, False])
def test_publisher_alias_before_unread_article(tmp_path, monkeypatch, resume, same_article):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setattr(follow_runner, 'publisher_public_pages', lambda: {})
    monkeypatch.setattr(NativeSettings, 'from_env', lambda: NativeSettings('offline', 'offline'))
    path = tmp_path / 'follows.sqlite'
    store = Store(path)
    publisher = 'publisher01'
    criteria = {'publisher_id': publisher, 'name': '样例公众号', 'unlisted_publisher': True}
    identifier = store.add('alice', 'wechat', 'biz:' + publisher, '样例公众号', criteria,
                           enabled=True, recurring_on_create=True)
    first = 'https://mp.weixin.qq.com/s/first?__biz=publisher01'
    second = 'https://mp.weixin.qq.com/s?__biz=publisher01&mid=101&idx=' + ('1' if same_article else '2')
    last = 'https://mp.weixin.qq.com/s/last'
    requests = []
    blocked = {first, second} if resume else {second}

    async def search(self, query):
        return [{'url': url, 'title': '文章'} for url in (first, second, last)]

    def read(url, **kwargs):
        requests.append(url)
        if url in blocked:
            raise WebError('VERIFICATION_REQUIRED')
        key = (publisher, '102' if url == last else '101', '2' if url == second else '1')
        return dict(publisher='样例公众号', publisher_id=publisher, publisher_alias='',
                    article_key=key, title='文章', text='正文', published_at=now - 1)

    monkeypatch.setattr(NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)

    def run():
        assert follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False,
                                     owner_active=lambda owner: owner == 'alice', clock=lambda: now, wechat_only=True)
        return store.list('alice')[0]['verification']

    def retry(marker, url):
        assert marker['url'] == url
        assert store.resume_verification('bob', identifier, marker['token']) == 'missing'
        assert store.resume_verification('alice', identifier, marker['token']) == 'ok'
        blocked.remove(url)
        return run()

    now += 60
    marker = run()
    if resume:
        assert requests == [first]
        marker = retry(marker, first)
    if not same_article:
        assert last not in requests
        marker = retry(marker, second)
    assert marker is None
    assert requests == [first] * (1 + resume) + ([] if same_article else [second, second]) + [last]
    with store.database() as db:
        assert [(row['owner'], row['url']) for row in db.execute('SELECT owner,url FROM wechat_inbox ORDER BY id')] == [
            ('alice', url) for url in ((first, last) if same_article else (first, second, last))
        ]
