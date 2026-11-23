import hashlib
import json
from types import SimpleNamespace

import pytest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from baoyan.modules.message_sources import bindings
from test_web import HEADERS, signup, web

BASE = '/web-api/information-messages'
CONNECT = BASE + '/qq/connections'
GROUP = 'pilot-1'
OTHER_GROUP = 'pilot-2'
SECRET = b's' * 32


def configure(monkeypatch):
    monkeypatch.setenv('BAOYAN_QQ_APP_ID', 'app')
    monkeypatch.setenv('BAOYAN_QQ_SECRET', 's')
    monkeypatch.setenv('BAOYAN_QQ_PILOT_GROUPS', json.dumps({GROUP: '试点一', OTHER_GROUP: '试点二'}))
    monkeypatch.setenv('BAOYAN_QQ_BOT_CARD_URL', 'https://qun.qq.com/team-robot')
    return CONNECT + '/' + bindings.group_code(GROUP)


def event(client, kind, group=GROUP, signed=True, **data):
    body = json.dumps({'op': 0, 't': kind, 'd': {'group_openid': group, **data}}).encode()
    headers = {'x-bot-appid': 'app', 'x-signature-timestamp': '123'}
    if signed:
        headers['x-signature-ed25519'] = Ed25519PrivateKey.from_private_bytes(SECRET).sign(b'123' + body).hex()
    return client.post('/qq/events', content=body, headers=headers)


def message(client, content, role='admin', member='a', group=GROUP, signed=True, event_id='msg'):
    author = {'member_openid': member}
    if role:
        author['member_role'] = role
    return event(client, 'GROUP_AT_MESSAGE_CREATE', group, signed, author=author, content=content, id=event_id)


def state(client):
    return client.get(CONNECT, headers=HEADERS).json()['groups'][0]


def alerts(client):
    return client.get(BASE + '/alerts', headers=HEADERS).json()['items']


def challenge(client, endpoint, kind='bind'):
    response = client.post(endpoint + '/challenge', headers=HEADERS, json={'kind': kind})
    assert response.status_code == 200, response.text
    return response.json()['command']


def test_signed_qq_binding_is_owner_group_role_and_challenge_bound(web, monkeypatch):
    client, _, _, _, accounts, current = web
    endpoint = configure(monkeypatch)
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', json.dumps({current['id']: [GROUP]}))
    assert client.get(CONNECT, headers=HEADERS).json()['enabled']
    assert state(client)['state'] == 'unbound'
    assert GROUP not in client.get(CONNECT, headers=HEADERS).text
    assert 'qq:' + GROUP not in client.get(BASE + '/sources', headers=HEADERS).json()['available']
    issued = challenge(client, endpoint)
    assert issued not in client.get(CONNECT, headers=HEADERS).text

    assert message(client, issued, signed=False).status_code == 403
    assert message(client, issued, group=OTHER_GROUP).status_code == 200
    assert state(client)['state'] == 'unbound'
    assert message(client, issued, role=None).status_code == 200
    assert state(client)['pending']['failure'] == 'role_unavailable'
    assert message(client, issued, role='member').status_code == 200
    assert state(client)['pending']['failure'] == 'administrator_required'
    assert message(client, issued).status_code == 200
    assert message(client, issued).status_code == 200
    assert state(client)['state'] == 'active' and state(client)['pending'] is None
    assert client.put(BASE + '/subscriptions', headers=HEADERS, json={
        'source': 'qq:' + GROUP, 'keywords': ['夏令营'],
    }).status_code == 200
    for _ in range(2):
        assert message(client, '合成夏令营报名通知').status_code == 200
    rows = alerts(client)
    assert len(rows) == 1 and rows[0]['content'] == '合成夏令营报名通知'
    old = rows[0]['id']
    test = challenge(client, endpoint, kind='test')
    assert message(client, test, member='different-admin').status_code == 200
    assert state(client)['pending']['failure'] == 'different_administrator'
    assert state(client)['last_test_at'] is None
    assert message(client, test).status_code == 200
    assert state(client)['last_test_at'] and state(client)['pending'] is None
    assert len(alerts(client)) == 1

    assert client.put(endpoint, headers=HEADERS, json={'state': 'paused'}).status_code == 200
    assert message(client, '合成夏令营第二条', event_id='paused-event').status_code == 200
    assert alerts(client) == []
    assert client.put(endpoint, headers=HEADERS, json={'state': 'active'}).status_code == 200
    assert len(alerts(client)) == 1
    assert client.put(endpoint, headers=HEADERS, json={'state': 'unbound'}).status_code == 200
    assert alerts(client) == []
    assert client.post(f'{BASE}/alerts/{old}/read', headers=HEADERS).status_code == 404
    assert message(client, issued).status_code == 200
    assert state(client)['state'] == 'unbound'

    issued = challenge(client, endpoint)
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.get(CONNECT, headers=HEADERS).status_code == 401
    signup(client, accounts, 'different-binding@example.com')
    assert client.put(endpoint, headers=HEADERS, json={'state': 'active', 'command': issued}).status_code == 422
    assert message(client, issued).status_code == 200
    assert state(client)['state'] == 'unbound'
    assert alerts(client) == []
    assert client.post(f'{BASE}/alerts/{old}/read', headers=HEADERS).status_code == 404


