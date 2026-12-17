"""A paused university publisher can switch to its own reviewed listing only."""
import json
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat


BIZ = 'review01'
NAME = '示例大学'
ROOT = 'https://www.example.edu.cn/news.htm'
ARTICLE = 'https://mp.weixin.qq.com/s/verifiednew'


def configure(monkeypatch, case='normal'):
    website = ROOT if case not in ('moved', 'replaced') else 'https://other.edu.cn/news.htm'
    page = dict(url=website, publisher_name=NAME, body_selector='section.public', public_only=True)
    if case == 'renamed':
        page['publisher_name'] = '另一大学'
    if case == 'unnamed':
        del page['publisher_name']
    pages = [page]
    if case == 'multiple':
        pages.append(dict(page, url='https://www.example.edu.cn/more.htm'))
    mapping = {BIZ: website if case == 'replaced' else ROOT}
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({BIZ: pages}))
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', json.dumps({} if case == 'removed' else mapping))


def paused(tmp_path, monkeypatch):
    configure(monkeypatch)
    store = Store(tmp_path / 'follows.db')
    now = int(time.time())
    identifier = store.add('a', 'wechat', 'biz:' + BIZ, NAME, dict(name=NAME, publisher_id=BIZ),
                           enabled=True, recurring_on_create=True)
    claim = store.claim(now=now+1)
    claim.update(verification_url='https://mp.weixin.qq.com/s/blocked',
                 verification_pending=('https://mp.weixin.qq.com/s/later',))
    store.finish(claim, [], 'VERIFICATION_REQUIRED', now=now+1, pause=True)
    row, = store.list('a')
    assert row['public_column_available']
    return store, identifier, row['verification']['token'], now


@pytest.mark.parametrize('case', ['renamed', 'unnamed', 'moved', 'multiple', 'removed'])
def test_revocation_before_click_keeps_original_batch(tmp_path, monkeypatch, case):
    store, identifier, token, _ = paused(tmp_path, monkeypatch)
    configure(monkeypatch, case)
    assert not store.list('a')[0]['public_column_available']
    assert store.resume_verification('a', identifier, token, public_column=True) == 'stale'
    with store.database() as db:
        assert db.execute('SELECT follow_id FROM wechat_verification_pending').fetchone()[0] == identifier


@pytest.mark.parametrize('case', ['normal', 'renamed', 'moved', 'replaced', 'removed', 'multiple', 'during_read'])
def test_recheck_column_before_read_and_delivery(tmp_path, monkeypatch, case):
    store, identifier, token, now = paused(tmp_path, monkeypatch)
    assert store.resume_verification('other', identifier, token, public_column=True) == 'missing'
    assert store.resume_verification('a', identifier, token, public_column=True) == 'ok'
    configure(monkeypatch, case)
    visited = []
    def links(pages, **_):
        visited.append(pages[0]['url'])
        return {ARTICLE: '新文章'}

    def original(url, **_):
        visited.append(url)
        if case == 'during_read':
            configure(monkeypatch, 'replaced')
        return dict(url=url, publisher=NAME, publisher_id=BIZ, publisher_alias='',
                    article_key=(BIZ, '9', '1'), title='新文章', text='已核验正文', published_at=now+2)

    search = follow_runner.search_wechat
    async def restricted(*args, **kwargs):
        if not kwargs.get('direct_urls'):
            pytest.fail('A column-only task must not fall back to general discovery')
        return await search(*args, **kwargs)

    monkeypatch.setattr(follow_runner, 'public_source_article_links', links)
    monkeypatch.setattr(follow_runner, 'search_wechat', restricted)
    monkeypatch.setattr(wechat, 'read_article', original)
    assert follow_runner.run_due(Store(store.path), task_store=None, xhs_enabled=False, clock=lambda:now+60,
                                 owner_active=lambda uid:uid=='a', verification=('a', identifier, token), wechat_only=True)
    assert visited == ([ROOT, ARTICLE] if case in ('normal', 'during_read') else [])
    with store.database() as db:
        delivered = [tuple(row) for row in db.execute('SELECT owner,url FROM wechat_inbox')]
    assert delivered == ([('a', ARTICLE)] if case == 'normal' else [])
    if case != 'normal':
        assert store.list('a')[0]['error'] == 'FOLLOW_TARGET_INVALID'
