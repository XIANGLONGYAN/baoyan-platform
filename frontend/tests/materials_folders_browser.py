"""Unified folder API contract at 1440/390px; synthetic records, no network/model."""
from copy import deepcopy
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from materials_editor_browser import Api, CONTENT, DIST, NOW, SITE, TEMPLATE_PNG

PROOF = Path(os.getenv('BAOYAN_UI_PROOF_ROOT', str(DIST.parents[1] / 'var'))) / 'materials-folders-proof'


class FolderApi(Api):
    def __init__(self):
        super().__init__()
        self.folders = [dict(id='finished', name='做好的材料', kind='system', system_key='documents', sort_order=0, created_at=NOW), dict(id='source', name='原始资料', kind='custom', system_key=None, sort_order=1, created_at=NOW)]
        self.files = [dict(kind='file', id='source-file', title='【示例】成绩单.txt', filename='【示例】成绩单.txt', media_type='text/plain', bytes=20, updated_at=NOW, folder_id='source')]
        self.old = self.document(None, None, '【示例】旧个人陈述', kind='statement', body='本人整理文献。', folder_id='finished')

    def handle(self, method, path, query, body):
        if path == '/materials/template-library':
            return 200, [dict(id=key, kind=kind, name=name, language='zh', tags=[], photo=False, order=1, pages=2, license={'name':'示例','source':'','file':''}) for key,kind,name in [('resume-cn-classic','resume_docx','中文单栏·经典'),('resume-fixture-modern','resume_docx','现代测试简历'),('ppt-academic-blue','ppt','学术蓝')]]
        if path == '/materials/folders' and method == 'GET':
            return 200, [{**f, 'item_count': len(self.items(f['id']))} for f in self.folders]
        if path.startswith('/materials/folders/') and path.endswith('/items'):
            return 200, self.items(path.split('/')[-2])
        if path == '/materials/folders' and method == 'POST':
            self.calls.append((path, body))
            self.folders.append(dict(id='new-folder', name=body['name'], kind='custom', system_key=None, sort_order=2, created_at=NOW))
            return 201, self.folders[-1]
        if path.startswith('/materials/folders/') and method in ('PATCH', 'DELETE'):
            identifier = path.split('/')[-1]
            assert identifier != 'finished'
            self.calls.append((method + ':' + path, body))
            folder = next(f for f in self.folders if f['id'] == identifier)
            if method == 'PATCH':
                folder['name'] = body['name']
                return 200, folder
            self.folders.remove(folder)
            for entry in list(self.documents.values()) + self.files:
                if entry.get('folder_id') == identifier: entry['folder_id'] = 'finished'
            return 204, None
        if path.startswith('/materials/documents/') and method == 'PATCH':
            self.documents[path.split('/')[-1]]['folder_id'] = body['folder_id']
        return super().handle(method, path, query, body)

    def items(self, identifier):
        return [dict(kind='document', id=d['id'], title=d['title'], material_kind=d['kind'], revision=d['revision'], reviewed=d['reviewed'], updated_at=d['updated_at']) for d in self.documents.values() if d.get('folder_id', 'finished') == identifier] + [f for f in self.files if f['folder_id'] == identifier]


