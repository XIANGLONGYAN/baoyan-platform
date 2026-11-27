"""Structured PPT journeys at 1440/390px; real renderers, local model/API fixtures."""
import base64
from copy import deepcopy
import os
from pathlib import Path
import re
import sys
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from materials_editor_browser import Api as MaterialsApi, DIST, SITE, NOW, APPLICATION, ITEM_RESUME, until
from baoyan.modules.materials.ppt.model import PptContent
from baoyan.modules.materials.ppt.render import sample, render_pdf, render_pptx, page_image, template_preview

PROOF = DIST.parents[1] / 'var' / 'ppt-proof'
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


def verify(browser, width):
    api = Api()
    page = browser.new_page(viewport={'width': width, 'height': 1000}, locale='zh-CN')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    def serve(route):
        url = urlsplit(route.request.url)
        if not route.request.url.startswith(SITE + '/'):
            return route.abort()
        if not url.path.startswith('/web-api/'):
            return route.fulfill(path=DIST / url.path.lstrip('/') if url.path.startswith('/assets/') else DIST / 'index.html')
        path = url.path[len('/web-api'):]
        if path.startswith('/materials/ppt/templates/'):
            return route.fulfill(body=template_preview(path.split('/')[-2]), content_type='image/png')
        if '/export/' in path:
            record = api.documents[path.split('/')[3]]
            content = PptContent.model_validate(record['ppt_content'])
            api.calls.append((path, parse_qs(url.query)))
            format = path.rsplit('/', 1)[1]
            data = render_pdf(content, record['template'])[0] if format == 'pdf' else render_pptx(content, record['template'])
            return route.fulfill(body=data, content_type='application/pdf' if format == 'pdf' else 'application/vnd.openxmlformats-officedocument.presentationml.presentation',
                                 headers={'Content-Disposition': f'attachment; filename="presentation.{format}"'})
        body = route.request.post_data_json if route.request.post_data else None
        api.headers.append((path, route.request.headers.get('x-workspace-user')))
        if path == '/materials/ppt/revise' and api.hold_ai:
            api.held = (route, body)
            return
        status, value = api.handle(route.request.method, path, parse_qs(url.query), body)
        route.fulfill(status=status, json=value)
    page.route('**/*', serve)
    main = page.locator('#main-content')
    def show(tab):
        if width < 900 or tab != '预览':
            main.get_by_role('group', name='PPT 编辑视图').get_by_role('button', name=tab, exact=True).click()
    def proof(name):
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), name
        page.screenshot(path=PROOF / f'{width}-{name}.png', full_page=True)
    def settled():
        until(page, lambda: main.locator('.ppt-stage').get_attribute('aria-busy') == 'false', 'preview settled')
    def render_title(title):
        until(page, lambda: any(c['content']['slides'][0]['title'] == title for c in api.sent('/materials/ppt/render')), title)
        settled()

    page.goto(SITE + f'/materials?view=new&kind=presentation&application={APPLICATION}&item={ITEM_RESUME}')
    expect(main.get_by_role('heading', name='新建 PPT')).to_be_visible()
    expect(main.get_by_label('用途', exact=True)).to_have_value('面试自我介绍')
    expect(main.get_by_label('时长')).to_have_value('5')
    expect(main.get_by_role('img', name='经典学术模板预览')).to_be_visible()
    proof('new')
    main.get_by_role('button', name='从空白开始').click()
    expect(main.locator('.ppt-editor')).to_be_visible()
    expect(main.get_by_label('标题', exact=True)).to_have_value('自我介绍')
    until(page, lambda: api.project['data']['checklist'][1]['material_id'] is not None, 'linked to application')
    linked = api.project['data']['checklist'][1]
    assert linked['done'] and linked['material_id'] == list(api.documents)[-1]
    assert api.sent('/materials/ppt')[0]['application_id'] == APPLICATION
    proof('blank')

    page.goto(SITE + '/materials?view=new&kind=presentation&application=&item=&template=ppt-modern')
    main.get_by_label('名称', exact=True).fill('【示例】面试自我介绍')
    main.get_by_label('用途', exact=True).select_option('科研汇报')
    main.get_by_label('时长').select_option('8')
    main.get_by_role('button', name='从个人资料生成').click()
    expect(main.locator('.ppt-editor')).to_be_visible()
    made = list(api.documents)[-1]
    assert api.sent('/materials/ppt/from-profile')[-1]['duration'] == 8
    assert api.sent('/materials/ppt/from-profile')[-1]['application_id'] is None
    assert api.sent('/materials/ppt/from-profile')[-1]['item_id'] is None
    assert api.documents[made]['template'] == 'ppt-modern'
    expect(main.locator('.ppt-slide-list li')).to_have_count(2)
    settled()
    show('预览')
    image = main.get_by_role('img', name='第 1 页预览')
    expect(image).to_be_visible()
    before = image.get_attribute('src')
    proof('generated-preview')
    main.get_by_role('button', name='下一页', exact=True).click()
    expect(main.get_by_role('img', name='第 2 页预览')).to_be_visible()
    main.get_by_role('button', name='上一页', exact=True).click()
    settled()
    show('内容')
    main.get_by_label('标题', exact=True).fill('【示例】修改后的介绍')
    render_title('【示例】修改后的介绍')
    show('预览')
    expect(image).not_to_have_attribute('src', before)
    proof('edited-preview')
    show('内容')
    original_notes = main.get_by_label('讲稿', exact=True).input_value()
    main.get_by_label('修改要求').fill('让表达更简洁')
    main.get_by_role('button', name='修改当前页').click()
    suggestion = main.get_by_label('AI 修改建议')
    expect(suggestion).to_be_visible()
    expect(main.get_by_label('讲稿', exact=True)).to_have_value(original_notes)
    suggestion.get_by_role('button', name='采用', exact=True).click()
    expect(main.get_by_label('讲稿', exact=True)).to_have_value('【示例】这是精简后的讲稿。')
    suggestion.get_by_role('button', name='撤销', exact=True).click()
    expect(main.get_by_label('讲稿', exact=True)).to_have_value(original_notes)
    expect(suggestion).to_have_count(0)
    main.get_by_role('button', name='修改当前页').click()
    suggestion.get_by_role('button', name='采用', exact=True).click()
    proof('ai-adopted')
    # A proposal arriving after manual editing must never overwrite the new text.
    api.hold_ai = True
    main.get_by_label('修改要求').fill('再调整一次')
    main.get_by_role('button', name='修改当前页').click()
    until(page, lambda: api.held is not None, 'held AI response')
    main.get_by_label('讲稿', exact=True).fill('【示例】模型等待时手动编辑的讲稿')
    route, body = api.held
    status, value = api.handle('POST', '/materials/ppt/revise', {}, body)
    route.fulfill(status=status, json=value)
    api.hold_ai = False
    expect(main.get_by_text('这一页已修改，请重新发送 AI 修改。')).to_be_visible()
    expect(main.get_by_label('讲稿', exact=True)).to_have_value('【示例】模型等待时手动编辑的讲稿')
    expect(suggestion).to_have_count(0)
    # Reordering, adding and deleting keep current-page identity.
    main.get_by_role('button', name='下移', exact=True).click()
    expect(main.locator('.ppt-slide-list button[aria-current=step]')).to_contain_text('2. 【示例】修改后的介绍')
    main.get_by_role('button', name='上移', exact=True).click()
    main.get_by_role('button', name='＋ 添加一页').click()
    expect(main.locator('.ppt-slide-list li')).to_have_count(3)
    expect(main.get_by_label('标题', exact=True)).to_have_value('')
    page.once('dialog', lambda dialog: dialog.accept())
    main.get_by_role('button', name='删除这一页', exact=True).click()
    expect(main.locator('.ppt-slide-list li')).to_have_count(2)
    main.locator('.ppt-slide-list button').first.click()
    show('模板')
    main.get_by_role('button', name='经典学术', exact=True).click()
    expect(main.get_by_role('button', name='经典学术', exact=True)).to_have_attribute('aria-pressed', 'true')
    proof('template')
    show('内容')
    expect(main.get_by_label('标题', exact=True)).to_have_value('【示例】修改后的介绍')
    expect(main.get_by_label('讲稿', exact=True)).to_have_value('【示例】模型等待时手动编辑的讲稿')
    # All navigation is guarded, then export saves this template/content revision first.
    main.get_by_role('link', name='← 全部材料').click()
    dialog = page.get_by_role('dialog', name='修改尚未保存')
    expect(dialog).to_be_visible()
    dialog.get_by_role('button', name='继续编辑').click()
    expect(main.get_by_role('button', name='导出 PPTX', exact=True)).to_be_enabled()
    with page.expect_download() as download:
        main.get_by_role('button', name='导出 PPTX', exact=True).click()
    download.value.save_as(PROOF / f'{width}-presentation.pptx')
    expect(main.get_by_role('button', name='已保存', exact=True)).to_be_visible()
    saved = api.sent(f'/materials/ppt/{made}')[-1]
    assert saved['template'] == 'ppt-classic' and saved['content']['slides'][0]['notes'] == '【示例】模型等待时手动编辑的讲稿'
    assert api.documents[made]['revision'] == 2
    with page.expect_download() as download:
        main.get_by_role('button', name='导出 PDF', exact=True).click()
    download.value.save_as(PROOF / f'{width}-presentation.pdf')
    proof('saved')
    # A rejected model output preserves the user's slide and reports the failure.
    api.fail_ai = True
    main.get_by_label('修改要求').fill('检查表达')
    main.get_by_role('button', name='修改当前页').click()
    expect(main.get_by_role('alert')).to_contain_text('事实')
    expect(main.get_by_label('标题', exact=True)).to_have_value('【示例】修改后的介绍')
    # Restore a tab draft without erasing it with an older saved revision.
    main.get_by_label('标题', exact=True).fill('【示例】未保存的草稿')
    until(page, lambda: '未保存的草稿' in (page.evaluate(f"sessionStorage.getItem('baoyan.ppt-draft.fixture.{made}')") or ''), 'draft persisted')
    page.reload()
    expect(main.get_by_label('标题', exact=True)).to_have_value('【示例】未保存的草稿')
    proof('draft-restored')
    assert all(owner == 'fixture' for path, owner in api.headers if path.startswith('/materials/ppt') or path.startswith('/applications/projects/')), api.headers
    assert not api.unexpected, api.unexpected
    assert not errors, errors
    page.context.close()
    print(f'{width}px: PASS', flush=True)


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    for template in ('ppt-classic', 'ppt-modern'):
        (PROOF / f'{template}.png').write_bytes(template_preview(template))
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path,
                                     chromium_sandbox=sys.platform.startswith('linux'))
        for width in (1440, 390):
            verify(browser, width)
        browser.close()
