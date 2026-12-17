"""Windows preview status only. No consumer session or external browser is involved."""
import asyncio
from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest

from baoyan.modules.information_search import diandian
from test_web import HEADERS, web  # noqa: F401


def test_local_refresh_header_is_scoped_to_the_dev_status_post(web):
    client, *_ = web
    path = '/web-api/xhs/connection/status'
    headers = {'Origin': 'http://127.0.0.1:5173', 'Access-Control-Request-Method': 'POST',
               'Access-Control-Request-Headers': 'x-workspace-client, x-workspace-user, x-workspace-local-refresh'}
    response = client.options(path, headers=headers)
    assert response.status_code == 204
    assert 'x-workspace-local-refresh' in response.headers['access-control-allow-headers']
    for invalid in [{'Origin': 'https://invalid.example'}, {'Origin': HEADERS['Origin']},
                    {'Access-Control-Request-Method': 'GET'}]:
        assert client.options(path, headers={**headers, **invalid}).status_code == 403
    assert client.options('/web-api/xhs/connection/qr', headers=headers).status_code == 403


def test_preview_status_refresh_requires_the_active_owner_and_an_explicit_click(web, tmp_path, monkeypatch):
    client, store, _, _, _, user = web
    path = '/web-api/xhs/connection/status'
    capability = '/web-api/information-search/platform-capabilities'
    headers = {**HEADERS, 'X-Workspace-Local-Refresh': '1'}
    root = str(tmp_path / 'authorized')
    monkeypatch.setenv('BAOYAN_LOCAL_DIANDIAN_OWNER', user['id'])
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    monkeypatch.setenv('XHS_DIANDIAN_PROFILE_ROOT', root)
    monkeypatch.delenv('XHS_SESSION_SOCKET', raising=False)
    monkeypatch.setattr(diandian, 'local_profile_root', lambda owner: root if str(owner) == user['id'] else None)
    probe = AsyncMock(return_value='logged_in')
    monkeypatch.setattr(diandian, 'local_profile_status', probe)
    assert client.get(capability, headers=HEADERS).json()['xhs_local_only']
    assert client.post(path, headers=HEADERS).json() == {'status': 'unknown'}
    probe.assert_not_awaited()
    held = store.begin_probe(user['id'])
    try:
        assert client.post(path, headers=headers).status_code == 429
        probe.assert_not_awaited()
    finally:
        store.end_probe(held)
    assert client.post(path, headers=headers).json() == {'status': 'logged_in'}
    probe.assert_awaited_once_with(root, user['id'])
    probe.return_value = 'unknown'
    assert client.post(path, headers=headers).json() == {'status': 'unknown'}
    monkeypatch.delenv('BAOYAN_LOCAL_DIANDIAN_OWNER')
    assert 'xhs_local_only' not in client.get(capability, headers=HEADERS).json()
    assert client.post(path, headers=headers).status_code == 503
    assert probe.await_count == 2


@pytest.mark.skipif(diandian.os.name != 'nt', reason='Windows local owner')
def test_preview_scope_excludes_collector_and_other_accounts(monkeypatch, tmp_path):
    root = str(tmp_path)
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    monkeypatch.setenv('XHS_DIANDIAN_PROFILE_ROOT', root)
    monkeypatch.setenv('BAOYAN_LOCAL_DIANDIAN_OWNER', 'alice')
    monkeypatch.delenv('XHS_SESSION_SOCKET', raising=False)
    assert diandian.local_profile_root('alice') == root
    assert diandian.local_profile_root('bob') is None
    monkeypatch.setenv('XHS_SESSION_SOCKET', 'fixture')
    monkeypatch.setattr(asyncio, 'open_unix_connection', AsyncMock(), raising=False)
    assert diandian.local_profile_root('alice') is None


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['not_present', 'foreign', 'active', 'challenge', 'not_signed_in', 'profile', 'redirect', 'changed'])
async def test_only_fresh_visible_account_on_current_chat_can_confirm(case, monkeypatch, tmp_path):
    root = str(tmp_path)
    directory = diandian.owner_directory(root, 'alice')
    if case != 'not_present':
        directory.mkdir()
    monkeypatch.setattr(diandian, 'local_profile_root', lambda owner: root if owner == 'alice' else None)
    monkeypatch.setattr(diandian, 'authorization_window_open', lambda *_: case == 'active')
    current = AsyncMock(return_value=True)
    monkeypatch.setattr(diandian, 'authorization_state', current)
    site = 'https://www.xiaohongshu.com/ai_chat'
    editor = SimpleNamespace(is_visible=AsyncMock(return_value=case != 'not_signed_in'))
    page = SimpleNamespace(url=site if case != 'redirect' else 'https://www.xiaohongshu.com.example.org/ai_chat',
                           is_closed=lambda: False, close=AsyncMock(), locator=lambda *_: SimpleNamespace(first=editor),
                           goto=AsyncMock(return_value=SimpleNamespace(ok=True)), wait_for_timeout=AsyncMock())
    checks = AsyncMock()
    if case == 'challenge':
        checks.side_effect = diandian.DiandianError('DIANDIAN_VERIFICATION_REQUIRED')
    if case == 'changed':
        checks.side_effect = [None, diandian.DiandianError('DIANDIAN_LOGIN_REQUIRED')]
    monkeypatch.setattr(diandian, 'check_page', checks)
    opened = Mock()

    @asynccontextmanager
    async def context(path, owner, *, profile_only):
        assert profile_only and path == root and owner == 'alice'
        opened()
        yield SimpleNamespace(new_page=AsyncMock(return_value=page))

    monkeypatch.setattr(diandian, 'scheduled_context', context)
    status = await diandian.local_profile_status(root, 'bob' if case == 'foreign' else 'alice')
    assert status == ('logged_in' if case in ('active', 'profile') else 'unknown')
    if case in ('foreign', 'not_present', 'active'):
        opened.assert_not_called()
    else:
        opened.assert_called_once()
        page.close.assert_awaited_once()
