"""Public campus admissions notices must keep the programme, office and degree together."""
import asyncio
import json
from uuid import uuid4

import httpx2
import pytest

from baoyan.modules.information_search import official, official_direct as direct
from baoyan.modules.information_search.admission_documents import safe_publication_text
from baoyan.modules.information_search.campus_admissions import brochure_section, campus_matches
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow

ROOT = 'https://zs.xmu.edu.cn/'
MASTERS = ROOT + 'sss.htm'
DOCTORS = ROOT + 'bss.htm'
SECTION = ROOT + 'sss/zsjz.htm'
DOC = ROOT + 'info/1200/4567.htm'
CHARTER = '厦门大学2027年硕士研究生招生章程'
QUESTION = '厦门大学招生网2027年硕士研究生招生简章'
SPECIAL = '厦门大学2027年“少数民族高层次骨干人才计划”博士研究生招生报考须知'
CENTRE = '厦门大学报考点2027年全国硕士研究生招生考试网上报名公告'
GENERIC = '厦门大学2027年博士研究生招生考试网上报名公告'
CONTENT = ('<p>我校面向社会招收攻读硕士学位的研究生，具体招生安排按照专业目录公布。</p>'
           '<p>一、报考条件</p><p>1.申请人须取得规定的学历，提交相应学位证明。</p>'
           '<p>2.申请人应符合拟报专业的具体要求，通过资格审核。</p><p>二、报名</p>'
           '<p>报名时间为2026年10月5日9:00至10月25日17:00。</p>')


def detail(title, *, footer='厦门大学招生网', content=CONTENT):
    return (f'<title>{title}-{footer}</title><body><div class="chapter"><form>'
            f'<div class="chapter-title">{title}</div>'
            '<div class="chapter-info">发布时间：2026年10月1日 点击量：'
            '<script>_showDynClicks("wbnews", 123, 4567)</script></div>'
            f'<div class="content">{content}</div></form></div></body>')


def listing(*labels):
    return '<title>招生公告-厦门大学招生网</title><body>' + ''.join(
        f'<p><a href="{url}">{label}</a></p>' for url, label in labels
    ) + '</body>'


def local(monkeypatch, pages):
    calls = []

    def fetch(url, domains, **kwargs):
        assert domains == ('zs.xmu.edu.cn',)
        calls.append(url)
        return url, 'text/html', pages[url].encode()

    def no_model(*args):
        pytest.fail('No model calls on the direct route')

    monkeypatch.setattr(direct, 'download', fetch)
    monkeypatch.setattr(official.NativeSettings, 'from_env', no_model)
    return calls


@pytest.mark.parametrize(('label', 'question', 'expect'), [
    (CHARTER, QUESTION, True),
    (GENERIC, QUESTION, False),
    (CENTRE, QUESTION, False),
    (CENTRE, '厦门大学招生网2027硕士研究生报考点报名公告', True),
    (CENTRE, '厦门大学招生网2027硕士研究生报名时间', False),
    (CENTRE + '残疾考生合理便利通知', '厦门大学招生网硕士研究生报考点', False),
    (SPECIAL, '厦门大学招生网2027年博士研究生招生报考须知', False),
    (SPECIAL, '厦门大学招生网2027少骨博士报考须知', True),
    (GENERIC, '厦门大学招生网2027少数民族骨干计划博士报考须知', False),
    ('博士后招收公告', '博士研究生招生公告', False),
    ('关于硕博连读博士研究生的招生通知', '博士研究生招生通知', False),
    ('复旦大学博士生招生报名预通知', '复旦大学研究生院博士报名', False),
    ('复旦大学推免生报名通知', '复旦大学研究生院报名公告', False),
    ('复旦大学推免生报名通知', '复旦大学研究生院推荐免试报名', True),
    ('厦门大学2027年硕士研究生招生章程（草案）', QUESTION, False),
])
def test_scope(label, question, expect):
    assert campus_matches(label, question) is expect


def test_no_guessed_urls_or_offices():
    assert brochure_section(MASTERS, [], QUESTION) is None
    assert brochure_section(MASTERS, [(SECTION, '招生简章', None), (DOC, '招生简章', None)], QUESTION) is None
    assert brochure_section(DOCTORS, [(SECTION, '招生简章', None)], QUESTION) is None
    assert official.query_scope('厦门大学2027年硕士研究生招生简章')[:2] == ('厦门大学', '招生网')
    assert official.query_scope('厦门大学能源学院2027年硕士研究生招生简章')[:2] == ('厦门大学', '能源学院')
    assert not official.query_scope('厦门大学材料方向硕士研究生招生简章')[1]
    assert not official.query_scope('厦门大学全校导师')[1]
    assert not official.query_scope('复旦大学博士生招生简章', explicit=True)[1]


