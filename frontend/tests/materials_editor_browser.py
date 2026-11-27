"""申请材料: template library, new resume, the structured editor, AI 修改 / AI 审阅 and application context.

The built frontend runs against route-mocked /web-api/* responses: no backend, model or network. The mocks keep
documents and the application in memory so saves, links and replays behave like the real API. Every resume, file
and application here is fictional and marked 【示例】.
"""
import base64
from copy import deepcopy
import os
from pathlib import Path
import re
import struct
from urllib.parse import parse_qs, urlsplit
import zlib

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / 'dist'
PROOF = DIST.parents[1] / 'var' / 'materials-editor-proof'
SITE = 'http://127.0.0.1:5173'
NOW = '2026-11-24T08:00:00+00:00'
APPLICATION = '6f1c2b8e-0000-4000-8000-0000000a0001'
ITEM_STATEMENT = '6f1c2b8e-0000-4000-8000-0000000a0011'
ITEM_RESUME = '6f1c2b8e-0000-4000-8000-0000000a0012'
FILE_ID = '6f1c2b8e-0000-4000-8000-0000000f0001'
OVERFLOW = 'document.documentElement.scrollWidth - innerWidth'
OPENED = re.compile(r'[?&]document=')

RES1_OLD = ['参与访谈相关工作，协助整理和分析资料', '参与问卷调查，进行了一些数据分析']
RES1_NEW = ['负责访谈提纲设计，完成访谈的转录与编码', '设计并发放问卷，独立完成数据清洗与描述统计']
RES2_OLD = '梳理相关文献，完成综述初稿'
RES2_REVISED = '系统梳理国内外文献，完成文献综述初稿'
RES2_REVIEWED = '梳理国内外相关文献，独立完成文献综述初稿并在课题组汇报'


def entry(key, title, subtitle='', start='', end='', meta='', bullets=(), pairs=()):
    return {'id': key, 'title': title, 'subtitle': subtitle, 'meta': meta, 'start': start, 'end': end,
            'bullets': list(bullets), 'pairs': [{'label': a, 'value': b} for a, b in pairs]}


CONTENT = {
    'basics': {'name': '【示例】林知远', 'phone': '138-0000-0000', 'email': 'lin@example.com', 'intent': '新闻传播学 学术型硕士', 'extra_lines': []},
    'sections': [
        {'id': 'education', 'kind': 'education', 'title': '教育背景', 'entries': [
            entry('edu-1', '【示例】华东某大学', '新闻传播学（本科）', '2023.09', '2027.06', '均分 89.6 / 100')]},
        {'id': 'research', 'kind': 'research', 'title': '科研经历', 'entries': [
            entry('res-1', '短视频平台中的公共议题传播', '大创项目　核心成员', '2025.03', '至今', bullets=RES1_OLD),
            entry('res-2', '县级融媒体中心的用户参与机制', '研究助理', '2024.09', '2025.01', bullets=[RES2_OLD])]},
        {'id': 'projects', 'kind': 'projects', 'title': '项目与实践', 'entries': [
            entry('pro-1', '校报融媒体中心', '副主编', '2023.10', '2025.06', bullets=['策划校园专题报道 9 期'])]},
        {'id': 'awards', 'kind': 'awards', 'title': '获奖', 'entries': [entry('awd-1', '全国大学生广告艺术大赛', '省级二等奖', '2024.06')]},
        {'id': 'skills', 'kind': 'skills', 'title': '技能', 'entries': [entry('skl-1', '', pairs=[('软件', 'NVivo、Python、SPSS')])]},
    ]}
ENTRIES = sum(len(s['entries']) for s in CONTENT['sections'])
SKELETON = {'basics': {'name': '', 'phone': '', 'email': '', 'intent': '', 'extra_lines': []},
            'sections': [{'id': f'blank-{k}', 'kind': k, 'title': t, 'entries': []}
                         for k, t in (('education', '教育背景'), ('research', '科研经历'), ('projects', '项目与实践'), ('awards', '获奖'), ('skills', '技能'))]}


def png(width, height, rgb):
    """A solid PNG from the standard library, so CI needs no imaging package."""
    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)
    raw = b''.join(b'\x00' + bytes(rgb) * width for _ in range(height))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', width, height, 8, 2, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(raw)) + chunk(b'IEND', b''))


