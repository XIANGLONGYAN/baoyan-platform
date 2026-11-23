from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
import pytest

from baoyan.modules.message_sources import identity

BASE = '/web-api/message-identities'


@pytest.fixture
def service(tmp_path, monkeypatch):
    owner = ['first']
    app = FastAPI()
    app.include_router(identity.create_router(tmp_path/'sources.db', lambda: owner[0], 'https://work.example'))
    for prefix in identity.PREFIX.values():
        monkeypatch.setenv(prefix+'_APP_ID', 'website')
        monkeypatch.setenv(prefix+'_APP_SECRET', 'test-only-secret')
    return TestClient(app), owner


def begin(client, provider):
    url = client.post(f'{BASE}/{provider}/start').json()['url']
    params = parse_qs(urlsplit(url).query)
    assert params['redirect_uri'] == [f'https://work.example/connect-source/{provider}']
    assert 'test-only-secret' not in url
    return {'state': params['state'][0], 'code': 'sample-code'}


@pytest.mark.parametrize('provider', ['qq', 'wechat'])
def test_authorize_once_and_reopen_with_owner_bound_state(service, monkeypatch, provider):
    client, owner = service
    body = begin(client, provider)
    calls = []

    def fake(host, path, params):
        calls.append(path)
        if path == '/oauth2.0/me':
            return {'openid': 'user-123', 'client_id': 'website'}
        return {'access_token': 'token', 'openid': 'user-123'}
    monkeypatch.setattr(identity, 'provider_json', fake)
    finish = f'{BASE}/{provider}/finish'
    owner[0] = 'second'
    assert client.post(finish, json=body).status_code == 409
    assert not calls
    owner[0] = 'first'
    assert client.post(finish, json=body).json()['linked']
    assert client.post(finish, json=body).status_code == 409
    assert len(calls) == (2 if provider == 'qq' else 1)
    assert next(i for i in client.get(BASE).json() if i['provider'] == provider)['linked']
    owner[0] = 'second'
    assert not any(i['linked'] for i in client.get(BASE).json())
    assert client.post(finish, json=begin(client, provider)).status_code == 409
    owner[0] = 'first'
    pending = begin(client, provider)
    assert client.delete(f'{BASE}/{provider}').status_code == 204
    assert client.post(finish, json=pending).status_code == 409
    assert not any(i['linked'] for i in client.get(BASE).json())


def test_stale_request_or_provider_error_never_links(service, monkeypatch):
    client, _ = service
    first = begin(client, 'qq')
    current = begin(client, 'qq')
    monkeypatch.setattr(identity, 'provider_json', lambda *args: {'error': 'denied'})
    assert client.post(BASE+'/qq/finish', json=first).status_code == 409
    assert client.post(BASE+'/qq/finish', json=current).status_code == 502
    assert not any(i['linked'] for i in client.get(BASE).json())
    monkeypatch.delenv('BAOYAN_QQ_CONNECT_APP_SECRET')
    assert client.post(BASE+'/qq/start').status_code == 503
    assert client.get(BASE).json()[0]['configured'] is False


def test_unlink_while_exchanging_invalidates_inflight_authorization(service, monkeypatch):
    client, _ = service

    def unlink(*args):
        assert client.delete(BASE+'/wechat').status_code == 204
        return 'synthetic-subject'

    monkeypatch.setattr(identity, 'subject_from_code', unlink)
    assert client.post(BASE+'/wechat/finish', json=begin(client, 'wechat')).status_code == 409
    assert not any(i['linked'] for i in client.get(BASE).json())


def test_changed_website_app_requires_fresh_authorization(service, monkeypatch):
    client, _ = service
    monkeypatch.setattr(identity, 'subject_from_code', lambda *args: 'subject')
    assert client.post(BASE+'/qq/finish', json=begin(client,'qq')).status_code == 200
    pending = begin(client,'qq')
    monkeypatch.setenv('BAOYAN_QQ_CONNECT_APP_ID','replacement')
    assert not client.get(BASE).json()[0]['linked']
    assert client.post(BASE+'/qq/finish', json=pending).status_code == 409
    assert client.post(BASE+'/qq/finish', json=begin(client,'qq')).status_code == 200
    assert client.get(BASE).json()[0]['linked']

def test_workbench_cookie_owns_authorization_after_account_switch(tmp_path, monkeypatch):
    import test_web
    from baoyan.accounts import AccountSettings
    from baoyan.modules.xiaohongshu.settings import Settings
    from baoyan.web import create_web_app

    origin = 'https://127.0.0.1:18080'
    headers = {'Origin': origin, 'X-Workspace-Client': 'web'}
    monkeypatch.setattr(test_web, 'HEADERS', headers)
    monkeypatch.setenv('BAOYAN_WECHAT_OPEN_APP_ID','website')
    monkeypatch.setenv('BAOYAN_WECHAT_OPEN_APP_SECRET','test-only-secret')
    monkeypatch.setattr(identity, 'subject_from_code', lambda *args: 'opaque-subject')
    app = create_web_app(Settings(tmp_path/'data', test_web.KEY),
                         account_settings=AccountSettings(tmp_path/'accounts', public_origin=origin))
    with TestClient(app, base_url=origin, client=('127.0.0.1',12345)) as client:
        assert client.get(BASE,headers=headers).status_code == 401
        test_web.signup(client,tmp_path/'accounts')
        url = client.post(BASE+'/wechat/start',headers=headers).json()['url']
        body = {'state':parse_qs(urlsplit(url).query)['state'][0], 'code':'trial'}
        client.post('/web-api/auth/logout',headers=headers)
        test_web.signup(client,tmp_path/'accounts','second@example.com')
        assert client.post(BASE+'/wechat/finish',headers=headers,json=body).status_code == 409
        client.post('/web-api/auth/logout',headers=headers)
        assert client.post('/web-api/auth/login',headers=headers,
                           data={'username':'first@example.com','password':test_web.PASSWORD}).status_code == 204
        assert client.post(BASE+'/wechat/finish',headers=headers,json=body).json()['linked']