def verify(browser, width):
    api = FolderApi()
    page = browser.new_page(viewport={'width': width, 'height': 950}, locale='zh-CN', accept_downloads=True)
    page.set_default_timeout(20000)
    errors, private_headers = [], []
    page.on('pageerror', lambda error: errors.append(str(error)))

    def serve(route):
        url = urlsplit(route.request.url)
        if not url.path.startswith('/web-api/'):
            return route.fulfill(path=DIST/url.path.lstrip('/') if url.path.startswith('/assets/') else DIST/'index.html')
        path = url.path[len('/web-api'):]
        if path.startswith('/materials/'):
            private_headers.append(route.request.headers.get('x-workspace-user'))
        if '/images/' in path:
            return route.fulfill(body=TEMPLATE_PNG['modern'], content_type='image/png')
        if path.endswith('/download'):
            return route.fulfill(body='【示例】原始文件内容', content_type='text/plain; charset=utf-8')
        if path == '/materials/files' and route.request.method == 'POST':
            raw = route.request.post_data_buffer
            assert b'folder_id' in raw and b'source' in raw
            api.files.append(dict(kind='file', id='upload', title='new.txt', filename='new.txt', media_type='text/plain', bytes=7, updated_at='2026-12-04T10:00:00Z', folder_id='source'))
            return route.fulfill(status=201, json={'id': 'upload'})
        body = route.request.post_data_json if route.request.post_data else None
        status, value = api.handle(route.request.method, path, parse_qs(url.query), body)
        return route.fulfill(status=status, json=value) if status != 204 else route.fulfill(status=204)

    page.route('**/*', serve)
    main = page.locator('#main-content')
    page.goto(SITE + '/files')
    expect(page).to_have_url(SITE + '/materials')
    expect(main.get_by_role('heading', name='我的材料', exact=False)).to_be_visible()
    expect(main.get_by_role('heading', name='开始制作', exact=True)).to_have_count(0)
    expect(main.get_by_role('button', name='删除做好的材料文件夹')).to_have_count(0)
    folder = main.get_by_role('region', name='原始资料文件夹')
    folder.locator('.material-folder-toggle').click()
    search = main.get_by_role('searchbox', name='按名称筛选材料')
    search.fill('成绩单')
    expect(folder.get_by_role('button', name='【示例】成绩单.txt', exact=False)).to_be_visible()
    expect(main.get_by_role('link', name='【示例】旧个人陈述', exact=False)).to_have_count(0)
    search.fill('')
    expect(folder.get_by_role('button', name='【示例】成绩单.txt', exact=False)).to_have_count(0)
    folder.locator('.material-folder-toggle').click()
    folder.get_by_role('button', name='【示例】成绩单.txt 文件 1 KB', exact=False).click()
    expect(page.get_by_role('dialog')).to_contain_text('【示例】原始文件内容')
    with page.expect_download(): page.get_by_role('dialog').get_by_role('link', name='下载文件').click()
    page.get_by_role('dialog').get_by_role('button', name='关闭').click()
    folder.get_by_role('button', name='上传到原始资料').click()
    main.get_by_label('上传材料文件').set_input_files({'name': 'new.txt', 'mimeType': 'text/plain', 'buffer': b'example'})
    expect(folder.get_by_role('button', name='new.txt', exact=False)).to_be_visible()
    page.screenshot(path=PROOF/f'{width}-folders.png', full_page=True)
    main.get_by_role('button', name='新建文件夹').click()
    dialog = page.get_by_role('dialog')
    dialog.get_by_label('文件夹名称').fill('申请材料')
    dialog.get_by_role('button', name='保存', exact=True).click()
    expect(main.get_by_role('region', name='申请材料文件夹')).to_be_visible()
    main.get_by_role('button', name='重命名申请材料文件夹').click()
    dialog.get_by_label('文件夹名称').fill('目标学校')
    dialog.get_by_role('button', name='保存', exact=True).click()
    expect(main.get_by_role('region', name='目标学校文件夹')).to_be_visible()
    main.get_by_role('button', name='开始制作', exact=True).click()
    expect(main.locator('.material-kind-options button')).to_have_count(4)
    assert main.locator('.material-kind-options button').all_text_contents() == ['简历', 'PPT', '提交文件包', '其他']
    expect(main.locator('.material-selected-template')).to_contain_text('已选模板：中文单栏·经典')
    main.get_by_role('button', name='PPT', exact=True).click()
    expect(main.locator('.material-selected-template')).to_contain_text('已选模板：学术蓝')
    main.get_by_role('button', name='简历', exact=True).click()
    main.get_by_label('保存到').select_option('source')
    main.get_by_role('button', name='手动新建', exact=True).click()
    created = main.locator('.material-highlight a')
    expect(created).to_be_visible()
    expect(main.get_by_role('heading', name='开始制作', exact=True)).to_have_count(0)
    assert api.documents[next(reversed(api.documents))]['folder_id'] == 'source'
    main.get_by_role('button', name='删除原始资料文件夹').click()
    expect(dialog).to_contain_text('文件和材料都会移到「做好的材料」')
    dialog.get_by_role('button', name='取消', exact=True).click()
    assert len(api.folders) == 3
    main.get_by_role('button', name='删除原始资料文件夹').click()
    page.screenshot(path=PROOF/f'{width}-delete-confirmation.png', full_page=True)
    dialog.get_by_role('button', name='确认删除', exact=True).click()
    expect(main.get_by_role('region', name='原始资料文件夹')).to_have_count(0)
    finished = main.get_by_role('region', name='做好的材料文件夹')
    expect(finished.get_by_role('button', name='new.txt', exact=False)).to_be_visible()
    expect(finished.get_by_role('link', name='简历', exact=False)).to_be_visible()
    finished.locator('.material-folder-toggle').click()
    expect(finished.locator('ul')).to_have_count(0)
    finished.locator('.material-folder-toggle').click()
    expect(finished.locator('ul')).to_be_visible()
    finished.get_by_role('link', name='【示例】旧个人陈述', exact=False).click()
    expect(main.get_by_label('A4 预览')).to_contain_text('本人整理文献。')
    assert not errors, errors
    assert all(owner == 'fixture' for owner in private_headers), private_headers
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.context.close()
    print(f'{width}px: folder creation/rename/delete, mixed items, upload/preview/download, four kinds, legacy editor passed', flush=True)


def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'))
        for width in (1440, 390): verify(browser, width)
        browser.close()


if __name__ == '__main__': main()