@pytest.mark.asyncio
@pytest.mark.parametrize('mismatch', ['', 'degree', 'year'])
async def test_empty_index_still_reads_scoped_campus_brochure(monkeypatch, mismatch):
    title = {'degree': CHARTER.replace('硕士', '博士'), 'year': CHARTER.replace('2027', '2026')}.get(mismatch, CHARTER)
    calls = local(monkeypatch, {MASTERS: listing((ROOT + 'info/1200/1111.htm', CENTRE), (SECTION, '招生简章')),
                                SECTION: listing((DOC, CHARTER)), DOC: detail(title)})

    class Empty:
        async def search(self, *args, **kwargs):
            return []

    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: None)
    monkeypatch.setattr(official, 'NativeWeb', lambda *args, **kwargs: Empty())
    token = official.WORKFLOW_READ_ALL.set(True)
    try:
        rows = await official.search_official('one', '厦门大学 2027年硕士研究生招生简章')
    finally:
        official.WORKFLOW_READ_ALL.reset(token)
    assert calls == [MASTERS, SECTION, DOC]
    assert [r['url'] for r in rows] == ([] if mismatch else [DOC])


@pytest.mark.asyncio
@pytest.mark.parametrize('mismatch', ['', 'office', 'degree', 'year', 'special', 'moved', 'hidden'])
async def test_brochure_requires_verified_live_link_and_matching_detail(monkeypatch, mismatch):
    title = {'degree': CHARTER.replace('硕士', '博士'), 'year': CHARTER.replace('2027', '2026'),
             'special': CHARTER+'（少数民族骨干计划）'}.get(mismatch, CHARTER)
    pages = {
        MASTERS: listing((ROOT + 'info/1200/1111.htm', CENTRE),
                         (SECTION if mismatch != 'moved' else ROOT + 'test/zsjz.htm', '招生简章')),
        SECTION: listing((DOC, CHARTER)),
        DOC: detail(title, footer='外校招生网' if mismatch == 'office' else '厦门大学招生网'),
    }
    if mismatch == 'hidden':
        pages[MASTERS] = pages[MASTERS].replace('<p>', '<p hidden>')
    calls = local(monkeypatch, pages)
    rows, unit = await direct.directory_pages('厦门大学', '招生网', QUESTION, {'2027'}, False, '',
                                              asyncio.get_running_loop().time() + 4)
    assert calls == ([MASTERS] if mismatch in ('moved', 'hidden') else [MASTERS, SECTION, DOC])
    assert unit == '招生网'
    assert [page['url'] for page in rows] == ([] if mismatch else [DOC])
    if rows:
        assert rows[0]['verified_section'] == SECTION


@pytest.mark.asyncio
async def test_specific_program_and_followup_never_take_dates_from_general_notices(monkeypatch, tmp_path):
    sdk = pytest.importorskip('openai')

    async def blocked(*args, **kwargs):
        response = httpx2.Response(402, request=httpx2.Request('POST', 'https://service.invalid'))
        raise sdk.APIStatusError('quota', response=response, body={})

    pages = {DOCTORS: listing((ROOT + 'info/1200/9123.htm', GENERIC), (DOC, SPECIAL)),
             DOC: detail(SPECIAL, content=CONTENT.replace('硕士', '博士'))}
    calls = local(monkeypatch, pages)
    runtime = Workflow(tmp_path / 'test.db', None, runner=blocked)
    runtime.fallback_search = official.search_official_fallback
    session = uuid4()

    async def ask(question, version):
        return await runtime.start('test', TurnRequest(task_id=session, turn_id=uuid4(),
                                   expected_scope_version=version, question=question))

    first = await ask('厦门大学招生网2027年少数民族高层次骨干人才计划博士研究生招生报考须知', 0)
    assert [card.url for card in first.cards] == [DOC]
    follow = await ask('报名时间是什么时候？', first.scope_version)
    assert [card.url for card in follow.cards] == [DOC]
    assert '10月25日' in follow.cards[0].summary
    assert calls == [DOCTORS, DOC] * 2


@pytest.mark.parametrize('defect', ['', 'hidden', 'outside', 'contact', 'absent', 'duplicate', 'cross_host'])
def test_office_must_be_a_unique_visible_imprint(defect):
    page = dict(url='https://gsao.fudan.edu.cn/aa/bb/c12a13/page.htm', title='复旦大学2027年博士研究生招生网上报名须知',
                _discovery={'publication_text': '2026-11-27', 'identity_text': '复旦大学研究生院'})
    if defect == 'cross_host':
        page['url'] = 'https://other.fudan.edu.cn/aa/bb/c12a13/page.htm'
    content = 'Copyright©2026复旦大学研究生院版权所有' if defect != 'absent' else '复旦大学研究生院'
    mark = f'<span class="copyright">{content}</span>' * (2 if defect == 'duplicate' else 1)
    if defect == 'contact':
        mark = '<span class="copyright">招生咨询</span>' + mark
    if defect == 'hidden':
        mark = '<div aria-hidden="true">' + mark + '</div>'
    if defect != 'outside':
        mark = '<footer><div>' + mark + '</div></footer>'
    raw = f'<body>{mark}</body>'.encode()
    key = '复旦大学', '研究生院'
    proof = direct._campus_imprint(page, raw, *key, direct._ADMISSIONS[key])
    assert bool(proof) == (defect in ('', 'contact'))


