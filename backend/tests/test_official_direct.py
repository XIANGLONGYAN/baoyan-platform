"""Offline regression tests with real HTML parsing and synthetic campus pages."""
import asyncio

import pytest

from baoyan.modules.information_search import official as search, official_direct as direct
from baoyan.modules.information_search import admission_preselection, faculty_roster
from baoyan.web_sources import WebError

INDEX = direct._ADMISSIONS['厦门大学', '能源学院']
HOST = 'https://energy.xmu.edu.cn'
TITLE = '厦门大学能源学院2027年接收推荐免试研究生报名通知'
QUESTION = '厦门大学 能源学院 2027 推免'
TEXT = '所有报名考生必须在报名系统提交完整的推荐免试研究生申请材料。请及时关注学院后续通知。' * 3


def html(title, body):
    return f'<html><head><title>{title}</title></head><body>{body}</body></html>'.encode()


def index(number=123):
    return html('通知公告-厦门大学能源学院', f'<a href="/info/1056/{number}.htm">2026-07-09{TITLE[:21]}...</a>')


def detail(title=TITLE, body=TEXT):
    return html(title + '-厦门大学能源学院', f'<article>{body}</article>')


@pytest.fixture
def site(monkeypatch):
    docs = {INDEX: index(), HOST+'/info/1056/123.htm': detail()}
    visits = []

    def fetch(url, domains, *, check_redirect, **kwargs):
        assert domains == (search.urlsplit(url).hostname,)
        visits.append(url)
        if docs[url] == b'redirect':
            check_redirect('https://sibling.edu.cn')
        return url, 'text/html;charset=utf-8', docs[url]

    def forbidden(*args, **kwargs):
        raise AssertionError('provider or browser must not be contacted')

    monkeypatch.setattr(search.NativeSettings, 'from_env', forbidden)
    monkeypatch.setattr(search.NativeWeb, 'post', forbidden)
    monkeypatch.setattr(search, 'read_candidate', forbidden)
    monkeypatch.setattr(direct, 'download', fetch)
    monkeypatch.setattr(faculty_roster, 'download', fetch)
    token = search.WORKFLOW_DIRECT_ONLY.set(True)
    full = search.WORKFLOW_READ_ALL.set(True)
    try:
        yield docs, visits
    finally:
        search.WORKFLOW_READ_ALL.reset(full)
        search.WORKFLOW_DIRECT_ONLY.reset(token)


@pytest.mark.asyncio
@pytest.mark.parametrize('notices', [True, False])
async def test_direct_read_uses_only_live_list_and_body(site, notices):
    docs, visits = site
    for i in (123, 345):
        docs[INDEX] = index(i)
        url = HOST + f'/info/1056/{i}.htm'
        docs[url] = detail()
        rows = await search.search_official('local', QUESTION, notices_only=notices)
        assert [(r['url'], r['retrieval_method']) for r in rows] == [(url, 'official_reader')]
        assert TEXT in rows[0]['read_text'] and visits[-2:] == [INDEX, url]


@pytest.mark.asyncio
@pytest.mark.parametrize('code', ['MODEL_INSUFFICIENT_BALANCE', 'MODEL_QUOTA_OR_AUTH', 'MODEL_NOT_CONFIGURED'])
async def test_stop_paid_discovery_on_provider_failure(site, monkeypatch, code):
    docs, visits = site
    calls = []

    async def failed(*args):
        calls.append(code)
        raise WebError(code)

    monkeypatch.setattr(search.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(search.NativeWeb, 'search', failed)
    search.WORKFLOW_DIRECT_ONLY.set(False)
    rows = await search.search_official('isolated', QUESTION)
    assert len(rows) == 1 and len(visits) == 2 and calls == [code]


@pytest.mark.asyncio
@pytest.mark.parametrize('bad', [
    detail(body='请完成安全验证' + TEXT), detail(body=''), b'redirect',
    detail(title=TITLE.replace('2027', '2026')), detail(title='浙江大学能源学院2027年接收推荐免试研究生报名通知'),
    detail(title=TITLE.replace('能源学院', '材料学院')), detail(title=TITLE + '名单'),
    detail(body='考生编号：1234567890' + TEXT),
])
async def test_never_fabricate_evidence_when_body_is_unusable(site, bad):
    docs, visits = site
    docs[HOST+'/info/1056/123.htm'] = bad
    with pytest.raises(WebError) as failed:
        await search.search_official('local', QUESTION)
    assert failed.value.code == 'WEB_UNAVAILABLE' and len(visits) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['valid', 'wrong_column', 'cross_site', 'hidden', 'ambiguous', 'incorrect_intake'])
