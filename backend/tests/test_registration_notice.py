"""The registration period comes from the cited university notice, never from a paperwork deadline."""
from uuid import uuid4

import httpx2
import pytest

from baoyan.modules.information_search import official_direct as direct, registration_notice as notice
from baoyan.modules.information_search.official_passages import displayable_excerpt, literal_summary
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow

TITLE = '南京大学2027年报考博士研究生（普通招考类）网上报名须知'
UNIT = '南京大学化学学院2027年博士研究生招生实施细则'
ASK = '报名截止什么时候？'
PROMPT = '南京大学化学学院2027年博士研究生报名要求'
REF = '普通招考类网上报名具体安排详见 “南京大学研究生招生\n网”后续公布的《南京大学 2027 年报考博士研究生（普通招考\n类）网上报名须知》 。'
DATES = '2. 时间：网上报名时间为 2026 年 11 月 20 日至 2026 年 12\n月 21 日，截止时间为 2026 年 12 月 21 日（星期一）17:00。'
ARTICLE = 'https://yzb.nju.edu.cn/ab/cd/c47865a13579/page.htm'
ROOT = notice._COLUMN
PATH = '/_upload/article/files/aa/bb/demo.pdf'
FOOTER = '<div id="footer"><div><p class="copyright"><span>Copyright © 2025 All rights reserved. 南京大学研究生招生网版权所有</span></p></div></div>'
LIST = (f'<title>博士最新通知</title><body><ul class="news_list"><li class="news clearfix">'
        f'<span class="news_title"><a href="{ARTICLE}">{TITLE}</a></span></li></ul>{FOOTER}</body>')
HTML = (f'<title>{TITLE}</title><body><div class="article"><h1>{TITLE}</h1><div class="read">'
        f'<div class="wp_articlecontent"><p><span class="wp_pdf_player" pdfsrc="{PATH}"></span></p>'
        f'<a href="/doc/template.doc">推荐信模板</a></div></div></div>{FOOTER}</body>')
BODY = ('第 1 页 共 2 页\n' + TITLE + '\n一、准备材料\n' + '按要求提供各项证明材料，核实学历和相关报名信息。\n' * 5
        + '二、报名\n' + DATES + '\n重新提交后历史报名信息将自动作废。')
SOURCE = dict(platform='official', url='https://chem.nju.edu.cn/ab/cd/c27024a13579/page.htm',
              retrieval_method='official_reader', read_status='readable', title=UNIT,
              read_text='在读博士报名前应在另行规定的5月6日前提交证明。\n二、报名安排\n（一）网上报名\n' + REF)


def install(monkeypatch, *, root=LIST, html=HTML, body=BODY, replacement=None):
    calls = []

    def page(url):
        calls.append(url)
        if url == ROOT:
            return dict(url=ROOT, title='博士最新通知', _discovery={'kind': 'section'}), root.encode()
        assert url == ARTICLE
        return dict(url=ARTICLE, title=TITLE, text=TITLE + '\n[PDF附件](' + PATH + ')',
                    _discovery={'publication_text': '2026-11-18'}), html.encode()

    def pdf(record, name, target):
        assert target == 'https://yzb.nju.edu.cn' + PATH and record['url'] == ARTICLE and name == TITLE
        calls.append('PDF')
        if replacement:
            raise replacement
        return dict(record, text=TITLE + '\n' + body)

    monkeypatch.setattr(direct, '_html', page)
    monkeypatch.setattr(direct, '_rules_pdf', pdf)
    return calls


@pytest.mark.parametrize('change', [
    dict(platform='wechat'), dict(read_status='excerpt_only'), dict(text_truncated=True),
    dict(retrieval_method='official_index'), dict(url='https://other.nju.edu.cn/ab.htm'),
    dict(title=UNIT.replace('化学', '材料')), dict(title=UNIT.replace('2027', '2028')),
    dict(read_text=REF + REF), dict(read_text='请查看学校后续公告。'),
])
def test_cross_issuer_route_requires_a_unique_exact_referral(change):
    assert notice.referral(dict(SOURCE, **change), '南京大学', '化学学院', ASK, PROMPT) is None


@pytest.mark.parametrize('query', [PROMPT + '专项', PROMPT + '申请材料寄送', PROMPT + '直博', PROMPT + '2028'])
def test_no_cross_track_registration(query):
    assert notice.referral(SOURCE, '南京大学', '化学学院', ASK, query) is None


