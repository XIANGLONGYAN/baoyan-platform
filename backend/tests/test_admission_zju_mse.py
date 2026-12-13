"""Synthetic CMS listings only. The degree adjustment is not an application checklist."""
import pytest

from baoyan.modules.information_search import admission_zju_mse as mse, official, official_direct
from test_workflow_source_recovery import request, setup

MASTER = 'https://mse.zju.edu.cn/ssszs/listm.htm'
DETAIL = 'https://mse.zju.edu.cn/2028/0801/c125a893/pagem.htm'
PLAN = 'https://mse.zju.edu.cn/2028/0601/c126a479/pagem.htm'
WHO = '浙江大学 材料科学与工程学院 '
TITLE = '材料学院关于2029年外校免试研究生招生的第1号通知'
ADJUSTMENT = '材料学院关于2029年硕士研究生招生学科专业调整的公告'
IMPRINT = '<div id="footer"><p class="copyright"><span>浙江大学材料科学与工程学院</span></p></div>'


def listing(title, url):
    return ('<title>学校栏目</title><body>招生工作、招生简章和各专业招生工作报名通知与考核办法。'
            f'<span class="news_title"><a href="{url}">{title}</a></span></body>')


@pytest.fixture
def pages(monkeypatch):
    html = {
        MASTER: listing(ADJUSTMENT, PLAN),
        PLAN: f'<title>{ADJUSTMENT}</title><body><article><p>我院硕士研究生招生专业从2029年起作统一调整，具体安排以发布的招生简章为准。本次调整涉及材料学科方向，最终安排以学校研究生招生简章及招生专业目录为准。</p>'
              f'<p>材料科学与工程学院</p><p>2028年6月</p></article>{IMPRINT}</body>',
        mse.SECTION: listing(TITLE, DETAIL),
        DETAIL: f'<title>{TITLE}</title><body><article>'
                '<p>材料学院2029年接收外校免试研究生的系统报名时间为八月上旬。</p>'
                '<p>请查阅<a href="https://www.grs.zju.edu.cn/yjszs/2028/08/c127a456/page.htm">'
                '浙江大学关于2029年接收外校推荐免试研究生工作安排的通知</a></p>'
                '<p>二、上传材料</p><p>请按顺序将以下材料合成一个PDF文档上传报名系统：</p>'
                '<p>（1）学校开具的证明；</p><p>（2）个人研究计划。</p>'
                f'<p>三、其他</p><p>直博另行提交推荐信。</p></article>{IMPRINT}</body>',
    }

    def download(url, *args, **kwargs):
        assert url in html
        return url, 'text/html;charset=utf-8', html[url].encode()

    monkeypatch.setattr(official_direct, 'download', download)
    return html


@pytest.mark.asyncio
async def test_only_on_materials_followup(tmp_path, pages):
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    first = await runtime.start('student', request(WHO + '研究生招生通知'))
    assert [c.title for c in first.cards] == [ADJUSTMENT], first.platform_reasons
    again = await runtime.start('student', request('申请材料有哪些？', first))
    card, = again.cards
    assert (card.title, card.url) == (TITLE, DETAIL)
    assert '2029年接收外校免试' in card.summary and '（2）个人研究计划。' in card.summary
    assert '直博' not in card.summary and all(v in card.read_text for v in card.summary.split('\n…\n'))
    assert not again.answer_blocks


@pytest.mark.parametrize('topic', ['统考', '考研', '博士', '硕士', '本校跨院', '本院', '本校', '不看外校', '仅限夏令营'])
def test_external_scope_is_not_implied(topic):
    assert not mse.requested(WHO + topic + '研究生招生申请材料有哪些？')


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['other_year', 'other_school', 'internal', 'incomplete', 'no_notice', 'incorrect_link'])
async def test_unverified_or_inapplicable_call_is_not_a_checklist(pages, case):
    if case == 'other_school':
        pages[DETAIL] = pages[DETAIL].replace('浙江大学材料科学与工程学院', '中南大学材料科学与工程学院')
    if case == 'internal':
        pages[DETAIL] = pages[DETAIL].replace('接收外校', '接收本校')
    if case == 'incomplete':
        pages[DETAIL] = pages[DETAIL].replace('（2）', '（3）')
    if case == 'no_notice':
        pages[mse.SECTION] = listing(ADJUSTMENT, PLAN)
    if case == 'incorrect_link':
        pages[DETAIL] = pages[DETAIL].replace('www.grs.zju.edu.cn', 'www.grs.zju.edu.cn.invalid')
    token = official.WORKFLOW_DIRECT_ONLY.set(True)
    try:
        year = '2028' if case == 'other_year' else '2029'
        rows = await official.search_official('student', WHO + year + '年外校推免申请材料有哪些？')
    except official.WebError as error:
        assert error.code == 'WEB_UNAVAILABLE'
        rows = []
    finally:
        official.WORKFLOW_DIRECT_ONLY.reset(token)
    assert not any(row['url'] == DETAIL for row in rows)


@pytest.mark.asyncio
@pytest.mark.parametrize('unit', ['材料学院', '材料科学与工程学院'])
async def test_external_intake_question_can_precede_checklist(tmp_path, pages, unit):
    runtime, _ = setup(tmp_path)
    runtime.fallback_search = official.search_official_fallback
    first = await runtime.start('student', request('浙江大学' + unit + '2029年外校推免通知'))
    card, = first.cards
    assert card.url == DETAIL and '外校免试' in card.summary
    assert card.summary in card.read_text and '个人研究计划' not in card.summary
    for question in ('需要哪些材料？', '报名什么时候截止？'):
        again = await runtime.start('student', request(question, first))
        card, = again.cards
        assert card.url == DETAIL and '外校免试' in card.summary
        assert ('个人研究计划' in card.summary) == ('材料' in question)
        assert all(part in card.read_text for part in card.summary.split('\n…\n'))
        first = again


@pytest.mark.parametrize('topic', [
    '推免通知', '2029级免试研究生申请通知', '本院推免通知', '2029年推免截止日期',
    '2029年外校推免通知还有报名名额吗？', '外校推免博士申请条件', '外校硕士考研',
    '外校推免综合考核流程', '不要外校推免通知', '2029年外校推免通知 2028年呢',
])
def test_notice_does_not_assume_an_external_applicant_or_other_scope(topic):
    assert not mse.requested(WHO + topic)