async def test_specific_intake_can_reach_one_verified_archive_page(site, case):
    docs, visits = site
    archive = INDEX[:-4] + '/17.htm'
    detail_url = HOST + '/info/1056/209.htm'
    target = {'wrong_column': HOST + '/xwzx/awards/17.htm',
              'cross_site': 'https://other.xmu.edu.cn/xwzx/tzgg/17.htm'}.get(case, archive)
    extra = '<li><a href="tzgg/2.htm">下页</a></li>' if case == 'ambiguous' else ''
    visibility = ' hidden' if case == 'hidden' else ''
    docs[INDEX] = html('通知公告-厦门大学能源学院',
                       f'<a href="/info/1056/123.htm">2026-07-09{TITLE}</a>'
                       f'<span{visibility}><a href="{target}">2</a></span>{extra}')
    title = TITLE.replace('2027', '2026')
    docs[archive] = html('通知公告-厦门大学能源学院',
                         f'<a href="{detail_url}">2025-07-09{title}</a><li><a href="16.htm">下页</a></li>')
    docs[detail_url] = detail(title=title if case != 'incorrect_intake' else TITLE)
    if case == 'valid':
        items = await search.search_official('local', QUESTION.replace('2027', '2026'))
        assert [item['url'] for item in items] == [detail_url]
    else:
        with pytest.raises(WebError):
            await search.search_official('local', QUESTION.replace('2027', '2026'))
    assert visits == ([INDEX, archive, detail_url] if case in ('valid', 'incorrect_intake') else [INDEX])


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['valid', 'hidden', 'duplicate', 'mismatch', 'unavailable',
                                  'wrong_department', 'student', 'invalid_pdf', 'redirect', 'wrong_pdf', 'not_pdf'])
async def test_read_only_matching_single_inline_plan(site, monkeypatch, case):
    docs, visits = site
    title = '厦门大学能源学院2027年博士研究生第一批招生计划（增量计划）'
    shown = title.replace('能源学院', '数学学院') if case == 'wrong_department' else title
    url = HOST + '/info/1056/888.htm'
    path = '/virtual_attach_file.vsb?file=fixture' + ('' if case == 'not_pdf' else '&e=.pdf')
    script = f"<script>showVsbpdfIframe('{path}',700,900)</script>"
    listed = '数据校验失败' if case == 'mismatch' else title
    docs[INDEX] = html('通知公告-厦门大学能源学院', f'<a href="{url}">{title}</a>')
    visible = ' hidden' if case == 'hidden' else ''
    banner = '<p>请先登录</p>' if case == 'unavailable' else ''
    docs[url] = html(shown + '-厦门大学能源学院',
                     f'{banner}<h3>{listed}</h3><article><p{visible}>{script * (2 if case=="duplicate" else 1)}</p></article>')
    old_read, old_fetch = direct.direct_read, direct.download

    def fetch(target, domains, **opts):
        if target != HOST + path:
            return old_fetch(target, domains, **opts)
        visits.append(target)
        if case == 'redirect':
            opts['check_redirect'](HOST + '/other.pdf')
        return target, 'application/pdf', b'<html>' if case == 'invalid_pdf' else b'%PDF-1.7\n%%EOF'

    def read(target, domains, **opts):
        if target != HOST + path:
            return old_read(target, domains, **opts)
        body = (title.replace('2027', '2026') if case == 'wrong_pdf' else title)
        body += '\n学位类型 招生专业 学习方式 招生计划 备注\n学术学位 先进能源 全日制 3 普通计划\n' + TEXT * 2
        if case == 'student':
            body += '\n考生编号：123456789'
        return dict(url=target, title='招生计划', text=body, text_truncated=False)

    monkeypatch.setattr(direct, 'direct_read', read)
    monkeypatch.setattr(direct, 'download', fetch)
    q = '厦门大学能源学院最近有哪些研究生招生通知？'
    if case == 'valid':
        items = await search.search_official('local', q)
        assert [item['url'] for item in items] == [url]
        assert '先进能源 全日制 3' in items[0]['read_text'] and path not in str(items)
    else:
        with pytest.raises(WebError):
            await search.search_official('local', q)
    assert visits[:2] == [INDEX, url]
    assert visits[2:] == ([] if case in ('hidden', 'duplicate', 'mismatch', 'unavailable', 'wrong_department', 'not_pdf')
                          else [HOST + path])


