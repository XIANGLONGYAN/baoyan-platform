"""Stay on the named person and fill missing teachers without reopening the whole list."""
from types import SimpleNamespace
import json

import pytest

from baoyan.modules.information_search import workflow_runtime as rt
from baoyan.modules.information_search.api import SearchResponse, Source, SearchBlock
from baoyan.modules.information_search.workflow_fallback import named_mentor, supplement
from test_search_workflow import Fixture
from test_workflow_displayed import sample


def profile_pair():
    scope, prior, req = sample()
    first = prior['documents'][0]
    body = '赵乙丙 博士\n单位\n化学学院\n研究方向：电化学催化。\n相关教师：李甲乙。'
    second = dict(first, doc_id='old-second', body=body, paragraphs=rt.paragraphs(body),
                  title='赵乙丙-示例大学个人主页', url='https://profiles.example.edu.cn/456')
    prior['documents'].append(second)
    prior['cards'].append({'doc_id': second['doc_id']})
    req.displayed_doc_ids.append(second['doc_id'])
    return scope, prior, req


async def simulate(folder, scope, previous, req, *, require_topic=False, timeout=False):
    fixture = Fixture()
    fixture.cache_sufficient = True
    calls = []

    async def run(stage, payload, *args):
        result = await fixture.model(stage, payload, *args)
        if stage == 'assess' and require_topic:
            for item, doc in zip(result['items'], payload['documents_with_paragraph_ids']):
                if not any('电化学催化' in p['text'] for p in doc['paragraphs']):
                    item.update(decision='discard', contributions=[], evidence=[], satisfies_goal=False)
        return result

    async def execute(payload, owner, **kwargs):
        calls.append(payload.query)
        if timeout:
            raise TimeoutError
        first = previous['documents'][0]
        source = Source(platform='official', url=first['url'], title=first['title'], read_status='readable',
                        read_text=first['body'] + '\n方向：电化学催化。')
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source], blocked_sources=[], points=[])])

    runtime = rt.Workflow(folder/'offline.sqlite', execute, runner=run)
    runtime.store = SimpleNamespace(recent=lambda *_:[], completed=lambda *_:[previous],
        turn=lambda *_:dict(state='completed', data=json.dumps(previous, ensure_ascii=False)),
        initial_question=lambda *_:previous['raw_question'])
    data = dict(scope=scope, xhs_search_mode='diandian', selected_platforms=['official'])
    row = dict(id=str(req.turn_id), task=str(req.task_id))
    await runtime._search('alice', row, req, scope, data, rt.model.Budget(), lambda *_:None, {})
    return data, calls, runtime


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['李甲乙呢？', '李甲乙老师有没有做电化学催化？', '只看李甲乙老师',
                                     '只查官网，李甲乙老师也做这个吗？', '李甲乙老师怎么样？'])
async def test_only_named_teacher_reaches_assessor_and_fallback(tmp_path, question):
    scope, prior, request = profile_pair()
    request.question = question
    data, calls, runtime = await simulate(tmp_path, scope, prior, request)
    assert not calls
    assert [doc['title'] for doc in data['documents']] == [prior['documents'][0]['title']]
    async def fallback(owner, query, original_query):
        calls.append(query)
        return []
    runtime.fallback_search = fallback
    data.update(answer_blocks=[], cards=[])
    await supplement(runtime, 'alice', {'task': 'task'}, request, scope, data, lambda _:None)
    assert len(calls) == 2 and all('李甲乙' in q for q in calls)


@pytest.mark.asyncio
async def test_filter_rechecks_only_the_unresolved_teacher_in_a_partially_satisfied_list(tmp_path):
    scope, prior, request = profile_pair()
    data, calls, _ = await simulate(tmp_path, scope, prior, request, require_topic=True)
    assert calls == ['示例大学 化学学院 李甲乙 电化学催化 研究方向']
    assert {doc['title'] for doc in data['cards']} == {doc['title'] for doc in prior['documents']}


@pytest.mark.parametrize('question', ['只看这位老师', '有其他老师做这个吗？', '哪些老师有没有机会？',
                                     '请对比李甲乙和赵乙丙老师', '这两位老师做什么？'])
def test_no_single_target_for_generic_or_comparison_request(question):
    assert not named_mentor({}, question)



@pytest.mark.asyncio
async def test_existing_match_survives_one_profile_timeout(tmp_path):
    scope, prior, request = profile_pair()
    data, calls, _ = await simulate(tmp_path, scope, prior, request, require_topic=True, timeout=True)
    assert len(calls) == 1 and '李甲乙' in calls[0]
    assert data['platform_status'] == {'official': 'partial'}
    assert [card['title'] for card in data['cards']] == [prior['documents'][1]['title']]


@pytest.mark.parametrize('case', ['changed_school', 'not_shown', 'invalid', 'another', 'exclude', 'both', 'index'])
def test_bare_name_requires_unambiguous_visible_profile_in_current_scope(case):
    from baoyan.modules.information_search.workflow_displayed import mentioned_profile

    scope, prior, request = profile_pair()
    goal = scope['goals'][0]
    question = '李甲乙呢？'
    shown = set(request.displayed_doc_ids)
    if case == 'changed_school':
        goal['school']['value'] = '第二大学'
    elif case == 'not_shown':
        shown.remove(request.displayed_doc_ids[0])
    elif case == 'invalid':
        shown.add('invalid')
    elif case == 'another':
        question = '李甲乙和孙甲乙老师各有哪些方向？'
    elif case == 'exclude':
        question = '除李甲乙外，谁还做电化学催化？'
    elif case == 'both':
        question = '李甲乙和赵乙丙呢？'
    elif case == 'index':
        prior['documents'][0]['retrieval_method'] = 'official_index'
    assert not mentioned_profile(question, goal, prior, shown)


def test_refined_followup_uses_only_requested_items_from_multi_focus():
    from baoyan.modules.information_search.workflow_fallback import _web_queries

    scope, prior, _ = profile_pair()
    goal = scope['goals'][0]
    goal['direction'] = dict(status='explicit', value='人工智能辅助催化')
    goal['focus'] = dict(status='explicit', value=['人工智能辅助催化', '电化学催化', '光催化'])
    queries = _web_queries(goal, '李甲乙老师有没有做电化学催化？', prior['raw_question'], person='李甲乙')
    assert all('李甲乙' in q and '电化学催化' in q and '光催化' not in q for q in queries)
    goal['focus']['status'] = 'skipped'
    first, _ = _web_queries(goal, '光催化呢？', prior['raw_question'])
    assert '光催化' not in first
