"""Campus directory to a current research direction, offline."""
import asyncio

import pytest

from baoyan.modules.information_search import official, official_direct as direct, faculty_intersection as focus

HOST = 'https://hic.zju.edu.cn'
UNIT = '化学工程与生物工程学院'
ROLE = f'张晓明博士，浙江大学{UNIT}，担任博士生导师。'
QUESTION = f'浙江大学 {UNIT}导师推荐 有没有用机器学习做催化剂设计的老师？'
SECTION = '/test_123/list.htm'
PROFILE = '/2099/1231/c123a456/page.htm'
LINE = '智能化学：发展机器学习算法辅助设计合成路线，条件优化，催化剂和药物结构设计等'


def html(title, body):
    if title in {'人才队伍', '研究院'}:
        body += '<p>' + '学院教师团队与人才培养情况。' * 8 + '</p>'
    return f'<html><head><title>{title}</title></head><body><article>{body}</article></body></html>'


@pytest.fixture
def campus(monkeypatch):
    docs = {
        focus._DIRECTORY: html('人才队伍', f'<a href="{SECTION}">生物与分子智造研究院</a>'),
        HOST+SECTION: html('研究院', f'<a title="张晓明" href="{PROFILE}">{ROLE}</a>'),
        HOST+PROFILE: html('张晓明', '<div><h1>张晓明</h1><div class="bottominfo"><span>研究方向：</span>'
                           f'<span>1. 常规化工；2. {LINE}。</span></div></div><div class="wp_articlecontent"><p>{ROLE}</p>'
                           '<p>这里是个人简介和履历。' + '在相关领域主持多项科研项目。' * 6 + '</p></div>'),
    }
    seen = []
    redirects = {}

    def fetch(url, domains, **kw):
        seen.append(url)
        return redirects.get(url, url), 'text/html;charset=utf-8', docs[url].encode()

    monkeypatch.setattr(direct, 'download', fetch)
    return docs, seen, redirects


async def directory():
    pages, _ = await direct.directory_pages(
        '浙江大学', UNIT, QUESTION, set(), True, '机器学习', asyncio.get_running_loop().time() + 10)
    return pages


def test_profile_reaches_original_source_fallback(campus):
    forced = official.WORKFLOW_DIRECT_ONLY.set(True)
    read_all = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = asyncio.run(official.search_official_fallback('student', QUESTION, original_query=True))
    finally:
        official.WORKFLOW_DIRECT_ONLY.reset(forced)
        official.WORKFLOW_READ_ALL.reset(read_all)
    assert campus[1] == [focus._DIRECTORY, HOST+SECTION, HOST+PROFILE]
    assert len(rows) == 1 and rows[0]['title'] == '张晓明' and rows[0]['url'] == HOST+PROFILE
    text = rows[0]['read_text']
    assert ROLE in text and LINE in text and '个人简介' not in text and '常规化工' not in text


@pytest.mark.parametrize('old,new', [
    (LINE, '机器学习辅助反应优化；催化剂设计'),
    (LINE, '机器学习辅助设计药物，另一项研究做催化剂设计'),
    (LINE, '智能化学：未开展机器学习辅助催化剂设计'),
    (LINE, '其他团队发展机器学习算法辅助催化剂设计'),
    ('<h1>张晓明', '<h1>李晓华'), ('<span>1.', '<span hidden>1.'),
    ('<p>张晓明', '<p hidden>张晓明'),
    (ROLE, ROLE.replace('担任', '曾担任')),
    (ROLE, ROLE.replace('担任', '特聘担任')),
    (ROLE, ROLE.replace('担任', '访问期间担任')),
    (ROLE, ROLE.replace(UNIT, '其他学院')),
    (ROLE, ROLE+'现已调离。'),
])
def test_reject_wrong_scope_or_unrelated_projects(campus, old, new):
    docs = campus[0]
    docs[HOST+PROFILE] = docs[HOST+PROFILE].replace(old, new)
    assert asyncio.run(directory()) == []
    assert HOST+PROFILE in campus[1]


def test_previous_link_and_external_target_not_followed(campus):
    docs, seen, redirects = campus
    token = direct.WORKFLOW_SEEN_URLS.set({HOST+PROFILE})
    try:
        assert asyncio.run(directory()) == [] and HOST+PROFILE not in seen
    finally:
        direct.WORKFLOW_SEEN_URLS.reset(token)
    redirects[HOST+PROFILE] = HOST+'/different'
    assert asyncio.run(directory()) == [] and HOST+PROFILE in seen
    seen.clear()
    docs[HOST+SECTION] = docs[HOST+SECTION].replace(PROFILE, 'https://example.org/'+PROFILE)
    assert asyncio.run(directory()) == [] and HOST+PROFILE not in seen


def test_named_and_extra_restrictions_not_silently_dropped():
    assert focus.requested(QUESTION.replace(UNIT, '化工学院'))
    assert not focus.requested(QUESTION.replace('有没有', '请问王老师是否'))
    assert not focus.requested(QUESTION.replace('老师', '年轻老师'))
    assert not focus.requested(QUESTION.replace('催化剂', '药物'))