@pytest.mark.asyncio
async def test_reject_sibling_hosts_menus_candidates_and_hidden_links(site):
    docs, visits = site
    docs[INDEX] = html('招生信息-厦门大学能源学院', f'''
      <a href="https://other.xmu.edu.cn/info/1056/100.htm">{TITLE}</a>
      <a href="/index/ggtz.htm">{TITLE}</a>
      <a href="/info/1056/333.htm">{TITLE}复试名单</a>
      <div hidden><a href="/info/1056/444.htm">{TITLE}</a></div>
      <a href="/info/1056/555.htm">{TITLE.replace("2027", "2025")}</a>''')
    with pytest.raises(WebError):
        await search.search_official('local', QUESTION)
    assert visits == [INDEX]


@pytest.mark.asyncio
async def test_recommendation_listing_keeps_section_and_avoids_duplicate_requests(site):
    docs, visits = site
    key = '中南大学', '材料科学与工程学院'
    main, extra = direct._ADMISSIONS[key], direct._ADMISSIONS_EXTRA[key]
    title = ''.join(key) + '2027年接收推荐免试研究生报名通知'
    url = 'https://mse.csu.edu.cn/info/1057/123.htm'
    docs[main] = docs[extra] = html('通知公告', f'<a href="{url}">{title}</a>')
    docs[url] = html(title + '-中南大学材料科学与工程学院', f'<article>{TEXT}</article>')
    pages, unit = await direct.directory_pages(
        *key, '推免报名', {'2027'}, False, '', asyncio.get_running_loop().time() + 7)
    assert unit == key[1] and len(pages) == 1
    assert pages[0]['verified_section'] == extra and pages[0]['url'] == url
    assert sorted(visits) == sorted([main, extra, url])
    visits.clear()
    docs[extra] = b'redirect'
    pages, _ = await direct.directory_pages(
        *key, '推免报名', {'2027'}, False, '', asyncio.get_running_loop().time() + 7)
    assert len(pages) == 1 and pages[0]['verified_section'] == main
    assert sorted(visits) == sorted([main, extra, url])
    visits.clear()
    pages, _ = await direct.directory_pages(
        *key, '考试大纲', {'2027'}, False, '', asyncio.get_running_loop().time() + 7)
    assert pages == [] and visits == [main]