@pytest.mark.asyncio
@pytest.mark.parametrize('time_range', ['', '2027年', '2027年博士招生'])
async def test_browser_fallback_matches_intake_not_calendar_year(monkeypatch, tmp_path, time_range):
    from test_search_workflow import Fixture, setup, body

    calls = install(monkeypatch)
    fixture = Fixture()
    fixture.bodies = 0
    _, _, runtime = setup(tmp_path, fixture)
    queries = []

    async def search(owner, query, *, original_query):
        queries.append(query)
        return [dict(SOURCE, title=title, url=f'https://chem.nju.edu.cn/{i}.htm')
                for i, title in enumerate(['2027年接收推荐免试研究生实施细则', '2026年博士复试通知', UNIT])]

    async def model(stage, payload, *args):
        result = await fixture.model(stage, payload, *args)
        if stage == 'interpret':
            fields = dict(school='南京大学', department='化学学院', stage='博士招生',
                          content='2027年博士招生报名截止时间', platforms=['official'])
            if time_range:
                fields['time_range'] = time_range
            result['scope_patch'] = {'goals.g1.' + k: dict(value=v, status='explicit', source='turn:'+payload['turn_id'])
                                     for k, v in fields.items()}
            if time_range == '2027年博士招生':
                result.update(action='ask_user', questions=[dict(field='goals.g1.department', question='请确认学院'),
                                                           dict(field='goals.g1.content', question='要了解什么内容？')])
        return result

    runtime.runner = model
    runtime.fallback_search = search
    req = TurnRequest(**body(question='南京大学化学学院2027年博士招生，什么时候截止报名？'))
    answer = await runtime.start('alice', req)
    assert len(queries) == 1 and '2027' in queries[0]
    assert calls == [ROOT, ARTICLE, 'PDF']
    assert [c.url for c in answer.cards] == [ARTICLE]
    assert answer.cards[0].summary == DATES
    assert answer.answer_blocks[0].citations[0].url == ARTICLE


def test_explicit_publication_time_and_other_intake_remain_restricted():
    goal = dict(time_range=dict(value='2027年', status='explicit'), content=dict(value='2027年博士招生', status='explicit'))
    assert notice.assessment_scope(goal, '只看2027年发布的公告', SOURCE) is goal
    assert notice.assessment_scope(goal, ASK, dict(SOURCE, title=UNIT.replace('2027', '2026'))) is goal


@pytest.mark.parametrize('question', ['博士招生，什么时候截止报名？', '2027年博士招生，报名和邮寄截止时间？',
                                      '2027年专项博士招生，什么时候截止报名？', '2028年博士招生，什么时候截止报名？'])
def test_ambiguous_or_different_deadline_keeps_confirmation(question):
    goal = dict(content=dict(value='2027年博士招生报名截止时间', status='explicit'))
    assert not notice.explicit_deadline(goal, '某大学材料学院' + question)


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['ordinary', 'other_year', 'special', 'mismatch', 'timeout', 'originals_only'])
async def test_discovered_department_pdf_with_wrapped_heading(monkeypatch, case):
    calls = install(monkeypatch, replacement=TimeoutError() if case == 'timeout' else None)
    title = '南京大学化学学院 2027 年博士研究生'
    body = title + '\n“申请-考核制”招生选拔实施细则\n' + REF
    doc = dict(SOURCE, title=title, body=body, url='https://chem.nju.edu.cn/rules.pdf')
    if case == 'mismatch':
        doc['body'] = body.replace('化学学院', '材料学院')
    goal = {k: dict(value=v, status='explicit') for k, v in [
        ('school', '南京大学'), ('department', '化学学院'), ('stage', '专项博士' if case == 'special' else '博士'),
        ('time_range', '2028' if case == 'other_year' else '2027')]}
    question = '南京大学化学学院2027年博士招生，什么时候截止报名？'
    if case == 'originals_only':
        question = '只看学院原文的' + question
    result = await notice.related_notice([doc], goal, question)
    if case == 'ordinary':
        assert result['url'] == ARTICLE and result['excerpt'] == DATES
    else:
        assert result is None
    assert calls == ([ROOT, ARTICLE, 'PDF'] if case in ('ordinary', 'timeout') else [])
    assert '寄送期限' in notice.date_instructions('纸质的什么时候寄？')
    assert not notice.date_instructions('还需要推荐信吗？')


