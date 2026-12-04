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
from material_workspace_layout import check_workspace

DIST = Path(__file__).resolve().parents[1] / 'dist'
PROOF = Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(DIST.parents[1] / 'var'))) / 'materials-editor-proof'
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
            if path == '/materials/folders':
                return 200, [dict(id='finished', name='做好的材料', kind='system', system_key='documents', sort_order=0, created_at=NOW, item_count=len(self.documents))]
            if path == '/materials/folders/finished/items':
                return 200, [dict(kind='document', id=d['id'], title=d['title'], material_kind=d['kind'], revision=d['revision'], reviewed=d['reviewed'], updated_at=d['updated_at']) for d in self.documents.values()]
            if path == '/materials/capabilities':
                return 200, {'generation_ready': True, 'kinds': {}, 'upload_limit_bytes': 5242880, 'file_formats': [], 'export_formats': []}
            if path == '/materials/template-library':
                return 200, [dict(id='resume-fixture-modern',kind='resume_docx',name='现代测试简历',language='zh',tags=['单栏'],photo=False,order=1,pages=2,license={'name':'原创','source':'','file':''})]
            if path == '/materials/templates':
                return 200, [{'id': 'classic', 'name': '经典学术', 'kind': 'resume'}, {'id': 'resume-fixture-modern', 'name': '现代测试简历', 'kind': 'resume'}]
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
        if path.startswith('/materials/documents/') and method == 'PATCH':
            return 200, self.documents[path.rsplit('/', 1)[1]]
        if path == '/materials/resume/render':
            pages = 2 if sum(len(s['entries']) for s in body['content']['sections']) > ENTRIES else 1
            page = min(body['page'], pages)
            return 200, {'template': body['template'], 'page': page, 'page_count': pages, 'width': body['width'],
                         'height': round(body['width'] * 297 / 210), 'image': PAGE_PNG['modern' if body['template']=='resume-fixture-modern' else body['template'], page], 'missing_glyphs': []}
        if path == '/materials/resume' and method == 'POST':
            return 201, self.document(body.get('content') or SKELETON, body['template'], body.get('title') or '简历',
                                      file_origin={'file_id': body['source_file_id'], 'filename': '【示例】林知远简历.pdf', 'sha256': 'a' * 64}
                                      if body.get('source_file_id') else None)
        if path == '/materials/resume/from-profile':
            return 201, self.document(CONTENT, body['template'], '【示例】画像简历')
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
    check_workspace(page,PROOF,name)
    assert page.evaluate(OVERFLOW) <= 0, (name, width, page.evaluate(OVERFLOW))
    page.screenshot(path=PROOF / f'{width}-{name}.png', full_page=True)