def test_group_instruction_is_not_a_student_record_but_cannot_hide_a_roster():
    group = '硕博连读考生：参照学院通知，于规定时间完成报名。'
    assert safe_publication_text(group)
    assert not safe_publication_text(group + '考生：赵甲，专业为化工。')
    assert not safe_publication_text(group + '考生编号：1234567')


def test_followup_keeps_publisher_and_prefers_charter_only_for_same_generic_degree():
    from baoyan.modules.information_search.workflow_source_recovery import _admission_followup

    outcome = _admission_followup('复旦大学2027年博士研究生招生网上报名须知', '报名截止什么时候？')
    assert official.query_scope(outcome)[:2] == ('复旦大学', '研究生院')
    initial = '厦门大学招生网2027年硕士研究生网上报名公告'
    assert _admission_followup(initial, '报名时间？') == '厦门大学 招生网 2027年硕士研究生招生章程 报名时间？'
    assert '章程' not in _admission_followup(initial.replace('硕士', '少数民族骨干计划硕士'), '什么时候报名？')
    assert '章程' not in _admission_followup(initial, '报名材料有哪些？')
    assert '章程' not in _admission_followup(initial, '提交材料截止时间？')
    assert '章程' not in _admission_followup(initial.replace('硕士', '博士'), '什么时候报名？')


def test_dated_charter_overview_keeps_both_registration_periods_in_the_correct_intake():
    from baoyan.modules.information_search.admission_segments import charter_registration

    answer = ('报名时间为2026年10月19日至10月28日（预报名时间为2026年10月1日至10月9日，'
              '相关工作安排由各省级教育招生考试机构确定并公布），每日8:00—20:00。')
    text = ('四、报名\n（一）报名\n1.考生应在规定时间登录“中国研究生招生信息网”'
            '（网址：https://yz.chsi.com.cn）参加报名，' + answer + '\n五、考试和录取\n')
    for follow in ('报名截止什么时候？', '什么时候报名？', '报名的时间是什么时候？'):
        assert charter_registration(CHARTER, text, follow, QUESTION) == answer
    for old, new in [('2026', '2027'), ('8:00', '23:00'), ('10月9日', '10月26日'), ('20:00', '28:00'),
                     ('五、考试', '报名延期。\n五、考试'), ('chsi', 'invalid'), ('10月1日', '10月32日')]:
        assert not charter_registration(CHARTER, text.replace(old, new), '报名时间', QUESTION)
    assert not charter_registration(CHARTER, text, '报名时间', QUESTION+'少数民族专项')


@pytest.mark.asyncio
async def test_date_followup_suppresses_undated_enrolment_quota(tmp_path):
    sdk = pytest.importorskip('openai')

    async def blocked(*args, **kwargs):
        response = httpx2.Response(402, request=httpx2.Request('POST', 'https://service.invalid'))
        raise sdk.APIStatusError('quota', response=response, body={})

    async def originals(owner, query, *, original_query):
        base = dict(platform='official', read_status='readable', retrieval_method='official_reader')
        return [
            dict(base, url='https://energy.xmu.edu.cn/info/1000/8.htm', title='厦门大学能源学院2027年博士研究生招生计划',
                 read_text='博士生招生计划于9月2日更新，各专业名额以官网为准。'),
            dict(base, url='https://energy.xmu.edu.cn/info/1000/9.htm', title='厦门大学能源学院2027年推免研究生报名通知',
                 read_text='网上报名时间为9月1日至9月10日，申请人须于规定时间内完成报名。'),
        ]

    runtime = Workflow(tmp_path / 'test.db', None, runner=blocked)
    runtime.fallback_search = originals
    task = uuid4()
    first = await runtime.start('me', TurnRequest(task_id=task, turn_id=uuid4(), expected_scope_version=0,
                                                 question='厦门大学能源学院2027年研究生招生最新通知'))
    assert len(first.cards) == 2
    next_turn = await runtime.start('me', TurnRequest(task_id=task, turn_id=uuid4(), expected_scope_version=first.scope_version,
                                                     question='什么时候报名？'))
    assert len(next_turn.cards) == 1
    assert '9月10日' in next_turn.cards[0].summary
    saved = json.loads(runtime.store.turn('me', task, next_turn.turn_id)['data'])
    assert saved['displayed_doc_ids'] == [next_turn.cards[0].doc_id]
    assert [doc['doc_id'] for doc in saved['documents']] == saved['displayed_doc_ids']
