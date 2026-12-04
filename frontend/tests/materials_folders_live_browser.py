"""Real unified-folder API browser journey; requires the matching backend contract.

A separate run against the old backend is covered by materials_hub_browser.py.
All records are fictional. No model or external service is invoked here.
"""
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

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/tests'))
import test_web
from template_fixtures import make_templates
PROOF = Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(ROOT / 'var'))) / 'materials-folders-live-proof'
PRIOR_RECORDS = []


def verify(browser, origin, client, accounts, width):
    test_web.signup(client, accounts, f'folder-ui-{width}@example.org')
    for previous_folder, previous_document in PRIOR_RECORDS:
        assert client.get(f'/web-api/materials/folders/{previous_folder}/items', headers=test_web.HEADERS).status_code == 404
        assert client.get(f'/web-api/materials/documents/{previous_document}', headers=test_web.HEADERS).status_code == 404
    folders = client.get('/web-api/materials/folders', headers=test_web.HEADERS)
    assert folders.status_code == 200, folders.text
    assert len(folders.json()) == 1 and folders.json()[0]['system_key'] == 'documents'
    default_id = folders.json()[0]['id']
    with browser.new_context(viewport={'width': width, 'height': 950}, locale='zh-CN', accept_downloads=True) as context:
        context.add_cookies([dict(name=c.name, value=c.value, domain='127.0.0.1', path='/') for c in client.cookies.jar])
        page = context.new_page(); page.set_default_timeout(30000)
        errors = []; page.on('pageerror', lambda error: errors.append(str(error)))
        main = page.locator('#main-content')
        page.goto(origin + '/files')
        expect(page).to_have_url(origin + '/materials')
        expect(main.get_by_role('heading', name='做好的材料', exact=True)).to_be_visible()
        with page.expect_file_chooser() as chooser: main.get_by_role('button', name='上传材料', exact=True).click()
        chooser.value.set_files({'name': '【示例】原始材料.txt', 'mimeType': 'text/plain', 'buffer': '本人参与文献整理。'.encode()})
        expect(main.get_by_role('button', name='【示例】原始材料.txt', exact=False)).to_be_visible()
        file = client.get('/web-api/materials/files', headers=test_web.HEADERS).json()[0]
        assert file['folder_id'] == default_id
        with page.expect_file_chooser() as chooser: main.get_by_role('button', name='上传材料', exact=True).click()
        chooser.value.set_files({'name': '【示例】原始材料.txt', 'mimeType': 'text/plain', 'buffer': '本人参与文献整理。'.encode()})
        expect(main.get_by_role('status').filter(has_text='正在上传')).to_have_count(0)
        assert len(client.get('/web-api/materials/files', headers=test_web.HEADERS).json()) == 1
        main.get_by_role('button', name='新建文件夹', exact=True).click()
        dialog = page.get_by_role('dialog')
        dialog.get_by_label('文件夹名称').fill('【示例】申请资料')
        dialog.get_by_role('button', name='保存', exact=True).click()
        expect(main.get_by_role('region', name='【示例】申请资料文件夹')).to_be_visible()
        main.get_by_role('button', name='重命名【示例】申请资料文件夹').click()
        dialog.get_by_label('文件夹名称').fill('【示例】待提交')
        dialog.get_by_role('button', name='保存', exact=True).click()
        folder = main.get_by_role('region', name='【示例】待提交文件夹')
        expect(folder).to_be_visible()
        custom = next(f for f in client.get('/web-api/materials/folders', headers=test_web.HEADERS).json() if f['system_key'] is None)
        with page.expect_file_chooser() as chooser: folder.get_by_role('button', name='上传到【示例】待提交').click()
        chooser.value.set_files({'name': '【示例】要求.txt', 'mimeType': 'text/plain', 'buffer': b'Word document and original transcript.'})
        expect(folder.get_by_role('button', name='【示例】要求.txt', exact=False)).to_be_visible()
        main.get_by_role('button', name='开始制作', exact=True).click()
        main.get_by_label('保存到').select_option(custom['id'])
        main.get_by_role('button', name='手动新建', exact=True).click()
        expect(folder.locator('.material-highlight a')).to_be_visible()
        expect(main.get_by_role('heading', name='开始制作', exact=True)).to_have_count(0)
        items = client.get(f"/web-api/materials/folders/{custom['id']}/items", headers=test_web.HEADERS).json()
        assert {item['kind'] for item in items} == {'file', 'document'}
        assert [item['updated_at'] for item in items] == sorted([item['updated_at'] for item in items], reverse=True)
        doc = next(item for item in items if item['kind'] == 'document')
        raw = next(item for item in items if item['kind'] == 'file')
        before = client.get(f"/web-api/materials/files/{raw['id']}/download", headers=test_web.HEADERS).content
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=PROOF/f'{width}-mixed-folder.png', full_page=True)
        main.get_by_role('button', name='删除【示例】待提交文件夹').click()
        expect(dialog).to_contain_text('里面的文件和材料都会移到「做好的材料」')
        dialog.get_by_role('button', name='确认删除', exact=True).click()
        expect(main.get_by_role('region', name='【示例】待提交文件夹')).to_have_count(0)
        finished = main.get_by_role('region', name='做好的材料文件夹')
        expect(finished.get_by_role('button', name='【示例】要求.txt', exact=False)).to_be_visible()
        expect(finished.get_by_role('link', name='简历', exact=False)).to_be_visible()
        final = client.get(f'/web-api/materials/folders/{default_id}/items', headers=test_web.HEADERS).json()
        assert {item['id'] for item in items} <= {item['id'] for item in final}
        assert client.get(f"/web-api/materials/documents/{doc['id']}", headers=test_web.HEADERS).json()['folder_id'] == default_id
        assert client.get(f"/web-api/materials/files/{raw['id']}/download", headers=test_web.HEADERS).content == before
        finished.get_by_role('button', name='【示例】要求.txt', exact=False).click()
        expect(dialog).to_contain_text('Word document and original transcript.')
        with page.expect_download() as download: dialog.get_by_role('link', name='下载文件').click()
        download.value.save_as(PROOF/f'{width}-download.txt')
        assert (PROOF/f'{width}-download.txt').read_bytes() == before
        assert not errors, errors
        PRIOR_RECORDS.append((default_id, doc['id']))
        return dict(width=width, owner_isolation=bool(width == 390), upload_idempotency=True, real_folder_api=True, default_upload=True, folder_upload=True, manual_resume=True, mixed_order=True, rename=True, safe_delete=True, file_bytes_preserved=True)


def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    with TemporaryDirectory() as folder, socket.socket() as listener:
        root = Path(folder); templates = make_templates(root/'templates')
        listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        with patch.dict(os.environ, {'BAOYAN_TEMPLATE_ROOT': str(templates)}), patch.object(test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}):
            app = create_web_app(Settings(root/'data', 'folder-fixture', collection_enabled=False), account_settings=AccountSettings(data_dir=root/'accounts', public_origin=origin), frontend_dir=ROOT/'frontend/dist', enqueue=lambda _: None, notice_enqueue=lambda _: None)
            server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
            thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True); thread.start()
            try:
                for _ in range(600):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin, trust_env=False, timeout=30) as client, sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'))
                    checks = [verify(browser, origin, client, root/'accounts', width) for width in (1440, 390)]
                    browser.close()
            finally:
                server.should_exit = True; thread.join(20); assert not thread.is_alive(); gc.collect()
    (PROOF/'report.json').write_text(json.dumps(dict(status='passed', checks=checks), ensure_ascii=False, indent=2))
    print(checks)


if __name__ == '__main__': main()
