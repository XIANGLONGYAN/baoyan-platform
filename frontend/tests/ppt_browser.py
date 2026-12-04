"""Structured PPT journeys at 1440/390px; real renderers, local model/API fixtures."""
import base64
from copy import deepcopy
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from material_workspace_layout import check_workspace

sys.path.insert(0, str(Path(__file__).resolve().parent))
from materials_editor_browser import Api as MaterialsApi, DIST, SITE, NOW, APPLICATION, ITEM_RESUME, until
from baoyan.modules.materials.ppt.model import PptContent
from baoyan.modules.materials.ppt.render import sample, render_pdf, render_pptx, page_image, template_preview

PROOF = Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(DIST.parents[1] / 'var'))) / 'ppt-proof'
CONTENT = sample().model_dump(mode='json')


class Api(MaterialsApi):
    def __init__(self):
        super().__init__()
        self.project['data']['checklist'][1]['title'] = '面试 PPT'
        self.headers = []
        self.held = None
        self.hold_ai = False
        self.fail_ai = False
        self.rendered = {}

    def document(self, content, template, title):
        identifier = f'6f1c2b8e-0000-4000-8000-0000000e{len(self.documents) + 1:04d}'
        record = dict(id=identifier, kind='presentation', title=title, body='', revision=1, created_at=NOW,
                      updated_at=NOW, reviewed=False, evidence=[], evidence_ids=[], missing_information=[],
                      content=None, ppt_content=deepcopy(content), template=template)
        self.documents[identifier] = record
        return record

    def handle(self, method, path, query, body):
        if path.startswith('/materials/ppt'):
            self.calls.append((path, deepcopy(body)))
            if path in ('/materials/ppt', '/materials/ppt/from-profile'):
                content = body.get('content') or (CONTENT if path.endswith('from-profile') else {'slides': [dict(id='blank', layout='cover', title='自我介绍', bullets=[], notes='')]})
                return 201, self.document(content, body['template'], body['title'])
            if path == '/materials/ppt/render':
                content = PptContent.model_validate(body['content'])
                page = min(body['page'], len(content.slides))
                key = (content.model_dump_json(), body['template'], page)
                if key not in self.rendered:
                    pdf, count, missing = render_pdf(content, body['template'])
                    png, width, height = page_image(pdf, page, 1280)
                    self.rendered[key] = dict(template=body['template'], page=page, page_count=count, width=width,
                                              height=height, image='data:image/png;base64,' + base64.b64encode(png).decode(), missing_glyphs=missing)
                return 200, self.rendered[key]
            if path == '/materials/ppt/revise':
                if self.fail_ai:
                    return 422, {'detail': {'code': 'PPT_UNSUPPORTED_FACT'}}
                slide = deepcopy(next(s for s in body['content']['slides'] if s['id'] == body['slide_id']))
                slide.update(bullets=['围绕公共议题传播梳理研究问题', '完成访谈资料整理与交流'], notes='【示例】这是精简后的讲稿。')
                return 200, {'slide': slide}
            if method == 'PUT':
                record = self.documents[path.rsplit('/', 1)[1]]
                if self.conflict_next_save:
                    self.conflict_next_save = False
                    return 409, {'detail': {'code': 'DOCUMENT_REVISION_CONFLICT'}}
                assert record['revision'] == body['expected_revision']
                record.update(title=body['title'], template=body['template'], ppt_content=deepcopy(body['content']), revision=record['revision'] + 1)
                return 200, record
        return super().handle(method, path, query, body)


