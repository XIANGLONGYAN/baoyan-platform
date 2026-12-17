"""A missing secondary index must not stop an explicitly reviewed active subscription."""
import time

import pytest

from baoyan.modules.information_search import follow_runner
from test_wechat_optional_name import BASE, NAME, SITE, lookup, reviewed, source


@pytest.mark.parametrize('case', ['ok', 'renamed', 'impostor', 'challenge', 'missing', 'revoked',
                                  'department_first', 'department_only', 'department_then_challenge'])
def test_pinned_school_lookup_and_scheduled_change(source, monkeypatch, case):
    from baoyan.modules.message_sources import wechat_search as ws

    client, state, store = source
    publisher, (school, home, _) = next((k, v) for k, v in ws.SCHOOL_COLUMNS.items() if v[0] == '西安交通大学')
    if case != 'revoked':
        monkeypatch.delenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS')
    slugs = [] if case == 'missing' else ['101', '100']
    visits = []

    def listing(url, *args, **kwargs):
        assert url == home
        visits.append(url)
        links = ''.join(f'<a href="{BASE}{slug}">文章</a>' for slug in slugs)
        return url, 'text/html', f'<div class="wechat"><ul class="w-list1">{links}</ul></div>'

    monkeypatch.setattr(ws, 'download', listing)
    state.publishers = {slug: (school, publisher) for slug in ('100', '101', '102')}
    if case == 'renamed':
        state.publishers['101'] = ('交大西迁博物馆', publisher)
    if case == 'impostor':
        state.publishers['101'] = (school, 'other0001')
    if case == 'challenge':
        state.blocked.add(BASE + '101')
    if case.startswith('department'):
        state.publishers['101'] = ('西安交大化学学院', 'other0001')
        if case == 'department_only':
            state.publishers['100'] = state.publishers['101']
        if case == 'department_then_challenge':
            state.blocked.add(BASE + '100')
    response = client.post('/wechat-account-lookup', json={'query': '西安交大'})
    if case == 'revoked':
        assert not visits and not response.json()
        return
    assert not state.searches and visits == [home]
    assert not store.list('alice')
    if case not in ('ok', 'department_first'):
        assert response.status_code == (503 if case == 'missing' else 422)
        if case in ('challenge', 'department_then_challenge'):
            assert response.json()['detail']['code'] == 'VERIFICATION_REQUIRED'
        if case in ('renamed', 'impostor', 'challenge'):
            assert state.originals == [BASE + '101']
        assert not store.lookup_receipt('alice', BASE + '101', publisher)
        return
    match, = response.json()
    assert match['label'] == school and match['official_evidence_url'] == home
    if case == 'department_first':
        assert state.originals == [BASE + '101', BASE + '100']
        assert match['url'] == BASE + '100'
        assert not store.lookup_receipt('alice', BASE + '101', 'other0001')
    else:
        assert state.originals == [BASE + '101']
    payload = dict(url=match['url'], expected_publisher_id=publisher, recurring_on_create=True)
    assert client.post('/wechat-article-follows', json=payload).status_code == 200
    now = int(time.time()) + 300
    slugs[:] = ['102', '101']
    state.stamp = now - 1
    assert follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                 clock=lambda: now, wechat_only=True)
    assert [a['url'] for a in client.get('/wechat-inbox').json()] == [BASE + '102']
    assert not state.searches


@pytest.mark.parametrize('query,school', [
    ('华科大', '华中科技大学'), ('武大', '武汉大学'), ('同济', '同济大学'),
    ('南京大学', '南京大学'), ('中山大学', '中山大学'), ('天津大学', '天津大学'),
    ('福州大学', '福州大学'), ('湖南农业大学', '湖南农业大学'),
])
def test_school_main_publisher_requires_verified_link(source, monkeypatch, query, school):
    from baoyan.modules.message_sources import wechat_search as ws

    client, state, store = source
    monkeypatch.delenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS')
    publisher, (name, home, _) = next((k, v) for k, v in ws.SCHOOL_COLUMNS.items() if v[0] == school)
    assert name == school
    markup = {
        '华中科技大学': '<div class="hecon"><div class="aleft"><div class="item1">{}</div></div></div>',
        '武汉大学': '<div class="list7-2">{}</div>',
        '同济大学': '<div class="tzjs"><div class="slick">{}</div></div>',
        '南京大学': '<div class="slide-banner">{}</div>',
        '中山大学': '<div class="mediaListBig">{}</div>',
        '天津大学': '<div class="s10-rl">{}</div>',
        '福州大学': '<div class="miso-slide"><div class="left fl"><ul class="list_box12">{}</ul></div></div>',
        '湖南农业大学': '<div class="list_bds2"><ul class="swiper-wrapper list7">{}</ul></div>',
    }

    def listing(url, *args, **kwargs):
        assert url == home
        html = markup[school].format(f'<a href="{BASE}101">学校新闻</a>')
        return url, 'text/html', f'<a href="{BASE}100">学院新闻</a>' + html

    monkeypatch.setattr(ws, 'download', listing)
    state.publishers['101'] = (school, publisher)
    match, = client.post('/wechat-account-lookup', json={'query': query}).json()
    assert match['label'] == school and match['official_evidence_url'] == home
    assert state.originals == [BASE + '101'] and not store.list('alice')


