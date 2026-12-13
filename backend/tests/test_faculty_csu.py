"""A public directory is a hint; the personal page must prove the affiliation and research."""
import asyncio

import pytest

from baoyan.modules.information_search import faculty_csu as csu, official, official_direct as direct
from test_workflow_source_recovery import setup, request

URL = 'https://faculty.csu.edu.cn/sample/zh_CN/index.htm'
LIST = ('姓名\t链接\t系所\t职称\t导师类型\n'
        f'王甲\t{URL}\t材料学系\t教授\t博士生导师;硕士生导师\n')
GENERIC = '主要从事高性能轻质合金材料制备与表征工作。'
AI = '主要研究：基于机器学习的金属材料组成优化与设计。'
PROJECT = '[1] 重点课题：机器学习驱动的电池材料设计，主持'
BODY = ('王甲\n教授\n博士生导师\n所在单位：材料科学与工程学院\n在职信息：在职\n'
        '个人简介\n王甲，中南大学材料学院教授。\n' + GENERIC + '\n邮箱：private@example.com\n')
HTML = ('<main data-teacher-page="graduate" data-teacher-file="data/teachers/list.txt">'
        '博士生导师</main>')


def roster(monkeypatch, listing=LIST, markup=HTML, body=BODY):
    reads = []

    def html(url):
        reads.append(url)
        if url == csu._ROSTER:
            return dict(title='研究生导师-材料科学与工程学院门户网站'), markup.encode()
        assert url == URL
        return dict(url=url, title='中南大学 王甲', text=body), b''

    def download(url, domains, *, max_bytes, check_redirect):
        assert url == 'https://mse.csu.edu.cn/data/teachers/list.txt'
        assert domains == ('mse.csu.edu.cn',) and check_redirect is direct._block
        return url, 'text/plain', listing.encode('utf-16')

    monkeypatch.setattr(direct, '_html', html)
    monkeypatch.setattr(csu, 'download', download)
    return reads


@pytest.mark.asyncio
@pytest.mark.parametrize('unit', ['材料学院', '材料科学与工程学院'])
@pytest.mark.parametrize('proof', [AI, PROJECT])
async def test_two_department_names_use_the_official_links(tmp_path, monkeypatch, unit, proof):
    reads = roster(monkeypatch, listing=LIST.replace('https:', 'http:'), body=BODY + proof)
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    result = await runtime.start('student', request('中南大学 ' + unit + ' AI for Science 相关导师推荐'))
    assert reads == [csu._ROSTER, URL] and [card.title for card in result.cards] == ['王甲']
    assert result.cards[0].summary == proof and result.cards[0].url == URL
    assert result.cards[0].text_truncated and 'private' not in result.model_dump_json()


@pytest.mark.parametrize(('old', 'new'), [
    ('材料科学与工程学院', '粉末冶金研究院'), ('材料科学与工程学院', '新材料学院'),
    ('在职信息：在职', '在职信息：退休'), ('博士生导师', '兼职博士生导师'),
    ('王甲，', '王乙，'), ('王甲，', '王甲，已离职，'),
    ('在职信息：在职', '在职信息：在职\n所属学院：化学化工学院'),
])
def test_multiple_units_or_wrong_teacher_are_never_promoted(old, new):
    item = dict(url=URL, title='中南大学 王甲', text=BODY.replace(old, new) + AI), b''
    assert not csu._profile(item, '王甲', URL, True)


@pytest.mark.parametrize('extra', [
    '主要研究人工智能辅助材料教学改革。', '主要从事机器学习，兼任材料专业班主任。',
    '主要从事机器学习方面工作。课题组还有材料研究。', '团队介绍\n' + AI,
    '主要从事材料研究，尚未开展机器学习用于材料设计。', '学术论文\n' + AI,
    '李乙，教授。\n' + AI, '研究方向包括机器学习用于合金材料的讲座。',
])
def test_unrelated_ai_does_not_count(extra):
    item = dict(url=URL, title='中南大学 王甲', text=BODY + extra), b''
    assert not csu._profile(item, '王甲', URL, True)


@pytest.mark.parametrize(('listing', 'markup'), [
    (LIST.replace('faculty.', 'other.'), HTML), (LIST.replace('王甲', '某某教授1'), HTML),
    (LIST.replace('博士生导师', '兼职博士生导师'), HTML), (LIST, HTML.replace('graduate', 'retired')),
    (LIST, HTML.replace('list.txt', 'copy.txt')), (LIST, HTML.replace('<main ', '<main hidden ')),
    (LIST + LIST.split('\n')[1], HTML),
])
def test_roster_rejects_untrusted_or_ambiguous_links(monkeypatch, listing, markup):
    reads = roster(monkeypatch, listing, markup)
    assert not csu._roster(direct._html, direct._visible, direct._block)
    assert reads == [csu._ROSTER]


@pytest.mark.asyncio
@pytest.mark.parametrize('query', ['粉末冶金研究院 导师推荐', '材料学院 2027导师推荐',
                                   '材料学院 AI for Science 导师就业排名', '材料学院 老师薪资信息'])
async def test_unhandled_scope_does_not_query_roster(monkeypatch, query):
    reads = roster(monkeypatch)
    school, unit, _, _ = official.query_scope('中南大学' + query)
    pages, _ = await direct.directory_pages(school, unit, '中南大学' + query,
                                            set(official.YEAR.findall(query)), True, '',
                                            asyncio.get_running_loop().time() + 5)
    assert not pages and not reads