def verify(browser,width):
    api=Api();page=browser.new_page(viewport={'width':width,'height':950},locale='zh-CN',accept_downloads=True)
    page.set_default_timeout(30000);expect.set_options(timeout=30000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    def serve(route):
        url=urlsplit(route.request.url)
        if not url.path.startswith('/web-api/'):
            return route.fulfill(path=DIST/url.path.lstrip('/') if url.path.startswith('/assets/') else DIST/'index.html')
        path=url.path[len('/web-api'):]
        if path.startswith('/materials/templates/'):
            from materials_editor_browser import TEMPLATE_PNG
            return route.fulfill(body=TEMPLATE_PNG[path.split('/')[3]],content_type='image/png')
        if path.startswith('/materials/ppt/templates/'):
            return route.fulfill(body=template_preview(path.split('/')[-2]),content_type='image/png')
        if '/export/' in path:
            record=api.documents[path.split('/')[3]];content=PptContent.model_validate(record['ppt_content']);format=path.rsplit('/',1)[1]
            assert parse_qs(url.query)['revision']==[str(record['revision'])]
            return route.fulfill(body=render_pdf(content,record['template'])[0] if format=='pdf' else render_pptx(content,record['template']),content_type='application/octet-stream')
        body=route.request.post_data_json if route.request.post_data else None
        api.headers.append((path,route.request.headers.get('x-workspace-user')))
        if path=='/materials/ppt/revise' and api.hold_ai:api.held=(route,body);return
        status,value=api.handle(route.request.method,path,parse_qs(url.query),body)
        return route.fulfill(status=status,json=value)
    page.route('**/*',serve);main=page.locator('#main-content')
    def proof(name):
        check_workspace(page,PROOF,name)
        assert page.evaluate('document.documentElement.scrollWidth<=innerWidth'),name
        page.screenshot(path=PROOF/f'{width}-{name}.png',full_page=True)
    def saved():expect(main.get_by_label('保存状态')).to_have_text('已保存')
    page.goto(SITE+f'/materials?view=new&kind=presentation&template=ppt-modern&application={APPLICATION}&item={ITEM_RESUME}')
    expect(main.get_by_role('button',name='PPT',exact=True)).to_have_attribute('aria-pressed','true')
    main.get_by_label('用途',exact=True).select_option('科研汇报');main.get_by_label('时长',exact=True).select_option('8')
    main.get_by_label('有什么要求？',exact=True).fill('讲清楚研究问题')
    main.get_by_role('button',name='生成草稿',exact=True).click(); main.locator('.material-highlight a').click()
    expect(main.get_by_role('img',name='第 1 页预览')).to_be_visible();saved()
    assert api.sent('/materials/ppt/from-profile')[-1]['duration']==8
    assert api.sent('/materials/ppt/from-profile')[-1]['requirements']=='讲清楚研究问题'
    assert api.project['data']['checklist'][1]['done']
    proof('generated')
    main.get_by_role('button',name='下一页',exact=True).click();expect(main.get_by_role('img',name='第 2 页预览')).to_be_visible()
    main.get_by_role('button',name='上一页',exact=True).click()
    main.get_by_role('button',name='手动修改',exact=True).click();expect(main.locator('.ppt-slide-list li')).to_have_count(2)
    original=main.get_by_label('讲稿',exact=True).input_value()
    main.get_by_label('标题',exact=True).fill('【示例】修改后的介绍');saved()
    until(page,lambda:main.locator('.material-slide-paper').get_attribute('aria-busy')=='false','render settled')
    before=main.get_by_role('img',name='第 1 页预览').get_attribute('src')
    main.get_by_role('button',name='对话',exact=True).click();main.get_by_label('告诉 AI 怎么改').fill('更精简');main.get_by_role('button',name='发送',exact=True).click()
    saved();expect(main.get_by_label('对话记录')).to_contain_text('已调整当前页')
    main.get_by_role('button',name='手动修改',exact=True).click();expect(main.get_by_label('讲稿',exact=True)).to_have_value('【示例】这是精简后的讲稿。')
    until(page,lambda:main.get_by_role('img',name='第 1 页预览').get_attribute('src')!=before,'AI preview updated')
    main.get_by_role('button',name='对话',exact=True).click();main.get_by_role('button',name='撤销',exact=True).click();saved()
    main.get_by_role('button',name='手动修改',exact=True).click();expect(main.get_by_label('讲稿',exact=True)).to_have_value(original)
    # In-flight AI locks manual inputs, so a late response cannot overwrite concurrent edits.
    main.get_by_role('button',name='对话',exact=True).click();api.hold_ai=True
    main.get_by_label('告诉 AI 怎么改').fill('再精简');main.get_by_role('button',name='发送',exact=True).click()
    until(page,lambda:api.held is not None,'AI held')
    main.get_by_role('button',name='手动修改',exact=True).click();expect(main.get_by_label('讲稿',exact=True)).to_be_disabled()
    route,body=api.held;status,value=api.handle('POST','/materials/ppt/revise',{},body);route.fulfill(status=status,json=value);api.hold_ai=False
    expect(main.get_by_label('讲稿',exact=True)).to_be_enabled();saved()
    main.get_by_role('button',name='下移',exact=True).click();expect(main.locator('.ppt-slide-list button[aria-current=step]')).to_contain_text('2. 【示例】修改后的介绍')
    main.get_by_role('button',name='上移',exact=True).click()
    main.get_by_role('button',name='＋ 添加一页').click();expect(main.locator('.ppt-slide-list li')).to_have_count(3)
    main.get_by_role('button',name='删除这一页',exact=True).click();expect(main.locator('.ppt-slide-list li')).to_have_count(2);saved()
    proof('edited')
    api.conflict_next_save=True;main.get_by_label('讲稿',exact=True).fill('【示例】冲突本地稿')
    expect(main.get_by_label('保存状态')).to_have_text('保存失败');expect(main.get_by_label('讲稿',exact=True)).to_have_value('【示例】冲突本地稿')
    main.get_by_role('button',name='读取最新版本').click();saved()
    for label,format in [('导出 PPTX','pptx'),('导出 PDF','pdf')]:
        with page.expect_download() as download:main.get_by_role('button',name=label).click()
        target=PROOF/f'{width}-presentation.{format}';download.value.save_as(target)
        if format=='pptx':
            from zipfile import ZipFile
            with ZipFile(target) as archive:assert 'ppt/slides/slide1.xml' in archive.namelist()
        else:
            from pypdf import PdfReader
            assert len(PdfReader(target).pages)==2
    main.get_by_role('button',name='对话',exact=True).click();api.fail_ai=True
    main.get_by_label('告诉 AI 怎么改').fill('编造获奖');main.get_by_role('button',name='发送',exact=True).click()
    expect(main.get_by_role('alert')).to_contain_text('没有的事实')
    expect(main.get_by_label('未应用的修改')).to_contain_text('没有的事实')
    proof('rejected');assert not errors,errors
    assert all(owner=='fixture' for path,owner in api.headers if path.startswith('/materials/'))
    page.context.close();print(f'{width}px PPT: PASS',flush=True)

if __name__=='__main__':
    PROOF.mkdir(parents=True,exist_ok=True)
    (PROOF/'workspace-layout.json').write_text('[]')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=sys.platform.startswith('linux'))
        for width in (1440,390):verify(browser,width)
        browser.close()
