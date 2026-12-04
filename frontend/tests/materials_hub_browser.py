"""Unified materials hub with real accounts/SQLite/native exports. Model outputs are controlled local fixtures."""
import gc
from io import BytesIO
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

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright
from material_workspace_layout import check_workspace

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from baoyan.modules.materials import smart
from baoyan.modules.materials.submission import service
from baoyan.modules.materials.submission.schemas import RequirementsResult, SubmissionModelPlan, SubmissionSelection
from baoyan.modules.materials.schemas import Generated
from baoyan.modules.materials.resume import service as resume_service
from baoyan.modules.materials.resume.schemas import Extracted, BulletResult
from baoyan.modules.materials.ppt import service as ppt_service
from baoyan.modules.materials.ppt.model import GeneratedSlides
from baoyan.modules.materials.forms import service as form_service
from baoyan.modules.materials.forms.schemas import Mappings, Mapping, Drafts, Draft

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/tests'))
import test_web
from test_profile_intake import submission
from test_application_forms import sample_docx
from template_fixtures import make_templates
PROOF=Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(ROOT/'var')))/'materials-hub-proof'
CHECKS=[]
MODEL_CALLS=[]

async def completion(config, instruction, context, model, **kwargs):
    MODEL_CALLS.append(context)
    if model is RequirementsResult:
        return RequirementsResult(items=['个人简历','个人陈述','获奖情况汇总表']),{},'fixture'
    if model is SubmissionModelPlan:
        doc=next(d for d in context['documents'] if d['kind']=='resume')
        return SubmissionModelPlan(entries=[SubmissionSelection(source='document',id=doc['id'],revision=doc['revision'],name='个人简历'),
            SubmissionSelection(source='awards_summary',name='获奖情况汇总表')],missing=['推荐信'],format='zip'),{},'fixture'
    if model is Generated:
        english=context.get('language')=='en'
        if not context['evidence']:
            return Generated(title='个人陈述',body='姓名：【待补充】\n研究方向：【待补充】',evidence_ids=[],missing_information=['姓名']),{},'fixture'
        return Generated(title='Personal Statement' if english else '【示例】个人陈述',body='I hope to continue my research.' if english else '本人整理文献，关注传播问题。',evidence_ids=[context['evidence'][0]['id']] if context['evidence'] else [],missing_information=[]),{},'fixture'
    if model is smart.SmartModelEdit:
        return smart.SmartModelEdit(body=context['body'].replace('整理','梳理'),issues=['开头可以更精简。'],summary='精简表达'),{},'fixture'
    if model is BulletResult:
        return BulletResult(items=[],missing_information=[]),{},'fixture'
    if model is GeneratedSlides:
        return GeneratedSlides(slides=[{'layout':'cover','title':'自我介绍','bullets':[],'notes':'本人整理文献，关注传播问题。'}, {'layout':'bullets','title':'研究经历','bullets':['本人整理文献，关注传播问题。'],'notes':''}]),{},'fixture'
    if model is Mappings:
        return Mappings(items=[Mapping(id=f['id'],profile_field='name' if f['label']=='姓名' else None,long_text='科研经历' in f['label']) for f in context['labels']]),{},'fixture'
    if model is Drafts:
        return Drafts(items=[Draft(id=f['id'],text='本人整理文献，关注传播问题。',evidence_ids=[context['evidence'][0]['id']]) for f in context['fields']]),{},'fixture'
    if model is Extracted:
        return Extracted(basics={'name':'【示例】同学'},sections=[{'kind':'research','title':'科研经历','entries':[{'title':'文献整理','bullets':['本人整理文献，关注传播问题。']}]}]),{},'fixture'
    raise AssertionError(model)


def settled(page,name,width):
    if page.locator('.material-start-form').count():
        expect(page.locator('.material-destination select option').first).to_be_attached()
        if page.locator('.material-selected-template').count():
            expect(page.locator('.material-selected-template img')).to_be_visible()
            for image in page.locator('.material-template-choice img').all():
                expect(image).to_be_visible()
    check_workspace(page,PROOF,name)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), (width,name)
    page.evaluate('window.scrollTo(0,0)')
    page.screenshot(path=PROOF/f'{width}-{name}.png',full_page=True)


