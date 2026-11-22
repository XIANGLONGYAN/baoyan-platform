import json
from types import SimpleNamespace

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
