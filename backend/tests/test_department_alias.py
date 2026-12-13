"""Small public quotations establish local abbreviations, never global mappings."""
from copy import deepcopy

import pytest

from baoyan.modules.information_search.department_alias import resolve_department_alias as resolve


SCHOOL = '示例大学'
SHORT = '材料学院'
FULL = '材料科学与工程学院'
ROOT = 'https://www.example.edu.cn/'
HOME = 'https://mse.example.edu.cn/'


def page(**changes):
    p = dict(url=HOME + 'about', title='学院概况', site_name=SCHOOL + FULL,
             text=SCHOOL + FULL + '（以下简称“材料学院”）设有多个研究方向。')
    return {**p, **changes}


@pytest.mark.parametrize('school, short, full, url, quote', [
    ('中南大学', '材料学院', '材料科学与工程学院', 'https://mse.csu.edu.cn/xygk/hyc.htm',
     '中南大学材料科学与工程学院正式成立，简称材料学院'),
    ('浙江大学', '化工学院', '化学工程与生物工程学院', 'https://atc.zju.edu.cn/about/detail-22.html',
     '浙江大学化学工程与生物工程学院（简称“化工学院”）'),
    (SCHOOL, '计科学院', '计算机科学与技术学院', ROOT + 'about', '示例大学计算机科学与技术学院（简称“计科学院”）'),
])
def test_declarations_require_the_actual_issuer_and_verbatim_quote(school, short, full, url, quote):
    source = dict(platform='official', url=url, title=full, publisher_text='版权所有：' + school,
                  read_status='readable', read_text='2002年' + quote + '，其余正文。')
    before = deepcopy(source)
    assert resolve(school, short, [source]) == dict(
        school=school, department=full, alias=short, source_url=url, quote=quote)
    assert source == before
    assert resolve(school, short, []) is None


@pytest.mark.parametrize('change', [
    dict(platform='wechat'), dict(read_status='excerpt_only'), dict(retrieval_method='official_index'),
    dict(url='https://unrelated.example.org/'), dict(title='转载学院简介'),
    dict(title='其他大学举办学术论坛'), dict(site_name='其他大学材料学院'),
    dict(text=''), dict(text='转载：' + page()['text']), dict(text='其他大学' + FULL + '（简称材料学院）'),
    dict(text='原示例大学' + FULL + '（简称材料学院）'), dict(text=page()['text'] + '现已更名。'),
    dict(text=SCHOOL + FULL + '和材料学院开展合作。'),
    dict(text=SCHOOL + FULL + '（简称材料学院实验室）'),
    dict(text=SCHOOL + FULL + '（简称先进材料学院）'),
    dict(text=SCHOOL + '新材料学院（简称材料学院）'),
    dict(text=SCHOOL + '材料学院与' + FULL + '（简称材料学院）'),
    dict(text=SCHOOL + FULL + '（简称材料学院）', site_name=''),
    dict(text='大学网站学校新闻。', excerpt=page()['text']),
])
def test_unknown_ambiguous_or_unsupported_page_is_insufficient(change):
    assert resolve(SCHOOL, SHORT, [page(**change)]) is None


def directory(*entries):
    return page(url=ROOT + 'departments', title=SCHOOL + '院系设置', site_name=SCHOOL,
                text='\n'.join(n for n, _ in entries),
                _discovery={'links': [dict(url=u, label=n) for n, u in entries]})


@pytest.mark.parametrize('label, homepage_name', [(FULL, SHORT), (SHORT, FULL)])
def test_verified_directory_and_read_homepage_only(label, homepage_name):
    index = directory((label, HOME))
    home = page(url=HOME+'index.htm', title=SCHOOL+homepage_name, site_name=SCHOOL+homepage_name, text='学院首页')
    result = resolve(SCHOOL, SHORT, [index, home])
    assert result['department'] == FULL and result['quote'] in (FULL, SCHOOL + FULL)
    assert resolve(SCHOOL, SHORT, [index]) is None
    assert resolve(SCHOOL, SHORT, [home]) is None
    assert resolve(SCHOOL, SHORT, [index, {**home, 'url': HOME + 'article/1'}]) is None
    assert resolve(SCHOOL, SHORT, [index, {**home, 'url': 'https://other.example.edu.cn/'}]) is None
    assert resolve(SCHOOL, SHORT, [index, {**home, 'site_name': '其他大学'}]) is None
    assert resolve(SCHOOL, SHORT, [{**index, 'title': '友情链接'}, home]) is None


