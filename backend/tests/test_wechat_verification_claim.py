"""A verified original is not a permanent grant to read a later batch."""
import time
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search import follow_runner, follows
from baoyan.modules.message_sources import wechat_search


@pytest.mark.parametrize('event', ['paused', 'removed', 'inactive', 'expired', 'expired_in_tail'])
def test_verification_requires_a_live_claim_for_tail_and_delivery(tmp_path, monkeypatch, event):
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    now = start = int(time.time()) - 3600
    monkeypatch.setattr(follows, 'time', SimpleNamespace(time=lambda: now))
    store = follows.Store(tmp_path / 'db')
    publisher = 'synthetic01'
    first, second = ('https://mp.weixin.qq.com/s/' + key for key in ('first', 'second'))
    fid = store.add('alice', 'wechat', 'biz:' + publisher, '保研人',
                    dict(publisher_id=publisher, name='保研人', unlisted_publisher=True),
                    enabled=True, recurring_on_create=True)
    claim = store.claim(now=now)
    claim.update(verification_url=first, verification_pending=(second,))
    store.finish(claim, [], 'VERIFICATION_REQUIRED', now=now, pause=True)
    token = claim['lease_token']
    now += 30
    assert store.resume_verification('alice', fid, token) == 'ok'
    calls = []
    active = True

    def read(url, **kwargs):
        nonlocal active, now
        calls.append(url)
        if len(calls) == 1:
            if event == 'paused':
                store.toggle('alice', fid, False)
            elif event == 'removed':
                store.remove('alice', fid)
            elif event == 'inactive':
                active = False
            elif event == 'expired':
                now += follows.LEASE_SECONDS
        if len(calls) == 2 and event == 'expired_in_tail':
            now += follows.LEASE_SECONDS
        return dict(publisher='保研人', publisher_id=publisher, publisher_alias='',
                    article_key=(publisher, '1' if url == first else '2', '1'),
                    title='fixture', text='body', published_at=start + 1)

    monkeypatch.setattr(wechat_search.wechat, 'read_article', read)

    def tick():
        return follow_runner.run_due(store, task_store=None, xhs_enabled=False, clock=lambda: now,
                                     owner_active=lambda user: user == 'alice' and active,
                                     verification=('alice', fid, token), wechat_only=True)

    def count():
        with store.database() as db:
            return db.execute('SELECT count(*) FROM wechat_inbox').fetchone()[0]

    assert tick()
    assert calls == ([first, second] if event == 'expired_in_tail' else [first])
    assert count() == 0
    if event.startswith('expired'):
        assert store.list('alice')[0]['verification']['rechecking']
        assert tick() and calls[-2:] == [first, second]
        assert count() == 2
        assert not tick()
        assert count() == 2
