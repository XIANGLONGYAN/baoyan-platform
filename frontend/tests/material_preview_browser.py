"""Read-only material previews: real accounts, APIs, renderers and exports; local model stubs only."""
import gc
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import socket
import sys
import threading
import time
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from baoyan.modules.materials.submission import service
from baoyan.modules.materials.submission.schemas import SubmissionModelPlan, SubmissionSelection
from baoyan.modules.materials.forms import service as form_service
from baoyan.modules.materials.forms.schemas import Mappings, Mapping
from baoyan.modules.materials.ppt.render import sample
from materials_editor_browser import CONTENT, until
from profile_browser import call, open_page, no_overflow, test_web

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/tests'))
from test_application_forms import sample_docx
PROOF = ROOT / 'var/material-preview-proof'
REPORT = {'status': 'failed', 'checks': [], 'scope': 'Fictional materials; real APIs/SQLite/renderers/exports; stubbed models.'}


async def plan_model(config, instruction, payload, schema, **kwargs):
    assert schema is SubmissionModelPlan
    source = next(d for d in payload['documents'] if d['kind'] == 'statement')
    return SubmissionModelPlan(entries=[SubmissionSelection(source='document', id=source['id'], revision=source['revision'], name='个人陈述')], missing=['推荐信']), {}, 'stub'


async def form_model(config, instruction, payload, schema, **kwargs):
    assert schema is Mappings
    return Mappings(items=[Mapping(id=f['id'], profile_field=None, long_text=False) for f in payload['labels']]), {}, 'stub'


def seed(client):
    content = deepcopy(CONTENT)
    content['sections'][1]['entries'] += [{**deepcopy(content['sections'][1]['entries'][0]), 'id': f'long-{i}', 'title': f'【示例】课程项目 {i}'} for i in range(18)]
    resume = call(client, 'POST', '/materials/resume', json={'request_id': str(uuid4()), 'title': '【示例】简历', 'template': 'classic', 'content': content})
    ppt = call(client, 'POST', '/materials/ppt', json={'request_id': str(uuid4()), 'title': '【示例】PPT', 'template': 'ppt-classic', 'content': sample().model_dump(mode='json')})
    text = call(client, 'POST', '/materials/documents', json={'kind': 'statement', 'title': '【示例】个人陈述', 'body': '\n\n'.join(f'第{i}段：本人整理文献，参与课程项目，关注传播问题。' for i in range(1, 100))})
    file = call(client, 'POST', '/materials/forms/upload', files={'file': ('【示例】学校表格.docx', sample_docx(), 'application/vnd.openxmlformats-officedocument.wordprocessingml.document')}, data={'request_id': str(uuid4())})
    form = call(client, 'POST', '/materials/forms/analyze', json={'request_id': str(uuid4()), 'file_id': file['id']})
    form = call(client, 'PUT', '/materials/forms/' + form['id'], json={'request_id': str(uuid4()), 'title': '【示例】申请表', 'expected_revision': form['revision'], 'expected_profile_revision': 0,
        'values': [{'id': f['id'], 'value': '【示例】表格内容'} for f in form['form']['fields'] if not f['manual']]})
    plan = call(client, 'POST', '/materials/submission/plans', json={'request_id': str(uuid4()), 'requirements': '提交个人陈述和推荐信'})
    package = call(client, 'POST', '/materials/submission/documents', json={'request_id': str(uuid4()), 'plan_id': plan['id'], 'title': '【示例】提交文件包'})
    return [resume, ppt, text, form, package]