def test_expiry_departure_and_legacy_env_fail_closed(web, monkeypatch):
    client, _, _, _, _, current = web
    endpoint = configure(monkeypatch)
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', json.dumps({current['id']: [GROUP, 'legacy']}))
    clock = [1000]
    monkeypatch.setattr(bindings, 'time', SimpleNamespace(time=lambda: clock[0]))
    expired = challenge(client, endpoint)
    clock[0] += bindings.CODE_LIFETIME + 1
    assert message(client, expired).status_code == 200
    assert state(client)['state'] == 'unbound'
    assert message(client, challenge(client, endpoint), role='owner').status_code == 200
    assert state(client)['state'] == 'active'
    assert 'qq:legacy' in client.get(BASE + '/sources', headers=HEADERS).json()['available']

    assert event(client, 'GROUP_DEL_ROBOT', timestamp=4000).status_code == 200
    assert state(client)['state'] == 'departed'
    assert client.post(endpoint + '/challenge', headers=HEADERS, json={'kind': 'bind'}).status_code == 409
    assert event(client, 'GROUP_ADD_ROBOT', timestamp=3000).status_code == 200
    assert state(client)['state'] == 'departed'
    assert event(client, 'GROUP_ADD_ROBOT', timestamp=5000).status_code == 200
    assert state(client)['state'] == 'unbound'
    assert 'qq:' + GROUP not in client.get(BASE + '/sources', headers=HEADERS).json()['available']
    assert message(client, challenge(client, endpoint)).status_code == 200
    assert event(client, 'GROUP_DEL_ROBOT', timestamp=4000).status_code == 200
    assert state(client)['state'] == 'active'

    assert event(client, 'GROUP_DEL_ROBOT', 'legacy', timestamp=4000).status_code == 200
    assert event(client, 'GROUP_ADD_ROBOT', 'legacy', timestamp=5000).status_code == 200
    assert 'qq:legacy' not in client.get(BASE + '/sources', headers=HEADERS).json()['available']


def test_unapproved_challenge_keeps_legacy_access_if_pilot_config_is_removed(web, monkeypatch):
    client, _, _, _, _, current = web
    endpoint = configure(monkeypatch)
    monkeypatch.setenv('BAOYAN_QQ_GROUPS', json.dumps({current['id']: [GROUP]}))
    first = challenge(client, endpoint)
    assert message(client, first, signed=False).status_code == 403
    assert message(client, first, role='member').status_code == 200
    assert state(client)['state'] == 'unbound'
    challenge(client, endpoint)
    monkeypatch.setenv('BAOYAN_QQ_PILOT_GROUPS', '{}')
    assert 'qq:' + GROUP in client.get(BASE + '/sources', headers=HEADERS).json()['available']


