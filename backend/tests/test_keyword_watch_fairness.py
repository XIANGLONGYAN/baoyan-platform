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


