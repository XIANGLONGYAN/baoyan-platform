from types import SimpleNamespace
from uuid import uuid4

import pytest

from baoyan.modules.information_search import school_interview, workflow_fallback
from baoyan.modules.information_search.workflow_model import Budget
from baoyan.modules.information_search.workflow_models import TurnRequest
from baoyan.modules.information_search.workflow_runtime import Workflow
from baoyan.web_sources import WebError

QUESTION = '北京邮电大学计算机学院近两年推免面试会考什么？'
TITLE = '北京邮电大学2027年接收优秀应届本科毕业生免试攻读研究生工作办法'
URL = 'https://zsc.bupt.edu.cn/info/1016/example.htm'
QUOTE = '主要考核文献检索和方法设计。'
BODY = '（二）面试考核\n2.面试考核内容\n（1）思想品德\n（2）专业面试\n' + QUOTE


def scope(**changes):
    fields = dict(school='北京邮电大学', department='计算机学院', stage='保研/推免',
                  content='近两年推免面试会考什么（面试内容与形式）', direction='推免面试考核内容')
    fields.update(changes)
    return {'goals': [dict(goal_id='g1', **{k: dict(value=v, status='explicit') for k, v in fields.items()})]}


@pytest.mark.parametrize('suffix', ['只看学院', '仅限院级', '不要校级通知', '含统考', '对比2027年', '公示名单'])
def test_scut_respects_scope(suffix):
    question = '华南理工大学材料学院2026年推免复试安排'
    assert not school_interview._scut_intake({}, question + suffix, question)


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['valid', 'confirmation', 'other_year', 'other_host', 'truncated', 'wrong_issuer', 'redirect'])
async def test_scut_original_must_match_live_catalog_title_and_issuer(monkeypatch, case):
    from baoyan.modules.information_search import official_direct
    question = '只看官网，华南理工大学材料学院2026年推免复试安排'
    url = 'https://yz.scut.edu.cn/2025/0913/c30111a602399/page.htm'
    title = '关于公布各院（系）2026年研究生招生预推免接收工作复试方案的通知'
    quote = '具体安排见各接收院系2026年研究生招生预推免接收工作复试方案'
    confirmation = ('请各位考生根据院（系）复试安排在华南理工大学接收推荐免试研究生预报名系统'
                    '（[点击](https://yanzhao.scut.edu.cn/MasterTm/Signin.aspx)）查看是否获得复试资格，并及时确认是否参加复试。')
    pages = []

    def links(directory):
        pages.append(directory)
        if len(pages) < 3:
            return [(url, title.replace('2026', '2027'), None)]
        return [(url.replace('yz.', 'other.') if case == 'other_host' else url, title, None)]

    def html(target):
        assert target == url
        issuer = '华南理工大学研究生招生办公室' if case != 'wrong_issuer' else '其他高校'
        body = '复试资格审核。' + quote + '。' + (confirmation if case == 'confirmation' else '') + issuer
        return dict(url=url + 'other' if case == 'redirect' else url, title=title,
                    text=body.replace('2026', '2027') if case == 'other_year' else body,
                    text_truncated=case == 'truncated'), b''

    monkeypatch.setattr(official_direct, '_links', links)
    monkeypatch.setattr(official_direct, '_html', html)
    data = dict(web_fallback_attempts=[], platform_reasons={'official': 'upstream_unavailable'})
    goal = dict(goal_id='g1', school=dict(value='华南理工大学'))
    result = await school_interview.supplement(None, 'alice', goal, question, question, data, Budget(), lambda _: None)
    assert len(pages) == 3
    assert result == (case in ('valid', 'confirmation'))
    if result:
        card, = data['cards']
        assert card['url'] == url and card['summary'] == '校级通知 · ' + quote
        block, = data['answer_blocks']
        assert quote in block['text'] and '材料学院' not in block['text']
        if case == 'confirmation':
            assert '复试时间和考核内容' in block['text'] and '预报名系统' in block['text']
            assert '确认是否参加复试' in block['text'] and '2027' not in block['text']
        else:
            assert '预报名系统' not in block['text']
        assert block['citations'][0]['url'] == url and block['citations'][0]['doc_id'] == card['doc_id']
        assert not data['platform_reasons']
        assert data['platform_status']['official'] == 'partial'
        data['scope'] = dict(goals=[goal])
        did = card['doc_id']
        reused = {}
        assert school_interview.reuse_notice(data, goal, did, reused)
        assert reused['platform_status'] == {'official': 'reused'}
        assert reused['answer_blocks'] == data['answer_blocks']
        assert not school_interview.reuse_notice(data, goal, 'other', {})
        for key, value in [('school', '华东理工大学'), ('department', '化学学院'), ('time_range', '2027年'),
                           ('stage', '统考'), ('exclusions', '排除校级通知')]:
            changed = {**goal, key: dict(value=value, status='explicit')}
            assert not school_interview.reuse_notice(data, changed, did, {})
        for cards in [[card, card], [dict(card, url='https://example.edu.cn/news')],
                      [dict(card, read_text='不同原文')]]:
            assert not school_interview.reuse_notice(dict(data, cards=cards), goal, did, {})
        assert not school_interview.reuse_notice(dict(data, answer_blocks=[]), goal, did, {})
        from baoyan.modules.information_search.workflow_synthesis_sources import facts_for_synthesis
        fact, = facts_for_synthesis(data)
        assert fact['platform'] == 'official' and fact['doc_id'] == did
        assert fact['evidence'] == [dict(evidence_id='school_notice', quote=quote + '。' + confirmation
                                         if case == 'confirmation' else quote)]
        assert fact['contributions'][0]['text'] == block['text']
        social = dict(doc_id='dd123', evidence_id='r1', url='https://www.xiaohongshu.com/explore/example')
        combined = dict(block, text='个人经验与校级通知', citations=[social, *block['citations']])
        mixed = dict(data, pre_diandian_answers=[block], answer_blocks=[combined])
        followup = {}
        assert school_interview.reuse_notice(mixed, goal, did, followup)
        assert followup['answer_blocks'] == [block]
        assert not school_interview.reuse_notice(dict(mixed, answer_blocks=[dict(combined, citations=[social])]), goal, did, {})
        assert not school_interview.reuse_notice(dict(mixed, answer_blocks=[]), goal, did, {})
        assert not school_interview.reuse_notice(dict(mixed, pre_diandian_answers=[combined]), goal, did, {})
    else:
        assert not data.get('cards') and data['platform_reasons']['official'] == 'upstream_unavailable'


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(school_interview, '_years', lambda: {2026, 2027})
    calls = []
    page = dict(platform='official', url=URL, title=TITLE, read_text=BODY, read_status='readable',
                retrieval_method='official_reader')
    runtime = Workflow(tmp_path / 'workflow.sqlite', None)
    request = TurnRequest(question=QUESTION, task_id=uuid4(), turn_id=uuid4(), expected_scope_version=0)
    row, _ = runtime.store.start('alice', request)
    data = dict(selected_platforms=['official'], scope=scope())

    async def search(owner, query, original_query):
        calls.append((owner, query, original_query))
        if 'site:zsc.bupt.edu.cn' in query:
            return [page]
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')

    runtime.fallback_search = search

    async def run(question=QUESTION):
        turn = request.model_copy(update={'question': question})
        assert await workflow_fallback.supplement(runtime, 'alice', row, turn, data['scope'], data, lambda _: None)
        return data

    return run, calls, page, runtime, request, row


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['different_host', 'wrong_year', 'other_school', 'index', 'undergraduate',
                                  'doctorate', 'unread', 'empty', 'contradiction'])
