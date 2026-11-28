"""Files at 1440/390: real owner-scoped API/SQLite, synthetic fixtures, no model/network."""
import gc
import json
import os
import socket
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from profile_browser import call, confirm, image_bytes, no_overflow, open_page, record_put, status, STUDENT, test_web

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / 'var/files-proof'


def journey(browser, origin, client, width):
    confirm(client, STUDENT)
    file = call(client, 'POST', '/materials/files', files={'file': ('【示例】获奖证书.png', image_bytes(), 'image/png')}, data={'category': 'award_certificate'})
    for category, name in [('transcript', '成绩单'), ('language_score', '英语成绩'), ('resume', '简历'), ('other', '其他文件')]:
        call(client, 'POST', '/materials/files', files={'file': ('【示例】' + name + '.txt', name.encode(), 'text/plain')}, data={'category': category})
    documents = [call(client, 'POST', '/materials/documents', json={'kind': kind, 'title': title, 'body': '【示例】材料正文'}) for kind, title in
                 [('resume', '【示例】做好的简历'), ('presentation', '【示例】旧文字提纲'), ('statement', '【示例】个人陈述')]]
    documents.append(call(client, 'POST', '/materials/ppt', json={'request_id': str(uuid4()), 'title': '【示例】做好的PPT', 'template': 'ppt-classic'}))
    package = call(client, 'POST', '/materials/packages', json={'request_id': str(uuid4()), 'title': '【示例】旧材料包', 'target': '', 'confirmed': True,
        'items': [{'source': 'file', 'id': file['id'], 'sha256': file['sha256']}]})
    record = next(r for r in status(client)['latest']['resume_records'] if r['category'] == 'competition')
    record['file_ids'] = [file['id']]; record_put(client, record)
    context, page = open_page(browser, client, width)
    with context:
        # Native forms require analysis owned by M; R3 submission_package is also
        # supplied by M. Their list/deep-link contracts use fixtures, without a model.
        submission = {'id': str(uuid4()), 'kind': 'submission_package', 'title': '【示例】提交文件包', 'updated_at': '2026-11-28T08:00:00Z', 'revision': 1, 'reviewed': False, 'template': None, 'application_id': None, 'profile_revision': None}
        form = {**submission, 'id': str(uuid4()), 'kind': 'application_form', 'title': '【示例】申请表'}
        def list_with_submission(route):
            response = route.fetch()
            route.fulfill(response=response, json=response.json() + [form, submission])
        page.route('**/web-api/materials/documents', list_with_submission)
        page.goto(origin + '/files')
        expect(page.get_by_role('heading', level=1)).to_contain_text('文件夹')
        tabs = page.get_by_role('navigation', name='我的资料内的功能')
        expect(tabs.get_by_role('link')).to_have_text(['入门问卷', '个人画像', '材料制作', '文件夹'])
        expect(tabs.get_by_role('link', name='文件夹')).to_have_attribute('aria-current', 'page')
        for group in ['做好的材料', '获奖证书', '成绩与排名', '语言成绩', '简历', '其他']:
            expect(page.get_by_role('region', name=group, exact=True)).to_be_visible()
        for document in [*documents, form, submission]:
            link = page.get_by_role('link', name=document['title'], exact=False)
            expect(link).to_have_attribute('href', '/materials?document=' + document['id'])
            expect(link.locator('time')).to_be_visible()
        expect(page.get_by_role('region', name='做好的材料')).to_contain_text('PPT')
        expect(page.get_by_role('region', name='做好的材料')).to_contain_text('介绍与答辩提纲')
        expect(page.get_by_role('region', name='做好的材料')).to_contain_text('提交文件包')
        # The independently owned material editor guarantees all kinds open at these links.
        page.get_by_role('link', name='【示例】个人陈述', exact=False).click()
        expect(page).to_have_url(origin + '/materials?document=' + next(d['id'] for d in documents if d['kind'] == 'statement'))
        page.goto(origin + '/files')
        proof = page.get_by_role('article', name=file['filename'], exact=True)
        expect(proof.get_by_role('img')).to_be_visible()
        no_overflow(page); page.screenshot(path=PROOF / f'groups-{width}.png', full_page=True)
        # A linked proof cannot be deleted. Unlink in the profile editor, then delete succeeds.
        proof.get_by_role('button', name='删除', exact=True).click()
        expect(page.get_by_role('alert')).to_contain_text('先在履历中解除关联')
        assert any(f['id'] == file['id'] for f in call(client, 'GET', '/materials/files'))
        page.goto(origin + '/profile')
        card = page.get_by_role('region', name='竞赛获奖', exact=True).get_by_role('article', name=record['name'], exact=True)
        card.get_by_role('button', name='编辑', exact=True).click()
        editor = page.get_by_role('dialog', name='编辑履历', exact=True)
        editor.get_by_role('checkbox', name=file['filename'], exact=True).uncheck()
        editor.get_by_role('button', name='保存', exact=True).click()
        expect(editor).to_be_hidden()
        page.goto(origin + '/files')
        proof.get_by_role('button', name='删除', exact=True).click()
        expect(proof).to_have_count(0)
        # Upload, recategorize, then use a real drop event to add another file.
        page.get_by_label('上传类别', exact=True).select_option('other')
        page.get_by_label('上传证明文件', exact=True).set_input_files({'name': '【示例】待分类.txt', 'mimeType': 'text/plain', 'buffer': '【示例】上传内容'.encode()})
        uploaded = page.get_by_role('article', name='【示例】待分类.txt', exact=True)
        expect(uploaded).to_be_visible()
        uploaded.get_by_label('分类【示例】待分类.txt', exact=True).select_option('transcript')
        expect(page.get_by_role('region', name='成绩与排名', exact=True).get_by_role('article', name='【示例】待分类.txt', exact=True)).to_be_visible()
        transfer = page.evaluate_handle("() => { const d = new DataTransfer(); d.items.add(new File(['example'], '【示例】拖拽文件.txt', {type:'text/plain'})); return d; }")
        page.get_by_label('拖拽上传文件', exact=True).dispatch_event('drop', {'dataTransfer': transfer})
        expect(page.get_by_role('article', name='【示例】拖拽文件.txt', exact=True)).to_be_visible()
        legacy = page.get_by_role('region', name='以前的材料包')
        expect(legacy).to_contain_text('【示例】旧材料包')
        with page.expect_download() as downloading:
            legacy.get_by_role('button', name='下载', exact=True).click()
        assert downloading.value.suggested_filename == '【示例】旧材料包.zip'
        downloaded = Path(os.environ['TMPDIR']) / f'legacy-package-{width}.zip'
        downloading.value.save_as(downloaded)
        assert downloaded.read_bytes().startswith(b'PK')
        no_overflow(page); page.screenshot(path=PROOF / f'changed-{width}.png', full_page=True)
    return {'width': width, 'groups': 6, 'document_links': len(documents) + 2, 'upload_and_drop': True, 'reclassified': True, 'unlink_required': True, 'legacy_download': package['id'], 'no_overflow': True}


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(directory)
        app = create_web_app(Settings(root/'data', 'test-server-key', collection_enabled=False), account_settings=AccountSettings(data_dir=root/'accounts', public_origin=origin),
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
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440, 390):
                        with httpx.Client(base_url=origin, trust_env=False) as client:
                            test_web.signup(client, root/'accounts', f'files-{width}@example.org')
                            report['checks'].append(journey(browser, origin, client, width))
                    browser.close()
            finally:
                server.should_exit = True; thread.join(10); assert not thread.is_alive(); gc.collect()


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    report = {'status': 'failed', 'checks': [], 'scope': 'Built app; real account-scoped API/SQLite; fictional data; no model/network.'}
    try:
        main(); report['status'] = 'passed'
    finally:
        (PROOF/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(report, flush=True)
