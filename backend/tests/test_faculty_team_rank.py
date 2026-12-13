"""Public card ranking may reorder current faculty profiles, never supply a new one."""
import asyncio

import pytest

from baoyan.modules.information_search import faculty_team_rank as rank
from baoyan.modules.information_search import official_direct as direct

HOME = 'https://ai.xmu.edu.cn/'
NEXT = HOME + 'teams/PI2032.htm'
THIS = HOME + 'teams/PI2031.htm'
TEAM = HOME + 'info/201/455.htm'
TOPIC = '2031年 PI团队｜电化学人工智能'
FACULTY = 'https://energy.xmu.edu.cn/info/111/'
PEOPLE = {FACULTY + f'{i}.htm': (0, name) for i, name in enumerate(['测试甲', '测试乙', '测试丙', '测试丁'])}
CARD = '<div><p>测试丁 特任副研究员 能源学院</p><p>主要研究人工智能辅助材料设计</p></div>'


def page(title, contents):
    return f'<html><title>{title}-厦门大学人工智能学院</title><body>{contents}<p>学院提供师资团队信息、各年度交叉研究项目介绍与研究方向，欢迎关注最新动态。</p></body></html>'.encode()


@pytest.fixture
def public(monkeypatch):
    calls = []
    pages = {
        HOME: page('学院首页', '<a href="teams/PI2032.htm">PI团队</a>'),
        NEXT: page('2032年', '<a href="PI2031.htm">2031年</a>'),
        THIS: page('2031年', '<a href="/info/201/992.htm">2031年PI团队｜智能机器人学科交叉</a>'
                            f'<a href="{TEAM}">{TOPIC} 学科交叉</a>'
                            f'<a href="/info/201/886.htm">{TOPIC} 学科交叉</a>'),
        TEAM: page(TOPIC, CARD),
    }

    def download(url, domains, *, check_redirect, **kwargs):
        assert domains == ('ai.xmu.edu.cn',)
        calls.append(url)
        if pages[url] == b'redirect':
            check_redirect('https://other.xmu.edu.cn/')
        return url, 'text/html;charset=utf-8', pages[url]

    monkeypatch.setattr(direct, 'download', download)
    monkeypatch.setattr(rank, '_year', lambda: '2031')
    return pages, calls


async def run(people=PEOPLE, *, school='厦门大学', department='能源学院', direction='AI for Science', left=9):
    return await rank.rank_team_members(school, department, direction, people, asyncio.get_running_loop().time()+left)


@pytest.mark.asyncio
@pytest.mark.parametrize('same', [False, True])
async def test_year_navigation_and_stable_permutation(public, same):
    pages, calls = public
    if same:
        pages[HOME] = page('首页', '<a href="teams/PI2031.htm">PI团队</a>')
    original = dict(PEOPLE)
    updated = await run()
    assert list(updated) == [list(original)[3], *list(original)[:3]]
    assert original == PEOPLE == updated and list(original) == list(PEOPLE)
    assert calls == ([HOME, THIS, TEAM] if same else [HOME, NEXT, THIS, TEAM])


@pytest.mark.asyncio
@pytest.mark.parametrize('changes', [
    dict(school='其他大学'), dict(department='材料学院'), dict(direction='光伏'), dict(direction='training'),
    dict(direction=''), dict(left=2), dict(people={}), dict(people={**PEOPLE, 'https://other.xmu.edu.cn/': (0, '教师')}),
])
async def test_out_of_scope_does_not_start_requests(public, changes):
    _, calls = public
    result = await run(**changes)
    assert result is changes.get('people', PEOPLE) and not calls


@pytest.mark.asyncio
@pytest.mark.parametrize('card', [
    CARD.replace('能源学院', '新能源学院'), CARD.replace('测试丁', '测试戊'),
    CARD.replace('人工智能', '常规方法'), CARD.replace('主要研究', '招生要求'),
    CARD.replace('<div>', '<div hidden>'), CARD.replace('主要研究', '曾任'),
    CARD.replace('</div>', '<p>其他教师信息</p></div>'),
    CARD.replace('</p><p>', '</p></div><div><p>'),
])
async def test_another_department_or_adjacent_card_cannot_rank_a_teacher(public, card):
    pages, calls = public
    pages[TEAM] = page(TOPIC, card)
    assert await run() is PEOPLE and len(calls) == 4


@pytest.mark.asyncio
async def test_ambiguous_roster_entry_is_not_promoted(public):
    people = {**PEOPLE, FACULTY + '888.htm': (0, '测试丁')}
    assert await run(people) is people


@pytest.mark.asyncio
@pytest.mark.parametrize(('url', 'body', 'count'), [
    (HOME, b'redirect', 1),
    (HOME, page('首页', '<a href="https://ai.xmu.edu.cn.evil.edu.cn/PI2031.htm">PI团队</a>'), 1),
    (HOME, page('首页', '<a href="http://ai.xmu.edu.cn/PI2031.htm">PI团队</a>'), 1),
    (NEXT, page('2032年', '<a href="PI2029.htm">2031年</a>'), 2),
    (THIS, page('2031年', '<a href="https://cs.xmu.edu.cn/info/201/455.htm">'+TOPIC+'学科交叉</a>'), 3),
    (THIS, page('2031年', '<a href="/info/201/455.htm?redirect=1">'+TOPIC+'学科交叉</a>'), 3),
    (TEAM, page('2030年 PI团队｜电化学人工智能', CARD), 4),
    (TEAM, page(TOPIC, '请完成人机验证' + CARD), 4),
    (TEAM, page('2031年 PI团队｜能源技术', CARD), 4),
])
async def test_external_links_login_pages_and_old_catalogues_fail_closed(public, url, body, count):
    pages, calls = public
    pages[url] = body
    assert await run() is PEOPLE and len(calls) == count


@pytest.mark.asyncio
async def test_bounded_wait_and_cancellation(monkeypatch):
    seen = []

    async def wait_for(task, timeout):
        task.close()
        seen.append(timeout)
        if len(seen) == 3:
            raise asyncio.CancelledError
        raise TimeoutError

    monkeypatch.setattr(rank.asyncio, 'wait_for', wait_for)
    assert await run(left=12) is PEOPLE
    assert await run(left=3) is PEOPLE
    with pytest.raises(asyncio.CancelledError):
        await run(left=8)
    assert seen[0] == 4.5 and 1 < seen[1] <= 1.5 and seen[2] == 4.5
