"""When a follow-up planner returns malformed JSON, retain a bounded public scope."""
import asyncio
from copy import deepcopy
from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi import HTTPException
from baoyan.modules.information_search import workflow_runtime as rt, workflow_fallback as fb
from baoyan.modules.information_search.api import SearchResponse


def setting(value):
    return {'value':value, 'status':'explicit'}


def sample():
    goal = dict(goal_id='g1', school=setting('示例大学'), department=setting('信息学院'),
                stage=setting('推免'), time_range=setting('近两年'),
                content=setting(['考核方式', '推免复试', 'PRIVATE_CONTENT']),
                platforms=setting(list(rt.PUBLIC)))
    turn = dict(raw_question='示例大学信息学院推免复试流程 PRIVATE_INITIAL',
                scope=dict(goals=[deepcopy(goal)]), documents=[], queries=[])
    return goal, [turn]


@pytest.mark.parametrize('case', ['no_history', 'different_school', 'disabled', 'more_sources', 'year',
                                   'stage', 'postcode', 'name', 'extra_field', 'scope', 'old_goal', 'private_school'])
def test_failed_plan_does_not_guess_or_expand_scope(case):
    goal, history = sample()
    question = '英语考核有哪些形式？'
    if case == 'no_history': history = []
    if case == 'different_school': goal['school'] = setting('其他大学')
    if case == 'disabled': goal['platforms']['status'] = 'skipped'
    if case == 'more_sources': history[0]['scope']['goals'][0]['platforms'] = setting(['official'])
    if case == 'year': goal['time_range'] = setting('今年')
    if case == 'stage': question = '统考英语考核呢'
    if case == 'postcode': question = '英语 https://example.edu.cn/a'
    if case == 'name': question = '某教授怎么样？'
    if case == 'extra_field': goal['focus'] = setting('新条件')
    if case == 'scope': question = '只看官网英语考核'
    if case == 'old_goal': history[0]['scope']['goals'].append(deepcopy(goal))
    if case == 'private_school': history[0]['raw_question'] = '我想问推免英语考核'
    assert not rt.confirmed_interview_followup(question, goal, history)


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['malformed', 'narrower', 'healthy', 'rejected_boundary', 'timeout'])
async def test_followup_retry_keeps_public_terms_only_on_all_adapters(tmp_path, monkeypatch, case):
    goal, history = sample()
    if case == 'narrower':
        goal['platforms'] = setting(['official','zhihu'])
    scope = {'goals':[goal]}
    seen = {}
    request = rt.TurnRequest(task_id=uuid4(), turn_id=uuid4(), expected_scope_version=1,
                             question='英语考核和科研项目追问各有哪些形式？ PRIVATE_FOLLOWUP 联系方式 13800000000 student@example.org')
    async def model(stage, payload, *args):
        assert stage == 'queries'
        if case == 'timeout':
            raise TimeoutError
        if case == 'rejected_boundary':
            return dict(queries=[dict(goal_id='g2', platform='official', query='test')])
        if case == 'healthy':
            return dict(queries=[dict(goal_id='g1', platform=p, query='healthy') for p in rt.PUBLIC])
        return {'queries':None}
    async def retrieve(payload, owner, **options):
        assert owner == 'current-user'
        seen[payload.sources[0]] = payload.query
        return SearchResponse(blocks=[])
    async def social(runtime, row, owner, goal_id, question, data):
        seen['xiaohongshu'] = question
        rt.workflow_diandian.record_report(data, goal_id, question, dict(status='unavailable'))
    async def lookup(owner, query, *, original_query):
        seen['raw' if original_query else 'refined'] = query
        return []
    monkeypatch.setattr(rt.workflow_diandian, 'collect', social)
    data = dict(xhs_search_mode='diandian', scope=scope, diandian_query_variants={'g1':['PRIVATE_CANDIDATE']},
                steering_context=dict(original_question='PRIVATE_ORIGINAL', recent_supplements=['PRIVATE_STEERING']))
    runtime = rt.Workflow(tmp_path / 'test.sqlite', retrieve, runner=model)
    runtime.store = SimpleNamespace(completed=lambda *_:history, recent=lambda *_:[],
                                    initial_question=lambda *_:history[0]['raw_question'],
                                    turn=lambda *_:dict(claim='claim',state='searching'))
    runtime.fallback_search = lookup
    row = dict(task=str(request.task_id),id=str(request.turn_id),claim='claim')
    budget = rt.model.Budget()
    pending = {}
    args = ('current-user', row, request, scope, data, budget, lambda *_:None, pending)
    if case in ('timeout', 'rejected_boundary'):
        with pytest.raises(HTTPException):
            await runtime._search(*args)
        assert not seen
        return
    await runtime._search(*args)
    await asyncio.gather(*pending.values())
    if case == 'healthy':
        assert not data.get('recovered_interview_query') and seen['official'] == 'healthy'
        return
    assert set(seen) == set(goal['platforms']['value'])
    assert budget.calls == 2 and budget.retries == 1
    assert all('英语' in x and '科研项目' in x and '示例大学' in x and '近两年' in x for x in seen.values())
    await fb.supplement(runtime, 'current-user', row, request, scope, data, lambda *_:None)
    assert {'raw','refined'} <= set(seen)
    assert all('PRIVATE_' not in x and '13800000000' not in x and 'student@example.org' not in x for x in seen.values())
