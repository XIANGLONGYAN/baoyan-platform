"""Signed articles in a verified college section, including false positives."""
import pytest

from baoyan.modules.information_search import official, official_direct

UNIT = '材料科学与工程学院'
TITLE = '材料学院关于2027年硕士研究生招生学科专业调整的公告'
FOOTER = '<div id="footer"><div class="foot-left"><p class="copyright"><span>浙江大学材料科学与工程学院</span></p></div></div>'
PATH = '/2026/0615/c123a456/pagem.htm'
SECTION = 'https://mse.zju.edu.cn/ssszs/listm.htm'


def signed(school='浙江大学'):
    is_csu = school == '中南大学'
    return dict(
        title='材料学院2027年推荐优秀应届本科毕业生免试攻读研究生考核录取工作通知-材料科学与工程学院门户网站' if is_csu else TITLE,
        url='https://mse.csu.edu.cn/info/1003/123.htm' if is_csu else 'https://mse.zju.edu.cn' + PATH,
        site_name=school + UNIT, verified_section='https://mse.csu.edu.cn/index/tzgg.htm' if is_csu else SECTION,
        text='正文。中南大学材料科学与工程学院2026年9月4日' if is_csu else '正文。\n材料科学与工程学院\n2026年6月',
        _verified_department_alias=(school, UNIT, '材料学院'))


@pytest.mark.parametrize('school', ['浙江大学', '中南大学'])
def test_title_alias_requires_internal_marker_host_section_and_signed_copy(school):
    page = signed(school)
    owns = official.department_owns_page
    assert owns(page, UNIT, school)
    assert not owns(page, '材料学院', school)
    assert not owns(page, UNIT, '中山大学')
    for change in ({'text_truncated': True}, {'url': 'https://other.zju.edu.cn/info/2027.htm'},
                   {'verified_section': ''}, {'text': page['text'].replace(UNIT, '化学学院')},
                   {'title': '材料学院与化学学院联合招生公告'}, {'site_name': '中山大学' + UNIT},
                   {'_verified_department_alias': list(page['_verified_department_alias'])}):
        assert not owns({**page, **change}, UNIT, school)
    del page['_verified_department_alias']
    assert not owns(page, UNIT, school)


@pytest.mark.parametrize('footer', [
    FOOTER.replace('浙江大学', '中南大学'), FOOTER.replace('copyright', 'friends'),
    '<article>' + FOOTER + '</article>', FOOTER.replace('<span>', '<span hidden>'),
    FOOTER.replace('foot-left', 'friend-links'), FOOTER.replace('<span>', '<a>').replace('</span>', '</a>'),
])
def test_campus_template_is_not_article_content_or_friend_link(footer):
    assert not official_direct._zju_materials_imprint(
        signed(), ('<body>' + footer + '</body>').encode(), '浙江大学', UNIT)


@pytest.mark.asyncio
async def test_signed_short_title_is_discovered_from_a_fresh_section(monkeypatch):
    phrase = '我院硕士研究生招生专业自2027年起调整，最终以学校研究生招生简章及专业目录为准。'
    pages = {
        SECTION: f'<title>硕士生招生</title><body>招生工作、招生简章和招生安排等通知栏目<a href="{PATH}">{TITLE}</a></body>',
        'https://mse.zju.edu.cn' + PATH: f'<title>{TITLE}</title><body><article><p>{phrase * 2}</p>'
                                          f'<p>{UNIT}</p><p>2026年6月</p></article>{FOOTER}</body>',
    }

    def download(url, domains, **kwargs):
        assert url in pages
        return url, 'text/html;charset=utf-8', pages[url].encode()

    monkeypatch.setattr(official_direct, 'download', download)
    token = official.WORKFLOW_DIRECT_ONLY.set(True)
    try:
        rows = await official.search_official('local', '浙江大学 材料科学与工程学院 研究生招生通知')
    finally:
        official.WORKFLOW_DIRECT_ONLY.reset(token)
    assert [(row['url'], row['title']) for row in rows] == [('https://mse.zju.edu.cn' + PATH, TITLE)]
    assert rows[0]['invitation']['source_url'] == SECTION
    assert '_verified_department_alias' not in rows[0]
