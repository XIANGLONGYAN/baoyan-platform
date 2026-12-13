"""Bounded campus-wide discovery and follow-ups with no model or index available."""
import asyncio

import pytest

from baoyan.modules.information_search import faculty_energy as energy, official, official_direct
from baoyan.modules.information_search.official_passages import joint_research, research_focus
from test_workflow_source_recovery import request, setup

INITIAL = '上海交通大学 AI for Science相关导师'
NEXT = '有没有AI+电化学相关的'
PATH = '/index/ziyoushizi/20.html'
PROFILE = energy._SITE + PATH
PROJECT = '深度学习驱动电化学界面智能设计，科学基金面上项目，主持；'
OTHER = '基于深度学习的绿色燃料设计研究，负责人，在研'
PERSON = '王乙'
LINK = f'<a class="people " href="{PATH}">{PERSON}</a>'


def listing(links=LINK):
    result = f'<div class="teach-box-1"><div class="teachs clearfix">{links}</div></div>'
    for group in energy._GROUPS:
        result += (f'<div class="newstyle"><div class="sz-title"><b>{group}（以下均按姓氏拼音的顺序排列）</b></div>'
                   f'<div class="teachs">{links}</div></div>')
    return result


def profile(name=PERSON, project=PROJECT):
    def section(title, line):
        return (f'<div class="ot-box"><div class="new-auto"><h2>{title}</h2>'
                f'<div class="pstyle"><p><span>{line}</span></p></div></div></div>')

    return (f'<div class="new-js-info"><div><div class="js-ot-info"><h2>{name}</h2><ul>'
            '<li>长聘教轨副教授</li><li>新能源与储能研究中心（先进储能技术研究所）/AI+能源研究中心</li>'
            '<li>联系方式：private@example.org</li></ul></div></div>'
            + section('工作经历', '2024.10-至今 上海交通大学 长聘教轨副教授')
            + section('研究方向', '固体电池新型电极材料设计与性能研究')
            + section('科研项目', project)
            + section('讲授课程', '人工智能用于电化学界面计算')
            + '</div>')


def page(url, title, raw):
    return {'url': url, 'title': title + '-' + energy.UNIT}, raw.encode()


def roster(markup):
    return energy._roster(lambda u: page(u, '全职师资', markup), official_direct._visible)


@pytest.mark.parametrize('alias', ['AI for Science', 'AI4S'])
@pytest.mark.asyncio
async def test_real_flow_without_college_then_narrow_and_repeat(tmp_path, monkeypatch, alias):
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    links = LINK + LINK.replace('20.html', '27.html').replace(PERSON, '陈甲')
    reads = []

    def live(url):
        reads.append(url)
        if url == energy._ROSTER:
            return page(url, '全职师资', listing(links))
        if url == PROFILE:
            return page(url, PERSON, profile())
        assert url == PROFILE.replace('20.html', '27.html')
        return page(url, '陈甲', profile('陈甲', OTHER))

    monkeypatch.setattr(official_direct, '_html', live)
    first = await runtime.start('student', request(INITIAL.replace('AI for Science', alias)))
    assert {card.title for card in first.cards} == {PERSON, '陈甲'}
    assert all(card.text_truncated and '@' not in card.read_text and '讲授课程' not in card.read_text
               for card in first.cards)
    result = await runtime.start('student', request(NEXT, first))
    assert [(c.title, c.url, c.summary) for c in result.cards] == [(PERSON, PROFILE, PROJECT)]
    assert reads.count(PROFILE) == 2
    detailed = await runtime.start('student', request('给我详细的研究方向。', result))
    assert [c.title for c in detailed.cards] == [PERSON]
    more = await runtime.start('student', request('再找一些', detailed))
    assert not more.cards and more.platform_reasons['official'] == 'no_additional_originals'
    assert reads.count(PROFILE) == 3


@pytest.mark.parametrize('change', [
    (PATH, 'https://example.org/' + PATH),
    (PATH, PATH + '?goto=page'), (PATH, '/index/ziyoushizi/../7.html'),
    ('class="people ', 'hidden class="people '), ('class="teachs clearfix"', 'class="teachs" style="display: none"'),
    (PERSON, '<span aria-hidden="true">王乙</span>'), ('AI+能源研究中心', '其他中心'),
    ('ambiguous_name', ''),
])
def test_identity_must_agree_in_live_roster_and_both_centers(change):
    mark = listing()
    assert roster(mark) == [(PERSON, PROFILE)]
    if change[0] == 'ambiguous_name':
        mark = listing(LINK + LINK.replace('20.html', '29.html'))
    else:
        mark = mark.replace(*change, 1)
    assert roster(mark) == []


@pytest.mark.parametrize('old,bad', [
    ('2024.10-至今', '2024.10-2025.10'), ('上海交通大学', '上海其他大学'),
    ('主持；', '参与；'), ('主持；', '合作方李甲主持；'),
    ('长聘教轨副教授', '博士后'), ('AI+能源研究中心', '某单位人工智能实验室'),
    (PERSON, '不同人'), ('科研项目', '教学项目'), ('科研项目', '讲授课程'),
    ('深度学习', '尚未开展深度学习'), ('深度学习', '<span hidden>深度学习</span>'),
    ('深度学习', '深度学习课程，机器视觉'), ('深度学习驱动电化学', '深度学习与图像识别。电化学'),
    ('深度学习驱动电化学', '机器学习用于汇报材料'), ('设计，', '设计，private@example.org，')
])
def test_do_not_use_course_content_contact_details_or_unverified_identity(old, bad):
    markup = profile().replace(old, bad)
    item = energy._profile(lambda u: page(u, PERSON, markup), official_direct._visible, PERSON, PROFILE, None)
    assert item is None or item is energy._UNRELATED


@pytest.mark.parametrize('body', [
    '深度学习在图像处理上有应用；独立项目涉及电化学',
    '学生表示没有采用深度学习驱动电化学的建模方法',
    '实验室研究深度学习与电化学，还举办交流讲座',
])
def test_nearby_terms_do_not_prove_a_method(body):
    assert not joint_research(body, research_focus(NEXT))


def test_ai_umbrella_only_expands_one_way():
    assert joint_research(PROJECT, research_focus(NEXT)) == PROJECT
    assert not joint_research('人工智能驱动电化学建模和智能制造', research_focus('机器学习+电化学相关导师'))


@pytest.mark.parametrize('question,direction', [
    ('化学学院 AI for Science相关导师', ''), ('2027年AI4S导师', ''),
    ('AI4S方向的老师，限定博士招生', ''), ('AI for Science相关导师', '电力系统'),
    ('AI4S导师排除燃料方向', ''), ('张甲老师的AI研究方向', ''),
    ('人工智能用于电池设计的老师', ''), ('AI4S导师，组内氛围如何？', ''),
])
@pytest.mark.asyncio
async def test_other_departments_years_people_and_preferences_never_use_the_energy_roster(monkeypatch, question, direction):
    query = energy.SCHOOL + question
    school, unit, _, _ = official.query_scope(query)
    monkeypatch.setattr(official_direct, '_html', lambda *a: pytest.fail('unexpected campus-wide search'))
    pages, _ = await official_direct.directory_pages(
        school, unit, query, set(official.YEAR.findall(query)), True, direction, asyncio.get_running_loop().time() + 3)
    assert not pages
