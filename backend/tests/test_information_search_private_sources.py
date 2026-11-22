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
