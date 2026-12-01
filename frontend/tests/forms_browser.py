"""Real FastAPI + fictional DOCX/PDF + stubbed model, desktop and narrow acceptance."""
import gc
from io import BytesIO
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
from docx import Document
from playwright.sync_api import expect, sync_playwright
from material_workspace_layout import check_workspace

from baoyan.accounts import AccountSettings
from baoyan.model_api import ModelConfig
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.materials.forms import service
from baoyan.modules.materials.forms.schemas import Mappings, Mapping, Drafts, Draft
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend/tests'))
import test_web
from test_application_forms import sample_docx, sample_pdf

PROOF = ROOT/'var/forms-proof'


async def model(config, instructions, payload, schema, **kwargs):
    # The correspondence boundary receives no profile values, including ordinary name and school values.
    text = json.dumps(payload, ensure_ascii=False)
    for secret in ('123456200401020019', '13800000000', 'forms@example.org'):
        assert secret not in text
    if schema == Mappings:
        assert '【示例】林同学' not in text
        aliases = {'姓名':'name', '民族':'ethnicity', '身份证号':'id_number', '电子邮箱':'email', '联系电话':'phone'}
        return Mappings(items=[Mapping(id=f['id'], profile_field=next((v for k,v in aliases.items() if k in f['label']),None), long_text='科研经历' in f['label']) for f in payload['labels']]), {}, 'stub'
    if 'field' in payload:
        return Drafts(items=[Draft(id=payload['field']['id'], text='本人参与课程项目', evidence_ids=[payload['evidence'][0]['id']])]), {}, 'stub'
    return Drafts(items=[Draft(id=f['id'], text='参与课程项目', evidence_ids=[payload['evidence'][0]['id']]) for f in payload['fields']]), {}, 'stub'