@pytest.mark.parametrize('include', ['含 12 月 30 日', '含当日', '含当天', '不含当日'])
def test_mailing_date_preserved_only_when_explicit_and_missing(include):
    from baoyan.modules.information_search.workflow_models import Composition
    from baoyan.modules.information_search.workflow_runtime import paragraphs

    part = f'请通过 EMS 于12月30日前（{include}，\n以寄出邮局邮戳为准）寄出。'
    doc = dict(doc_id='d1', goal_id='g1', paragraphs=paragraphs(part))
    exact = notice.literal_assessment(doc, part)
    short = Composition(answer_blocks=[dict(goal_id='g1', text='请于12月30日前寄出。',
                                             citations=[dict(doc_id='d1', evidence_id='r1')])])
    ask = '纸质的什么时候寄？'
    assert '含当日' in notice.date_instructions(ask)
    assert notice.preserve_deadline('还需要推荐信吗？', exact, short) is short
    checked = notice.preserve_deadline(ask, exact, short)
    if include.startswith('不含'):
        assert checked is short
    else:
        block, = checked.answer_blocks
        assert block.text == part.replace('\n', '')
        assert [(c.doc_id, c.evidence_id) for c in block.citations] == [('d1', 'r1'), ('d1', 'r2')]
        assert notice.preserve_deadline(ask, exact, checked) is checked


def test_pdf_title_and_first_page_are_independently_required():
    assert notice.timing(TITLE, BODY) == DATES
    assert notice.timing(TITLE, TITLE + '\n' + BODY) == DATES
    assert notice.timing(TITLE, TITLE + '\n' + BODY.split('\n', 1)[1]) == DATES
    assert not notice.timing(TITLE, TITLE + '\n' + BODY.replace('第 1 页', '第 2 页'))
    assert not notice.timing(TITLE, TITLE + '\n' + BODY.replace(TITLE, '其他项目'))


def test_department_referral_preserves_split_paragraphs_without_crossing_track():
    from baoyan.modules.information_search.workflow_runtime import paragraphs, validate_assessment

    goal = {k: dict(value=v, status='explicit') for k, v in [
        ('school', '南京大学'), ('department', '化学学院'), ('content', '2027年博士招生报名时间')]}
    goal['goal_id'] = 'g1'
    department = dict(SOURCE, body=SOURCE['read_text'], doc_id='d1', goal_id='g1')
    campus = dict(department, doc_id='d2', title=TITLE, url=ARTICLE, body=BODY, paragraphs=paragraphs(BODY))
    extra = dict(department, doc_id='d3', title='2027年博士研究生联培专项招生')
    documents = [department, extra, campus]
    doc, part = notice.verified_passage(documents, goal, ASK)
    assert doc == campus and part == DATES
    assessment = notice.literal_assessment(doc, part)
    assert validate_assessment(assessment, doc, goal)
    assert '\n'.join(e.quote for e in assessment.evidence) == DATES
    assert not notice.verified_passage([extra, campus], goal, ASK)
    assert not notice.verified_passage([department, extra], goal, ASK)
    assert not notice.verified_passage(documents, dict(goal, stage=dict(value='联培专项', status='explicit')), ASK)
    assert not notice.literal_assessment(dict(doc, paragraphs=doc['paragraphs'][:1]), part)


@pytest.mark.parametrize(('before', 'after'), [
    ('星期一', '星期五'), ('17:00', '27:00'), ('12 月 21', '12 月 32'),
    ('12 月 21', '12 月 22'), ('11 月 20', '12 月 26'), ('网上报名时间为', '另行报名时间为'),
    ('重新提交后', '报名延期。'), ('重新提交后', '此报名通知作废。'), ('2026', '2024'),
])
def test_no_inferred_or_contradictory_deadline(before, after):
    assert not notice.timing(TITLE, BODY.replace(before, after))


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['match', 'hidden_footer', 'second', 'foreign', 'other_column', 'hidden_player',
                                  'mismatch', 'missing_pdf', 'clock', 'different_heading', 'timeout'])
