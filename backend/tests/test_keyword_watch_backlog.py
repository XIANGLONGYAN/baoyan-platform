"""Cross-source scheduling cases. Controlled collectors, independent temporary databases."""
from collections import Counter

from baoyan.modules.message_sources import scheduled as plans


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


def test_minute_watch_cannot_consume_another_plans_baseline_window(tmp_path):
    db = tmp_path / 'jobs'
    plans.save(db, 'a', 'web', rule(interval_unit='minute').model_copy(update={'time_of_day': '11:50'}), NOON - 600)
    plans.save(db, 'b', 'zhihu', rule(), NOON - 600)

    async def search(user, channel, _scope, _word):
        if user == 'b' and now >= NOON:
            return [('new', '新闻', 'https://example.org/new', '')]
        return []

    for now in range(NOON - 600, NOON + 121, 60):
        tick(db, search, now)
    assert deliveries(db) == {('b', 'zhihu'): 1}


def test_overdue_multiday_plan_does_not_monopolize_other_users(tmp_path):
    db = tmp_path / 'jobs'
    plans.save(db, 'a', 'web', rule(12), NOON - 600)
    calls = []

    async def search(user, channel, _scope, _word):
        calls.append((user, channel))
        return []

    for _ in range(12):
        tick(db, search, NOON - 600)
    plans.save(db, 'b', 'zhihu', rule(), NOON + 3 * DAY)
    calls.clear()
    for i in range(3):
        tick(db, search, NOON + 3 * DAY + i * 60)
    assert ('b', 'zhihu') in calls
    for i in range(3, 15):
        tick(db, search, NOON + 3 * DAY + i * 60)
    with plans.connect(db) as conn:
        rows = conn.execute('SELECT due FROM keyword_watches').fetchall()
    assert [row['due'] for row in rows] == [NOON + 4 * DAY] * 2
