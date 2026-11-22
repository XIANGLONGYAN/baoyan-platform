import json
from uuid import uuid4

import pytest

from baoyan.modules.information_search.qq import search_qq
from baoyan.modules.information_search.scope import ScopeError, resolve_scope
from baoyan.modules.mentor_matching.discovery import DiscoveryRequest, DiscoveryStore
from baoyan.modules.message_sources.inbox import deliver, subscribe
from test_web import HEADERS, signup, web


def test_scope_uses_completed_owner_report_and_requested_candidate_indices(tmp_path):
    store = DiscoveryStore(tmp_path / 'discovery.sqlite3')
    store.init()
    job, _ = store.create(
        'owner-one', DiscoveryRequest(profile_revision=1, request_id=uuid4()), {'private': 'profile'}
    )
    with pytest.raises(ScopeError, match='NOT_COMPLETE'):
        resolve_scope(store, 'owner-one', job['id'], [0])
    with pytest.raises(ScopeError, match='NOT_FOUND'):
        resolve_scope(store, 'owner-two', job['id'], [0])
    assert resolve_scope(store, 'owner-one', None, None) == []
    with pytest.raises(ScopeError, match='SCOPE_INVALID'):
        resolve_scope(store, 'owner-one', None, [])
    job.update(status='partial', stage='complete')
    job['result']['sources'] = [{'id': 'source-one'}]
    job['result']['candidates'] = [
        {'name': name, 'school': '天津大学', 'department': '计算机学院', 'email': 'example@example.invalid',
         'identity_evidence': [{'source_id': source, 'quote': name + ' 天津大学'}]}
        for name, source in [('候选甲', 'source-one'), ('候选乙', 'source-one'), ('候选丙', 'missing')]
    ]
    store.save(job)
    actual = resolve_scope(store, 'owner-one', job['id'], [1, 0, 1])
    assert actual == [{'name': name, 'school': '天津大学', 'department': '计算机学院'} for name in ['候选乙', '候选甲']]
    for indices in ([], [2], [3], [-1], [1, 3]):
        with pytest.raises(ScopeError, match='INVALID'):
            resolve_scope(store, 'owner-one', job['id'], indices)


def test_qq_search_and_deep_link_keep_current_owner_and_group_permissions(web, monkeypatch):
    client, _, _, _, accounts, user = web
    path = client.app.state.message_path
    owner = user['id']
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', json.dumps({owner: ['private-g'], 'other': ['other-g']}))
    subscribe(owner, 'qq:private-g', ['天津大学'], path=path)
    subscribe('other', 'qq:other-g', ['天津大学'], path=path)
    summer = '天津大学计算机学院发布了2027年夏令营报名通知。'
    admission = '张和宁 天津大学 计算机学院 2027年招收推免生。'
    review = '对张和宁（天津大学计算机学院）的亲历评价。'
    deliver('qq:private-g', 'summer', summer, path=path)
    deliver('qq:private-g', 'admission', admission, path=path)
    deliver('qq:private-g', 'review', review, path=path)
    deliver('qq:other-g', 'other', '天津大学另一群的夏令营消息', path=path)

    matches = search_qq(path, owner, '天津大学今年有哪些夏令营通知')
    assert [item['excerpt'] for item in matches] == [summer]
    identity = ('张和宁', '天津大学', '计算机学院')
    matches = search_qq(path, owner, '招生与评价', identity=identity)
    assert [item['match_text'] for item in matches] == [review, admission]
    url = matches[1]['url']
    identifier = url.partition('alert=')[2].split('#')[0]
    api_url = f'/web-api/information-messages/alerts/{identifier}'
    assert client.get(api_url, headers=HEADERS).json()['content'] == admission
    assert client.get(api_url, headers=HEADERS).json()['read_at'] is None
    assert search_qq(path, owner, '2026年招生', identity=identity) == []
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', '{}')
    assert search_qq(path, owner, '招生', identity=identity) == []
    assert client.get(api_url, headers=HEADERS).status_code == 404
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', json.dumps({owner: ['private-g'], 'other': ['other-g']}))
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.get(api_url, headers=HEADERS).status_code == 401
    signup(client, accounts, 'qq-evidence-other@example.com')
    assert client.get(api_url, headers=HEADERS).status_code == 404


def test_bound_group_search_monitor_switch_and_citation_share_workbench_db(web, monkeypatch):
    from test_qq_team_binding import BASE, GROUP, challenge, configure, event, message

    client, _, _, _, _, user = web
    endpoint = configure(monkeypatch)
    monkeypatch.delenv('BAOYAN_MESSAGE_DB', raising=False)
    assert message(client, challenge(client, endpoint)).status_code == 200
    source = 'qq:' + GROUP
    assert client.put(BASE + '/subscriptions', headers=HEADERS, json={
        'source': source, 'keywords': ['夏令营'], 'pause_new': True,
    }).status_code == 200
    route = '/web-api/information-search/search'
    query = {'sources': ['qq'], 'query': '夏令营'}

    def search():
        response = client.post(route, headers=HEADERS, json=query)
        assert response.status_code == 200, response.text
        return response.json()['blocks'][0]['sources']

    assert message(client, '夏令营报名消息', event_id='opted-out').status_code == 200
    assert search() == []
    assert client.put(BASE + '/qq-monitoring', headers=HEADERS, json={
        'source': source, 'enabled': True,
    }).status_code == 200
    assert message(client, '夏令营报名消息', event_id='opted-in').status_code == 200
    hit, = search()
    identifier = hit['url'].partition('alert=')[2].partition('#')[0]
    detail = f'{BASE}/alerts/{identifier}'
    assert client.get(detail, headers=HEADERS).status_code == 200
    monitoring = BASE + '/qq-monitoring'
    assert client.put(monitoring, headers=HEADERS, json={'source': source, 'enabled': False}).status_code == 200
    assert search() == [hit]
    assert client.put(endpoint, headers=HEADERS, json={'state': 'paused'}).status_code == 200
    assert search() == []
    assert client.get(detail, headers=HEADERS).status_code == 404
    assert client.put(monitoring, headers=HEADERS, json={'source': source, 'enabled': True}).status_code == 422
    assert client.put(endpoint, headers=HEADERS, json={'state': 'active'}).status_code == 200
    assert search() == [hit]
    assert message(client, '夏令营暂停回调', event_id='paused').status_code == 200
    assert search() == [hit]

    from baoyan.modules.message_sources.inbox import database

    def paused_rows():
        with database(client.app.state.message_path) as db:
            return db.execute('SELECT count(*) FROM paused_subscriptions WHERE owner=? AND source=?',
                              (user['id'], source)).fetchone()[0]

    assert paused_rows() == 1
    assert client.put(endpoint, headers=HEADERS, json={'state': 'unbound'}).status_code == 200
    assert paused_rows() == 0
    assert search() == []
    assert client.get(detail, headers=HEADERS).status_code == 404
    assert message(client, challenge(client, endpoint)).status_code == 200
    assert client.put(BASE + '/subscriptions', headers=HEADERS, json={
        'source': source, 'keywords': ['夏令营'], 'pause_new': True,
    }).status_code == 200
    assert paused_rows() == 1
    assert event(client, 'GROUP_DEL_ROBOT', timestamp=5000).status_code == 200
    assert paused_rows() == 0
    assert search() == []
    assert client.get(detail, headers=HEADERS).status_code == 404