async def test_untrusted_or_mismatched_page_not_even_a_reference(setup, case):
    run, calls, page, *_ = setup
    page.update({
        'different_host': dict(url=URL.replace('zsc.', 'faculty.')),
        'wrong_year': dict(title=TITLE.replace('2027', '2025')),
        'other_school': dict(title=TITLE.replace('北京邮电大学', '示例大学')),
        'index': dict(retrieval_method='official_index'),
        'undergraduate': dict(title='北京邮电大学2027年推荐本科生免试攻读研究生工作办法'),
        'doctorate': dict(title='北京邮电大学2027年博士研究生招生办法'),
        'unread': dict(read_status='excerpt_only'),
        'empty': dict(read_text=''),
        'contradiction': dict(read_text=TITLE.replace('2027', '2025') + '\n' + BODY),
    }[case])
    data = await run()
    assert len(calls) == 3 and not data.get('cards') and not data.get('school_plan_links')


@pytest.mark.asyncio
@pytest.mark.parametrize('question', [QUESTION + '只看学院通知', QUESTION + '有没有考生回忆？',
                                      '有没有考生对英语提问和机试的具体回忆？', '再说说夏令营复试考什么？',
                                      '学院自己的面试内容？', '其他大学复试考什么？', '2025年推免面试考什么？', '统考面试考什么？'])