def test_group_number_request_is_private_and_needs_verified_mapping_and_admin(web, monkeypatch):
    client, _, _, _, accounts, current = web
    endpoint = configure(monkeypatch)
    request_url = BASE + '/qq/group-requests'
    number = '12345678'
    pending = client.post(request_url, headers=HEADERS, json={'number': number}).json()['requests']
    assert pending == [{'number': number, 'code': None, 'failure': None}]
    assert client.post(request_url, headers=HEADERS, json={'number': number}).json()['requests'] == pending
    issued = client.post(f'{request_url}/{number}/challenge', headers=HEADERS).json()['command']
    assert message(client, issued).status_code == 200
    assert state(client)['state'] == 'unbound'
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', json.dumps({number: GROUP}))
    assert message(client, issued, group=OTHER_GROUP).status_code == 200
    assert message(client, issued, signed=False).status_code == 403
    assert message(client, issued, role='member').status_code == 200
    assert state(client)['state'] == 'unbound'
    assert message(client, issued).status_code == 200
    assert state(client)['monitoring'] and state(client)['rules']['mode'] == 'default'
    assert state(client)['full_state'] == 'mentions_only'
    client.post(request_url, headers=HEADERS, json={'number': '98765432'})
    assert len(client.get(CONNECT, headers=HEADERS).json()['requests']) == 2
    assert message(client, '请问什么时候报名？', event_id='question').status_code == 200
    assert message(client, '今天的材料真难', event_id='chat').status_code == 200
    assert not alerts(client)
    assert message(client, '报名通知：请于周一提交材料', event_id='notice').status_code == 200
    assert len(alerts(client)) == 1
    monkeypatch.setenv('BAOYAN_QQ_FULL_MESSAGE_GROUPS', json.dumps([GROUP]))
    assert state(client)['full_state'] == 'awaiting_event'
    for _ in range(2):
        assert event(client, 'GROUP_MESSAGE_CREATE', id='full', content='材料提交截止时间调整至周二',
                     author={'member_openid': 'teacher'}).status_code == 200
    assert len(alerts(client)) == 2
    assert state(client)['full_state'] == 'verified'
    assert client.put(endpoint, headers=HEADERS, json={'state': 'paused'}).status_code == 200
    message(client, '复试通知，明天参加', event_id='paused')
    assert client.put(endpoint, headers=HEADERS, json={'state': 'active'}).status_code == 200
    assert len(alerts(client)) == 2
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'qq-rules-other@example.com')
    assert not client.get(CONNECT, headers=HEADERS).json()['requests']
    assert state(client)['full_state'] == 'awaiting_event'
    assert client.put(endpoint + '/rules', headers=HEADERS, json={'mode': 'custom', 'includes': ['面试']}).status_code == 409
    client.post(request_url, headers=HEADERS, json={'number': number})
    assert message(client, challenge(client, endpoint)).status_code == 200
    assert client.put(endpoint + '/rules', headers=HEADERS, json={
        'mode': 'custom', 'includes': ['讲座'], 'excludes': ['广告'], 'targets': ['计算机学院'],
    }).status_code == 200
    message(client, '计算机学院讲座通知', event_id='special')
    message(client, '计算机学院讲座广告', event_id='excluded')
    message(client, '软件学院讲座通知', event_id='later')
    assert [row['target_match'] for row in alerts(client)] == ['计算机学院', '']
    from baoyan.modules.message_sources.inbox import database
    with database(client.app.state.message_path) as db:
        stored = {r[0] for r in db.execute('SELECT event FROM alerts WHERE owner=?', (current['id'],))}
    assert stored == {'notice', 'full'}
    client.put(endpoint, headers=HEADERS, json={'state': 'unbound'})
    assert message(client, issued).status_code == 200
    assert state(client)['state'] == 'unbound'
    assert not client.get(CONNECT, headers=HEADERS).json()['requests']


def test_default_requires_actionable_evidence_and_custom_terms_take_precedence():
    from baoyan.modules.message_sources.qq_subscriptions import matches
    default = {'mode': 'default', 'includes': [], 'excludes': [], 'targets': []}
    for chat in ['我今天已经报名啦，哈哈', '报名好麻烦', '请问复试几号开始？', '这材料好难']:
        assert not matches(default, chat)
    for notice in ['报名时间调整至周三', '材料须于明天上传', '复试名单已公布', '请尽快报名']:
        assert matches(default, notice)
    custom = {**default, 'mode': 'custom', 'includes': ['报名'], 'excludes': ['广告']}
    assert matches(custom, '报名好麻烦') and matches(custom, '请问如何报名？')
    assert not matches(custom, '报名广告')


def test_second_verified_group_keeps_first_group_rules_and_pause_state(web, monkeypatch):
    client, *_ = web
    first = configure(monkeypatch)
    second = CONNECT + '/' + bindings.group_code(OTHER_GROUP)
    mapping = {'111110': GROUP, '222220': OTHER_GROUP}
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', json.dumps(mapping))
    for number, group in mapping.items():
        client.post(BASE + '/qq/group-requests', headers=HEADERS, json={'number': number}).raise_for_status()
        url = BASE + '/qq/group-requests/' + number + '/challenge'
        issued = client.post(url, headers=HEADERS).json()['command']
        message(client, issued, group=group)
        if group == GROUP:
            client.put(first + '/rules', headers=HEADERS, json={'mode': 'custom', 'includes': ['英语']}).raise_for_status()
            client.put(first, headers=HEADERS, json={'state': 'paused'}).raise_for_status()
    active, other = client.get(CONNECT, headers=HEADERS).json()['groups']
    assert active['state'] == 'paused' and active['rules']['includes'] == ['英语']
    assert other['state'] == 'active' and other['rules']['mode'] == 'default'
    message(client, '英语复试通知', group=GROUP, event_id='one')
    message(client, '复试名单公布', group=OTHER_GROUP, event_id='two')
    assert [row['event'] for row in alerts(client)] == ['two']
    client.put(second, headers=HEADERS, json={'state': 'unbound'}).raise_for_status()
    assert len(client.get(CONNECT, headers=HEADERS).json()['requests']) == 1
    client.put(first, headers=HEADERS, json={'state': 'active'}).raise_for_status()
    message(client, '英语复试通知', group=GROUP, event_id='three')
    assert [row['event'] for row in alerts(client)] == ['three']