def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    (PROOF/'workspace-layout.json').write_text('[]')
    fixtures = PROOF/'fixtures'; fixtures.mkdir(exist_ok=True)
    for layout in ('left','top','merged'):
        (fixtures/f'fictional-{layout}.docx').write_bytes(sample_docx(layout))
    (fixtures/'fictional-acroform.pdf').write_bytes(sample_pdf())
    # The interactive fixture also has a photo destination and a manual signature.
    doc = Document(BytesIO(sample_docx()))
    t = doc.tables[0]
    t.add_row().cells[0].text = '照片'
    t.add_row().cells[0].text = '签名'
    upload_path = fixtures/'fictional-browser.docx'; doc.save(upload_path)
    checks = []
    with TemporaryDirectory() as folder, socket.socket() as listener:
        listener.bind(('127.0.0.1',0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(folder)
        app = create_web_app(Settings(root/'data','synthetic-forms-key',collection_enabled=False),
            account_settings=AccountSettings(data_dir=root/'accounts',public_origin=origin),
            frontend_dir=ROOT/'frontend/dist',enqueue=lambda _:None,notice_enqueue=lambda _:None)
        server = uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False))
        thread = threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        headers = {'Origin':origin,'X-Workspace-Client':'web'}
        with patch.object(test_web,'HEADERS',headers), patch.object(ModelConfig,'from_env',return_value=object()), patch.object(service,'json_completion',model):
            thread.start()
            try:
                for _ in range(200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin,trust_env=False) as client, sync_playwright() as pw:
                    user = test_web.signup(client,root/'accounts','forms@example.org')
                    latest = client.put('/web-api/profile-intake/basic',headers=headers,json=dict(expected_revision=0,request_id=str(uuid4()),basic=dict(
                        name='【示例】林同学',phone='13800000000',email='forms@example.org',id_number='123456200401020019')))
                    assert latest.status_code == 200, latest.text
                    record_id = str(uuid4())
                    result = client.put('/web-api/profile-intake/records/'+record_id,headers=headers,json=dict(expected_revision=1,request_id=str(uuid4()),
                        record=dict(id=record_id,category='project',name='课程项目',description=['参与课程项目'])))
                    assert result.status_code == 200,result.text
                    image = BytesIO()
                    from PIL import Image
                    with Image.new('RGB',(120,180),'#c7cec9') as im: im.save(image,format='JPEG')
                    result = client.post('/web-api/materials/files',headers=headers,files={'file':('【示例】证件照片.jpg',image.getvalue(),'image/jpeg')},data={'category':'other'})
                    assert result.status_code == 201,result.text
                    browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440,390):
                        # Each viewport gets missing fields again, exercising all three sources independently.
                        profile = client.get('/web-api/profile-intake',headers=headers).json()['latest']
                        basic = profile['basic']; basic.update(name='【示例】林同学',ethnicity='',form_fields={})
                        result = client.put('/web-api/profile-intake/basic',headers=headers,json=dict(expected_revision=profile['profile_revision'],request_id=str(uuid4()),basic=basic))
                        assert result.status_code == 200,result.text
                        with browser.new_context(viewport={'width':width,'height':950},accept_downloads=True) as context:
                            context.add_cookies([dict(name=c.name,value=c.value,domain='127.0.0.1',path='/') for c in client.cookies.jar])
                            page = context.new_page(); page.goto(origin+'/materials?view=new&kind=application_form')
                            main = page.locator('#main-content')
                            expect(main.get_by_role('button',name='申请表',exact=True)).to_have_attribute('aria-pressed','true')
                            main.get_by_label('上传学校表格（Word 或可填写的 PDF）',exact=True).set_input_files(upload_path)
                            main.get_by_role('button',name='3. 开始制作',exact=True).click()
                            expect(page).to_have_url(__import__('re').compile(r'[?&]document='))
                            check_workspace(page,PROOF,'form-chat')
                            main.get_by_role('button',name='手动修改',exact=True).click()
                            table = main.locator('.form-review')
                            expect(table.get_by_role('columnheader')).to_have_text(['表格项目','填入内容','来源'])
                            expect(table.get_by_text('个人画像',exact=True).first).to_be_visible()
                            expect(table.get_by_text('AI 撰写',exact=True)).to_be_visible()
                            expect(table.get_by_text('需要你填',exact=True).first).to_be_visible()
                            rows = table.locator('tbody tr')
                            assert rows.first.get_attribute('data-source') == 'missing'
                            sources = rows.evaluate_all('(rows) => rows.map(row => ({source: row.dataset.source, manual: row.innerText.includes("需手工处理")}))')
                            seen_other = False
                            for row in sources:
                                if row['source'] != 'missing' or row['manual']: seen_other = True
                                else: assert not seen_other, sources
                            expect(table.get_by_label('姓名',exact=True)).to_have_value('【示例】林同学')
                            expect(table.get_by_label('身份证号',exact=True)).to_have_value('123456200401020019')
                            expect(table.get_by_text('需手工处理',exact=True).first).to_be_visible()
                            expect(table.get_by_role('img',name='证件照预览')).to_be_visible()
                            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                            check_workspace(page,PROOF,'review')
                            page.screenshot(path=PROOF/f'review-{width}.png',full_page=True)
                            table.get_by_label('姓名',exact=True).fill('【示例】核对后姓名')
                            table.get_by_label('民族',exact=True).fill('汉族')
                            with page.expect_response(lambda r: '/materials/forms/' in r.url and r.request.method == 'PUT') as save_response:
                                table.get_by_label('籍贯',exact=True).fill('【示例】某地')
                            result = save_response.value
                            assert result.ok, result.text()
                            saved_document = result.json()
                            assert next(f for f in saved_document['form']['fields'] if f['label']=='姓名')['value'] == '【示例】核对后姓名', result.request.post_data
                            expect(main.get_by_label('保存状态')).to_have_text('已保存')
                            preview = main.get_by_role('region',name='近似预览',exact=True)
                            expect(preview.get_by_role('table',name='表格 1')).to_be_visible()
                            expect(preview).to_contain_text('【示例】核对后姓名')
                            expect(preview).to_contain_text('参与课程项目')
                            expect(preview.get_by_role('img',name='证件照预览')).to_be_visible()
                            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                            check_workspace(page,PROOF,'preview')
                            page.screenshot(path=PROOF/f'preview-{width}.png',full_page=True)
                            profile = client.get('/web-api/profile-intake',headers=headers).json()['latest']
                            assert profile['basic']['name'] == '【示例】核对后姓名', profile['basic']
                            assert profile['basic']['ethnicity'] == '汉族' and profile['basic']['form_fields']['籍贯'] == '【示例】某地'
                            main.get_by_role('button',name='对话',exact=True).click()
                            main.get_by_label('告诉 AI 怎么改').fill('精简科研经历')
                            main.get_by_role('button',name='发送',exact=True).click()
                            expect(preview).to_contain_text('本人参与课程项目')
                            expect(main.get_by_label('保存状态')).to_have_text('已保存')
                            main.get_by_role('button',name='撤销',exact=True).click()
                            expect(preview).not_to_contain_text('本人参与课程项目')
                            expect(main.get_by_label('保存状态')).to_have_text('已保存')
                            with page.expect_download() as download:
                                main.get_by_role('button',name='下载',exact=True).click()
                            target = PROOF/f'filled-{width}.docx'; download.value.save_as(target)
                            output = Document(target)
                            assert '【示例】核对后姓名' in output.tables[0].cell(0,1).text
                            assert len(output.inline_shapes) == 1
                            page.reload()
                            main.get_by_role('button',name='手动修改',exact=True).click()
                            expect(main.get_by_label('姓名',exact=True)).to_have_value('【示例】核对后姓名')
                            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                            page.goto(origin+'/materials?view=new&kind=application_form')
                            main.get_by_label('从文件库选择报名表',exact=True).select_option(saved_document['form']['template_file_id'])
                            main.get_by_role('button',name='3. 开始制作',exact=True).click()
                            main.get_by_role('button',name='手动修改',exact=True).click()
                            expect(main.get_by_label('姓名',exact=True)).to_have_value('【示例】核对后姓名')
                            expect(main.get_by_label('籍贯',exact=True)).to_have_value('【示例】某地')
                            checks.append(dict(width=width,upload=True,three_sources=True,missing_first=True,edit=True,writeback=True,download=True,preview=True,no_overflow=True))
                    browser.close()
            finally:
                server.should_exit = True; thread.join(10); assert not thread.is_alive(); gc.collect()
    (PROOF/'report.json').write_text(json.dumps({'status':'passed','checks':checks},ensure_ascii=False,indent=2))
    print(checks)


if __name__ == '__main__': main()
