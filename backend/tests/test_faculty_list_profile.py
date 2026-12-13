"""A faculty CMS may serve person-specific biographies at list.htm."""
import pytest

from baoyan.modules.information_search import official
from baoyan.web_sources import WebError

URL = 'https://lab.example.edu.cn/team/staff/member/list.htm'
TITLE = '余云飞'
SCHOOL, DEPT = '示例大学', '工程学院'
QUESTION = f'{SCHOOL} {DEPT} 导师推荐'
BIO = (f'团队成员\n教师\n{TITLE}\n{TITLE}，现任{SCHOOL}{DEPT}副教授，博士生导师。\n'
       '研究方向：计算材料学与材料设计方法。\n'
       '课题组以数据驱动的方法研究催化剂，采用实验和理论模拟相结合的策略。'
       '近年来研究内容涵盖多尺度模拟、高通量实验与智能计算，推进绿色化学发展。'
       '欢迎具有化学、计算机或材料背景的同学加入。')


def setup_pages(monkeypatch, page, failure=''):
    calls = []

    async def search(self, query):
        return [dict(url=URL, title=TITLE)]

    async def read(url):
        calls.append('read')
        if failure:
            raise WebError(failure)
        return page, 'browser'

    async def index(self, method, payload):
        calls.append('index')
        return {'results': [dict(url=page['url'], title=page['title'], content=page['text'])]}

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: object())
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official.NativeWeb, 'post', index)
    monkeypatch.setattr(official, 'read_candidate', read)
    return calls


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['', 'OFFICIAL_CONNECTION_FAILED'])
async def test_person_list_page_requires_full_profile(monkeypatch, failure):
    calls = setup_pages(monkeypatch, dict(url=URL, title=TITLE, text=BIO), failure)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official.search_official('owner', QUESTION)
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert [r['title'] for r in rows] == [TITLE]
    assert '计算材料学' in rows[0]['excerpt']
    assert rows[0]['url'] == URL and '催化剂' in rows[0]['read_text']
    assert rows[0]['retrieval_method'] == ('official_index' if failure else 'browser')
    assert calls == (['read', 'index'] if failure else ['read'])


@pytest.mark.asyncio
@pytest.mark.parametrize('text,title,kind', [
    (BIO.replace('现任', '曾任'), TITLE, 'unknown'),
    (BIO.replace(DEPT, '资源学院'), TITLE, 'unknown'),
    (BIO.replace(SCHOOL, '他校大学'), TITLE, 'unknown'),
    (BIO.replace('研究方向', '工商信息'), TITLE, 'unknown'),
    (BIO.replace('研究方向', '王明海，现任示例大学资源学院教授。\n研究方向'), TITLE, 'unknown'),
    (BIO.replace('研究方向：', '研究方向：点击查看'), TITLE, 'unknown'),
    ('请完成人机验证\n' + BIO, TITLE, 'unknown'),
    (BIO, TITLE, 'section'),
    (BIO, '教师名录', 'unknown'),
    (BIO.replace(TITLE, '王小星'), '王小星', 'unknown'),
])
async def test_wrong_person_directory_or_affiliation(monkeypatch, text, title, kind):
    setup_pages(monkeypatch, dict(url=URL, title=title, text=text, _discovery={'kind': kind}))
    assert not await official.search_official('owner', QUESTION)


@pytest.mark.asyncio
@pytest.mark.parametrize('error', ['OFFICIAL_ACCESS_RESTRICTED', 'OFFICIAL_CONTENT_UNAVAILABLE'])
async def test_verification_does_not_trigger_index(monkeypatch, error):
    calls = setup_pages(monkeypatch, dict(url=URL, title=TITLE, text=BIO), error)
    with pytest.raises(WebError, match='OFFICIAL_CONTENT_UNAVAILABLE'):
        await official.search_official('owner', QUESTION)
    assert calls == ['read']


@pytest.mark.asyncio
async def test_no_redirect_or_nonfaculty_search(monkeypatch):
    calls = setup_pages(monkeypatch, dict(url='https://other.edu.cn/home', title=TITLE, text=BIO))
    assert not await official.search_official('owner', QUESTION, notices_only=True)
    assert not calls
    with pytest.raises(WebError, match='OFFICIAL_CONTENT_UNAVAILABLE'):
        await official.search_official('owner', QUESTION)
    assert calls == ['read']


@pytest.mark.asyncio
async def test_actual_direct_reader_on_profile_html(monkeypatch):
    html = (f'<html><head><title>{TITLE}</title></head><body>'
            + ''.join(f'<p>{line}</p>' for line in BIO.splitlines()) + '</body></html>')
    parsed = official.direct_read(URL, official.DOMAINS, attachments=False,
                                  downloaded=(URL, 'text/html', html.encode()))
    setup_pages(monkeypatch, parsed)

    async def read(url):
        return parsed, 'official_reader'

    monkeypatch.setattr(official, 'read_candidate', read)
    rows = await official.search_official('owner', QUESTION)
    assert [r['retrieval_method'] for r in rows] == ['official_reader']
    assert rows[0]['title'] == TITLE and '计算材料学' in rows[0]['excerpt']
