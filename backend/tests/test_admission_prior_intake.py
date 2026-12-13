"""Read only same-unit, explicitly dated historical intake announcements."""
import re

import pytest

from baoyan.modules.information_search import official, official_direct
from baoyan.modules.information_search.workflow_runtime import Workflow
from test_workflow_source_recovery import provider_error, request


SCHOOL = '中南大学'
UNIT = '材料科学与工程学院'
ISSUER = SCHOOL + UNIT
INDEX = official_direct._ADMISSIONS_EXTRA[SCHOOL, UNIT]
ACADEMIC = official_direct._ADMISSIONS[SCHOOL, UNIT]
HOST = 'https://mse.csu.edu.cn'
ARCHIVE = INDEX[:-4] + '/93.htm'
ARTICLE = HOST + '/info/1234/12345.htm'
QUESTION = SCHOOL + '材料学院2026年推免报名通知'
TITLE = ISSUER + '2026年推免研究生考核录取工作通知'
MOBILE = '13' + '0' * 9
TEXT = f'''{TITLE}
二、工作安排
我院2026年推免研究生招生采用线上考核方式。
1.预推免报名截止时间：9月4日中午12:00
报名材料发送至邮箱：[notice@example.invalid](mailto:notice@example.invalid)，未提交视为放弃资格。
2.资格审查：学院将于9月5日完成资格审查。
考生可通过报名网站查询是否取得报名资格。
3.考核时间：具体时间由学院另行通知
三、考核内容
考核内容包括专业能力测试、外语能力测试。
四、其他注意事项
考生未按规定时间参加考核视为自行放弃。
五、咨询方式
甲老师（0000-00000000/{MOBILE}）
乙老师（0000-00000000/{MOBILE}）
材料科学与工程学院
2025年8月29日'''


def markup(title, text):
    return f'<title>{title}</title><main>{text}</main>'.encode()


def listing(title, article, nav):
    steps = (f'<li>2025-08-28<a href="{article}">{title}</a></li>'
             '<li>2025-08-27<a href="/info/1234/999.htm">研究生招生信息说明会</a></li>')
    return markup('通知公告-' + ISSUER, steps + f'<nav class="pb_sys_common">{nav}</nav>')


def workflow(monkeypatch, tmp_path, mode):
    visits = []
    nav = f'<span class="p_no"><a href="{ARCHIVE}">4</a></span>'
    target = ARTICLE
    body = TEXT
    header = TITLE
    previous = f'<a href="{INDEX}">首页</a>'
    if mode == 'other_column':
        target = ARTICLE.replace('1234/', '5555/')
    elif mode == 'outside':
        nav = nav.replace('mse.csu.edu.cn', 'other.edu.cn')
    elif mode == 'hidden':
        nav = nav.replace('<span', '<span hidden')
    elif mode == 'wrong_backlink':
        previous = f'<a href="{ACADEMIC}">首页</a>'
    elif mode == 'changed':
        header = TITLE.replace('2026', '2027')
    elif mode == 'different':
        header = TITLE.replace(UNIT, '计算机学院')
    elif mode == 'private':
        body += '\n姓名：丁某 学号：12345678'
    elif mode == 'unknown_phone':
        body = body.replace('五、咨询方式', '五、其他信息')
    pages = {
        INDEX: listing(TITLE.replace('2026', '2027'), '/info/1234/4444.htm', nav),
        ACADEMIC: markup('招生信息-' + ISSUER, '<p>研究生考试大纲及申请须知。</p>' * 8),
        ARCHIVE: listing(TITLE, target, previous),
        ARTICLE: markup(header + '-' + UNIT + '门户网站',
                        '<article>' + ''.join(f'<p>{s}</p>' for s in body.splitlines()) + '</article>'),
    }

    def download(url, domains, *, check_redirect, **kw):
        assert domains == ('mse.csu.edu.cn',) and check_redirect
        visits.append(url)
        return url, 'text/html', pages[url]

    async def runner(stage, *args):
        raise provider_error()

    monkeypatch.setattr(official_direct, 'download', download)
    worker = Workflow(tmp_path / 'intake.db', None, runner=runner)
    worker.fallback_search = official.search_official_fallback
    return worker, visits


@pytest.mark.asyncio
async def test_prior_intake_reaches_both_turns_without_sharing_contacts(monkeypatch, tmp_path):
    worker, visits = workflow(monkeypatch, tmp_path, 'ok')
    result = await worker.start('student', request(QUESTION))
    assert result.state == 'completed' and '9月4日' in result.cards[0].summary
    followup = await worker.start('student', request('考核流程是什么？', result))
    assert followup.state == 'completed'
    assert all(label in followup.cards[0].summary for label in ('资格审查', '另行通知', '专业能力', '线上考核'))
    for turn in (result, followup):
        assert [card.url for card in turn.cards] == [ARTICLE]
        assert not re.search(f'{MOBILE}|0000-00000000|老师|@|mailto:', turn.model_dump_json())
        assert '未提交视为放弃资格' in turn.cards[0].read_text and '自行放弃' in turn.cards[0].read_text
    assert len(visits) == 8 and visits.count(ARTICLE) == 2


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['other_column', 'outside', 'wrong_backlink', 'hidden', 'changed', 'different',
                                  'private', 'unknown_phone', 'outside_year', 'different_unit'])
async def test_prior_intake_does_not_widen_identity(monkeypatch, tmp_path, mode):
    worker, visits = workflow(monkeypatch, tmp_path, mode)
    question = QUESTION
    if mode == 'outside_year':
        question = QUESTION.replace('2026', '2025')
    if mode == 'different_unit':
        question = QUESTION.replace('材料学院', '新材料学院')
    result = await worker.start('student', request(question))
    assert not result.cards and not result.answer_blocks and MOBILE not in result.model_dump_json()
    if mode not in ('private', 'unknown_phone', 'changed', 'different'):
        assert ARTICLE not in visits
    if mode in ('outside', 'hidden', 'outside_year', 'different_unit'):
        assert ARCHIVE not in visits