def seed(client,width):
    test_web.signup(client, ACCOUNT_DIR, f'materials-{width}@example.org')
    confirmed=client.post('/web-api/profile-intake/confirm',headers=test_web.HEADERS,json=submission()).json()
    record={'id':str(uuid4()),'category':'competition','name':'合成竞赛','organization':'合成学会','level':'校级二等奖','start_month':'2025-03','description':[]}
    assert client.put('/web-api/profile-intake/records/'+record['id'],headers=test_web.HEADERS,json={'request_id':str(uuid4()),'expected_revision':confirmed['profile_revision'],'record':record}).status_code==200
    ids=[]
    for school in ('【示例】复旦大学','【示例】北京大学'):
        p=client.post('/web-api/applications/projects',headers=test_web.HEADERS,json={'request_id':str(uuid4()),'data':{'school':school,'program':'夏令营','material_requirements':'提交个人陈述，简明说明研究经历。','deadline':'2027-06-10T00:00:00+08:00','checklist':[{'id':str(uuid4()),'title':'个人简历'},{'id':str(uuid4()),'title':'个人陈述'}]}})
        assert p.status_code==201,p.text;ids.append(p.json())
    old=client.post('/web-api/materials/documents',headers=test_web.HEADERS,json={'kind':'resume','title':'【示例】旧文字简历','body':'【示例】同学\n本人整理文献，关注传播问题。'}).json()
    # A historical package must stay downloadable even though making new packages has disappeared.
    package=client.post('/web-api/materials/packages',headers=test_web.HEADERS,json={'request_id':str(uuid4()),'title':'【示例】旧材料包','confirmed':True,'items':[{'source':'document','id':old['id'],'revision':1,'format':'pdf'}]})
    assert package.status_code==201,package.text
    return ids,old


def verify(browser,origin,client,width):
    projects,old=seed(client,width)
    with browser.new_context(viewport={'width':width,'height':900},locale='zh-CN',accept_downloads=True) as context:
        context.add_cookies([dict(name=c.name,value=c.value,domain='127.0.0.1',path='/') for c in client.cookies.jar])
        page=context.new_page();page.set_default_timeout(60000);expect.set_options(timeout=60000)
        errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        main=page.locator('#main-content')
        page.goto(origin+'/files')
        expect(page).to_have_url(origin+'/materials')
        expect(main.get_by_role('heading',name=re.compile('^我的材料'))).to_be_visible()
        expect(main.get_by_role('heading',name='做好的材料',exact=True)).to_be_visible()
        expect(main.get_by_role('link',name=re.compile('.*旧文字简历'))).to_be_visible()
        settled(page,'legacy-folders',width)
        for kind,display in [('resume','简历'),('presentation','PPT'),('custom','其他'),('submission_package','提交文件包')]:
            page.goto(origin+'/materials?view=new&kind='+kind)
            expect(main.locator('.material-kind-options button')).to_have_count(4)
            expect(main.get_by_role('button',name=display,exact=True)).to_have_attribute('aria-pressed','true')
            if kind=='custom':main.get_by_label('材料名称',exact=True).fill('课程介绍')
            if kind=='submission_package':main.get_by_label('有什么要求？',exact=True).fill('提交个人简历和获奖情况汇总表')
            settled(page,kind+'-creation',width)
            main.get_by_role('button',name='生成草稿',exact=True).click()
            created=main.locator('.material-highlight a')
            expect(created).to_be_visible()
            expect(main.get_by_role('heading',name='开始制作',exact=True)).to_have_count(0)
            created.click()
            expect(main.get_by_role('button',name='手动修改',exact=True)).to_be_visible()
            if kind=='resume': expect(main.get_by_role('img',name='简历预览，第 1 页')).to_be_visible()
            if kind=='presentation': expect(main.get_by_role('img',name='第 1 页预览')).to_be_visible()
            if kind=='submission_package': expect(main.get_by_role('heading',name='文件清单',exact=True)).to_be_visible()
            settled(page,kind+'-workspace',width)
            if kind in ('resume','presentation'):
                with page.expect_download() as download:main.get_by_role('button',name='导出 Word' if kind=='resume' else '导出 PPTX',exact=True).click()
                download.value.save_as(PROOF/f'{width}-{kind}.bin')
                assert (PROOF/f'{width}-{kind}.bin').read_bytes().startswith(b'PK')
        page.goto(origin+'/materials?view=new&kind=submission_package')
        expect(main.get_by_role('button',name='手动新建',exact=True)).to_be_disabled()
        expect(main).to_contain_text('文件包需先生成文件清单')
        for kind in ('statement','introduction','research_plan','outreach','recommender_brief'):
            response=client.post('/web-api/materials/documents',headers=test_web.HEADERS,json={'kind':kind,'title':'【示例】历史'+kind,'body':'本人整理文献。'})
            assert response.status_code==201,response.text
            page.goto(origin+'/materials?document='+response.json()['id'])
            expect(main.get_by_label('A4 预览')).to_contain_text('本人整理文献。')
            main.get_by_role('button',name='手动修改',exact=True).click()
            main.get_by_label('正文',exact=True).fill('本人整理文献，补充手动核对内容。')
            expect(main.get_by_label('保存状态')).to_have_text('已保存')
            with page.expect_download() as download: main.get_by_role('button',name='导出 Word',exact=True).click()
            download.value.save_as(PROOF/f'{width}-legacy-{kind}.docx')
            assert (PROOF/f'{width}-legacy-{kind}.docx').read_bytes().startswith(b'PK')
        uploaded=client.post('/web-api/materials/forms/upload',headers=test_web.HEADERS,files={'file':('【示例】旧报名表.docx',sample_docx(),'application/vnd.openxmlformats-officedocument.wordprocessingml.document')},data={'request_id':str(uuid4())})
        assert uploaded.status_code==201,uploaded.text
        form=client.post('/web-api/materials/forms/analyze',headers=test_web.HEADERS,json={'request_id':str(uuid4()),'file_id':uploaded.json()['id']})
        assert form.status_code==201,form.text
        page.goto(origin+'/materials?document='+form.json()['id'])
        main.get_by_role('button',name='手动修改',exact=True).click()
        expect(main.locator('.form-review')).to_be_visible()
        assert not errors,errors
        CHECKS.append(dict(width=width,four_types=True,legacy_folders=True,legacy_types_editable=True,native_exports=True))


