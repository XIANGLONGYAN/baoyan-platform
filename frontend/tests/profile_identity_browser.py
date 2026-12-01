"""R2 identity: profile name drives both menu and profile; old account display_name is ignored."""
import gc
import json
import os
from pathlib import Path
import socket
import sys
import threading
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

# Allow lazy modules and account reads to settle on shared development and CI hosts.
expect.set_options(timeout=20000)

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/tests'))
import test_web

PROOF = ROOT / 'var/profile-identity-proof'


def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    checks = []
    with TemporaryDirectory() as folder, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(folder)
        app = create_web_app(Settings(root/'data', 'synthetic-key', collection_enabled=False),
            account_settings=AccountSettings(data_dir=root/'accounts', public_origin=origin),
            frontend_dir=ROOT/'frontend/dist', enqueue=lambda _: None, notice_enqueue=lambda _: None)
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        with patch.object(test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}):
            thread.start()
            try:
                for _ in range(200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin, trust_env=False) as client, sync_playwright() as pw:
                    test_web.signup(client, root/'accounts', 'identity@example.org')
                    # Existing account nickname must never show, even while the profile loads.
                    assert client.patch('/web-api/account/profile', headers=test_web.HEADERS, json={'display_name': '旧称呼不应显示'}).status_code == 200
                    browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440, 390):
                        status = client.get('/web-api/profile-intake', headers=test_web.HEADERS).json()
                        latest = status['latest']
                        if latest:
                            basic = latest['basic']; basic['name'] = ''
                            assert client.put('/web-api/profile-intake/basic', headers=test_web.HEADERS, json=dict(basic=basic, expected_revision=latest['profile_revision'], request_id=str(uuid4()))).status_code == 200
                        with browser.new_context(viewport={'width': width, 'height': 940}) as context:
                            context.add_cookies([dict(name=c.name, value=c.value, domain='127.0.0.1', path='/') for c in client.cookies.jar])
                            page = context.new_page(); page.goto(origin + '/profile')
                            chip = page.locator('.account-chip')
                            expect(chip).to_have_attribute('aria-label', '账号：identity')
                            expect(page.get_by_role('heading', level=1)).to_contain_text('identity')
                            page.get_by_role('button', name='编辑基本情况').click()
                            basic = page.get_by_role('dialog', name='基本情况', exact=True)
                            expect(basic.get_by_label('姓名', exact=True)).to_have_value('')
                            expect(basic.get_by_label('称呼', exact=True)).to_have_count(0)
                            expect(basic.get_by_label('读研入学年份', exact=True)).to_be_visible()
                            basic.get_by_label('姓名', exact=True).fill('【示例】林同学')
                            consent = basic.get_by_role('checkbox', name='同意保存我的个人画像', exact=False)
                            if consent.count(): consent.check()
                            basic.get_by_role('button', name='保存', exact=True).click()
                            expect(page.get_by_role('status')).to_have_text('已保存到个人画像。')
                            expect(chip).to_have_attribute('aria-label', '账号：【示例】林同学')
                            expect(page.get_by_role('heading', level=1)).to_contain_text('【示例】林同学')
                            chip.click()
                            expect(page.locator('.account-menu-panel')).to_contain_text('【示例】林同学')
                            assert '旧称呼不应显示' not in page.locator('body').inner_text()
                            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                            page.screenshot(path=PROOF/f'name-{width}.png', full_page=True)
                            page.reload()
                            expect(chip).to_have_attribute('aria-label', '账号：【示例】林同学')
                            assert client.get('/web-api/account/profile', headers=test_web.HEADERS).json()['display_name'] == '旧称呼不应显示'
                            checks.append(dict(width=width, fallback=True, saved_name=True, nickname_unchanged=True, no_overflow=True))
                    browser.close()
            finally:
                server.should_exit = True; thread.join(10); assert not thread.is_alive(); gc.collect()
    (PROOF/'report.json').write_text(json.dumps({'status': 'passed', 'checks': checks}, ensure_ascii=False, indent=2))
    print(checks)


if __name__ == '__main__': main()
