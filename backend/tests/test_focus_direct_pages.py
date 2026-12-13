"""A short faculty card is a lead. Only a matched profile can support a joint topic."""
from urllib.parse import urlsplit

import pytest

from baoyan.modules.information_search import official, official_direct as direct
from test_official_direct import html
from test_workflow_source_recovery import request, setup

UNIT = '中山大学材料学院'
QUERY = UNIT + ' 人工智能用于高分子材料的老师'
GOOD = '主要开展人工智能设计高分子材料的研究。'


def roster(*entries):
    body = ''.join(f'<div><h3>{name}</h3><p>研究方向：人工智能结合多尺度模拟和实验优化性能。</p>'
                   f'<a href="/teacher/{n}">了解更多</a></div>' for n, name in entries)
    return html('师资队伍 | ' + UNIT, body)


def profile(name, activity, unit=UNIT):
    title = name + ' | ' + unit
    return html(title, f'<article><h1>{name}</h1><p>{unit} 副教授，博士生导师。</p>'
                '<p>主要从事功能材料的设计与应用，长期研究其物理特性和微观结构的关系。</p>'
                f'<p>研究方向</p><p>{activity}</p><p>承担多个材料性能研究相关科研项目。</p></article>')


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['match', 'mismatch', 'school', 'department', 'name', 'year'])
async def test_joint_topic_uses_second_current_page_and_requires_direct_evidence(tmp_path, monkeypatch, mode):
    first, second = official.FACULTY_DIRECTORIES['中山大学', '材料学院']
    host = 'https://' + urlsplit(first).netloc
    wanted = host + '/teacher/52'
    ignored = host + '/teacher/54'
    docs = {
        first: roster((51, '合成甲')),
        second: roster((52, '合成乙'), (53, '合成丙'), (54, '合成丁')),
        host + '/teacher/51': profile('合成甲', '从事人工智能相关研究，另外开展高分子材料相关工作。'),
        wanted: profile('合成乙', '尚未开展人工智能设计高分子材料的研究。' if mode == 'mismatch' else GOOD,
                        unit={'school': '厦门大学材料学院', 'department': '中山大学物理学院'}.get(mode, UNIT)),
        host + '/teacher/53': profile('合成丙', '主要开展人工智能设计半导体材料的研究。'),
        ignored: profile('合成丁', GOOD),
    }
    fetched = []

    def fetch(url, domains, **kw):
        assert domains == (urlsplit(first).hostname,)
        fetched.append(url)
        return url, 'text/html;charset=utf-8', docs[url]

    def forbidden(*args, **kwargs):
        raise AssertionError('no paid provider')

    monkeypatch.setattr(direct, 'download', fetch)
    monkeypatch.setattr(official.NativeSettings, 'from_env', forbidden)
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    q = QUERY.replace(' 人工智能', {'name': ' 合成甲老师 人工智能', 'year': ' 2027年人工智能'}.get(mode, ' 人工智能'))
    result = await runtime.start('student', request(q))
    assert len(fetched) <= 5 and ignored not in fetched
    if mode == 'match':
        assert len(result.cards) == 1 and result.cards[0].url == wanted
        assert GOOD in result.cards[0].summary
        assert first in fetched and second in fetched
    else:
        assert not result.cards