@pytest.mark.asyncio
async def test_faculty_roster_requires_live_alias_and_exact_unit(site):
    docs, visits = site
    intro = direct._INTROS['浙江大学', '化工学院']
    directory = direct._PROJECTS['浙江大学']
    docs[intro] = html('学院概况', '<article>浙江大学化学工程与生物工程学院（简称“化工学院”）的前身是化学工程系。现设有化学工程研究所、聚合物研究所，学校下属的学院提供招生培养工作。</article>')
    docs[directory] = html('项目导师', '以下为卓越培养项目导师名录与研究方向，请在目录中选择。<a href="/fresh/project/page.psp">高端化学品项目</a>')
    url = 'https://pi.zju.edu.cn/fresh/project/page.psp'
    docs[url] = html('2027级浙江大学培养项目校内导师及信息一览表', '''
      <table><tr><th>校内导师</th><th>所属学院</th><th>研究方向</th></tr>
      <tr><td>测试甲</td><td>化学工程与生物工程学院</td><td>机器学习催化剂筛选</td></tr>
      <tr><td>测试乙</td><td>化学学院</td><td>机器学习材料</td></tr></table>''')
    rows = await search.search_official('local', '浙江大学 化工学院 导师推荐')
    assert visits == [intro, directory, url]
    assert len(rows) == 1 and '测试甲' in rows[0]['read_text'] and '测试乙' not in rows[0]['read_text']
    docs[intro] = html('学院概况', '<article>浙江大学其他学院介绍。</article>')
    with pytest.raises(WebError):
        await search.search_official('local', '浙江大学 化工学院 导师推荐')
    assert visits[3:] == [intro]


@pytest.mark.asyncio
async def test_direct_context_does_not_leak_to_another_task(site, monkeypatch):
    calls = []

    async def paid_stub(_web, q):
        calls.append(q)
        return []

    monkeypatch.setattr(search.NativeWeb, 'search', paid_stub)
    monkeypatch.setattr(search.NativeSettings, 'from_env', lambda: None)

    async def run(direct_only):
        search.WORKFLOW_DIRECT_ONLY.set(direct_only)
        await asyncio.sleep(0)
        return await search.search_official('fixture', QUESTION)

    public, normal = await asyncio.gather(run(True), run(False))
    assert len(public) == 1 and normal == [] and calls == [QUESTION]


@pytest.mark.asyncio
async def test_specialized_reader_keeps_historical_label(site, monkeypatch):
    title = '复旦大学管理学院2025年推免生招生预选拔工作通知'
    article = {'url': 'https://www.fdsm.fudan.edu.cn/upec/2024/09/post.htm',
               'title': title, 'text': title + '\n' + TEXT, 'site_name': '复旦大学管理学院'}
    monkeypatch.setattr(admission_preselection, 'preselection', lambda *args: (article, '2025', True, ''))
    rows = await search.search_official('local', '复旦大学管理学院推免预审报名和面试通知')
    assert len(rows) == 1 and rows[0]['title'].endswith('（历史通知）')


@pytest.mark.asyncio
async def test_live_name_only_directory_does_not_trust_a_different_profile(site):
    docs, visits = site
    directory = search.FACULTY_DIRECTORIES['厦门大学', '能源学院'][0]
    docs[directory] = html('教师队伍-厦门大学能源学院', TEXT + '<a href="/info/500/234.htm">样例甲</a>')
    profile = HOST + '/info/500/234.htm'
    bio = '厦门大学能源学院教授，研究方向为机器学习与能源材料。' * 5
    docs[profile] = detail('样例甲', bio)
    rows = await search.search_official('local', '厦门大学 能源学院 机器学习导师推荐')
    assert [r['url'] for r in rows] == [profile]
    docs[profile] = detail('样例乙', bio)
    with pytest.raises(WebError):
        await search.search_official('local', '厦门大学 能源学院 机器学习导师推荐')
    assert visits == [directory, profile, directory, profile]


@pytest.mark.asyncio
async def test_bound_detail_requests_and_skip_expired_budget(site):
    docs, visits = site
    docs[INDEX] = html('通知公告', ''.join(
        f'<a href="/info/444/{i}.htm">{TITLE}</a>' for i in range(10)))
    for i in range(10):
        docs[HOST + f'/info/444/{i}.htm'] = detail(body='')
    with pytest.raises(WebError):
        await search.search_official('local', QUESTION)
    assert len(visits) == 4
    assert await direct.directory_pages('厦门大学', '能源学院', QUESTION, set(), False, '', 0) == ([], '能源学院')
    assert len(visits) == 4