def without_profile(browser,origin,client,width):
    test_web.signup(client, ACCOUNT_DIR, f'materials-no-profile-{width}@example.org')
    with browser.new_context(viewport={'width':width,'height':900},locale='zh-CN') as context:
        context.add_cookies([dict(name=c.name,value=c.value,domain='127.0.0.1',path='/') for c in client.cookies.jar])
        page=context.new_page();page.set_default_timeout(30000)
        main=page.locator('#main-content')
        page.goto(origin+'/materials?view=new&kind=resume')
        expect(main.get_by_role('checkbox',name='参考我的个人画像')).not_to_be_checked()
        main.get_by_role('button',name='手动新建',exact=True).click()
        # The new item is listed in its folder and marked as just created; open it from there.
        created = main.locator('.material-highlight a')
        expect(created).to_be_visible()
        created.click()
        expect(main.get_by_role('img',name='简历预览，第 1 页')).to_be_visible(timeout=60000)
        CHECKS.append(dict(width=width,manual_without_profile=True))


def main():
    global ACCOUNT_DIR
    PROOF.mkdir(parents=True,exist_ok=True)
    (PROOF/'workspace-layout.json').write_text('[]')
    with TemporaryDirectory() as folder,socket.socket() as listener:
        root=Path(folder);ACCOUNT_DIR=root/'accounts';os.environ['BAOYAN_TEMPLATE_ROOT']=str(make_templates(root/'templates'));listener.bind(('127.0.0.1',0));origin=f'http://127.0.0.1:{listener.getsockname()[1]}'
        app=create_web_app(Settings(root/'data','synthetic-key',collection_enabled=False),account_settings=AccountSettings(data_dir=ACCOUNT_DIR,public_origin=origin),frontend_dir=ROOT/'frontend/dist',enqueue=lambda _:None,notice_enqueue=lambda _:None)
        server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False));thread=threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        with patch.object(test_web,'HEADERS',{'Origin':origin,'X-Workspace-Client':'web'}),patch.dict(os.environ,{'MODEL_API_KEY':'synthetic-fixture','MODEL_NAME':'fixture'}),patch.object(service,'json_completion',completion),patch.object(smart,'json_completion',completion),patch.object(resume_service,'json_completion',completion),patch.object(ppt_service,'json_completion',completion),patch.object(form_service,'json_completion',completion):
            thread.start()
            try:
                for _ in range(2400):
                    if server.started:break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin,trust_env=False,timeout=30,limits=httpx.Limits(max_keepalive_connections=0)) as client,sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440,390):
                        without_profile(browser,origin,client,width)
                        verify(browser,origin,client,width)
                    browser.close()
            finally:server.should_exit=True;thread.join(10);assert not thread.is_alive();gc.collect()
    (PROOF/'report.json').write_text(json.dumps(dict(status='passed',checks=CHECKS,model_calls=len(MODEL_CALLS)),ensure_ascii=False,indent=2),encoding='utf8')
    print(CHECKS)

if __name__=='__main__':main()
