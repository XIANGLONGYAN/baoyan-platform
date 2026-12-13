"""Admissions documents are same-site primary sources. Other downloads are never followed."""
from io import BytesIO
import zipfile

import pytest

from baoyan.modules.information_search import admission_documents as docs, official
from baoyan.web_sources import WebError

SCHOOL, UNIT = '示例大学', '计算机学院'
LIST = 'https://cs.example.edu.cn/notice/list.htm'
DETAIL = 'https://cs.example.edu.cn/year/page.htm'
RULES = 'https://cs.example.edu.cn/public/rules.pdf'
FORM = 'https://cs.example.edu.cn/public/materials.docx'
TITLE = SCHOOL + UNIT + '2030年接收推荐免试研究生实施细则'
LABEL = '附件1：示例大学2030年接收推荐免试研究生申请材料清单.docx'


def word_file(lines=None, *, xml=None, macro=False):
    lines = lines or ['附件1：', LABEL[4:-5], '姓名', '学号', '1.本科成绩单', '2.英语成绩证明', '申请人（签名）：']
    parts = ''.join('<w:p><w:r><w:t>' + s + '</w:t></w:r></w:p>' for s in lines)
    blob = BytesIO()
    with zipfile.ZipFile(blob, 'w') as archive:
        archive.writestr('word/document.xml', xml or (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
            '<w:body>' + parts + '</w:body></w:document>'))
        if macro:
            archive.writestr('word/vbaProject.bin', 'ignored')
    return blob.getvalue()


@pytest.fixture
def bulletin(monkeypatch):
    files, calls = {}, []
    files[LIST] = ('text/html', (
        '<title>招生公告</title><main><a href="/year/page.htm">' + TITLE + '</a>'
        '<a href="/year/list.htm">' + TITLE + '（复试名单）</a>' + '其他信息' * 20 + '</main>').encode())
    files[DETAIL] = ('text/html', (
        '<title>' + TITLE + '</title><main>发布时间：2029-09-01'
        '<div pdfsrc="/public/rules.pdf"></div><a href="/public/materials.docx">' + LABEL + '</a>'
        '<a href="/public/form.docx">附件2：诚信承诺书.docx</a>'
        '<a href="/public/roster.pdf">附件3：复试名单.pdf</a></main>').encode())
    files[RULES] = ('application/pdf', b'%PDF-sample')
    files[FORM] = ('application/octet-stream', word_file())
    original = docs.direct_read

    def download(url, domains, *, check_redirect):
        calls.append(url)
        assert url in files
        return (url, *files[url])

    def read(url, domains, *, downloaded, attachments):
        assert not attachments
        if url == RULES:
            return dict(title='1/2', text='1/2\n' + TITLE + '\n一、申请条件\n收到复试通知后须按时提交申请材料，'
                        '考核包括面试和专业笔试，笔试时间为两小时。', text_truncated=False)
        return original(url, domains, downloaded=downloaded, attachments=False)

    monkeypatch.setattr(docs, 'download', download)
    monkeypatch.setattr(docs, 'direct_read', read)
    return files, calls


def test_department_landing_page_links_replaced_embedded_rules_and_verified_checklist(bulletin):
    _, calls = bulletin
    page = docs.read_publication(LIST, SCHOOL, UNIT, '2030')
    assert calls == [LIST, DETAIL, RULES, FORM]
    assert page['url'] == DETAIL
    assert '两小时' in page['text'] and '2.英语成绩证明' in page['text']
    assert all(word not in page['text'] for word in ['名单', '姓名', '签名', '学号'])


@pytest.mark.parametrize('target,before,after,expected', [
    (LIST, '2030', '2029', [LIST]),
    (LIST, '计算机学院', '计算机科学学院', [LIST]),
    (LIST, '/year/page.htm', 'https://other.example.edu.cn/year/page.htm', [LIST]),
    (DETAIL, '2030', '2029', [LIST, DETAIL]),
    (DETAIL, '/public/rules.pdf', '//other.example.edu.cn/files/rules.pdf', [LIST, DETAIL]),
    (DETAIL, 'pdfsrc=', 'data-disabled=', [LIST, DETAIL]),
    (RULES, '%PDF-', '<html>', [LIST, DETAIL, RULES]),
])
def test_reject_wrong_period_department_site_and_misleading_documents(bulletin, target, before, after, expected):
    files, calls = bulletin
    mime, body = files[target]
    files[target] = mime, body.replace(before.encode(), after.encode())
    assert docs.read_publication(LIST, SCHOOL, UNIT, '2030') is None
    assert calls == expected


@pytest.mark.parametrize('bad', [
    b'not a zip', word_file(macro=True), word_file(xml=b'<!DOCTYPE unsafe>'),
    word_file(xml=b'x' * 512_001), word_file([LABEL.replace('2030', '2028'), '1.成绩单', '2.英语']),
    word_file([LABEL, '1.其他资料', '2.入选名单']),
], ids=['not-zip', 'macro', 'declaration', 'oversized', 'wrong-year', 'roster'])
def test_optional_checklist_cannot_replace_the_verified_notice(bulletin, bad):
    files, _ = bulletin
    files[FORM] = ('application/octet-stream', bad)
    page = docs.read_publication(LIST, SCHOOL, UNIT, '2030')
    assert '两小时' in page['text'] and '清单' not in page['text']


def test_redirect_is_not_a_published_attachment(monkeypatch):
    def changed(url, domains, *, check_redirect):
        check_redirect('https://other.example.edu.cn/other.pdf')
    monkeypatch.setattr(docs, 'download', changed)
    with pytest.raises(WebError):
        docs._read_file(RULES)


@pytest.mark.parametrize('text', ['申请推免资格', '推免面试名单', '夏令营和推免对比', '学院年度预算'])
def test_registration_cannot_override_another_task(monkeypatch, text):
    monkeypatch.setitem(docs.BULLETINS, (SCHOOL, UNIT), LIST)
    assert docs.publication_listing(SCHOOL, UNIT, text, {'2030'}, [], 'example.edu.cn') is None


@pytest.mark.asyncio
async def test_current_article_cited_in_workflow_without_reopening_stale_pdf(monkeypatch, bulletin):
    _, calls = bulletin
    monkeypatch.setitem(official.SCHOOL_DOMAINS, SCHOOL, 'example.edu.cn')
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)

    async def search(self, query, **kwargs):
        return [{'url': LIST, 'title': SCHOOL + UNIT + '通知公告'},
                {'url': RULES + '.old.pdf', 'title': TITLE}]

    monkeypatch.setattr(official.NativeWeb, 'search', search)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official.search_official('sample', SCHOOL + ' ' + UNIT + ' 2030 推免 报名 考核')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert calls == [LIST, DETAIL, RULES, FORM]
    assert [(r['url'], r['retrieval_method']) for r in rows] == [(DETAIL, 'official_reader')]
    assert '2.英语成绩证明' in rows[0]['read_text']
