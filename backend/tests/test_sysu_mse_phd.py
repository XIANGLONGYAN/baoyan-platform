"""Check unambiguous SYSU intake and literal registration details on simulated public pages."""
import pytest

from baoyan.modules.information_search import official, official_direct
from baoyan.modules.information_search.admission_segments import admission_segments
from baoyan.modules.information_search.workflow_runtime import Workflow
from test_workflow_source_recovery import provider_error, request


ISSUER = '中山大学材料科学与工程学院'
OTHER = '中山大学材料学院'
QUESTION = ISSUER + '博士研究生招生简章'
TITLE = ISSUER + '2027年博士研究生招生简章'
HOST = 'https://mse.sysu.edu.cn'
INDEX = HOST + '/recruit/graduate'
FEE = '（报名考试费一经缴纳，概不退还，直博生和硕博连读生无须缴交）'
BODY = f"""一、招生对象
报名前按规定提交申请材料。
二、报考流程
（一）网上报名和缴费
符合申请条件的申请人请于2026年11月5日09:00至12月1日24:00登录“示例大学博士网上报名系统”，提交报名信息，缴纳报名考试费{FEE}。
（二）提交申请材料
网上报名成功后，须在报名系统上提交电子版申请材料，并于12月5日16点前提交纸质版材料至：学校研究生办公室
1. 报考登记表。
2．打印《研究计划》.
3. 申请人的申请材料真实性承诺书。

（三）逾期未提交材料视为放弃申请。
三、综合考核
面试须出示以下材料。
1. 面试申请表。"""


def markup(title, text):
    return f'<title>{title}</title><main>{text}</main>'.encode()


async def lookup(monkeypatch, tmp_path, question=QUESTION, heading=TITLE, body_title=TITLE, alternate=False):
    entries = [heading, TITLE.replace(ISSUER, OTHER), TITLE.replace('博士', '硕士'),
               ISSUER + '关于延长2026年春季公开招考博士研究生报名时间的通知', TITLE.replace('2027', '2026')]
    if alternate:
        entries.append(ISSUER + '2027年博士研究生招生实施办法')
        entries.append('材料科学与工程学院2026年“申请-考核”制招收博士研究生调剂公告')
    pages = {INDEX: markup('研究生招生 | ' + ISSUER, ''.join(
        f'<a href="/article/{i}">2026-11-05{title}</a>' for i, title in enumerate(entries, 110)))}
    for i, label in enumerate(entries, 110):
        title = body_title if i == 110 else label
        body = BODY if '2027' in title else BODY.replace('2026年', '2025年')
        html = '<article>' + ''.join(f'<p>{row}</p>' for row in body.splitlines()) + '</article>'
        pages[f'{HOST}/article/{i}'] = markup(title + ' | ' + ISSUER, html)
    visits = []

    def read(url, domains, *, check_redirect, **kw):
        visits.append(url)
        assert domains == ('mse.sysu.edu.cn',) and check_redirect
        return url, 'text/html', pages[url]

    async def runner(*args):
        raise provider_error(402)

    monkeypatch.setattr(official_direct, 'download', read)
    worker = Workflow(tmp_path / 'test.db', None, runner=runner)
    worker.fallback_search = official.search_official_fallback
    return worker, visits, await worker.start('student', request(question))


@pytest.mark.asyncio
async def test_unsubscribed_user_can_read_programme_and_materials(monkeypatch, tmp_path):
    worker, visits, result = await lookup(monkeypatch, tmp_path)
    assert [c.url for c in result.cards] == [HOST + '/article/110']
    summary = result.cards[0].summary
    assert FEE in summary and '12月5日16点前' in summary
    second = await worker.start('student', request('申请材料和报名时间是什么？', result))
    assert [c.url for c in second.cards] == [HOST + '/article/110']
    assert all(x in second.cards[0].summary for x in (FEE, '《研究计划》.', '承诺书。', '12月5日16点前'))
    assert '面试申请表' not in second.cards[0].summary
    assert visits.count(INDEX) == visits.count(HOST + '/article/110') == 2
    assert HOST + '/article/111' not in visits and HOST + '/article/112' not in visits


@pytest.mark.asyncio
@pytest.mark.parametrize('question, heading, body_title', [
    (QUESTION.replace('博士', '2028年博士'), TITLE, TITLE),
    (QUESTION.replace('博士', '2027年博士'), TITLE.replace(ISSUER, OTHER), TITLE),
    (QUESTION.replace('博士', '2027年博士'), TITLE, TITLE.replace(ISSUER, OTHER)),
    (QUESTION.replace('博士', '2027年博士'), TITLE, TITLE.replace('2027', '2026')),
    (QUESTION.replace('博士', '2027年博士'), TITLE, TITLE.replace('博士', '硕士')),
])
async def test_different_programmes_do_not_fill_a_missing_brochure(monkeypatch, tmp_path, question, heading, body_title):
    _, visits, result = await lookup(monkeypatch, tmp_path, question, heading, body_title)
    assert not result.cards and visits[0] == INDEX
    assert HOST + '/article/111' not in visits and HOST + '/article/112' not in visits


@pytest.mark.parametrize('before, after', [
    ('16点', '26点'), ('12月5日16点', '12月1日16点'),
    ('》.', '》，'), ('3. 申请人', '8. 申请人'),
    ('考试费一经', '考试费另行说明一经'),
])
def test_invalid_application_details_fail_closed(before, after):
    assert not admission_segments(TITLE, BODY.replace(before, after), '申请材料和报名时间是什么？', QUESTION)


@pytest.mark.asyncio
async def test_explicit_prior_year_remains_available(monkeypatch, tmp_path):
    _, visits, result = await lookup(monkeypatch, tmp_path, QUESTION.replace('博士', '2026年博士'))
    assert HOST + '/article/110' not in visits
    assert HOST + '/article/114' in [c.url for c in result.cards]
    assert all('2026年' in c.title and ISSUER in c.title for c in result.cards)


@pytest.mark.asyncio
async def test_same_intake_alternative_precedes_stale_pages(monkeypatch, tmp_path):
    _, visits, _ = await lookup(monkeypatch, tmp_path, alternate=True)
    assert visits == [INDEX, HOST + '/article/110', HOST + '/article/115']
    _, visits, _ = await lookup(monkeypatch, tmp_path, body_title='页面维护中', alternate=True)
    assert visits[:3] == [INDEX, HOST + '/article/110', HOST + '/article/115']