async def test_limits_do_not_widen_to_university(setup, question):
    run, calls, *_ = setup
    data = await run(question)
    assert len(calls) == 2 and not data.get('cards') and not data.get('school_plan_links')


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['具体面试由各学院安排。', '面试考核内容\n（1）专业面试\n主要考核某学院专项要求。',
                                   '面试考核内容\n三、初审\n（2）专业面试\n' + QUOTE])
async def test_unspecific_policy_stays_a_link(setup, text):
    run, _, page, *_ = setup
    page.update(read_text=text)
    data = await run()
    assert data['school_plan_links'][0]['url'] == URL and not data.get('cards')
    assert not data.get('documents') and not data.get('answer_blocks')


@pytest.mark.asyncio
async def test_school_card_bookmark_explicit_reference_and_new_followup(setup):
    run, calls, _, runtime, request, row = setup
    data = await run()
    card, = data['cards']
    assert calls[-1] == ('alice', '北京邮电大学 招生网 推免 面试 考核 site:zsc.bupt.edu.cn', False)
    assert data['platform_status']['official'] == 'partial'
    assert not data['answer_blocks'] and not data.get('synthesis_materials')
    assert card['publisher'] == '校级要求' and '2027年' in card['summary'] and QUOTE in card['summary']
    assert card['url'] == URL and card['read_text'] == BODY
    runtime.store.write('alice', row['task'], row['id'], row['claim'], 'completed', data)
    runtime.library = SimpleNamespace(capture=lambda owner, snapshot: snapshot)
    snapshot = runtime.save_card('alice', row['task'], row['id'], card['doc_id'])
    assert QUOTE in snapshot.text
    explicit = request.model_copy(update=dict(question='打开第一篇原文', turn_id=uuid4(),
                                            displayed_turn_id=request.turn_id, displayed_doc_ids=[card['doc_id']]))
    replay = {}
    await runtime._search('alice', row, explicit, scope(), replay, Budget(), lambda _: None, {})
    assert replay['cards'] == [card] and not replay['answer_blocks']

    async def no_results(*args):
        return []

    async def never_assess(*args):
        pytest.fail('University reference must not be inherited as department evidence')

    runtime._assess_documents = never_assess
    runtime._plan = no_results
    source = SimpleNamespace(**card, read_status='readable', created_at='')
    runtime.cached_plan = lambda *_: SimpleNamespace(cached=[SimpleNamespace(source=source, user_supplied_text=False)])
    followup = request.model_copy(update=dict(question='有没有考生对英语提问和机试的具体回忆？', turn_id=uuid4()))
    later = {}
    await runtime._search('alice', row, followup, scope(), later, Budget(), lambda _: None, {})
    assert not later.get('answer_blocks') and not later.get('cards') and not later.get('documents')
