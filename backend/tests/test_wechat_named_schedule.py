"""A missing secondary index must not stop an explicitly reviewed active subscription."""
import time

import pytest

from baoyan.modules.information_search import follow_runner
from test_wechat_optional_name import BASE, NAME, SITE, lookup, reviewed, source


@pytest.mark.parametrize('change', ['same', 'withdrawn', 'renamed', 'login', 'user_pause'])
def test_only_reviewed_matched_history_survives_an_unconfigured_model(reviewed, change):
    client, state, store, configure = reviewed
    match, = lookup(client).json()
    data = dict(url=match['url'], expected_publisher_id=match['publisher_id'], recurring_on_create=True)
    assert client.post('/wechat-article-follows', json=data).status_code == 200
    now = int(time.time()) + 300
    if change == 'withdrawn':
        state.config['sample001'][0].pop('publisher_name')
    elif change == 'renamed':
        state.config['sample001'][0]['publisher_name'] = '另一学院'
    elif change == 'login':
        state.failure = 'LOGIN_REQUIRED'
    configure()

    def tick():
        return follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                     clock=lambda: now, wechat_only=True)

    assert tick()
    row, = store.list('alice')
    assert row['error'] == state.failure
    assert not row['public_column_only']
    if change in ('withdrawn', 'renamed', 'login'):
        assert not row['enabled']
        return
    assert row['enabled'] and row['due'] > now and not tick()
    if change == 'user_pause':
        assert store.toggle('alice', row['id'], False)
    now = row['due']
    state.pages[SITE+'one'] = [(NAME, '102')]
    state.publishers['102'] = (NAME, 'sample001')
    state.stamp = now-1
    if change == 'user_pause':
        assert not tick()
        assert BASE+'102' not in state.originals
        return
    assert tick()
    row, = store.list('alice')
    assert not row['error'] and row['enabled'] and row['due'] == now + 86400
    now = row['due']
    assert tick()
    row, = store.list('alice')
    assert row['error'] == state.failure and row['enabled'] and row['due'] == now + 86400
    with store.database() as db:
        item, = db.execute('SELECT owner,url FROM wechat_inbox')
        assert tuple(item) == ('alice', BASE+'102')


@pytest.mark.parametrize('challenge', ['old', 'new'])
def test_reviewed_lookup_companions_are_history_on_later_checks(reviewed, monkeypatch, challenge):
    from baoyan.modules.message_sources import wechat_search as ws

    client, state, store, _ = reviewed
    slugs = ['101', '102']

    def listing(url, *args, **kwargs):
        links = ''.join(f'<a href="{BASE}{slug}">推文</a>' for slug in slugs)
        return url, 'text/html', f'<p>{links}</p>'

    monkeypatch.setattr(ws, 'download', listing)
    state.stamp = int(time.time()) - 300
    state.publishers.update({slug: (NAME, 'sample001') for slug in ('102', '103')})
    match, = lookup(client).json()
    assert set(state.originals) == {BASE+'101', BASE+'102'}
    data = dict(url=match['url'], expected_publisher_id=match['publisher_id'], recurring_on_create=True)
    assert client.post('/wechat-article-follows', json=data).status_code == 200
    now = int(time.time()) + 300

    def tick():
        assert follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                     clock=lambda: now, wechat_only=True)
        return store.list('alice')[0]

    state.originals.clear()
    now = tick()['due']
    assert not state.originals
    state.stamp = now - 1
    slugs.append('103')
    state.blocked = {BASE+'101', BASE+'102'} if challenge == 'old' else {BASE+'103'}
    row = tick()
    assert state.originals == [BASE+'103']
    if challenge == 'new':
        assert row['verification'] and not row['enabled']
        assert not client.get('/wechat-inbox').json()
        return
    assert not row['error'] and row['enabled']
    now = row['due']
    assert tick()['enabled'] and state.originals == [BASE+'103']
    assert [article['url'] for article in client.get('/wechat-inbox').json()] == [BASE+'103']