def test_many_publishers_share_no_account_limit_with_other_sources(source):
    client, state, store = source
    for n in range(6):
        assert store.add('alice', 'zhihu', f'关键词{n}', f'关键词{n}', {'query': f'关键词{n}'})
    for n in range(30):
        uid, label = f'sample{n:03d}', f'样例公众号{n}'
        slug = str(200 + n)
        state.publishers[slug] = (label, uid)
        payload = dict(url=BASE + slug, expected_publisher_id=uid, recurring_on_create=True)
        created = client.post('/wechat-article-follows', json=payload)
        assert created.status_code == 200, created.text
    assert client.post('/wechat-article-follows', json=payload).json() == created.json()
    assert len(client.get('/wechat-accounts').json()) == 30
    rows = store.list('alice')
    assert len(rows) == 36
    assert sum(bool(row['recurring_enabled'] and row['due']) for row in rows) == 30
    state.owner = 'bob'
    assert not client.get('/wechat-accounts').json()


@pytest.mark.parametrize('full, query', [
    ('西安交大化学学院', '西安交大化学学院'),
    ('合工大电气学院', '合工大电气学院'),
    ('西安交大化学学院', '西安交通大学化学学院'),
    ('合肥工业大学电气学院', '合工大电气学院'),
])
def test_explicit_department_keeps_full_identity_through_daily_delivery(reviewed, monkeypatch, full, query):
    from baoyan.modules.message_sources import wechat_search as ws

    client, state, store, configure = reviewed
    state.config['sample001'][0]['publisher_name'] = full
    slugs = ['101']

    def listing(url, *args, **kwargs):
        assert url == SITE + 'one'
        links = ''.join(f'<a href="{BASE}{slug}">推文</a>' for slug in slugs)
        return url, 'text/html', f'<p>{links}</p>'

    monkeypatch.setattr(ws, 'download', listing)
    state.publishers = {slug: (full, 'sample001') for slug in ('101', '102')}
    configure()
    match, = client.post('/wechat-account-lookup', json={'query': query}).json()
    assert match['label'] == full and not store.list('alice')
    payload = dict(url=match['url'], expected_publisher_id=match['publisher_id'], recurring_on_create=True)
    assert client.post('/wechat-article-follows', json=payload).status_code == 200

    def tick(now):
        assert follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                     clock=lambda: now, wechat_only=True)
        row, = store.list('alice')
        assert row['enabled'] and row['due'], (row['error'], state.originals, now, state.stamp)
        return row['due']

    due = tick(int(time.time()) + 300)
    assert not client.get('/wechat-inbox').json()
    slugs.insert(0, '102')
    state.stamp = due - 1
    following = tick(due)
    assert following == due + 86400
    assert [a['url'] for a in client.get('/wechat-inbox').json()] == [BASE + '102']
    tick(following)
    assert state.originals.count(BASE + '102') == 1
    assert [a['url'] for a in client.get('/wechat-inbox').json()] == [BASE + '102']
    state.owner = 'bob'
    assert not client.get('/wechat-inbox').json() and not store.list('bob')


@pytest.mark.parametrize('case', ['archive', 'archive_only', 'login', 'verification', 'renamed', 'undated',
                                  'different_name', 'different_id'])
def test_reviewed_column_with_newly_listed_old_article(reviewed, monkeypatch, case):
    from baoyan.modules.message_sources import wechat_search as ws

    client, state, store, configure = reviewed
    slugs = ['101']

    def listing(url, *args, **kwargs):
        assert url == SITE + 'one'
        links = ''.join(f'<a href="{BASE}{slug}">推文</a>' for slug in slugs)
        return url, 'text/html', f'<p>{links}</p>'

    monkeypatch.setattr(ws, 'download', listing)
    match, = lookup(client).json()
    data = dict(url=match['url'], expected_publisher_id=match['publisher_id'], recurring_on_create=True)
    assert client.post('/wechat-article-follows', json=data).status_code == 200
    now = int(time.time()) + 300
    slugs.insert(0, '102')
    state.publishers.update({slug: (NAME, 'sample001') for slug in ('102', '103')})
    state.stamp = now - 3600
    if case == 'archive_only':
        slugs.remove('101')
    elif case == 'different_name':
        state.publishers['102'] = ('另一学院', 'sample001')
    elif case == 'different_id':
        state.publishers['102'] = (NAME, 'other0001')
    elif case == 'login':
        state.failure = 'LOGIN_REQUIRED'
    elif case == 'verification':
        state.blocked.add(BASE + '102')
    elif case == 'renamed':
        state.config['sample001'][0]['publisher_name'] = '另一学院'
        configure()
    elif case == 'undated':
        state.stamp = 0

    def tick():
        assert follow_runner.run_due(store, task_store=None, xhs_enabled=False, owner_active=lambda uid: uid == 'alice',
                                     clock=lambda: now, wechat_only=True)
        return store.list('alice')[0]

    row = tick()
    assert not client.get('/wechat-inbox').json()
    if case not in ('archive', 'archive_only'):
        assert not row['enabled']
        assert row['error'] == ('VERIFICATION_REQUIRED' if case == 'verification' else state.failure)
        return
    assert row['enabled'] and row['error'] == state.failure and row['due'] > now
    now = row['due']
    state.stamp = now - 1
    state.blocked.add(BASE + '102')
    slugs.append('103')
    row = tick()
    assert row['enabled'] and not row['error']
    assert state.originals.count(BASE + '102') == 1
    assert [a['url'] for a in client.get('/wechat-inbox').json()] == [BASE + '103']
    now = row['due']
    assert tick()['enabled']
    assert len(client.get('/wechat-inbox').json()) == 1
    state.owner = 'bob'
    assert not client.get('/wechat-inbox').json() and not store.list('bob')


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