TEMPLATE_PNG = {'classic': png(105, 148, (236, 238, 236)), 'modern': png(105, 148, (220, 236, 228))}
PAGE_PNG = {(t, p): 'data:image/png;base64,' + base64.b64encode(png(105, 148, c)).decode()
            for (t, p), c in {('classic', 1): (250, 250, 250), ('classic', 2): (240, 240, 240),
                              ('modern', 1): (246, 252, 249), ('modern', 2): (236, 246, 240)}.items()}


def bullets_of(content, key):
    return next(e['bullets'] for s in content['sections'] for e in s['entries'] if e['id'] == key)


class Api:
    """In-memory stand-in for the materials and applications API."""

    def __init__(self):
        self.documents, self.calls, self.unexpected = {}, [], []
        self.conflict_next_save = False
        self.project = {'id': APPLICATION, 'revision': 1, 'created_at': NOW, 'updated_at': NOW, 'profile_hash': None, 'change': 'created',
                        'material_refs': [], 'data': {
                            'school': '【示例】复旦大学', 'department': '新闻学院', 'program': '夏令营', 'cycle': '夏令营', 'stage': 'preparing',
                            'profile_revision': None, 'deadline': None, 'interview_at': None, 'follow_up_at': None, 'source_url': None,
                            'notes': '', 'contacts': [], 'offer': None, 'archived': False, 'checklist': [
                                {'id': ITEM_STATEMENT, 'title': '个人陈述', 'done': False, 'material_id': None, 'material_revision': None},
                                {'id': ITEM_RESUME, 'title': '个人简历', 'done': False, 'material_id': None, 'material_revision': None}]}}

    def sent(self, name):
        return [body for kind, body in self.calls if kind == name]

    def document(self, content, template, title, revision=1, **extra):
        number = len(self.documents) + 1
        identifier = f'6f1c2b8e-0000-4000-8000-0000000d{number:04d}'
        record = {'id': identifier, 'kind': 'resume', 'title': title, 'body': '', 'revision': revision, 'created_at': NOW,
                  'updated_at': NOW, 'reviewed': False, 'evidence': [], 'evidence_ids': [], 'missing_information': [],
                  'content': deepcopy(content), 'template': template, **extra}
        self.documents[identifier] = record
        return record

    def handle(self, method, path, query, body):
        """(status, json) for an API call; `path` is below /web-api."""
        if method == 'GET':
            if path == '/auth/me':
                return 200, {'id': 'fixture', 'email': 'user@example.org', 'display_name': '【示例】林同学', 'is_verified': True, 'is_active': True}
            if path == '/profile-intake':
                return 200, {'latest': {'profile_revision': 1, 'profile_hash': 'fixture', 'created_at': NOW, 'student_profile': {}},
                             'draft': None, 'revisions': [{'profile_revision': 1, 'created_at': NOW}], 'questionnaire_started': True}
            if path == '/materials/capabilities':
                return 200, {'generation_ready': True, 'kinds': {}, 'upload_limit_bytes': 5242880, 'file_formats': [], 'export_formats': []}
            if path == '/materials/templates':
                return 200, [{'id': 'classic', 'name': '经典学术', 'kind': 'resume'}, {'id': 'modern', 'name': '现代简约', 'kind': 'resume'}]
            if path == '/materials/current-resume':
                return 200, {'id': FILE_ID, 'filename': '【示例】林知远简历.pdf', 'media_type': 'application/pdf', 'bytes': 81234,
                             'sha256': 'a' * 64, 'created_at': NOW, 'text': '【示例】简历原文', 'parse_warning': None, 'current_resume': True}
            if path == '/materials/documents':
                return 200, [{k: d[k] for k in ('id', 'kind', 'title', 'revision', 'updated_at', 'reviewed', 'template')} for d in self.documents.values()]
            if path.startswith('/materials/documents/') and path.count('/') == 3:
                record = self.documents.get(path.rsplit('/', 1)[1])
                return (200, record) if record else (404, {'detail': {'code': 'DOCUMENT_NOT_FOUND'}})
            if path == '/applications/projects':
                return 200, {'items': [self.project], 'total': 1, 'offset': 0, 'limit': 30}
            if path == f'/applications/projects/{APPLICATION}':
                return 200, self.project
            return 200, []  # header feeds, file lists and packages are empty here
        self.calls.append((path, body))
        if path == '/notices/following/check':
            return 200, []
        if path == '/materials/submission/links':
            assert body['application_id'] == APPLICATION
            self.project['data']['checklist'] = [{**i,'done':True,'material_id':body['document_id'],'material_revision':body['revision']} if i['id']==body['item_id'] else i for i in self.project['data']['checklist']]
            self.project['material_refs'] = [{'item_id':body['item_id'],'material_id':body['document_id'],'revision':body['revision'],'title':'简历'}]
            self.project['revision'] += 1
            return 200,self.project
        if path == '/materials/resume/render':
            pages = 2 if sum(len(s['entries']) for s in body['content']['sections']) > ENTRIES else 1
            page = min(body['page'], pages)
            return 200, {'template': body['template'], 'page': page, 'page_count': pages, 'width': body['width'],
                         'height': round(body['width'] * 297 / 210), 'image': PAGE_PNG[body['template'], page], 'missing_glyphs': []}
        if path == '/materials/resume' and method == 'POST':
            return 201, self.document(body.get('content') or SKELETON, body['template'], body.get('title') or '简历',
                                      file_origin={'file_id': body['source_file_id'], 'filename': '【示例】林知远简历.pdf', 'sha256': 'a' * 64}
                                      if body.get('source_file_id') else None)
        if path == '/materials/resume/extract':
            assert body['file_id'] == FILE_ID, body
            return 200, {'file_id': FILE_ID, 'filename': '【示例】林知远简历.pdf', 'sha256': 'a' * 64, 'content': CONTENT,
                         'missing_information': ['本科起止时间'], 'model': 'fixture', 'usage': {}}
        if path.startswith('/materials/resume/') and method == 'PUT':
            record = self.documents[path.rsplit('/', 1)[1]]
            if self.conflict_next_save:
                self.conflict_next_save = False
                return 409, {'detail': {'code': 'DOCUMENT_REVISION_CONFLICT'}}
            if body['expected_revision'] != record['revision']:
                return 409, {'detail': {'code': 'DOCUMENT_REVISION_CONFLICT'}}
            record.update(title=body['title'], template=body['template'], content=deepcopy(body['content']), revision=record['revision'] + 1)
            return 200, record
        if path == '/materials/resume/revise':
            proposal = deepcopy(body['content'])
            for section in proposal['sections']:
                for item in section['entries']:
                    if item['id'] == 'res-1':
                        item['bullets'] = list(RES1_NEW)
                    if item['id'] == 'res-2':
                        item['bullets'] = [RES2_REVISED]
            changes = [change('res-1', '短视频平台中的公共议题传播', zip(RES1_OLD, RES1_NEW)),
                       change('res-2', '县级融媒体中心的用户参与机制', [(RES2_OLD, RES2_REVISED)])]
            return 200, {'content': proposal, 'changes': changes, 'summary': '写明本人负责的环节',
                         'dropped': [{'label': '获奖 · 国家奖学金', 'reason': '资料中没有的名称：国家奖学金'}], 'issues': []}
        if path == '/materials/resume/review':
            proposal = deepcopy(body['content'])
            target = next((e for s in proposal['sections'] for e in s['entries'] if e['id'] == 'res-2'), None)
            issues = [{'id': 'issue-2', 'section_id': proposal['sections'][-1]['id'], 'entry_id': None, 'bullet': None,
                       'label': '技能', 'problem': '技能没有分主次', 'change_id': None}]
            changes = []
            if target:
                before = target['bullets'][0]
                target['bullets'][0] = RES2_REVIEWED
                changes = [change('res-2', '县级融媒体中心的用户参与机制', [(before, RES2_REVIEWED)])]
                issues.insert(0, {'id': 'issue-1', 'section_id': 'research', 'entry_id': 'res-2', 'bullet': 0,
                                  'label': '科研经历 · 县级融媒体中心的用户参与机制', 'problem': '没有写出本人贡献', 'change_id': 'entry:res-2'})
            return 200, {'content': proposal, 'changes': changes, 'summary': '', 'dropped': [], 'issues': issues}
        if path == f'/applications/projects/{APPLICATION}' and method == 'PATCH':
            assert body['expected_revision'] == self.project['revision'], body
            self.project = {**self.project, 'revision': self.project['revision'] + 1, 'data': body['data'],
                            'material_refs': [{'item_id': i['id'], 'material_id': i['material_id'], 'revision': 1, 'title': '简历'}
                                              for i in body['data']['checklist'] if i.get('material_id')]}
            return 200, self.project
        self.unexpected.append((method, path))
        return 404, {'detail': {'code': 'NOT_FOUND'}}