async def test_verified_links_only(monkeypatch, case):
    root, page = LIST, HTML
    if case == 'second':
        root = root + root.replace('13579', '24680').replace(FOOTER, '')
    if case == 'foreign':
        root = root.replace('yzb.nju', 'other.nju')
    if case == 'other_column':
        root = root.replace('c47865', 'c99999')
    if case == 'hidden_player':
        page = page.replace('<span class="wp_pdf_player"', '<span hidden class="wp_pdf_player"')
    if case == 'mismatch':
        page = page.replace('<h1>南京大学', '<h1>其他大学')
    if case == 'hidden_footer':
        root = root.replace('id="footer"', 'id="footer" hidden')
    if case == 'missing_pdf':
        page = page.replace(PATH, '/doc/unknown.pdf')
    body = BODY.replace('星期一', '星期二') if case == 'clock' else BODY
    if case == 'different_heading':
        body = body.replace(TITLE, '其他项目\n' + TITLE)
    calls = install(monkeypatch, root=root, html=page, body=body,
                    replacement=TimeoutError() if case == 'timeout' else None)
    result = await notice.supplement([SOURCE], '南京大学', '化学学院', ASK, PROMPT)
    if case == 'match':
        assert result['url'] == ARTICLE and result['excerpt'] == DATES
        assert calls == [ROOT, ARTICLE, 'PDF']
    else:
        assert not result
        if case in ('second', 'foreign', 'other_column', 'hidden_footer'):
            assert calls == [ROOT]
        elif case in ('missing_pdf', 'hidden_player', 'mismatch'):
            assert calls == [ROOT, ARTICLE]


@pytest.mark.asyncio
@pytest.mark.parametrize('fails', [False, True])
async def test_failure_does_not_pass_off_a_personal_document_as_the_application_period(monkeypatch, tmp_path, fails):
    sdk = pytest.importorskip('openai')
    calls = install(monkeypatch, replacement=OSError('not online') if fails else None)

    async def runner(*args):
        response = httpx2.Response(402, request=httpx2.Request('POST', 'https://example.invalid'))
        raise sdk.APIStatusError('unavailable', response=response, body={})

    async def read(owner, query, *, original_query):
        return [SOURCE]

    runtime = Workflow(tmp_path / 'temporary.db', None, runner=runner)
    runtime.fallback_search = read
    task = uuid4()
    first = await runtime.start('one', TurnRequest(task_id=task, turn_id=uuid4(), expected_scope_version=0,
                                                  question=PROMPT))
    assert not calls and [c.url for c in first.cards] == [SOURCE['url']]
    result = await runtime.start('one', TurnRequest(task_id=task, turn_id=uuid4(), expected_scope_version=first.scope_version,
                                                   question=ASK))
    assert len(result.cards) == 1
    assert result.cards[0].url == (SOURCE['url'] if fails else ARTICLE)
    assert result.cards[0].summary == (REF if fails else DATES)
    assert '5月6日' not in result.cards[0].summary
    assert calls == [ROOT, ARTICLE, 'PDF']


def test_general_and_separate_dates_stay_together():
    time = ('一、网上报名时间\n除另有规定以外，报名时间为2026年11月24日10:00至2026年12月5日17:00。\n'
            '分校报名时间为2026年12月5日10:00至2026年12月15日17:00。')
    pointer = '请阅读招生院系要求，确认申请材料清单和提交方式。'
    source = dict(title='示例大学2027年博士研究生招生网上报名须知', read_text=time + '\n二、其他事项\n' + pointer)
    assert literal_summary(source, ASK, source['title'], '', displayable_excerpt) == time
    assert literal_summary(source, '申请材料有哪些？', source['title'], time, displayable_excerpt) == pointer


def test_all_degree_routes_in_one_complete_section():
    time = ('（一）报名时间\n1.直接攻博：按学校规定登录报名系统（网址：https://yz.chsi.com.cn/tm）报名。\n'
            '2.硕博连读：申请人应在规定的春季时段提交报名申请。\n3.普通招考：\n'
            '（1）2026年10月12日8:00-2026年11月10日17:00，第一批报名。\n（2）2027年4月，第二批报名。')
    source = dict(title='示例大学2027年博士生招生简章',
                  read_text='四、报名和材料递交\n' + time + '\n（二）材料递交清单\n五、审核\n')
    outcome = literal_summary(source, '什么时候报名？', source['title'], '', displayable_excerpt)
    assert all(term in outcome for term in ['直接攻博', '硕博连读', '第一批', '第二批']) and 'http' not in outcome
    assert all(part in time for part in outcome.split('\n…\n'))
    for modified in [('第一批', '原定计划变更为第一批'), ('11月10日', '10月11日'), ('（2）', '（3）')]:
        other = dict(source, read_text=source['read_text'].replace(*modified))
        assert literal_summary(other, '什么时候报名？', source['title'], '第一批', displayable_excerpt) == ''