def test_same_school_sibling_and_multiple_full_names_block_resolution():
    sibling = directory((SHORT, 'https://materials.example.edu.cn/'), (FULL, HOME))
    assert resolve(SCHOOL, SHORT, [page(), sibling]) is None
    assert resolve(SCHOOL, SHORT, [page(), page(text=SCHOOL + '材料工程学院（简称材料学院）')]) is None
    assert resolve(SCHOOL, SHORT, [page(), page(url='https://another.edu.cn/about')]) is None
    assert resolve(SCHOOL, SHORT, [page(), page()])['department'] == FULL


def test_unrelated_link_or_lookalike_name_does_not_ground_an_alias():
    home = page(url=HOME, title='示例大学化学工程与生物工程学院',
                site_name='示例大学化学工程与生物工程学院', text='学校首页')
    assert resolve(SCHOOL, SHORT, [home, directory((SHORT, HOME))]) is None
    outside = 'https://mse.another.edu.cn/'
    assert resolve(SCHOOL, SHORT, [page(url=outside, text='学院首页'), directory((SHORT, outside))]) is None


def test_declared_alias_without_site_metadata_needs_independent_school_directory():
    listed = {**directory((FULL, HOME)), 'site_name': ''}
    source = page(url='https://center.example.edu.cn/department/1', site_name='', title=FULL)
    assert resolve(SCHOOL, SHORT, [source]) is None
    result = resolve(SCHOOL, SHORT, [source, listed])
    assert result['department'] == FULL and result['source_url'] == source['url']
    assert resolve(SCHOOL, SHORT, [listed, {**source, 'text': '本学院下设多个研究所'}]) is None
    assert resolve(SCHOOL, SHORT, [listed, {**source, 'title': '兄弟高校交流动态'}]) is None
    assert resolve(SCHOOL, SHORT, [listed, {**source, 'url': 'https://center.other.edu.cn/'}]) is None
    assert resolve(SCHOOL, SHORT, [directory(('物理学院', HOME)), source]) is None


def test_current_institution_followed_by_history_is_not_a_former_name():
    quote = '浙江大学化学工程与生物工程学院（简称“化工学院”）'
    source = page(url='https://che.zju.edu.cn/intro', site_name='浙江大学化学工程与生物工程学院',
                  text=quote + '的前身是某系，后更名为工科分部。')
    result = resolve('浙江大学', '化工学院', [source])
    assert result['department'] == '化学工程与生物工程学院' and result['quote'] == quote
    assert resolve('浙江大学', '化工学院', [{**source, 'url': HOME + 'intro'}]) is None


@pytest.mark.parametrize('value', [
    '曾用名：示例大学材料科学与工程学院（简称材料学院）的前身是某系。',
    '原简称：示例大学材料科学与工程学院（简称材料学院）。',
    '示例大学材料科学与工程学院（曾简称材料学院）。',
    '示例大学材料科学与工程学院（原简称材料学院）。',
    '示例大学材料科学与工程学院（简称材料学院）是另一所学院的前身。',
    '冒充院系发布：示例大学材料科学与工程学院（简称材料学院）。',
    '示例大学材料科学与工程学院（简称材料学院）属于虚假声明。',
])
def test_old_or_disavowed_declaration_is_not_an_alias(value):
    assert resolve(SCHOOL, SHORT, [page(text=value)]) is None


@pytest.mark.parametrize('identity', [
    dict(title=SCHOOL, site_name=''), dict(title='学院介绍-' + SCHOOL, site_name=''),
    dict(title='冒充院系发布通知'), dict(title=SCHOOL, publisher_text='版权所有：其他大学'),
])
def test_school_only_title_or_forged_declaration_is_not_an_issuer(identity):
    assert resolve(SCHOOL, SHORT, [page(**identity)]) is None


def test_long_adversarial_subsequence_and_bounded_department():
    from baoyan.modules.information_search.department_alias import _abbreviates
    full = '甲' * 100000 + '乙学院'
    assert _abbreviates('甲' * 50000 + '乙学院', full)
    assert not _abbreviates('甲' * 50000 + '丙学院', full)
    assert resolve(SCHOOL, '甲' * 50000 + '丙学院', [page()]) is None
    assert not _abbreviates('材料学院', '材料科学与工程学部')
