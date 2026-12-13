"""Calendar tests for keyword watches with an isolated clock and local sources."""
from collections import Counter
import pytest

from baoyan.modules.message_sources import scheduled as plans
from baoyan.web_sources import WebError

NOON = 14400  # 12:00 Shanghai time (UTC+08)
DAY = 86400
SCOPE = plans.Scope(school='示例学校')


def rule(*words, **changes):
    return plans.Rule(enabled=True, keywords=list(words), scopes=[SCOPE], time_of_day='12:00', **changes)


def tick(db, collect, now):
    plans.dispatch(db, None, collect, clock=lambda:now, owner_active=lambda who: who == 'a')


def due(db):
    with plans.connect(db) as conn:
        return conn.execute("SELECT due FROM keyword_watches WHERE owner='a'").fetchone()[0]


def titles(db):
    with plans.connect(db) as conn:
        return [r[0] for r in conn.execute("SELECT title FROM keyword_deliveries WHERE owner='a'")]


@pytest.mark.parametrize('channel', ['web', 'zhihu', 'diandian'])
def test_due_tick_during_preparation_still_checks_ready_keyword(tmp_path, channel):
    db = tmp_path / 'db'
    plans.save(db, 'a', channel, rule('推免', '讲座'), NOON - 90)
    calls = []

    async def collect(owner, source, scope, word):
        calls.append(word)
        if word == '推免' and now < NOON:
            return []
        return [(word, word, 'https://example.org/'+word, '')]

    for now in [NOON - 60, NOON, NOON + 60, NOON + 120]:
        tick(db, collect, now)
    assert titles(db) == ['推免']
    assert Counter(calls) == {'推免':2, '讲座':1}
    assert due(db) == NOON + DAY


@pytest.mark.parametrize('word_change', [['讲座', '推免'], ['推免', '补录']])
def test_keyword_edit_keeps_weekly_slot_and_active_keyword(tmp_path, word_change):
    db = tmp_path / 'db'
    plans.save(db, 'a', 'zhihu', rule('推免', '讲座', interval_unit='week'), NOON - 600)
    calls = []

    async def collect(owner, source, scope, word):
        calls.append(word)
        if now <= NOON or word == '讲座':
            return []
        return [(word, word, 'https://example.org/'+word, '')]

    for now in (NOON - 600, NOON - 540, NOON, NOON):
        tick(db, collect, now)
    assert due(db) == NOON + 7*DAY
    now = NOON + DAY - 300
    plans.save(db, 'a', 'zhihu', rule(*word_change, interval_unit='week'), now)
    calls.clear()
    for _ in range(3):
        tick(db, collect, now)
    assert due(db) == NOON + 7*DAY
    assert calls == (['补录'] if '补录' in word_change else [])
    assert not titles(db)
    now = NOON + 7*DAY
    for _ in range(3):
        tick(db, collect, now)
    assert titles(db) == ['推免']
    assert due(db) == NOON + 14*DAY


def test_final_preparation_finishing_after_due_preserves_one_slot(tmp_path):
    db = tmp_path / 'db'
    plans.save(db, 'a', 'web', rule('推免'), NOON - 60)
    now = NOON - 2
    calls = []

    async def collect(owner, source, scope, word):
        nonlocal now
        calls.append(now)
        now += 10
        return [] if len(calls) == 1 else [('a', '推免', 'https://example.org/news', '')]

    for _ in range(3):
        plans.dispatch(db, None, collect, clock=lambda: now, owner_active=lambda _: True)
    assert titles(db) == ['推免'] and len(calls) == 2
    assert due(db) == NOON + DAY


def test_login_declined_across_noon_does_not_start_immediate_retry(tmp_path):
    db = tmp_path / 'db'
    plans.save(db, 'a', 'diandian', rule('推免'), NOON - 60)
    calls = []
    now = NOON - 2

    async def collect(*args):
        nonlocal now
        calls.append(now)
        now += 10
        raise WebError('DIANDIAN_LOGIN_REQUIRED')

    for _ in range(3):
        plans.dispatch(db, None, collect, clock=lambda: now, owner_active=lambda _: True)
    assert len(calls) == 1 and not titles(db)
    assert due(db) == NOON + DAY



