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
from baoyan.modules.materials.resume.schemas import Extracted

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/tests'))
import test_web
from test_profile_intake import submission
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
        p=client.post('/web-api/applications/projects',headers=test_web.HEADERS,json={'request_id':str(uuid4()),'data':{'school':school,'program':'夏令营','deadline':'2027-06-10T00:00:00+08:00','checklist':[{'id':str(uuid4()),'title':'个人简历'},{'id':str(uuid4()),'title':'个人陈述'}]}})
        assert p.status_code==201,p.text;ids.append(p.json())
    old=client.post('/web-api/materials/documents',headers=test_web.HEADERS,json={'kind':'resume','title':'【示例】旧文字简历','body':'【示例】同学\n本人整理文献，关注传播问题。'}).json()
    # A historical package must stay downloadable even though making new packages has disappeared.
    package=client.post('/web-api/materials/packages',headers=test_web.HEADERS,json={'request_id':str(uuid4()),'title':'【示例】旧材料包','confirmed':True,'items':[{'source':'document','id':old['id'],'revision':1,'format':'pdf'}]})
    assert package.status_code==201,package.text
    return ids,old


def verify(browser,origin,client,width):
    projects,old=seed(client,width)
    with browser.new_context(viewport={'width':width,'height':950},locale='zh-CN') as context:
        context.add_cookies([dict(name=c.name,value=c.value,domain='127.0.0.1',path='/') for c in client.cookies.jar])
        page=context.new_page();page.set_default_timeout(15000);expect.set_options(timeout=15000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
        page.goto(origin+'/materials');main=page.locator('#main-content')
        expect(main.get_by_role('heading',name='模板库',exact=True)).to_be_visible()
        expect(main.get_by_role('heading',name='制作材料',exact=True)).to_be_visible()
        expect(main.get_by_role('group',name='模板类型').get_by_role('button',name='简历',exact=True)).to_have_attribute('aria-pressed','true')
        expect(main.locator('a.resume-template')).to_have_count(2)
        main.get_by_role('group',name='模板类型').get_by_role('button',name='PPT',exact=True).click()
        expect(main.get_by_role('link',name='用经典学术新建 PPT')).to_be_visible()
        expect(main.get_by_role('link',name='用现代简约新建 PPT')).to_be_visible()
        expect(main.get_by_role('link',name='用经典学术新建 PPT')).to_have_attribute('href',re.compile('kind=presentation'))
        expect(main.get_by_role('group',name='制作状态').get_by_role('button',name='准备制作')).to_have_attribute('aria-pressed','true')
        group=main.get_by_role('region',name='【示例】复旦大学 夏令营',exact=True)
        expect(group).to_contain_text('已完成 0/2')
        expect(group).to_contain_text('截止')
        row=group.locator('li').filter(has=page.get_by_label('完成：个人简历',exact=True))
        expect(row.get_by_role('link',name='制作',exact=True)).to_have_attribute('href',re.compile(r'kind=resume&application=.*&item='))
        for gone in ('原文件','本人核对状态','制作材料包'):
            expect(main.get_by_text(gone,exact=True)).to_have_count(0)
        settled(page,'home',width)

        # Make a resume from the checklist, then see the same completion in the application editor.
        row.get_by_role('link',name='制作',exact=True).click()
        expect(main.get_by_role('radio',name='从履历生成')).to_be_visible()
        main.get_by_role('radio',name='从空白开始').check()
        main.get_by_role('button',name='新建简历',exact=True).click()
        expect(page).to_have_url(re.compile(r'\?document='))
        expect(main.get_by_role('button',name='编辑科研经历')).to_be_visible()
        settled(page,'resume-created',width)
        page.goto(origin+'/materials')
        expect(group.get_by_label('完成：个人简历',exact=True)).to_be_checked()
        expect(group).to_contain_text('已完成 1/2')
        page.goto(origin+'/applications?project='+projects[0]['id'])
        main.get_by_role('button',name=re.compile('^材料清单')).click()
        expect(main.get_by_label('个人简历已准备',exact=True)).to_be_checked()
        # Reverse direction: unchecking in 申请进度 updates the hub's same ChecklistItem.
        main.get_by_label('个人简历已准备',exact=True).uncheck()
        main.get_by_role('button',name='保存项目',exact=True).click()
        expect(main.get_by_role('status').filter(has_text='已保存').first).to_be_visible()
        page.goto(origin+'/materials');expect(group.get_by_label('完成：个人简历',exact=True)).not_to_be_checked()
        settled(page,'checklist-sync',width)

        main.get_by_role('button',name='贴入学校要求',exact=True).click()
        form=main.locator('.hub-add')
        form.get_by_label('申请',exact=True).select_option(projects[0]['id'])
        form.get_by_label('学校要求',exact=True).fill('需要个人简历、个人陈述和获奖情况汇总表。')
        form.get_by_role('button',name='生成清单').click()
        expect(group.get_by_label('完成：获奖情况汇总表',exact=True)).to_be_visible()
        assert client.get('/web-api/applications/projects/'+projects[0]['id'],headers=test_web.HEADERS).json()['data']['material_requirements']=='需要个人简历、个人陈述和获奖情况汇总表。'
        group.get_by_role('button',name='＋ 手动添加',exact=True).click()
        group.get_by_label('材料名称',exact=True).fill('补充证明')
        group.get_by_role('button',name='添加',exact=True).click()
        expect(group.get_by_label('完成：补充证明',exact=True)).to_be_visible()
        settled(page,'requirements',width)

        group.get_by_role('button',name='导出提交文件',exact=True).click()
        export=group.get_by_label('提交文件计划',exact=True)
        export.get_by_role('button',name='生成提交计划').click()
        expect(export.get_by_role('heading',name='包含哪些')).to_be_visible()
        expect(export.get_by_role('heading',name='缺哪些')).to_be_visible()
        expect(export).to_contain_text('推荐信')
        export.get_by_label('调整要求').fill('简历放在最前面')
        export.get_by_role('button',name='重新生成计划').click()
        expect(export.get_by_role('button',name='制作提交文件')).to_be_enabled()
        export.get_by_role('button',name='制作提交文件').click()
        expect(export.get_by_text('提交文件已生成。')).to_be_visible()
        with page.expect_download() as downloaded:export.get_by_role('button',name='下载提交文件').click()
        download=downloaded.value;download.save_as(PROOF/f'{width}-submission.zip')
        from zipfile import ZipFile
        with ZipFile(PROOF/f'{width}-submission.zip') as archive:assert len(archive.namelist())==2
        group.locator('details.hub-export-history summary').click()
        expect(group.locator('details.hub-export-history').get_by_role('button',name='下载',exact=True)).to_be_visible()
        settled(page,'submission-export',width)

        main.get_by_role('button',name='新建 ▾',exact=True).click()
        for label in ('简历','PPT','申请表','智能材料'):expect(main.get_by_label('新建材料',exact=True).get_by_role('link',name=label,exact=True)).to_be_visible()
        main.get_by_label('新建材料',exact=True).get_by_role('link',name='智能材料',exact=True).click()
        expect(main.get_by_label('想写什么？',exact=True)).to_be_visible()
        for label in ('个人陈述','研究计划','套磁邮件','自我介绍','推荐人提纲'):expect(main.get_by_role('button',name=label,exact=True)).to_be_visible()
        main.get_by_role('button',name='个人陈述',exact=True).click()
        main.get_by_label('关联申请（可选）',exact=True).select_option(projects[0]['id'])
        main.locator('details summary').filter(has_text='学校要求').click()
        expect(main).to_contain_text('需要个人简历、个人陈述和获奖情况汇总表。')
        expect(main.get_by_label('语言',exact=True)).to_have_count(0)
        expect(main.get_by_label('目标与要求',exact=True)).to_have_count(0)
        expect(main.get_by_text('参考原文件',exact=True)).to_have_count(0)
        main.get_by_role('button',name='英文',exact=True).click()
        main.get_by_role('button',name='中文',exact=True).click()
        main.get_by_role('button',name='生成草稿',exact=True).click()
        expect(main.get_by_label('正文',exact=True)).to_have_value('本人整理文献，关注传播问题。')
        smart_id=page.url.split('document=')[1]
        main.get_by_label('告诉 AI 怎么改',exact=True).fill('写得精简些')
        main.get_by_role('button',name='发送',exact=True).click()
        suggestions=main.get_by_label('修改建议',exact=True)
        expect(suggestions).to_contain_text('梳')
        # Adoption and undo are reversible, including after the first adoption.
        suggestions.get_by_role('button',name='采用第 1 处').click()
        expect(main.get_by_label('正文',exact=True)).to_have_value('本人梳理文献，关注传播问题。')
        suggestions.get_by_role('button',name='撤销第 1 处').click()
        expect(main.get_by_label('正文',exact=True)).to_have_value('本人整理文献，关注传播问题。')
        main.get_by_role('button',name='AI 审阅',exact=True).click()
        expect(suggestions).to_contain_text('开头可以更精简。')
        suggestions.get_by_role('button',name='采用第 1 处').click()
        if width<900:main.get_by_role('group',name='编辑视图').get_by_role('button',name='预览',exact=True).click()
        expect(main.get_by_role('region',name='A4 预览')).to_contain_text('本人梳理文献')
        paper=main.locator('.smart-paper').bounding_box()
        assert paper and abs(paper['width']/paper['height']-210/297)<.02, paper
        settled(page,'smart-editor',width)
        for label,extension in (('导出 PDF','pdf'),('导出 Word','docx')):
            with page.expect_download() as downloaded:main.get_by_role('button',name=label,exact=True).click()
            downloaded.value.save_as(PROOF/f'{width}-smart.{extension}')
        assert client.get('/web-api/materials/documents/'+smart_id,headers=test_web.HEADERS).json()['body']=='本人梳理文献，关注传播问题。'
        for gone in ('材料功能','另存副本','我已核对个人事实、目标要求和引用'):
            expect(main.get_by_text(gone,exact=True)).to_have_count(0)

        page.goto(origin+'/materials');main.get_by_role('button',name='已制作',exact=True).click()
        main.get_by_label('搜索材料',exact=True).fill('个人陈述')
        main.get_by_label('按申请筛选',exact=True).select_option(projects[0]['id'])
        expect(main.locator('.hub-made > li')).to_have_count(1)
        item=main.locator('.hub-made > li')
        expect(item).to_contain_text('智能材料')
        item.get_by_role('button',name='复制给另一个申请',exact=True).click()
        item.get_by_label('复制到申请',exact=True).select_option(projects[1]['id'])
        item.get_by_role('button',name='复制',exact=True).click()
        expect(item.get_by_role('status')).to_have_text('已复制。')
        main.get_by_label('按申请筛选',exact=True).select_option(projects[1]['id'])
        expect(main.locator('.hub-made > li')).to_have_count(1)
        expect(main.locator('.hub-made > li')).to_contain_text('【示例】北京大学')
        settled(page,'made-filter-copy',width)
        copied=main.locator('.hub-made > li').get_by_role('link').get_attribute('href').split('document=')[1]
        main.locator('.hub-made > li').get_by_role('link').click()
        main.get_by_label('正文',exact=True).fill('准备删除的未保存内容')
        page.once('dialog',lambda dialog:dialog.accept())
        main.get_by_role('button',name='删除材料',exact=True).click()
        expect(page).to_have_url(origin+'/materials')
        assert client.get('/web-api/materials/documents/'+copied,headers=test_web.HEADERS).status_code==404
        main.get_by_role('button',name='已制作',exact=True).click()

        main.get_by_label('搜索材料',exact=True).fill('')
        main.get_by_label('按申请筛选',exact=True).select_option('general')
        expect(main.locator('.hub-made > li').filter(has_text='旧文字简历')).to_contain_text('通用')
        main.locator('details.hub-legacy summary').click()
        with page.expect_download() as downloaded:main.locator('details.hub-legacy').get_by_role('button',name='下载',exact=True).click()
        assert downloaded.value.suggested_filename.endswith('.zip')

        page.goto(origin+'/materials?document='+old['id'])
        main.get_by_role('button',name='转成结构化简历',exact=True).click()
        expect(main.get_by_role('button',name='编辑科研经历')).to_be_visible()
        assert client.get('/web-api/materials/documents/'+old['id'],headers=test_web.HEADERS).json()['content']
        assert client.get('/web-api/materials/documents/'+old['id']+'/versions/1',headers=test_web.HEADERS).json()['body']==old['body']
        settled(page,'legacy-converted',width)
        page.goto(origin+'/materials?view=new&kind=smart')
        main.get_by_label('想写什么？',exact=True).fill('写一份英文自我介绍')
        main.get_by_role('button',name='英文',exact=True).click()
        main.get_by_role('button',name='生成草稿',exact=True).click()
        expect(main.get_by_label('正文',exact=True)).to_have_value('I hope to continue my research.')
        settled(page,'english-material',width)
        assert not errors,errors
        CHECKS.append(dict(width=width,home=True,checklist_both_directions=True,requirements=True,manual=True,submission_download=True,copy=True,smart_assist_undo_export=True,english_material=True,delete_unsaved=True,legacy_conversion=True,no_overflow=True))


def main():
    global ACCOUNT_DIR
    PROOF.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as folder,socket.socket() as listener:
        root=Path(folder);ACCOUNT_DIR=root/'accounts';listener.bind(('127.0.0.1',0));origin=f'http://127.0.0.1:{listener.getsockname()[1]}'
        app=create_web_app(Settings(root/'data','synthetic-key',collection_enabled=False),account_settings=AccountSettings(data_dir=ACCOUNT_DIR,public_origin=origin),frontend_dir=ROOT/'frontend/dist',enqueue=lambda _:None,notice_enqueue=lambda _:None)
        server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False));thread=threading.Thread(target=server.run,kwargs={'sockets':[listener]},daemon=True)
        with patch.object(test_web,'HEADERS',{'Origin':origin,'X-Workspace-Client':'web'}),patch.dict(os.environ,{'MODEL_API_KEY':'synthetic-fixture','MODEL_NAME':'fixture'}),patch.object(service,'json_completion',completion),patch.object(smart,'json_completion',completion),patch.object(resume_service,'json_completion',completion):
            thread.start()
            try:
                for _ in range(200):
                    if server.started:break
                    time.sleep(.05)
                assert server.started
                with httpx.Client(base_url=origin,trust_env=False) as client,sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440,390):verify(browser,origin,client,width)
                    browser.close()
            finally:server.should_exit=True;thread.join(10);assert not thread.is_alive();gc.collect()
    (PROOF/'report.json').write_text(json.dumps(dict(status='passed',checks=CHECKS,model_calls=len(MODEL_CALLS)),ensure_ascii=False,indent=2),encoding='utf8')
    print(CHECKS)

if __name__=='__main__':main()
