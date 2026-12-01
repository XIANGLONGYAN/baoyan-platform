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
from profile_browser import call, confirm, image_bytes, no_overflow, open_page, record_put, status, STUDENT, test_web, certificate_model, certificates, model_calls

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / 'var/files-proof'


def journey(browser, origin, client, width):
    confirm(client, STUDENT)
    fids = {f['system_key']: f['id'] for f in call(client, 'GET', '/materials/files/folders')}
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
    measurements = []
    with context:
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
        expect(page.get_by_label('上传文件夹', exact=True)).to_have_value('')
        expect(page.get_by_role('button', name='上传简历', exact=True)).to_have_count(0)
        expect(page.locator('.files-folder')).to_have_count(7)
        for group in ['做好的材料', '获奖证书', '成绩与排名', '语言成绩', '简历', '其他']:
            tile = page.get_by_role('link', name=group, exact=True)
            expect(tile).to_be_visible()
            expect(tile.get_by_label(group + '数量', exact=True)).to_have_text('6' if group == '做好的材料' else '1')
        expect(page.get_by_role('link', name='获奖证书', exact=True).get_by_role('img')).to_be_visible()
        expect(page.get_by_role('link', name='简历', exact=True)).to_contain_text('【示例】简历.txt')
        no_overflow(page)
        if width == 1440:
            for w, h in [(1440, 900), (1366, 768)]:
                page.set_viewport_size({'width': w, 'height': h})
                dimensions = page.evaluate('({width:innerWidth, innerHeight, scrollHeight:document.documentElement.scrollHeight})')
                assert dimensions['scrollHeight'] <= h, dimensions
                no_overflow(page)
                measurements.append(dimensions)
                for tile in page.locator('.files-folder').all():
                    box = tile.bounding_box()
                    assert box['y'] >= 0 and box['y'] + box['height'] <= h
                page.screenshot(path=PROOF / f'overview-{w}x{h}.png', full_page=True)
            page.set_viewport_size({'width': width, 'height': 900})
        else:
            assert page.locator('.files-folder').nth(1).bounding_box()['y'] == page.locator('.files-folder').first.bounding_box()['y']
            page.screenshot(path=PROOF / f'overview-{width}.png', full_page=True)
        # Opening a folder updates the URL; native Back returns to the overview.
        page.get_by_role('link', name='获奖证书', exact=True).click()
        expect(page).to_have_url(origin + '/files?folder=award_certificate')
        expect(page.get_by_label('上传文件夹', exact=True)).to_have_value(fids['award_certificate'])
        proof = page.get_by_role('article', name=file['filename'], exact=True)
        expect(proof.get_by_role('img')).to_be_visible()
        before_calls = len(model_calls)
        page.get_by_label('上传证明文件', exact=True).set_input_files({'name': '【示例】等待识别.png', 'mimeType': 'image/png', 'buffer': image_bytes()})
        expect(page.locator('.pb-library-notice')).to_have_text('已上传。可以识别证书里的获奖信息')
        assert len(model_calls) == before_calls
        waiting = page.get_by_role('article', name='【示例】等待识别.jpg', exact=True)
        expect(waiting.get_by_role('button', name='识别证书', exact=True)).to_be_visible()
        waiting.get_by_role('button', name='删除', exact=True).click()
        expect(waiting).to_have_count(0)
        proof.get_by_role('button', name='识别证书', exact=True).click()
        consent = page.get_by_role('dialog', name='识别证书', exact=True)
        expect(consent).to_contain_text('这张图片会发给 AI 识别。请先确认图片里没有身份证号、手机号等个人信息，或已遮挡。')
        assert len(model_calls) == before_calls
        no_overflow(page); page.screenshot(path=PROOF / f'image-consent-{width}.png', full_page=True)
        consent.get_by_role('button', name='取消', exact=True).click()
        expect(consent).to_be_hidden()
        assert len(model_calls) == before_calls
        proof.get_by_role('button', name='识别证书', exact=True).click()
        consent.get_by_role('button', name='确认识别', exact=True).click()
        expect(consent).to_be_hidden()
        expect(page.locator('.pb-library-notice')).to_have_text('识别出 2 条新记录，去个人画像确认')
        assert len(model_calls) == before_calls + 1
        proof.get_by_role('button', name='查看识别记录', exact=True).click()
        expect(page.locator('.pb-library-notice')).to_have_text('识别出 2 条新记录，去个人画像确认')
        page.go_back()
        expect(page).to_have_url(origin + '/files')
        expect(page.locator('.files-folder')).to_have_count(7)
        # A linked proof cannot be deleted. Unlink in the profile editor, then delete succeeds.
        page.get_by_role('link', name='获奖证书', exact=True).click()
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
        page.goto(origin + '/files?folder=award_certificate')
        proof.get_by_role('button', name='删除', exact=True).click()
        expect(proof).to_have_count(0)
        expect(page.get_by_text('空', exact=True)).to_be_visible()
        # Empty folders still accept uploads, using the current folder even if a filename suggests another category.
        with page.expect_file_chooser() as chooser:
            page.get_by_role('button', name='上传文件', exact=True).click()
        chooser.value.set_files({'name': '【示例】简历附件.txt', 'mimeType': 'text/plain', 'buffer': b'folder default'})
        uploaded = page.get_by_role('article', name='【示例】简历附件.txt', exact=True)
        expect(uploaded.get_by_label('移到【示例】简历附件.txt', exact=True)).to_have_value(fids['award_certificate'])
        # Renaming and recategorizing preserve the original file; changing category removes it from this folder.
        uploaded.get_by_role('button', name='重命名', exact=True).click()
        rename = page.get_by_role('dialog', name='文件重命名', exact=True)
        rename.get_by_label('文件名', exact=True).fill('【示例】已改名.txt')
        rename.get_by_role('button', name='保存', exact=True).click()
        expect(rename).to_be_hidden()
        uploaded = page.get_by_role('article', name='【示例】已改名.txt', exact=True)
        uploaded.get_by_label('移到【示例】已改名.txt', exact=True).select_option(fids['transcript'])
        expect(uploaded).to_have_count(0)
        page.goto(origin + '/files?folder=transcript')
        expect(uploaded).to_be_visible()
        with page.expect_download() as downloading:
            uploaded.get_by_role('button', name='下载【示例】已改名.txt', exact=True).click()
        assert downloading.value.suggested_filename == '【示例】已改名.txt'
        uploaded.get_by_role('button', name='删除', exact=True).click()
        expect(uploaded).to_have_count(0)
        # Page-head upload from the overview: automatic classification and an explicit override.
        page.goto(origin + '/files')
        with page.expect_file_chooser() as chooser:
            page.get_by_role('button', name='上传文件', exact=True).click()
        chooser.value.set_files({'name': '【示例】自动成绩单.txt', 'mimeType': 'text/plain', 'buffer': b'auto category'})
        expect(page.get_by_role('link', name='成绩与排名', exact=True)).to_contain_text('【示例】自动成绩单.txt')
        expect(page.locator('.pb-library-notice')).to_have_text('已上传。')
        if width == 1440:
            page.set_viewport_size({'width': 1366, 'height': 768})
            dimensions = page.evaluate('({width:innerWidth, innerHeight, scrollHeight:document.documentElement.scrollHeight, state:"upload-notice"})')
            assert dimensions['scrollHeight'] <= dimensions['innerHeight'], dimensions
            measurements.append(dimensions)
            no_overflow(page)
            page.screenshot(path=PROOF / 'overview-upload-1366x768.png', full_page=True)
            page.set_viewport_size({'width': width, 'height': 900})
        page.get_by_label('上传文件夹', exact=True).select_option(fids['language_score'])
        with page.expect_file_chooser() as chooser:
            page.get_by_role('button', name='上传文件', exact=True).click()
        chooser.value.set_files({'name': '【示例】指定成绩单.txt', 'mimeType': 'text/plain', 'buffer': b'explicit category'})
        expect(page.get_by_role('link', name='语言成绩', exact=True)).to_contain_text('【示例】指定成绩单.txt')
        # Whole-document drag and drop shows an overlay and honors the head selector in the overview.
        transfer = page.evaluate_handle("() => { const d = new DataTransfer(); d.items.add(new File(['example'], '【示例】拖拽文件.txt', {type:'text/plain'})); return d; }")
        page.locator('body').dispatch_event('dragenter', {'dataTransfer': transfer})
        expect(page.locator('.files-drop-overlay')).to_have_text('松开上传到语言成绩')
        page.locator('body').dispatch_event('drop', {'dataTransfer': transfer})
        expect(page.locator('.files-drop-overlay')).to_have_count(0)
        expect(page.get_by_role('link', name='语言成绩', exact=True)).to_contain_text('【示例】拖拽文件.txt')
        # Default auto classification for a drop in the overview.
        page.get_by_label('上传文件夹', exact=True).select_option('')
        transfer = page.evaluate_handle("() => { const d = new DataTransfer(); d.items.add(new File(['drop auto'], '【示例】拖拽托福.txt', {type:'text/plain'})); return d; }")
        page.locator('body').dispatch_event('drop', {'dataTransfer': transfer})
        expect(page.get_by_role('link', name='语言成绩', exact=True)).to_contain_text('【示例】拖拽托福.txt')
        page.get_by_role('link', name='其他', exact=True).click()
        transfer = page.evaluate_handle("() => { const d = new DataTransfer(); d.items.add(new File(['folder drop'], '【示例】拖拽成绩单.txt', {type:'text/plain'})); return d; }")
        page.locator('body').dispatch_event('dragenter', {'dataTransfer': transfer})
        expect(page.locator('.files-drop-overlay')).to_have_text('松开上传到其他')
        page.locator('body').dispatch_event('drop', {'dataTransfer': transfer})
        dropped = page.get_by_role('article', name='【示例】拖拽成绩单.txt', exact=True)
        expect(dropped.get_by_label('移到【示例】拖拽成绩单.txt', exact=True)).to_have_value(fids['other'])
        no_overflow(page); page.screenshot(path=PROOF / f'folder-{width}.png', full_page=True)
        page.get_by_role('link', name='← 文件夹', exact=True).click()
        page.get_by_role('link', name='简历', exact=True).click()
        resume = page.get_by_role('article', name='【示例】简历.txt', exact=True)
        resume.get_by_role('button', name='设为当前简历', exact=True).click()
        expect(resume.get_by_text('当前简历', exact=True)).to_be_visible()
        with page.expect_file_chooser() as chooser:
            resume.get_by_role('button', name='替换', exact=True).click()
        chooser.value.set_files({'name': '【示例】替换简历.txt', 'mimeType': 'text/plain', 'buffer': b'replaced resume'})
        expect(page.locator('.pb-resume')).to_contain_text('【示例】替换简历.txt')
        page.get_by_role('link', name='← 文件夹', exact=True).click()
        # Custom folders: naming errors preserve input, rename, upload, move, inline delete and fallback.
        page.get_by_role('button', name='新建文件夹', exact=True).click()
        manage = page.get_by_role('dialog', name='新建文件夹', exact=True)
        manage.get_by_label('文件夹名称', exact=True).fill('【示例】申请附件')
        manage.get_by_role('button', name='保存', exact=True).click()
        expect(manage).to_be_hidden()
        custom_link = page.get_by_role('link', name='【示例】申请附件', exact=True)
        expect(custom_link).to_be_visible()
        custom_id = custom_link.get_attribute('href').split('=')[1]
        expect(page.locator('.files-folder')).to_have_count(8)
        if width == 1440:
            page.set_viewport_size({'width': 1366, 'height': 768})
            assert page.evaluate('document.documentElement.scrollHeight <= innerHeight')
            no_overflow(page); page.screenshot(path=PROOF / 'eight-tiles-1366x768.png', full_page=True)
            page.set_viewport_size({'width': width, 'height': 900})
        page.get_by_label('【示例】申请附件文件夹操作', exact=True).click()
        page.get_by_role('button', name='重命名【示例】申请附件文件夹', exact=True).click()
        manage = page.get_by_role('dialog', name='重命名文件夹', exact=True)
        manage.get_by_label('文件夹名称', exact=True).fill('简历')
        manage.get_by_role('button', name='保存', exact=True).click()
        expect(manage.get_by_role('alert')).to_contain_text('已有同名文件夹')
        expect(manage.get_by_label('文件夹名称', exact=True)).to_have_value('简历')
        manage.get_by_label('文件夹名称', exact=True).fill('【示例】学校附件')
        manage.get_by_role('button', name='保存', exact=True).click()
        expect(manage).to_be_hidden()
        page.get_by_role('link', name='【示例】学校附件', exact=True).click()
        expect(page.get_by_label('上传文件夹', exact=True)).to_have_value(custom_id)
        with page.expect_file_chooser() as chooser:
            page.get_by_role('button', name='上传文件', exact=True).click()
        chooser.value.set_files({'name': '【示例】自建成绩单.txt', 'mimeType': 'text/plain', 'buffer': b'custom folder'})
        custom_file = page.get_by_role('article', name='【示例】自建成绩单.txt', exact=True)
        expect(custom_file).to_be_visible()
        custom_file.get_by_label('移到【示例】自建成绩单.txt', exact=True).select_option(fids['other'])
        expect(custom_file).to_have_count(0)
        page.goto(origin + '/files?folder=other')
        expect(custom_file).to_be_visible()
        custom_file.get_by_label('移到【示例】自建成绩单.txt', exact=True).select_option(custom_id)
        expect(custom_file).to_have_count(0)
        page.goto(origin + '/files?folder=' + custom_id)
        expect(custom_file).to_be_visible()
        page.get_by_role('button', name='删除文件夹', exact=True).click()
        manage = page.get_by_role('dialog', name='删除文件夹', exact=True)
        expect(manage).to_contain_text('里面的文件会移到「其他」')
        no_overflow(page); page.screenshot(path=PROOF / f'delete-folder-{width}.png', full_page=True)
        manage.get_by_role('button', name='取消', exact=True).click()
        expect(custom_file).to_be_visible()
        page.get_by_role('button', name='删除文件夹', exact=True).click()
        manage.get_by_role('button', name='确认删除', exact=True).click()
        expect(page.get_by_role('link', name='【示例】学校附件', exact=True)).to_have_count(0)
        expect(page.get_by_role('link', name='其他', exact=True)).to_contain_text('【示例】自建成绩单.txt')
        # Deleted example folders stay deleted; auto classification falls back to Other.
        page.get_by_label('获奖证书文件夹操作', exact=True).click()
        page.get_by_role('button', name='删除获奖证书文件夹', exact=True).click()
        page.get_by_role('dialog', name='删除文件夹', exact=True).get_by_role('button', name='确认删除', exact=True).click()
        expect(page.get_by_role('link', name='获奖证书', exact=True)).to_have_count(0)
        page.reload()
        expect(page.get_by_role('link', name='获奖证书', exact=True)).to_have_count(0)
        with page.expect_file_chooser() as chooser:
            page.get_by_role('button', name='上传文件', exact=True).click()
        chooser.value.set_files({'name': '【示例】已删类别证书.txt', 'mimeType': 'text/plain', 'buffer': b'deleted category'})
        expect(page.get_by_role('link', name='其他', exact=True)).to_contain_text('【示例】已删类别证书.txt')
        # No folder is protected: 简历 and 其他 show 删除 too.
        for name in ('简历', '其他'):
            page.get_by_label(name + '文件夹操作', exact=True).click()
            expect(page.get_by_role('button', name='删除' + name + '文件夹', exact=True)).to_be_visible()
            page.get_by_label(name + '文件夹操作', exact=True).click()
        for tile in page.locator('.files-folder-shell').all():
            previews = tile.locator('.files-preview-item')
            assert previews.count() <= 2
            if previews.count():
                preview_box = previews.last.bounding_box()
                tile_box = tile.bounding_box()
                assert preview_box['y'] + preview_box['height'] <= tile_box['y'] + tile_box['height'], (preview_box, tile_box)
        no_overflow(page); page.screenshot(path=PROOF / f'custom-folders-{width}.png', full_page=True)
        page.get_by_role('link', name='做好的材料', exact=True).click()
        for document in [*documents, form, submission]:
            link = page.get_by_role('link', name=document['title'], exact=False)
            expect(link).to_have_attribute('href', '/files/materials/' + document['id'])
            expect(link.locator('time')).to_be_visible()
        region = page.get_by_role('region', name='做好的材料', exact=True)
        for label in ['PPT', '介绍与答辩提纲', '提交文件包', '申请表', '个人陈述', '简历']:
            expect(region.get_by_text(label, exact=True)).to_be_visible()
        expect(page.get_by_role('region', name='以前的材料包')).to_have_count(0)
        assert call(client, 'GET', '/materials/packages')[0]['id'] == package['id']
        no_overflow(page); page.screenshot(path=PROOF / f'materials-{width}.png', full_page=True)
        page.get_by_role('link', name='【示例】个人陈述', exact=False).click()
        expect(page).to_have_url(origin + '/files/materials/' + next(d['id'] for d in documents if d['kind'] == 'statement'))
        # Deleting 其他 while it holds files keeps them: they land in a recreated 其他.
        page.goto(origin + '/files')
        before = {f['id'] for f in call(client, 'GET', '/materials/files') if f['category'] == 'other'}
        assert before
        page.get_by_label('其他文件夹操作', exact=True).click()
        page.get_by_role('button', name='删除其他文件夹', exact=True).click()
        confirm_delete = page.get_by_role('dialog', name='删除文件夹', exact=True)
        expect(confirm_delete).to_contain_text('不会被删除')
        confirm_delete.get_by_role('button', name='确认删除', exact=True).click()
        expect(confirm_delete).to_be_hidden()
        recreated = [f for f in call(client, 'GET', '/materials/files/folders') if f['system_key'] == 'other']
        assert len(recreated) == 1 and recreated[0]['file_count'] >= len(before)
        assert before <= {f['id'] for f in call(client, 'GET', '/materials/files') if f['folder_id'] == recreated[0]['id']}
        expect(page.get_by_role('link', name='其他', exact=True)).to_be_visible()
        page.get_by_role('link', name='制作新材料', exact=True).click()
        expect(page).to_have_url(origin + '/materials')
    return {'width': width, 'default_tiles': 7, 'custom_folder_crud_and_fallback': True, 'document_links': len(documents) + 2, 'upload_and_drop': True, 'renamed_and_reclassified': True, 'unlink_required': True, 'legacy_entry_removed_data_kept': True, 'no_overflow': True, 'overview_measurements': measurements}

def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(directory)
        app = create_web_app(Settings(root/'data', 'test-server-key', collection_enabled=False), account_settings=AccountSettings(data_dir=root/'accounts', public_origin=origin),
            frontend_dir=ROOT/'frontend/dist', enqueue=lambda _: None, notice_enqueue=lambda _: None)
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        with patch.object(test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}), patch.object(certificates, 'json_completion', certificate_model), patch.dict(os.environ, {'MODEL_API_KEY': 'synthetic-key'}):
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