def verify(browser, width):
    api = Api()
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN', accept_downloads=True)
    page.set_default_timeout(20000); expect.set_options(timeout=20000)
    errors=[]; page.on('pageerror', lambda e: errors.append(str(e)))
    headers=[]
    def serve(route):
        url=urlsplit(route.request.url)
        if not route.request.url.startswith(SITE+'/'): return route.abort()
        if not url.path.startswith('/web-api/'):
            return route.fulfill(path=DIST/url.path.lstrip('/') if url.path.startswith('/assets/') else DIST/'index.html')
        path=url.path[len('/web-api'):]
        headers.append((path,route.request.headers.get('x-workspace-user')))
        if path.startswith('/materials/template-library/') and '/images/' in path:
            return route.fulfill(body=TEMPLATE_PNG['modern'],content_type='image/png')
        if path.startswith('/materials/templates/') and path.endswith('/preview'):
            return route.fulfill(body=TEMPLATE_PNG.get(path.split('/')[3],TEMPLATE_PNG['modern']),content_type='image/png')
        if path.startswith('/materials/ppt/templates/'):
            return route.fulfill(body=TEMPLATE_PNG['classic'],content_type='image/png')
        if '/export/' in path:
            assert parse_qs(url.query)['revision']==[str(api.documents[path.split('/')[3]]['revision'])]
            return route.fulfill(body=b'%PDF-fixture' if path.endswith('/pdf') else b'PK-fixture',content_type='application/octet-stream')
        body=route.request.post_data_json if route.request.post_data else None
        status,value=api.handle(route.request.method,path,parse_qs(url.query),body)
        return route.fulfill(status=status,json=value)
    page.route('**/*',serve)
    main=page.locator('#main-content')
    def manual(): main.get_by_role('button',name='手动修改',exact=True).click()
    def research():
        if not main.get_by_label('要点 1',exact=True).first.is_visible():main.get_by_role('button',name='编辑科研经历').click()
    def chat(): main.get_by_role('button',name='对话',exact=True).click()
    def saved(): expect(main.get_by_label('保存状态')).to_have_text('已保存')
    page.goto(SITE+'/resume-review'); expect(page).to_have_url(SITE+'/materials')
    expect(main.get_by_role('heading',name=re.compile('^我的材料'))).to_be_visible()
    main.get_by_role('button',name='开始制作',exact=True).click()
    main.get_by_role('button',name='生成草稿',exact=True).click()
    main.locator('.material-highlight a').click()
    expect(page).to_have_url(OPENED)
    expect(main.get_by_role('button',name='对话',exact=True)).to_have_attribute('aria-pressed','true')
    expect(main.get_by_role('img',name='简历预览，第 1 页')).to_be_visible()
    settled(page,'created',width)
    # AI changes are directly applied; unsupported changes remain a visible rejection.
    main.get_by_label('告诉 AI 怎么改').fill('写明我负责的工作')
    main.get_by_role('button',name='发送',exact=True).click()
    expect(main.get_by_label('未应用的修改')).to_contain_text('国家奖学金')
    saved(); manual()
    expect(main.get_by_role('button',name='编辑科研经历')).to_be_visible()
    research()
    expect(main.get_by_label('要点 1',exact=True).first).to_have_value(RES1_NEW[0])
    record=list(api.documents.values())[-1]
    assert bullets_of(record['content'],'res-1')==RES1_NEW
    chat(); main.get_by_role('button',name='撤销',exact=True).click(); saved()
    assert bullets_of(api.documents[record['id']]['content'],'res-1')==RES1_OLD
    settled(page,'ai-undo',width)
    # Review suggestions stay unapplied until the explicit Apply button.
    main.get_by_role('button',name='审阅',exact=True).click()
    expect(main.get_by_label('对话记录')).to_contain_text('没有写出本人贡献')
    expect(main.get_by_role('button',name='应用',exact=True)).to_be_visible()
    assert bullets_of(api.documents[record['id']]['content'],'res-2')==[RES2_OLD]
    main.get_by_role('button',name='应用',exact=True).click();saved()
    assert bullets_of(api.documents[record['id']]['content'],'res-2')==[RES2_REVIEWED]
    settled(page,'review-applied',width)
    manual()
    research()
    with page.expect_response(lambda r: '/materials/resume/' in r.url and r.request.method=='PUT') as result:
        main.get_by_label('要点 1',exact=True).first.fill('【示例】手动修改的要点')
    payload=result.value.request.post_data_json
    assert payload['expected_revision']>=1 and bullets_of(payload['content'],'res-1')[0]=='【示例】手动修改的要点'
    saved()
    until(page,lambda:any(bullets_of(b['content'],'res-1')[0]=='【示例】手动修改的要点' for b in api.sent('/materials/resume/render')),'manual preview')
    settled(page,'manual-autosave',width)
    # A delayed save must drain a newer edit before navigation; a 409 must keep the local text.
    api.conflict_next_save=True
    main.get_by_label('要点 1',exact=True).first.fill('【示例】冲突时本地内容')
    expect(main.get_by_label('保存状态')).to_have_text('保存失败')
    expect(main.get_by_label('要点 1',exact=True).first).to_have_value('【示例】冲突时本地内容')
    expect(main.get_by_role('button',name='读取最新版本')).to_be_visible()
    settled(page,'conflict-preserved',width)
    main.get_by_role('button',name='读取最新版本').click();saved()
    research()
    expect(main.get_by_label('要点 1',exact=True).first).to_have_value('【示例】手动修改的要点')
    for label in ('导出 PDF','导出 Word'):
        with page.expect_download() as download: main.get_by_role('button',name=label,exact=True).click()
        download.value.save_as(PROOF/f'{width}-{label}.bin')
    # Keep resume block add/reorder/remove and template switching coverage.
    main.get_by_role('button',name='完成',exact=True).click()
    main.locator('.resume-add select').select_option('custom')
    main.get_by_role('button',name='添加',exact=True).click()
    main.get_by_label('分节名称',exact=True).fill('【示例】补充经历')
    main.get_by_role('button',name='添加条目',exact=True).click()
    main.get_by_label('名称',exact=True).last.fill('【示例】新增条目')
    saved()
    expect(main.get_by_role('button',name='上移分节',exact=True)).to_be_enabled()
    main.get_by_role('button',name='上移分节',exact=True).click();saved()
    assert api.documents[record['id']]['content']['sections'][-2]['title']=='【示例】补充经历'
    page.once('dialog',lambda dialog:dialog.accept())
    main.get_by_role('button',name='删除分节',exact=True).click();saved()
    assert len(api.documents[record['id']]['content']['sections'])==len(CONTENT['sections'])
    main.locator('summary').filter(has_text='模板').click()
    main.get_by_role('group',name='模板',exact=True).get_by_role('button',name='现代测试简历').click()
    saved(); assert api.documents[record['id']]['template']=='resume-fixture-modern'
    page.goto(SITE+f'/materials?view=new&kind=resume&application={APPLICATION}&item={ITEM_RESUME}')
    expect(main.get_by_role('button',name='简历',exact=True)).to_have_attribute('aria-pressed','true')
    main.get_by_role('link',name='模板库',exact=True).click()
    main.get_by_role('button',name='现代测试简历',exact=True).click()
    page.get_by_role('dialog').get_by_role('link',name='用这个模板做').click()
    assert f'application={APPLICATION}' in page.url and f'item={ITEM_RESUME}' in page.url
    main.get_by_label('基于当前简历',exact=True).check()
    main.get_by_role('button',name='生成草稿',exact=True).click(); main.locator('.material-highlight a').click(); expect(page).to_have_url(OPENED)
    saved()
    assert api.sent('/materials/resume/extract')[-1]['file_id']==FILE_ID
    assert api.sent('/materials/submission/links')[-1]['item_id']==ITEM_RESUME
    assert api.project['data']['checklist'][1]['done']
    manual(); main.get_by_label('材料标题',exact=True).fill('【示例】离开前保存')
    main.get_by_role('link',name='← 我的材料',exact=True).click()
    expect(main.get_by_role('heading',name=re.compile('^我的材料'))).to_be_visible()
    assert list(api.documents.values())[-1]['title']=='【示例】离开前保存'
    assert all(owner=='fixture' for path,owner in headers if path.startswith('/materials/') and path not in ('/materials/templates',))
    assert not errors,errors
    assert not api.unexpected,api.unexpected
    page.context.close(); print(f'{width}px: PASS',flush=True)

if __name__=='__main__':
    PROOF.mkdir(parents=True,exist_ok=True)
    (PROOF/'workspace-layout.json').write_text('[]')
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),chromium_sandbox=__import__('sys').platform.startswith('linux'))
        for width in (1440,390):verify(browser,width)
        browser.close()