@pytest.mark.asyncio
async def test_live_ranking_reads_current_profile_and_never_invents_a_member(site, monkeypatch):
    docs, visits = site
    directory = search.FACULTY_DIRECTORIES['厦门大学', '能源学院'][0]
    roster = [(HOST + f'/info/500/{n}.htm', name) for n, name in enumerate(['样例甲', '样例乙', '样例丙', '样例丁'])]
    docs[directory] = html('教师队伍-厦门大学能源学院', TEXT + ''.join(
        f'<a href="{url}">{name}</a>' for url, name in roster))
    for url, name in roster:
        docs[url] = detail(name, '研发方向为' + ('深度学习' if name == '样例丁' else '光化学') + '与新型能源材料计算。' + TEXT)

    async def rank(school, department, direction, candidates, deadline):
        assert direction == 'AI4S' and list(candidates) == [url for url, _ in roster]
        return dict(reversed(list(candidates.items())))
    monkeypatch.setattr(direct, 'rank_team_members', rank)
    result = await search.search_official('local', '厦门大学能源学院 AI4S 相关导师')
    assert [r['url'] for r in result] == [roster[-1][0]]
    assert len(visits) == 4 and roster[0][0] not in visits
    docs[roster[-1][0]] = detail('样例甲', '研发方向为深度学习。' + TEXT)
    with pytest.raises(WebError):
        await search.search_official('local', '厦门大学能源学院 AI4S 相关导师')


@pytest.mark.asyncio
async def test_named_teacher_outside_directory_is_not_replaced_by_another(site):
    docs, visits = site
    directory = search.FACULTY_DIRECTORIES['厦门大学', '能源学院'][0]
    docs[directory] = html('教师队伍-厦门大学能源学院', TEXT + '<a href="/info/500/234.htm">样例甲</a>')
    docs[HOST + '/info/500/234.htm'] = detail('样例甲', '研究方向为机器学习。' + TEXT)
    with pytest.raises(WebError):
        await search.search_official('local', '厦门大学 能源学院 样例乙老师的研究方向是什么？')
    assert visits == [directory]


def test_subject_topic_does_not_match_english_words():
    directory = search.FACULTY_DIRECTORIES['厦门大学', '能源学院'][0]
    assert search.faculty_topic_paths(directory, ['AI for Science'])
    assert not search.faculty_topic_paths(directory, ['training', 'email', 'retail'])
    assert not search.direction_matches('training', 'AI')
    assert not search.direction_matches('深度学习', 'AI + 电化学')


def test_verification_interstitial_is_not_a_readable_article():
    assert direct.is_unavailable_page('统一门户', '请验证以继续访问\n' + TEXT)
    assert not direct.is_unavailable_page('推免报名通知', '请完成学籍验证后提交材料。' + TEXT)


@pytest.mark.asyncio
@pytest.mark.parametrize('marker', ['已作废', '（征求意见稿）', '（退役大学生专项）', '（已撤回）'])
async def test_general_question_excludes_draft_or_specific_track_even_with_abbreviated_listing(site, marker):
    docs, visits = site
    docs[HOST + '/info/1056/123.htm'] = detail(TITLE + marker)
    with pytest.raises(WebError):
        await search.search_official('local', QUESTION + '普通推免报名')
    assert len(visits) == 2


def test_special_track_requires_matching_intent():
    assert not direct.inactive_or_unrelated_notice('推免退役大学生专项报名', '退役大学生专项报名条件')
    assert direct.inactive_or_unrelated_notice('退役大学生士兵专项报名', '少数民族骨干计划条件')
    assert direct.inactive_or_unrelated_notice('少数民族高层次骨干计划报名', '退役大学生专项怎么报名')
    assert direct.inactive_or_unrelated_notice('退役大学生士兵专项报名', '非专项推免怎么报名')
    assert not direct.inactive_or_unrelated_notice('少数民族高层次骨干计划报名', '少骨报名时间')