@pytest.mark.parametrize('bad_mapping', ['{', json.dumps({'111110':GROUP, '222220':GROUP})])
@pytest.mark.parametrize('legacy', [False, True])
def test_unbind_survives_invalid_number_mapping(web, monkeypatch, bad_mapping, legacy):
    from baoyan.modules.message_sources.inbox import database
    client, _, _, _, _, owner = web
    endpoint = configure(monkeypatch)
    mapping = json.dumps({'111110': GROUP, '222220': OTHER_GROUP})
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', mapping)
    def issue(number):
        client.post(BASE+'/qq/group-requests', headers=HEADERS, json={'number':number}).raise_for_status()
        return client.post(BASE+f'/qq/group-requests/{number}/challenge', headers=HEADERS).json()['command']
    message(client, issue('111110')).raise_for_status()
    message(client, '报名通知：请于周一提交材料', event_id='before').raise_for_status()
    old, = alerts(client)
    stale = issue('111110')
    unrelated = issue('222220')
    if legacy:
        with database(client.app.state.message_path) as db:
            db.execute('DELETE FROM qq_bound_numbers WHERE owner=?', (owner['id'],))
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', bad_mapping)
    assert state(client)['state'] == 'active'
    response = client.put(endpoint, headers=HEADERS, json={'state':'unbound'})
    assert response.status_code == 200 and response.json()['groups'][0]['state']=='unbound'
    assert client.get(BASE+'/alerts/'+str(old['id']),headers=HEADERS).status_code == 404
    message(client, '报名通知：请于周二提交材料', event_id='after').raise_for_status()
    assert not alerts(client)
    with database(client.app.state.message_path) as db:
        assert [row[0] for row in db.execute('SELECT event FROM alerts WHERE owner=?',(owner['id'],))] == ['before']
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', mapping)
    message(client, stale).raise_for_status()
    assert state(client)['state'] == 'unbound'
    message(client, unrelated, group=OTHER_GROUP).raise_for_status()
    assert client.get(CONNECT, headers=HEADERS).json()['groups'][1]['state']=='active'


@pytest.mark.parametrize('legacy', [False, True])
def test_departure_retires_handoffs_for_only_that_group_with_invalid_mapping(web, monkeypatch, legacy):
    from baoyan.modules.message_sources.inbox import database

    client, *_ = web
    configure(monkeypatch)
    mapping = json.dumps({'111110': GROUP, '222220': OTHER_GROUP})
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', mapping)

    def issue(number):
        client.post(BASE + '/qq/group-requests', headers=HEADERS, json={'number': number}).raise_for_status()
        result = client.post(BASE + f'/qq/group-requests/{number}/challenge', headers=HEADERS)
        result.raise_for_status()
        return result.json()['command']

    stale = issue('111110')
    other = issue('222220')
    if legacy:
        token = stale.removeprefix('/connect ')
        with database(client.app.state.message_path) as db:
            db.execute('DELETE FROM qq_handoff_issues WHERE digest=?',
                       (hashlib.sha256(token.encode()).hexdigest(),))
        message(client, stale).raise_for_status()
        assert state(client)['state'] == 'unbound'
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', '{')
    event(client, 'GROUP_DEL_ROBOT', timestamp=4000).raise_for_status()
    assert state(client)['state'] == 'departed'
    monkeypatch.setenv('BAOYAN_QQ_VERIFIED_GROUP_NUMBERS', mapping)
    event(client, 'GROUP_ADD_ROBOT', timestamp=5000).raise_for_status()
    message(client, stale).raise_for_status()
    assert state(client)['state'] == 'unbound'
    message(client, '报名通知：请于周一提交材料', event_id='rejected').raise_for_status()
    assert not alerts(client)

    message(client, other, group=OTHER_GROUP).raise_for_status()
    assert client.get(CONNECT, headers=HEADERS).json()['groups'][1]['state'] == 'active'
    fresh = issue('111110')
    event(client, 'GROUP_DEL_ROBOT', timestamp=4000).raise_for_status()
    message(client, fresh).raise_for_status()
    assert state(client)['state'] == 'active'
    message(client, '报名通知：请于周二提交材料', event_id='approved').raise_for_status()
    assert [alert['event'] for alert in alerts(client)] == ['approved']

    event(client, 'GROUP_DEL_ROBOT', timestamp=6000).raise_for_status()
    issued_after_departure = issue('111110')
    event(client, 'GROUP_DEL_ROBOT', timestamp=6000).raise_for_status()
    event(client, 'GROUP_ADD_ROBOT', timestamp=7000).raise_for_status()
    message(client, issued_after_departure).raise_for_status()
    assert state(client)['state'] == 'active'
    assert client.get(CONNECT, headers=HEADERS).json()['groups'][1]['state'] == 'active'