def test_scope_changed_while_searching_does_not_move_noon(tmp_path, monkeypatch):
    db = tmp_path / 'db'
    scopes = [SCOPE]
    monkeypatch.setattr(plans, 'scopes_for', lambda notices, owner: scopes)
    plans.save(db, 'a', 'web', plans.Rule(enabled=True, keywords=['推免'], time_of_day='12:00'), NOON-120)
    now = NOON-60

    async def collect(owner, source, scope, word):
        nonlocal scopes
        if now >= NOON and scope == SCOPE:
            scopes = [plans.Scope(school='新学校')]
        return [(scope.school, scope.school, 'https://example.org/school', '')]

    tick(db, collect, now)
    for now in (NOON+30, NOON+91):
        tick(db, collect, now)
    assert not titles(db)
    assert due(db) == NOON + DAY


@pytest.mark.parametrize('action', ['pause', 'change_time', 'unsubscribe_keywords'])
def test_edit_while_checking_cannot_deliver_cancelled_results(tmp_path, action):
    db = tmp_path / 'db'
    old = rule('推免')
    plans.save(db, 'a', 'web', old, NOON - 60)

    async def collect(owner, source, scope, word):
        if now < NOON:
            return []
        patch = {'pause':{'enabled':False}, 'change_time':{'time_of_day':'18:15'},
                 'unsubscribe_keywords':{'keywords':['面试']}}[action]
        plans.save(db, owner, source, old.model_copy(update=patch), now)
        return [('stale', '过期任务', 'https://example.org/stale', '')]

    for now in (NOON-30, NOON+30):
        tick(db, collect, now)
    assert not titles(db)
    assert due(db) == {'pause':None, 'change_time':NOON+22500, 'unsubscribe_keywords':NOON}[action]


@pytest.mark.parametrize('value,unit,minutes', [(12,'hour',720),(1,'week',10080),(37,'minute',37)])
def test_four_sources_choose_same_time_and_period(tmp_path, monkeypatch, value, unit, minutes):
    import time
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from baoyan.modules.information_search.follows import Store
    from baoyan.modules.official_notices.store import NoticeStore

    now = NOON - 600
    monkeypatch.setattr(time, 'time', lambda:now)
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '["fixture01"]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    notices = NoticeStore(tmp_path/'notices')
    notices.init()
    db = tmp_path/'jobs'
    app = FastAPI()
    app.include_router(plans.create_router(notices, db, lambda:'a'))
    client = TestClient(app)
    endpoint = '/web-api/information-messages/scheduled/'
    body = dict(enabled=True, keywords=['推免'], scopes=[SCOPE.model_dump()])
    channels = ('web', 'diandian', 'zhihu')
    for channel in channels:
        result = client.put(endpoint+channel, json=body)
        assert result.status_code == 200
        choice, = [r for r in result.json()['channels'] if r['channel']==channel]
        assert (choice['time_of_day'], choice['due']) == ('12:00', NOON)
    store = Store(tmp_path/'subscriptions')
    fid = store.add('a', 'wechat', 'biz:fixture01', '测试号', {'name':'测试号', 'publisher_id':'fixture01'},
                    enabled=True, recurring_on_create=True)
    store.finish(store.claim(now=now), [], None, now=now)
    assert store.list('a')[0]['due'] == NOON
    calls = []

    async def collect(owner, source, scope, word):
        calls.append(source)
        if now < NOON:
            return []
        return [('same', source, 'https://example.org/shared', '')]

    for _ in channels:
        tick(db, collect, now)
    now += 60
    for channel in channels:
        result = client.put(endpoint+channel, json={**body, 'time_of_day':'13:15',
                                                   'interval_value':value, 'interval_unit':unit})
        assert result.status_code == 200
    assert store.set_schedule('a', fid, dict(time_of_day='13:15', interval_minutes=minutes))
    calls.clear()
    now = NOON + 4500
    tick(db, collect, now - 1)
    assert not calls and not store.claim(now=now-1)
    for current in (now, now + 60*minutes):
        now = current
        for _ in range(5):
            tick(db, collect, now)
        store.finish(store.claim(now=now), [], None, now=now)
        assert not store.claim(now=now)
        assert store.list('a')[0]['due'] == now + 60*minutes
        states = plans.state(db, notices, 'a').channels
        assert {r.channel:r.due for r in states if r.enabled} == {c:now + 60*minutes for c in channels}
    assert Counter(calls) == {c:2 for c in channels}
    assert Counter(titles(db)) == {c:1 for c in channels}
    assert not plans.state(db, notices, 'b').items and not store.list('b')
