"""Natural follow-ups keep the programme, school and visible faculty in a model outage."""
import pytest

from baoyan.modules.information_search import registration_notice
from test_admission_degree_passages import GROUP, RULE
from test_doctoral_postal_list import BODY, MAIL
from test_workflow_source_recovery import ORIGINAL, request, setup


@pytest.mark.asyncio
async def test_deadline_mail_and_reference_are_different_questions(tmp_path, monkeypatch):
    title = '南京大学化学学院2027年学术学位博士研究生招生选拔实施细则'
    letter = '（3）相关领域两名专家的书面推荐信。'
    body = BODY.replace('（3）个人研究计划，不少于800字。', letter)
    body = body.replace('复试时核对', '首页备注作者，复试时核对')
    body = body.replace('报名时间另行通知。', '在读博士报名前须于5月30日前提交离校证明。')
    source = dict(ORIGINAL, title=title, read_text=body, url='https://chem.nju.edu.cn/details.htm')
    calls = []

    async def supplement(sources, school, unit, question, query):
        calls.append((school, unit))
        return dict(ORIGINAL, title='南京大学2027年普通招考报名公告',
                    url='https://yzb.nju.edu.cn/doctoral/notice.htm',
                    read_text='普通招考网上报名时间为11月25日至12月28日，逾期不再受理。')

    monkeypatch.setattr(registration_notice, 'supplement', supplement)
    runtime, _ = setup(tmp_path, rows=[source])
    first = await runtime.start('student', request('南京大学化学学院2027年博士招生，什么时候截止报名？'))
    assert calls == [('南京大学', '化学学院')]
    assert len(first.cards) == 1 and '12月28日' in first.cards[0].summary
    post = await runtime.start('student', request('纸质的什么时候寄？', first))
    assert [card.summary for card in post.cards] == [MAIL]
    letters = await runtime.start('student', request('还需要推荐信吗？', post))
    assert [card.summary for card in letters.cards] == [letter]
    assert len(calls) == 1


@pytest.mark.asyncio
@pytest.mark.parametrize('line', ['在读博士报名前须于5月30日前提交离校证明。', '网上报名后，请将纸质材料于5月30日前寄送至学院。'])
async def test_no_registration_date_does_not_use_a_paper_deadline(tmp_path, monkeypatch, line):
    async def unavailable(*args, **kwargs):
        return None

    monkeypatch.setattr(registration_notice, 'supplement', unavailable)
    source = dict(ORIGINAL, title='南京大学化学学院2027年学术学位博士研究生招生选拔实施细则',
                  read_text=BODY.replace('报名时间另行通知。', line), url='https://chem.nju.edu.cn/details.htm')
    runtime, _ = setup(tmp_path, rows=[source])
    answer = await runtime.start('student', request('南京大学化学学院2027年博士招生，什么时候截止报名？'))
    assert [c.url for c in answer.cards] == [source['url']]
    assert '5月30日' not in answer.cards[0].summary and MAIL not in answer.cards[0].summary
    post = await runtime.start('student', request('纸质的什么时候寄？', answer))
    assert [card.summary for card in post.cards] == [MAIL]


@pytest.mark.asyncio
async def test_eligibility_question_keeps_intake_and_degree(tmp_path):
    title = '厦门大学2027年硕士研究生招生章程'
    source = dict(ORIGINAL, title=title, read_text=RULE, url='https://zs.xmu.edu.cn/info/123/12.htm')
    runtime, _ = setup(tmp_path, rows=[source])
    first = await runtime.start('student', request('厦门大学2027年硕士研究生招生简章'))
    answer = await runtime.start('student', request('需要满足什么条件才能报？', first))
    assert [c.summary for c in answer.cards] == [GROUP]
    for other in ('天津大学需要满足什么条件才能报？', '2028年需要满足什么条件才能报？', '博士生需要满足什么条件才能报？'):
        result = await runtime.start('student', request(other, answer))
        assert not result.cards


@pytest.mark.asyncio
async def test_expand_visible_faculty_does_not_cross_scope(tmp_path):
    rows = [dict(ORIGINAL, title=f'{name} | 中山大学材料学院',
                 url=f'https://materials.sysu.edu.cn/team/{index}.htm',
                 read_text='研究方向\n机器学习、材料模拟和新能源材料的交叉应用。')
            for index, name in enumerate(('甲老师名', '乙老师名'))]
    runtime, _ = setup(tmp_path, rows=rows)
    first = await runtime.start('student', request('中山大学 材料学院AI for Science相关导师推荐'))
    assert len(first.cards) == 2
    detail = request('把每位老师的具体研究方向再展开说说', first)
    detail.displayed_doc_ids = [first.cards[1].doc_id]
    answer = await runtime.start('student', detail)
    assert [c.url for c in answer.cards] == [first.cards[1].url]
    assert '机器学习' in answer.cards[0].summary
