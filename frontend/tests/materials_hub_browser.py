"""R2 materials hub with real accounts/SQLite/native exports. Model outputs are controlled local fixtures."""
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
PROOF=ROOT/'var/materials-hub-proof'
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
        return Generated(title='Personal Statement' if english else '【示例】个人陈述',body='I hope to continue my research.' if english else '本人整理文献，关注传播问题。',evidence_ids=[context['evidence'][0]['id']],missing_information=[]),{},'fixture'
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
    headers=test_web.HEADERS
    with browser.new_context(viewport={'width':width,'height':950},locale='zh-CN',accept_downloads=True) as context:
        context.add_cookies([dict(name=c.name,value=c.value,domain='127.0.0.1',path='/') for c in client.cookies.jar])
        page=context.new_page();page.set_default_timeout(25000);expect.set_options(timeout=25000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        main=page.locator('#main-content')
        page.goto(origin+'/materials')
        expect(main.get_by_label('模板条',exact=True)).to_be_visible()
        expect(main.get_by_role('heading',name='开始制作',exact=True)).to_be_visible()
        for gone in ('准备制作','已制作','新建申请','贴入学校要求'):
            expect(main.get_by_text(gone,exact=True)).to_have_count(0)
        settled(page,'start',width)
        main.get_by_role('link',name='全部模板',exact=True).click()
        expect(page).to_have_url(origin+'/materials/templates')
        expect(main.get_by_role('heading',name=re.compile('^模板库'))).to_be_visible()
        expect(main.get_by_role('img',name='经典学术示例',exact=True)).to_be_visible()
        settled(page,'resume-templates',width)
        main.get_by_role('group',name='模板类型').get_by_role('button',name='PPT',exact=True).click()
        expect(main.get_by_role('img',name='现代简约模板预览')).to_be_visible()
        settled(page,'ppt-templates',width)
        main.get_by_role('button',name='现代简约',exact=True).click()
        expect(main.get_by_role('button',name='PPT',exact=True)).to_have_attribute('aria-pressed','true')
        expect(main).to_contain_text('已选模板')
        main.get_by_role('button',name='3. 开始制作').click()
        expect(main.get_by_role('img',name='第 1 页预览')).to_be_visible()
        expect(main.get_by_role('button',name='导出 PPTX')).to_be_visible()
        expect(main.get_by_role('button',name='手动修改')).to_be_visible()
        settled(page,'ppt-workspace',width)
        page.goto(origin+'/materials?view=new&kind=resume')
        main.get_by_role('button',name='3. 开始制作').click()
        expect(main.get_by_role('img',name='简历预览，第 1 页')).to_be_visible()
        settled(page,'resume-workspace',width)
        # Every text kind, plus custom free text, uses the same workspace and native exports.
        for kind,label in [('statement','个人陈述'),('research_plan','研究计划'),('outreach','套磁邮件'),('introduction','自我介绍'),('recommender_brief','推荐人提纲'),('custom','其他')]:
            page.goto(origin+'/materials?view=new&kind='+kind)
            expect(main.get_by_role('button',name=label,exact=True)).to_have_attribute('aria-pressed','true')
            if kind=='custom':main.get_by_label('材料名称',exact=True).fill('课程介绍')
            main.get_by_role('button',name='3. 开始制作').click()
            expect(main.get_by_label('A4 预览',exact=True)).to_contain_text('本人整理文献')
            expect(main.get_by_role('button',name='导出 PDF')).to_be_visible()
            expect(main.get_by_role('button',name='导出 Word')).to_be_visible()
            settled(page,kind+'-workspace',width)
        # AI applies immediately, undo saves again, manual edits debounce into PATCH.
        main.get_by_label('告诉 AI 怎么改').fill('精简表达')
        main.get_by_role('button',name='发送',exact=True).click()
        expect(main.get_by_label('A4 预览')).to_contain_text('本人梳理文献')
        expect(main.get_by_label('保存状态')).to_have_text('已保存')
        main.get_by_role('button',name='撤销',exact=True).click()
        expect(main.get_by_label('A4 预览')).to_contain_text('本人整理文献')
        expect(main.get_by_label('保存状态')).to_have_text('已保存')
        main.get_by_role('button',name='手动修改',exact=True).click()
        with page.expect_response(lambda r:'/materials/documents/' in r.url and r.request.method=='PATCH') as response:
            main.get_by_label('正文',exact=True).fill('【示例】手动修改正文')
        assert response.value.request.post_data_json['body']=='【示例】手动修改正文'
        docid=page.url.split('document=')[1]
        current=client.get('/web-api/materials/documents/'+docid,headers=headers).json()
        external=client.patch('/web-api/materials/documents/'+docid,headers=headers,json={'expected_revision':current['revision'],'title':current['title'],'body':'【示例】另一个页面更新','reviewed':False})
        assert external.status_code==200,external.text
        main.get_by_label('正文',exact=True).fill('【示例】冲突本地正文')
        expect(main.get_by_label('保存状态')).to_have_text('保存失败')
        expect(main.get_by_label('正文',exact=True)).to_have_value('【示例】冲突本地正文')
        settled(page,'conflict',width)
        main.get_by_role('button',name='读取最新版本').click()
        expect(main.get_by_label('正文',exact=True)).to_have_value('【示例】另一个页面更新')
        # Initial generation failure is shown inside the workspace and has an explicit retry.
        page.goto(origin+'/materials?view=new&kind=statement')
        page.route('**/web-api/materials/smart',lambda r:r.fulfill(status=503,json={'detail':{'code':'MODEL_UNAVAILABLE'}}),times=1)
        main.get_by_role('button',name='3. 开始制作').click()
        expect(main.get_by_role('alert')).to_be_visible()
        expect(main.get_by_role('region',name='成品预览')).to_be_visible()
        main.get_by_role('button',name='重试',exact=True).click()
        expect(main.get_by_label('A4 预览')).to_contain_text('本人整理文献')
        # Upload and fill a real native school form, then reopen it through document=.
        page.goto(origin+'/materials?view=new&kind=application_form')
        main.get_by_label('上传学校表格（Word 或可填写的 PDF）').set_input_files({'name':'【示例】学校表格.docx','mimeType':'application/vnd.openxmlformats-officedocument.wordprocessingml.document','buffer':sample_docx()})
        main.get_by_role('button',name='3. 开始制作').click()
        expect(main.get_by_role('region',name='近似预览')).to_be_visible()
        expect(main.get_by_role('button',name='下载',exact=True)).to_be_visible()
        settled(page,'form-workspace',width)
        page.reload();expect(main.get_by_role('region',name='近似预览')).to_be_visible()
        # Plans need no application; the saved package appears in the shared document inventory.
        page.goto(origin+'/materials?view=new&kind=submission_package')
        main.get_by_label('有什么要求？').fill('需要简历、获奖汇总表和推荐信')
        main.get_by_role('button',name='3. 开始制作').click()
        expect(main.get_by_role('heading',name='文件清单',exact=True)).to_be_visible()
        expect(main.get_by_role('heading',name='缺少的材料',exact=True)).to_be_visible()
        expect(main.get_by_role('region',name='成品预览')).to_contain_text('推荐信')
        packageid=page.url.split('document=')[1]
        inventory=client.get('/web-api/materials/documents',headers=headers).json()
        assert any(d['id']==packageid and d['kind']=='submission_package' for d in inventory)
        main.get_by_role('button',name='手动修改',exact=True).click()
        with page.expect_response(lambda r:'/submission/documents/' in r.url and r.request.method=='PUT') as package_save:
            main.get_by_label('文件 1',exact=True).fill('改名后的简历')
        assert package_save.value.request.post_data_json['entries'][0]['name']=='改名后的简历'
        expect(main.get_by_role('region',name='成品预览')).to_contain_text('改名后的简历')
        main.get_by_role('button',name='对话',exact=True).click()
        main.get_by_label('告诉 AI 怎么改').fill('简历放在最前面');main.get_by_role('button',name='发送',exact=True).click()
        expect(main.get_by_label('对话记录')).to_contain_text('重新整理提交计划')
        expect(main.get_by_label('保存状态')).to_have_text('已保存')
        with page.expect_download() as downloaded:main.get_by_role('button',name='下载',exact=True).click()
        downloaded.value.save_as(PROOF/f'{width}-submission.zip')
        from zipfile import ZipFile
        with ZipFile(PROOF/f'{width}-submission.zip') as archive:assert len(archive.namelist())==2
        settled(page,'submission-workspace',width)
        page.reload();expect(main.get_by_role('heading',name='文件清单')).to_be_visible()
        # Old text resumes remain editable and can still be structured.
        page.goto(origin+'/materials?document='+old['id'])
        expect(main.get_by_role('button',name='转成结构化简历')).to_be_visible()
        main.get_by_role('button',name='转成结构化简历').click()
        expect(main.get_by_role('img',name='简历预览，第 1 页')).to_be_visible()
        # A checklist deep link preselects kind/requirements and marks the exact item complete.
        p=projects[0];item=p['data']['checklist'][1]
        page.goto(origin+f"/materials?view=new&kind=smart&application={p['id']}&item={item['id']}")
        expect(main.get_by_role('button',name='个人陈述',exact=True)).to_have_attribute('aria-pressed','true')
        expect(main.get_by_label('有什么要求？')).to_have_value('提交个人陈述，简明说明研究经历。')
        main.get_by_role('button',name='3. 开始制作').click();expect(main.get_by_label('A4 预览')).to_be_visible()
        linked=client.get('/web-api/applications/projects/'+p['id'],headers=headers).json()['data']['checklist'][1]
        assert linked['done'] and linked['material_id']==page.url.split('document=')[1]
        settled(page,'deep-link',width)
        assert not errors,errors
        CHECKS.append({'width':width,'all_kinds':True,'templates':True,'auto_apply_undo':True,'autosave_conflict':True,'native_exports':True,'deep_link':True,'no_overflow':True})


def main():
    global ACCOUNT_DIR
    PROOF.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as folder,socket.socket() as listener:
        root=Path(folder);ACCOUNT_DIR=root/'accounts';listener.bind(('127.0.0.1',0));origin=f'http://127.0.0.1:{listener.getsockname()[1]}'
        app=create_web_app(Settings(root/'data','synthetic-key',collection_enabled=False),account_settings=AccountSettings(data_dir=ACCOUNT_DIR,public_origin=origin),frontend_dir=ROOT/'frontend/dist',enqueue=lambda _:None,notice_enqueue=lambda _:None)
        server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False));thread=threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        with patch.object(test_web,'HEADERS',{'Origin':origin,'X-Workspace-Client':'web'}),patch.dict(os.environ,{'MODEL_API_KEY':'synthetic-fixture','MODEL_NAME':'fixture'}),patch.object(service,'json_completion',completion),patch.object(smart,'json_completion',completion),patch.object(resume_service,'json_completion',completion),patch.object(ppt_service,'json_completion',completion),patch.object(form_service,'json_completion',completion):
            thread.start()
            try:
                for _ in range(200):
                    if server.started:break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin,trust_env=False,timeout=30,limits=httpx.Limits(max_keepalive_connections=0)) as client,sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440,390):verify(browser,origin,client,width)
                    browser.close()
            finally:server.should_exit=True;thread.join(10);assert not thread.is_alive();gc.collect()
    (PROOF/'report.json').write_text(json.dumps(dict(status='passed',checks=CHECKS,model_calls=len(MODEL_CALLS)),ensure_ascii=False,indent=2),encoding='utf8')
    print(CHECKS)

if __name__=='__main__':main()
