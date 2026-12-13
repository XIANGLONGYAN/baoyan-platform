"""Observed campus sources, exact names and same-topic follow-ups."""
import asyncio

import pytest

from baoyan.modules.information_search import faculty_discovery as lookup, official
from baoyan.modules.information_search.workflow_runtime import preserve_named_department


SCHOOL = '示例大学'
UNIT = '材料科学与工程学院'
SHORT = '材料学院'
HOST = 'https://faculty.example.edu.cn'
OTHER = 'https://notfaculty.example.edu.cn'


@pytest.fixture(autouse=True)
def trusted(monkeypatch):
    monkeypatch.setitem(official.SCHOOL_DOMAINS, SCHOOL, 'example.edu.cn')


def teacher(name='李明', unit=UNIT, role='教授 博士生导师 硕士生导师', bio=None, url=HOST + '/faculty/1'):
    intro = bio or name + '，材料科学与工程学院教授，博士生导师，主要从事机器学习用于合金设计的研究。'
    return dict(title=SCHOOL + ' ' + name, article_heading=name, url=url,
                text=f'{name}\n{role}\n所在单位：{unit}\n个人简介\n{intro}\n研究方向：合金设计。',
                _discovery={'kind': 'detail'})


def dual_name():
    return teacher('郑先', bio='郑先，示例大学材料学院教授、博士生导师，负责本科实验和专业课程教学。', url=HOST+'/2')


@pytest.mark.parametrize('change', [
    dict(url=OTHER), dict(role='曾任教授'), dict(role='访问研究员'), dict(name='教师名录'),
    dict(bio='李明，曾任示例大学材料学院教授，目前主要从事其他机构的个人研究工作。'),
    dict(bio='张林，现任示例大学材料学院教授，主要从事合金研究与应用开发工作。'),
    dict(bio='李明，已退休教授，有丰富的材料科学与固体物理领域的教学和研究经历。'),
])
def test_profile_ownership_is_not_inferred_from_old_or_other_persons_bio(change):
    assert lookup.identified_profile(teacher(**change), SCHOOL) is None


@pytest.mark.parametrize('bio', [
    '李明，毕业于示例大学材料学院，现任学校其他院系的材料专业教授。',
    '李明，在示例大学材料学院教授的指导下完成研究，随后在海外学习。',
    '李明，示例大学材料学院教授团队合作成员，负责校际联合培养工作。',
])
def test_not_a_current_alias(bio):
    info = lookup.identified_profile(teacher(bio=bio), SCHOOL)
    assert info and not lookup._current_alias(info, SCHOOL, SHORT)


def test_profile_requires_an_unambiguous_current_unit():
    p = teacher()
    assert lookup.identified_profile(p, SCHOOL)[:2] == ('李明', UNIT)
    p['text'] += '\n所在单位：材料学院'
    assert lookup.identified_profile(p, SCHOOL) is None


@pytest.mark.asyncio
async def test_preserves_primary_profile_after_alias_confirmation_without_reading_twice(monkeypatch):
    page, proof = teacher(), dual_name()
    reads = []

    async def search(self, query, **kwargs):
        if query == SCHOOL + ' ' + SHORT + ' AI for Science 导师':
            return [page]
        if '教师简介' in query:
            return [page, proof, dict(page, url='https://faculty.other.edu.cn/a')]
        return []

    async def read(url):
        assert url == page['url']
        reads.append(url)
        return page, 'browser'

    def check(url, domains, *, attachments):
        assert url == proof['url'] and not attachments
        reads.append(url)
        return proof

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(official, 'read_candidate', read)
    monkeypatch.setattr(lookup, 'direct_read', check)
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        results = await official.search_official('sample', SCHOOL + ' ' + SHORT + ' AI for Science 导师')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert reads == [page['url'], proof['url']]
    assert [(r['title'], r['url'], r['retrieval_method']) for r in results] == [('李明', page['url'], 'browser')]
    assert '机器学习' in results[0]['read_text'] and '郑先' not in results[0]['read_text']


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['missing', 'ambiguous', 'direct', 'expired'])
async def test_never_guess_a_longer_unit_or_lose_a_distinct_short_name(mode):
    class Empty:
        async def search(self, query):
            assert mode != 'expired'
            return []

    previous = [(teacher(), 'browser')]
    if mode != 'missing':
        previous.append((dual_name(), 'browser'))
    if mode == 'ambiguous':
        previous.append((dict(dual_name(), text=dual_name()['text'].replace(UNIT, '材料工程学院')), 'browser'))
    if mode == 'direct':
        previous.append((teacher('王亭', unit=SHORT, url=HOST+'/3',
                                 bio='王亭，示例大学材料学院教授，主要从事机器学习及合成材料研究。'), 'browser'))
    clock = asyncio.get_running_loop().time()
    results, unit = await lookup.campus_pages(Empty(), SCHOOL, SHORT, '', clock + (-1 if mode == 'expired' else 10),
                                              previous=previous if mode != 'expired' else [])
    assert unit == SHORT
    assert [p['title'] for p, _ in results] == ([SCHOOL+' 王亭'] if mode == 'direct' else [])


def goal(status='skipped'):
    return dict(school=dict(value='北京邮电大学', status='explicit'),
                department=dict(value='', status=status), direction=dict(value='', status='missing'))


def test_skip_additional_clarification_does_not_erase_named_school_and_department():
    g = goal()
    preserve_named_department(g, '北京邮电大学计算机学院近两年推免面试会考什么？', 'sample')
    assert g['department'] == dict(value='计算机学院', status='explicit', source='turn:sample')


@pytest.mark.parametrize('question', [
    '北京邮电大学计算机学院和电子学院推免面试', '除了北京邮电大学计算机学院推免面试',
    '北京邮电大学计算机学院推免面试，不限学院', '北京邮电大学计算机学院推免面试，和清华大学比较',
    '北京邮电大学计算机学院校级推免面试', '电子科技大学计算机学院推免面试',
])
def test_keep_nonliteral_or_multiple_institutions_for_the_model(question):
    g = goal()
    preserve_named_department(g, question, 'sample')
    assert g == goal()