def journey(browser, origin, client, other, width):
    records = seed(client)
    context, page = open_page(browser, client, width)
    page.set_default_timeout(120000)
    expect.set_options(timeout=120000)
    errors = []; page.on('pageerror', lambda value: errors.append(str(value)))
    with context:
        for record in records:
            page.goto(origin + '/files?folder=materials')
            link = page.get_by_role('link', name=re.compile('^' + re.escape(record['title'])))
            expect(link).to_have_attribute('href', '/files/materials/' + record['id'])
            link.click()
            expect(page).to_have_url(origin + '/files/materials/' + record['id'])
            # A direct refresh also goes through the backend SPA route.
            page.reload()
            main = page.locator('#main-content')
            expect(main.get_by_role('heading', name=record['title'], level=1, exact=True)).to_be_visible()
            expect(main.locator('time')).to_have_attribute('datetime', record['updated_at'])
            expect(main.get_by_role('link', name='去修改', exact=True)).to_have_attribute('href', '/materials?document=' + record['id'])
            expect(main.get_by_label('告诉 AI 怎么改')).to_have_count(0)
            region = main.get_by_role('region', name='材料预览', exact=True)
            if record['content']:
                expect(region.get_by_role('img', name='简历预览，第 1 页', exact=True)).to_be_visible()
                expect(region.get_by_role('button', name='下一页', exact=True)).to_be_enabled()
                region.get_by_role('button', name='下一页', exact=True).click()
                expect(region.get_by_role('img', name='简历预览，第 2 页', exact=True)).to_be_visible()
                page.screenshot(path=PROOF / f'{width}-resume-page2.png', full_page=True)
                region.get_by_role('button', name='上一页', exact=True).click()
            elif record['ppt_content']:
                expect(region.get_by_role('img', name='第 1 页预览', exact=True)).to_be_visible()
                region.get_by_role('button', name='下一页', exact=True).click()
                expect(region.get_by_role('img', name='第 2 页预览', exact=True)).to_be_visible()
                region.get_by_role('button', name='上一页', exact=True).click()
            elif record['form']:
                expect(region.get_by_role('region', name='近似预览', exact=True)).to_be_visible()
                expect(region.get_by_role('table', name='表格 1', exact=True)).to_be_visible()
                expect(region).to_contain_text('【示例】表格内容')
            elif record['submission_plan_id']:
                expect(region.get_by_role('heading', name='文件清单', exact=True)).to_be_visible()
                expect(region).to_contain_text('推荐信')
            else:
                expect(region.get_by_label('A4 预览', exact=True)).to_contain_text('第99段')
                expect(region.get_by_role('button', name='下一页', exact=True)).to_be_enabled()
                region.get_by_role('button', name='下一页', exact=True).click()
                expect(region.get_by_text(re.compile('第 2 /'))).to_be_visible()
                page.screenshot(path=PROOF / f'{width}-statement-page2.png', full_page=True)
                region.get_by_role('button', name='上一页', exact=True).click()
            no_overflow(page)
            dimensions = page.evaluate('({height:innerHeight, scrollHeight:document.documentElement.scrollHeight})')
            if width == 1440:
                assert dimensions['scrollHeight'] <= dimensions['height'], dimensions
            page.screenshot(path=PROOF / f"{width}-{record['kind']}.png", full_page=True)
            labels = ['导出 PPTX', '导出 PDF'] if record['ppt_content'] else ['下载'] if record['form'] or record['submission_plan_id'] else ['导出 PDF', '导出 Word']
            for label in labels:
                with page.expect_download() as downloaded:
                    main.get_by_role('button', name=label, exact=True).click()
                target = PROOF / f"{width}-{record['kind']}-{downloaded.value.suggested_filename}"
                downloaded.value.save_as(target)
                assert target.stat().st_size > 100
                if target.suffix in ['.zip', '.pptx', '.docx']:
                    with ZipFile(target) as archive: assert archive.namelist()
                else: assert target.read_bytes().startswith(b'%PDF')
            main.get_by_role('link', name='去修改', exact=True).click()
            expect(page).to_have_url(origin + '/materials?document=' + record['id'])
            expect(main.get_by_role('button', name='手动修改', exact=True)).to_be_visible()
            if record['submission_plan_id']:
                # A new immutable plan must not borrow the cached preview of the old plan.
                main.get_by_role('button', name='手动修改', exact=True).click()
                with page.expect_response(lambda response: '/submission/documents/' in response.url and response.request.method == 'PUT') as saved:
                    main.get_by_label('文件 1', exact=True).fill('【示例】已更新清单')
                record = saved.value.json()
                expect(main.get_by_label('保存状态')).to_have_text('已保存')
                page.get_by_role('link', name='文件夹', exact=True).click()
                page.get_by_role('link', name='做好的材料', exact=True).click()
                held = []
                page.route('**/web-api/materials/submission/plans/' + record['submission_plan_id'], lambda route: held.append(route))
                page.get_by_role('link', name=re.compile('^' + re.escape(record['title']))).click()
                expect(main.get_by_role('status').filter(has_text='正在读取材料')).to_be_visible()
                expect(main.get_by_role('heading', name='文件清单', exact=True)).to_have_count(0)
                until(page, lambda: bool(held), 'new submission plan requested')
                for route in held: route.continue_()
                page.unroute('**/web-api/materials/submission/plans/' + record['submission_plan_id'])
                expect(main.get_by_role('region', name='材料预览', exact=True)).to_contain_text('【示例】已更新清单')
            else:
                page.goto(origin + '/files/materials/' + record['id'])
            page.get_by_role('link', name='← 做好的材料', exact=True).click()
            expect(page).to_have_url(origin + '/files?folder=materials')
            # Another authenticated account receives no document, plan or exported bytes.
            response = other.get('/web-api/materials/documents/' + record['id'], headers=test_web.HEADERS)
            assert response.status_code == 404
            if record['submission_plan_id']:
                assert other.get('/web-api/materials/submission/plans/' + record['submission_plan_id'], headers=test_web.HEADERS).status_code == 404
            else:
                format = 'pptx' if record['ppt_content'] else record['form']['format'] if record['form'] else 'pdf'
                assert other.get('/web-api/materials/documents/' + record['id'] + '/export/' + format, headers=test_web.HEADERS).status_code == 404
            with browser.new_context(viewport={'width': width, 'height': 900}) as denied:
                denied.add_cookies([dict(name=c.name, value=c.value, domain='127.0.0.1', path='/') for c in other.cookies.jar])
                blocked = denied.new_page(); blocked.goto(origin + '/files/materials/' + record['id'])
                expect(blocked.locator('#main-content').get_by_role('alert')).to_be_visible()
                expect(blocked.get_by_role('link', name='去修改', exact=True)).to_have_count(0)
                expect(blocked.get_by_role('heading', name=record['title'], exact=True)).to_have_count(0)
                no_overflow(blocked)
                blocked.screenshot(path=PROOF / f"{width}-{record['kind']}-denied.png", full_page=True)
            REPORT['checks'].append({'width': width, 'kind': record['kind'], 'read_only': True, 'export': labels, 'isolated': True, **dimensions})
        assert not errors, errors


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(directory)
        app = create_web_app(Settings(root/'data', 'test-key', collection_enabled=False), account_settings=AccountSettings(data_dir=root/'accounts', public_origin=origin), frontend_dir=ROOT/'frontend/dist', enqueue=lambda _: None, notice_enqueue=lambda _: None)
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
        thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        with patch.object(test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}), patch.object(service, 'json_completion', plan_model), patch.object(form_service, 'json_completion', form_model), patch.dict(os.environ, {'MODEL_API_KEY': 'synthetic-key'}):
            thread.start()
            try:
                for _ in range(200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440, 390):
                        with httpx.Client(base_url=origin, trust_env=False, timeout=120) as client, httpx.Client(base_url=origin, trust_env=False, timeout=120) as other:
                            test_web.signup(client, root/'accounts', f'preview-{width}@example.org')
                            test_web.signup(other, root/'accounts', f'other-preview-{width}@example.org')
                            journey(browser, origin, client, other, width)
                    browser.close()
            finally:
                server.should_exit = True; thread.join(10); assert not thread.is_alive(); gc.collect()


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    try:
        main(); REPORT['status'] = 'passed'
    finally:
        (PROOF/'report.json').write_text(json.dumps(REPORT, ensure_ascii=False, indent=2))
        print(REPORT, flush=True)