def change(key, title, pairs):
    lines = [line for old, new in pairs for line in ({'kind': 'removed', 'text': old}, {'kind': 'added', 'text': new})]
    return {'id': f'entry:{key}', 'target': 'entry', 'op': 'update', 'section_id': 'research', 'entry_id': key,
            'label': f'科研经历 · {title}', 'lines': lines}


def until(page, check, message, timeout=8000):
    for _ in range(timeout // 100):
        if check():
            return
        page.wait_for_timeout(100)
    raise AssertionError(message)


def settled(page, name, width):
    """No horizontal page scroll; keep a full-page screenshot."""
    assert page.evaluate(OVERFLOW) <= 0, (name, width, page.evaluate(OVERFLOW))
    page.screenshot(path=PROOF / f'{width}-{name}.png', full_page=True)


def verify(browser, width):
    api = Api()
    phone = width < 760
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if not route.request.url.startswith(SITE + '/'):
            return route.abort()
        if not url.path.startswith('/web-api/'):
            file = DIST / url.path.lstrip('/') if url.path.startswith('/assets/') else DIST / 'index.html'
            return route.fulfill(path=file)
        path = url.path[len('/web-api'):]
        if path.startswith('/materials/templates/') and path.endswith('/preview'):
            return route.fulfill(body=TEMPLATE_PNG[path.split('/')[3]], content_type='image/png')
        body = route.request.post_data_json if route.request.post_data else None
        status, data = api.handle(route.request.method, path, parse_qs(url.query), body)
        route.fulfill(status=status, json=data)

    page.route('**/*', serve)
    renders = lambda: api.sent('/materials/resume/render')
    main = page.locator('#main-content')

    def show(tab):
        """Phones switch between 内容 / 模板 / 预览; desktop shows the preview beside the content."""
        if phone or tab != '预览':
            page.get_by_role('button', name=tab, exact=True).click()

    # The old 简历修改 address lands on 申请材料, which opens with the template library.
    page.goto(SITE + '/resume-review')
    expect(page).to_have_url(SITE + '/materials')
    expect(main.get_by_role('heading', name='模板库')).to_be_visible()
    cards = main.locator('a.resume-template')
    expect(cards).to_have_count(2)
    for name in ('经典学术', '现代简约'):
        image = main.get_by_role('img', name=f'{name}示例')
        expect(image).to_be_visible()
        until(page, lambda: image.evaluate('img => img.complete && img.naturalWidth > 0'), f'{name} preview did not load')
    expect(main.get_by_role('link', name='用经典学术新建简历')).to_be_visible()
    settled(page, 'library', width)

    # Choosing a template starts a new resume with it.
    main.get_by_role('link', name='用现代简约新建简历').click()
    expect(page).to_have_url(SITE + '/materials?view=new&template=modern')
    expect(main.get_by_role('heading', name='新建简历')).to_be_visible()
    expect(main.locator('.resume-template[aria-pressed="true"]')).to_have_text('现代简约')
    main.get_by_role('radio', name='从空白开始').check()
    main.get_by_role('button', name='新建简历').click()
    expect(page).to_have_url(OPENED)
    created = api.sent('/materials/resume')[-1]
    assert created['template'] == 'modern' and 'content' not in created, created
    expect(main.locator('h1 .sub')).to_contain_text('现代简约')
    expect(main.get_by_role('button', name='编辑科研经历')).to_be_visible()

    # An empty resume previews as one blank page, and so does one with every section cleared; it still saves.
    show('预览')
    expect(main.get_by_role('img', name='简历预览，第 1 页')).to_be_visible()
    expect(main.get_by_text('第 1 / 1 页')).to_be_visible()
    show('内容')
    for section in SKELETON['sections']:
        main.get_by_role('button', name=f"编辑{section['title']}").click()
        main.get_by_role('button', name='删除分节').click()
    expect(main.locator('.resume-block')).to_have_count(1)  # 基本信息 stays
    until(page, lambda: renders()[-1]['content']['sections'] == [] and renders()[-1]['template'] == 'modern', 'cleared content rendered')
    show('预览')
    expect(main.get_by_role('img', name='简历预览，第 1 页')).to_be_visible()
    expect(main.get_by_text('第 1 / 1 页')).to_be_visible()
    expect(main.get_by_text('超出一页')).to_have_count(0)
    expect(main.locator('.resume-preview [role=alert]')).to_have_count(0)
    settled(page, 'cleared', width)
    main.get_by_role('button', name='保存', exact=True).click()
    expect(main.get_by_role('button', name='已保存', exact=True)).to_be_visible()
    blank = list(api.documents)[-1]
    assert api.sent(f'/materials/resume/{blank}')[-1]['content'] == {**SKELETON, 'sections': []}

    # An existing current resume is reused: no second upload, its name and 替换 show, extract → confirm → editor.
    page.goto(SITE + '/materials?view=new')
    current = main.locator('.resume-current')
    expect(current).to_contain_text('【示例】林知远简历.pdf')
    expect(current.get_by_text('替换')).to_be_visible()
    expect(main.get_by_label('上传简历')).to_have_count(0)
    expect(main.get_by_label('替换当前简历')).to_have_count(1)
    settled(page, 'new-resume', width)
    main.get_by_role('radio', name='基于已有简历修改').check()
    main.get_by_role('button', name='读取简历').click()
    expect(main.get_by_role('heading', name='确认简历内容')).to_be_visible()
    assert api.sent('/materials/resume/extract')[-1]['file_id'] == FILE_ID
    expect(main.locator('.resume-outline')).to_contain_text('【示例】华东某大学')
    expect(main.locator('.resume-missing')).to_contain_text('本科起止时间')
    settled(page, 'extract-confirm', width)
    main.get_by_role('button', name='确认并编辑').click()
    expect(page).to_have_url(OPENED)
    saved = api.sent('/materials/resume')[-1]
    assert saved['source_file_id'] == FILE_ID and saved['content'] == CONTENT and saved['template'] == 'classic', saved
    document = list(api.documents)[-1]

    # The editor renders the unsaved content beside the blocks (behind 预览 on phones).
    expect(main.get_by_role('button', name='编辑教育背景')).to_be_visible()
    if phone:
        expect(main.locator('.resume-preview')).to_be_hidden()
    show('预览')
    preview = main.get_by_role('img', name='简历预览，第 1 页')
    expect(preview).to_be_visible()
    if phone:
        expect(main.get_by_role('button', name='编辑教育背景')).to_be_hidden()
    expect(main.get_by_role('button', name='导出 PDF')).to_be_visible()
    expect(main.get_by_role('button', name='导出 Word')).to_be_visible()
    until(page, lambda: renders() and renders()[-1]['content'] == CONTENT and renders()[-1]['template'] == 'classic', 'first render')
    settled(page, 'editor', width)

    # Switching the template re-renders the same content.
    show('模板')
    main.locator('.resume-templates').get_by_role('button', name='现代简约').click()
    expect(main.locator('h1 .sub')).to_contain_text('现代简约')
    until(page, lambda: renders()[-1]['template'] == 'modern' and renders()[-1]['content'] == CONTENT, 'template switch kept content')
    show('预览')
    until(page, lambda: preview.get_attribute('src') == PAGE_PNG['modern', 1], 'modern page shown')
    expect(main.get_by_text('超出一页')).to_have_count(0)
    settled(page, 'template-switched', width)

    # A longer resume flows onto page 2: page switcher and 超出一页.
    show('内容')
    main.get_by_role('button', name='编辑科研经历').click()
    main.get_by_role('button', name='添加条目').click()
    added = main.locator('.resume-entry-form').last
    added.get_by_label('名称', exact=True).fill('【示例】新增课题')
    added.get_by_role('button', name='添加要点').click()
    added.get_by_label('要点 1', exact=True).fill('整理课题资料')
    show('预览')
    expect(main.get_by_text('超出一页')).to_be_visible()
    expect(main.get_by_text('第 1 / 2 页')).to_be_visible()
    main.get_by_role('button', name='下一页').click()
    expect(main.get_by_text('第 2 / 2 页')).to_be_visible()
    until(page, lambda: renders()[-1]['page'] == 2, 'page 2 requested')
    expect(main.get_by_role('img', name='简历预览，第 2 页')).to_be_visible()
    settled(page, 'two-pages', width)
    show('内容')
    main.locator('.resume-entry-form').last.get_by_role('button', name='删除条目').click()
    main.get_by_role('button', name='完成').click()
    show('预览')
    expect(main.get_by_text('超出一页')).to_have_count(0)
    until(page, lambda: renders()[-1]['content'] == CONTENT, 'removing the entry restores the content')

    # AI 修改: changes are highlighted, the preview shows them, and each is adopted or rejected on its own.
    show('内容')
    main.get_by_label('告诉 AI 怎么改').fill('科研经历写得太空，突出我负责的部分')
    main.get_by_role('button', name='发送').click()
    proposal = main.locator('.resume-change')
    expect(proposal.locator('.resume-diff-add').filter(has_text=RES1_NEW[0])).to_be_visible()
    expect(proposal.locator('.resume-diff-del').filter(has_text=RES1_OLD[0])).to_be_visible()
    expect(proposal).to_contain_text('国家奖学金')  # a change the server refused is listed, not offered
    assert api.sent('/materials/resume/revise')[-1]['instruction'] == '科研经历写得太空，突出我负责的部分'
    assert api.sent('/materials/resume/revise')[-1]['content'] == CONTENT
    expect(main.locator('.resume-entry .status-badge').filter(has_text='待确认')).to_have_count(2)
    expect(main.get_by_role('button', name='编辑科研经历')).to_be_disabled()
    until(page, lambda: bullets_of(renders()[-1]['content'], 'res-1') == RES1_NEW
          and bullets_of(renders()[-1]['content'], 'res-2') == [RES2_REVISED], 'preview shows the proposal')
    settled(page, 'ai-proposal', width)
    expect(main.get_by_role('button', name='导出 PDF', include_hidden=True)).to_be_disabled()  # undecided changes are not in any export
    if phone:
        show('预览')
        expect(main.locator('.resume-preview-change')).to_contain_text('AI 修改了 2 处')
        settled(page, 'ai-proposal-preview', width)
        show('内容')
    main.get_by_role('button', name='采用：科研经历 · 短视频平台中的公共议题传播').click()
    main.get_by_role('button', name='撤销：科研经历 · 县级融媒体中心的用户参与机制').click()
    expect(main.locator('.resume-change-done')).to_have_text('已采用 1 处，撤销 1 处。')
    expect(main.locator('.resume-entry .status-badge')).to_have_count(0)
    expect(main.get_by_role('button', name='导出 PDF', include_hidden=True)).to_be_enabled()
    until(page, lambda: bullets_of(renders()[-1]['content'], 'res-1') == RES1_NEW
          and bullets_of(renders()[-1]['content'], 'res-2') == [RES2_OLD], 'preview holds only the adopted change')
    main.get_by_role('button', name='编辑科研经历').click()
    expect(main.get_by_label('要点 1', exact=True).first).to_have_value(RES1_NEW[0])
    main.get_by_role('button', name='完成').click()

    # AI 审阅: issues tied to an entry or section; a concrete fix goes through 采用.
    main.get_by_role('button', name='AI 审阅').click()
    review = main.locator('.resume-change')
    expect(review).to_contain_text('发现 2 个问题')
    expect(review).to_contain_text('没有写出本人贡献')
    expect(review).to_contain_text('技能没有分主次')
    expect(review.locator('.resume-diff-add').filter(has_text=RES2_REVIEWED)).to_be_visible()
    assert api.sent('/materials/resume/review')[-1]['application_id'] is None
    assert bullets_of(api.sent('/materials/resume/review')[-1]['content'], 'res-1') == RES1_NEW
    settled(page, 'ai-review', width)
    review.get_by_role('button', name='采用：科研经历 · 县级融媒体中心的用户参与机制').click()
    expect(review.locator('.resume-change-done')).to_have_text('已采用。')
    until(page, lambda: bullets_of(renders()[-1]['content'], 'res-2') == [RES2_REVIEWED], 'review fix adopted')

    # Nothing was saved yet; 保存 (Ctrl/Cmd+S on desktop) sends exactly the adopted content.
    assert not api.sent(f'/materials/resume/{document}')
    if not phone:
        api.conflict_next_save = True
        page.keyboard.press('Control+s')
        expect(main.get_by_role('alert').filter(has_text='这份材料已在其他页面更新')).to_be_visible()
        expect(main.get_by_role('button', name='读取最新')).to_be_visible()
        # Unsaved changes hold the page against the back link and the header alike.
        for link in (main.get_by_role('link', name='← 全部材料'),
                     page.get_by_role('navigation', name='主要导航').get_by_role('link', name='首页', exact=True)):
            link.click()
            leave = page.get_by_role('dialog', name='修改尚未保存')
            expect(leave).to_be_visible()
            leave.get_by_role('button', name='继续编辑').click()
            expect(leave).to_be_hidden()
            expect(page).to_have_url(OPENED)
        page.keyboard.press('Control+s')
    else:
        main.get_by_role('button', name='保存', exact=True).click()
    expect(main.get_by_role('button', name='已保存', exact=True)).to_be_visible()
    body = api.sent(f'/materials/resume/{document}')[-1]
    assert body['template'] == 'modern' and body['expected_revision'] == 1, body
    assert bullets_of(body['content'], 'res-1') == RES1_NEW and bullets_of(body['content'], 'res-2') == [RES2_REVIEWED], body
    assert [s['id'] for s in body['content']['sections']] == [s['id'] for s in CONTENT['sections']]
    settled(page, 'saved', width)

    # From 申请进度: the kind follows the checklist item and the page head names the application.
    page.goto(SITE + f'/materials?view=new&application={APPLICATION}&item={ITEM_STATEMENT}')
    sub = main.locator('h1 .sub')
    expect(sub).to_have_text('用于 【示例】复旦大学 新闻学院 夏令营 · 个人陈述')
    expect(main.get_by_label('想写什么？')).to_have_value('个人陈述')
    expect(main.get_by_role('button', name='生成草稿')).to_be_enabled()
    settled(page, 'application-statement', width)
    page.goto(SITE + f'/materials?view=new&application={APPLICATION}&item={ITEM_RESUME}')
    expect(sub).to_have_text('用于 【示例】复旦大学 新闻学院 夏令营 · 个人简历')
    expect(main.get_by_role('radio',name='从履历生成')).to_be_checked()
    expect(main.get_by_role('heading', name='新建简历')).to_be_visible()
    settled(page, 'application-resume', width)
    main.get_by_role('radio', name='从空白开始').check()
    main.get_by_role('button', name='新建简历').click()
    expect(page).to_have_url(OPENED)
    linked = list(api.documents)[-1]
    until(page, lambda: any(i['id'] == ITEM_RESUME and i['material_id'] == linked for i in api.project['data']['checklist']),
          'the new resume is linked to the checklist item')
    assert all(i['material_id'] is None for i in api.project['data']['checklist'] if i['id'] == ITEM_STATEMENT)
    # AI 审阅 uses the application as its target.
    expect(main.get_by_label('审阅目标')).to_have_value(APPLICATION)
    main.get_by_role('button', name='AI 审阅').click()
    expect(main.locator('.resume-change')).to_contain_text('技能没有分主次')
    assert api.sent('/materials/resume/review')[-1]['application_id'] == APPLICATION
    settled(page, 'application-review', width)

    assert not api.unexpected, api.unexpected
    assert not errors, errors
    page.context.close()
    print(f'{width}px: PASS', flush=True)


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440, 390):
            verify(browser, width)
        browser.close()
