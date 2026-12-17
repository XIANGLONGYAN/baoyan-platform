"""Cross-source scheduling cases. Controlled collectors, independent temporary databases."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from threading import Event
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import scheduled as plans, wechat_search as ws
from baoyan.web_sources import WebError


NOON = 14400  # local noon on the first day of the test clock, UTC+8
DAY = 86400
SCOPE = plans.Scope(school='示例学校')


def rule(words=1, **options):
    return plans.Rule(enabled=True, keywords=[f'条目{i}' for i in range(words)],
                      scopes=[SCOPE], time_of_day='12:00', **options)


def tick(db, collect, now):
    plans.dispatch(db, None, collect, clock=lambda: now, owner_active=lambda _owner: True)


def deliveries(db):
    with plans.connect(db) as conn:
        return Counter((row['owner'], row['channel']) for row in conn.execute('SELECT * FROM keyword_deliveries'))


@pytest.mark.parametrize('failure', [
    ('diandian', 'DIANDIAN_LOGIN_REQUIRED'), ('web', 'MODEL_QUOTA_OR_AUTH'), ('zhihu', 'ZHIHU_HTTP_401'),
    ('diandian', 'DIANDIAN_NETWORK_RESTRICTED'), ('zhihu', 'ZHIHU_HTTP_403'),
    ('zhihu', 'ZHIHU_API_20001'), ('zhihu', 'ZHIHU_HTTP_429'),
])
def test_multi_keyword_outage_yields_to_other_accounts_and_recovers(tmp_path, failure):
    db = tmp_path / 'jobs'
    source, reason = failure
    plans.save(db, 'a', source, rule(12), NOON - 600)
    all_jobs = [(user, channel) for user in ('a', 'b') for channel in ('web', 'zhihu', 'diandian')]
    for user, channel in all_jobs:
        if (user, channel) != ('a', source):
            plans.save(db, user, channel, rule(), NOON - 600)

    now = NOON - 600
    calls = []
    async def search(user, channel, _scope, _word):
        calls.append((user, channel))
        if now == NOON and (user, channel) == ('a', source):
            raise WebError(reason)
        if now < NOON:
            return []
        return [('shared-id', user, 'https://example.org/article', 'text')]

    for _ in range(17):
        tick(db, search, now)
    calls.clear()
    now = NOON
    for _ in range(8):
        tick(db, search, now)
    assert Counter(calls) == Counter(all_jobs)
    expected = Counter(all_jobs)
    del expected['a', source]
    assert deliveries(db) == expected
    with plans.connect(db) as conn:
        status = conn.execute("SELECT error,due FROM keyword_watches WHERE owner='a' AND channel=?", (source,)).fetchone()
        assert tuple(status) == (reason, NOON + DAY)

    now += DAY
    for _ in range(17):
        tick(db, search, now)
    assert deliveries(db) == Counter(all_jobs)
    with plans.connect(db) as conn:
        assert not conn.execute('SELECT 1 FROM keyword_deliveries WHERE title<>owner').fetchone()
        assert not conn.execute('SELECT 1 FROM keyword_watches WHERE error IS NOT NULL').fetchone()


def test_due_pairs_take_turns_before_repeating_long_rules(tmp_path):
    db = tmp_path / 'jobs'
    groups = [('a', 'web'), ('a', 'diandian'), ('b', 'zhihu')]
    for user, channel in groups:
        plans.save(db, user, channel, rule(4), NOON - 600)
    calls = []
    async def search(user, channel, _scope, _word):
        calls.append((user, channel))
        return []
    for _ in range(12):
        tick(db, search, NOON - 600)
    calls.clear()
    for _ in range(12):
        tick(db, search, NOON)
    for start in range(0, 12, 3):
        assert Counter(calls[start:start + 3]) == Counter(groups)


def test_reselecting_rednote_backend_does_not_send_the_same_note_twice(tmp_path):
    db = tmp_path / 'jobs'
    note = '1' * 24
    async def search(user, channel, _scope, _word):
        if preparing:
            return []
        key = note if channel == 'diandian' else '/explore/' + note
        return [(key, '文章', 'https://www.xiaohongshu.com/explore/' + note + '?ref=' + channel, '')]
    for i, channel in enumerate(['xiaohongshu', 'diandian']):
        due = NOON + i * DAY
        plans.save(db, 'a', channel, rule(), due - 600)
        preparing = True
        tick(db, search, due - 600)
        preparing = False
        tick(db, search, due)
    assert deliveries(db) == {('a', 'xiaohongshu'): 1}


def test_wechat_verification_and_slow_keyword_lease_are_independent(tmp_path, monkeypatch):
    db = tmp_path / 'jobs'
    store = Store(tmp_path / 'publishers')
    now = NOON - 600
    monkeypatch.setattr(time, 'time', lambda: now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01","fixture02"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    addresses = {f'https://mp.weixin.qq.com/s/{user}': user for user in ('a', 'b')}
    ids = {}
    for i, user in enumerate(('a', 'b'), 1):
        ids[user] = f'fixture0{i}'
        store.add(user, 'wechat', 'biz:' + ids[user], user, {'name': user, 'publisher_id': ids[user]},
                  enabled=True, recurring_on_create=True)
    async def search_wechat(_self, query):
        return [dict(title='消息', url=url) for url, user in addresses.items() if query.startswith(user)]
    verified = False
    def read(url, **_options):
        user = addresses[url]
        if user == 'a' and not verified:
            raise WebError('VERIFICATION_REQUIRED')
        return dict(title='通知', text='摘要', publisher=user, publisher_id=ids[user], publisher_alias='',
                    article_key=(ids[user], '1', '1'), published_at=NOON - 120)
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    monkeypatch.setattr(ws.NativeWeb, 'search', search_wechat)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    begin, finish = Event(), Event()
    plans.save(db, 'a', 'diandian', rule(), now)
    plans.save(db, 'a', 'web', rule(), now)
    plans.save(db, 'b', 'zhihu', rule(), now)
    async def collect(user, channel, _scope, _word):
        if now < NOON:
            return []
        if channel == 'diandian':
            begin.set()
            assert finish.wait(12)
            raise WebError('DIANDIAN_LOGIN_REQUIRED')
        return [('new', user, 'https://example.org/news', '')]
    for _ in range(3):
        tick(db, collect, now)
    now = NOON
    def publisher():
        return follow_runner.run_due(store, task_store=None, xhs_enabled=False, clock=lambda: now,
                                     owner_active=lambda _owner: True, wechat_only=True)
    with ThreadPoolExecutor(max_workers=2) as pool:
        blocked = pool.submit(tick, db, collect, now)
        try:
            assert begin.wait(5)
            assert publisher() and publisher()
            old = store.list('a')[0]
            assert old['verification'] and not store.list('b')[0]['verification']
            tick(db, collect, now)
            tick(db, collect, now)
            assert deliveries(db) == {('a', 'web'): 1, ('b', 'zhihu'): 1}
            verified = True
            assert store.resume_verification('a', old['id'], old['verification']['token']) == 'ok'
            assert publisher()
            with store.database() as conn:
                rows = conn.execute('SELECT owner,url FROM wechat_inbox').fetchall()
                assert {row['url']:row['owner'] for row in rows} == addresses and len(rows) == 2
        finally:
            finish.set()
            blocked.result()
