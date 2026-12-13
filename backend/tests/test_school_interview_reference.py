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
