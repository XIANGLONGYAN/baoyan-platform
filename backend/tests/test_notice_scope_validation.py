"""Subscription identity, notice titles and listing selection. No network."""

import re

import pytest

from baoyan.modules.official_notices import discovery, following as f, service, store as storage
from baoyan.modules.official_notices.schemas import PageExtraction
from test_official_notices import data, source


@pytest.mark.parametrize('number', [2, 7697])
def test_numeric_article_breadcrumb_is_not_an_archive(number):
    url = f'https://synthetic.edu.cn/YanJS/mainnotice/{number}.html'
    html = ('<title>【推免招生】2027年机械学院招收推免研究生</title>'
            '<nav><a href="/YanJS/mainnotice.html">通知公告</a></nav>'
            '<article>合成大学机械学院招收推免研究生，报名时间 9 月 1 日。</article>')
    assert 'first_page' not in discovery.inspect_html(url, html)


def test_old_column_without_admission_rows_uses_its_observed_first_page():
    url = 'https://synthetic.edu.cn/index/tzgg/11.htm'
    html = ('<title>通知公告-合成大学计算机学院</title>'
            '<a href="/index/tzgg.htm">首页</a>本页 3/13'
            '<a href="/info/1045/2028.htm">近期学术讲座</a>')
    assert discovery.inspect_html(url, html)['first_page'] == 'https://synthetic.edu.cn/index/tzgg.htm'


@pytest.mark.parametrize('title', [
    '2027年硕士生入学考试大纲-网络空间安全学科',
    '【研究生】关于调整2026级硕士研究生入学考试初试科目的公告',
    '中山大学材料科学与工程学院关于延长2026年春季公开招考博士研究生报名时间的通知',
    '中山大学材料科学与工程学院2026年春季公开招考博士研究生报名通知',
    '2027年硕士研究生复试录取工作实施细则',
    '2027年秋季博士研究生报名及材料提交安排',
])
def test_official_admission_actions_reach_extraction(title):
    url = 'https://synthetic.edu.cn/123/list.htm'
    html = ('<title>研究生招生</title><header>合成大学材料学院</header>'
            f'<li>2026-10-28<a href="/2026/1028/c123a456/page.htm">{title}</a></li>')
    meta = discovery.inspect_html(url, html)
    assert any(x['role'] == 'detail' for x in meta['links'])
    assert re.search(service.CUE, title)


@pytest.mark.parametrize('mode', ['footer', 'party', 'archive', 'same_unit', 'empty'])
def test_which_section_can_seed_monitoring(tmp_path, monkeypatch, mode):
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path / 'sample.sqlite3')
    store.init()
    suffix = '/zs/2.htm' if mode == 'archive' else '/zs/list.htm'
    url = 'https://synthetic.edu.cn' + suffix
    target = f.FollowTarget(school='合成大学', department='材料学院', source_url=url)
    f.add_verified(store, 'one', target)
    pages = {
        'footer': '<title>研究生招生</title><h1>合成大学机械学院</h1>'
                  '<a href="/a/page.htm">合成大学机械学院2027年博士生招生</a>'
                  '<footer>友情链接<a href="/other/">合成大学材料学院</a></footer>',
        'party': '<title>通知公告</title><h2>党政综合</h2><li>2020-10-17关于召开党支部会议的通知</li>'
                 '<footer>合成大学材料学院</footer>',
        'archive': '<title>研究生招生-合成大学材料学院官网</title>'
                   '<a href="/zs.htm">首页</a>本页 2/3'
                   '<li>2025-11-01<a href="/info/1076/3491.htm">硕博连读生招生实施细则</a></li>'
                   '<li>2025-10-01<a href="/info/1076/3489.htm">博士招生工作方案</a></li>',
        'same_unit': '<title>研究生招生</title><h1>合成大学材料学院</h1>'
                     '<a href="/a/page.htm">合成大学材料学院2027年博士生招生</a>',
        'empty': '<title>通知公告</title><h1>合成大学材料学院</h1><p>加载中…</p>'
    }

    class Web:
        async def read(self, link):
            if link == url:
                return source() | {'url': url, '_discovery': discovery.inspect_html(url, pages[mode])}
            return source() | {'url': link}

    async def no_model(*_):
        return PageExtraction(notice=None, follow_refs=[]), {}, 'synthetic'

    _, identifier = f.start(store, 'one')
    service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=no_model))
    job = store.get(identifier)
    assert not job['error']
    assert bool(job['_state'].get('sections')) == (mode == 'same_unit')


def test_model_guess_cannot_turn_other_unit_into_own_evidence():
    request={'school': '合成大学', 'department': '材料学院'}
    title='合成大学机械学院2027年博士研究生招生通知'
    text=title+'\n报名截止时间以原通知为准。\n友情链接：合成大学材料学院'
    guess=data().model_copy(update={'title':title,'department':'材料学院','identity_evidence':[title]})
    verified, _ = service.validate(PageExtraction(notice=guess,follow_refs=[]),source(text),[],expected_school='合成大学')
    assert not verified or service.follow_mismatch(request,verified.model_dump(),text) == 'TARGET_DEPARTMENT_MISMATCH'
