"""Re-check a displayed lecturer, never replace that lecturer with another."""
from copy import deepcopy
from hashlib import sha256
import json
from types import SimpleNamespace
from uuid import uuid4

import pytest
from baoyan.modules.information_search import workflow_runtime as rt
from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
from baoyan.modules.information_search.topic import identity
from test_search_workflow import Fixture


def value(text):
    return dict(status='explicit', value=text)


def sample():
    goal = dict(goal_id='g1', school=value('示例大学'), department=value('化学学院'),
                content=value('筛选电化学催化方向导师'), platforms=value(['official']))
    scope = {'goals': [goal]}
    title, body = '李甲乙课题组 - 示例大学个人主页', '李甲乙 博士\n单位\n化学学院\n研究方向：有机合成。'
    url = 'https://profiles.example.edu.cn/123'
    gid = 'd'+sha256(('g1'+str(identity('official', url))).encode()).hexdigest()[:20]
    doc = dict(goal_id='g1', platform='official', doc_id=gid, url=url, title=title,
               publisher='', body=body, paragraphs=rt.paragraphs(body), text_truncated=False)
    history = dict(scope=deepcopy(scope), documents=[doc], cards=[dict(doc_id=gid)],
                   raw_question='示例大学化学学院有哪些老师？')
    req = rt.TurnRequest(task_id=uuid4(), turn_id=uuid4(), displayed_turn_id=uuid4(),
                         expected_scope_version=1, displayed_doc_ids=[gid],
                         question='只查官网，其中哪些老师还做电化学催化？请给出原文。')
    return scope, history, req


async def replay(folder, scope, previous, req, case):
    fixture = Fixture()
    first = previous['documents'][0]
    calls = []
    async def run(stage, payload, *args):
        assert stage not in ('interpret', 'queries')
        result = await fixture.model(stage, payload, *args)
        if stage == 'assess':
            for item, doc in zip(result['items'], payload['documents_with_paragraph_ids']):
                if (case != 'old_match' and not any('电化学催化' in p['text'] for p in doc['paragraphs'])):
                    item.update(decision='discard', contributions=[], evidence=[])
                else:
                    text = doc['paragraphs'][-1]
                    item['evidence'][0].update(paragraph_id=text['paragraph_id'], quote=text['text'])
                    item['contributions'][0]['text'] = text['text']
        return result
    async def execute(payload, owner, **kwargs):
        assert owner == 'alice' and payload.sources == ['official']
        calls.append(payload.query)
        if case == 'timeout':
            raise TimeoutError
        text = first['body'] + '\n研究方向：电化学催化。'
        url = first['url'] if case in ('same_url', 'unchanged') else first['url'] + '-new'
        title = first['title']
        if case == 'other_teacher':
            title = '张甲乙教授 | 示例大学'
            text = '张甲乙 教授\n' + text
        if case == 'other_school':
            url = 'https://example2.edu.cn/staff'
        if case == 'other_department':
            text = text.replace('化学学院','生物学院')
        if case == 'related_profile':
            text = first['body'] + '\n相关教师：张甲乙教授，研究电化学催化。'
        if case == 'title_only':
            title += ' 电化学催化'
            text = first['body']
        if case == 'unchanged':
            text = first['body']
        source = Source(platform='official', title=title, url=url, read_status='readable', read_text=text)
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[source], points=[], blocked_sources=[])])
    runtime = rt.Workflow(folder/'offline.sqlite', execute, runner=run)
    def turn(owner, task, turn_id):
        assert owner == 'alice' and str(task) == str(req.task_id) and str(turn_id) == str(req.displayed_turn_id)
        return dict(state='completed', data=json.dumps(previous, ensure_ascii=False))
    runtime.store = SimpleNamespace(recent=lambda *_:[], completed=lambda *_:[previous], turn=turn)
    data = dict(scope=scope, xhs_search_mode='diandian')
    row = dict(id=str(req.turn_id), task=str(req.task_id))
    await runtime._search('alice', row, req, scope, data, rt.model.Budget(), lambda *_:None, {})
    return data, calls


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['match', 'same_url', 'other_teacher', 'other_school', 'other_department',
                                  'title_only', 'related_profile', 'unchanged', 'timeout', 'no_identity', 'old_match',
                                  'offline', 'no_web', 'different_topic', 'invalid_snapshot'])
async def test_recheck_only_displayed_teacher_in_same_department(tmp_path, case):
    scope, previous, request = sample()
    if case == 'no_identity':
        previous['documents'][0]['title'] = '导师名录'
    elif case == 'no_web':
        request.question = '别再联网，其中哪些老师还做电化学催化？'
    elif case == 'offline':
        request.question = '只根据上轮原文，其中哪些老师还做电化学催化？'
    elif case == 'different_topic':
        request.question = '其中哪些老师还做另一个方向？'
    elif case == 'invalid_snapshot':
        request.displayed_doc_ids = ['forged']
        with pytest.raises(rt.HTTPException) as error:
            await replay(tmp_path, scope, previous, request, case)
        assert error.value.status_code == 422
        return
    data, calls = await replay(tmp_path, scope, previous, request, case)
    assert data['displayed_people_only']
    if case in ('old_match', 'no_identity', 'offline', 'no_web', 'different_topic'):
        assert not calls and data['platform_status'] == {'official': 'reused'}
        assert bool(data['cards']) == (case == 'old_match')
    else:
        assert calls == ['示例大学 化学学院 李甲乙 电化学催化 研究方向']
        assert data['platform_status'] == {'official': 'unavailable' if case == 'timeout' else 'completed'}
        assert bool(data['cards']) == (case in ('match', 'same_url'))
        if case == 'same_url':
            assert len(data['documents']) == 1 and '电化学催化' in data['documents'][0]['body']


def test_lookup_has_a_small_batch_limit_and_respects_exclusions():
    from baoyan.modules.information_search.workflow_displayed import bounded_queries

    scope, previous, request = sample()
    goal = scope['goals'][0]
    source = previous['documents'][0]
    docs = [dict(source, title=source['title'].replace('李甲乙', name),
                 body=source['body'].replace('李甲乙', name))
            for name in ('张甲乙', '李乙丙', '林丙丁', '赵丁甲')]
    assert len(bounded_queries(request.question, goal, docs[:3])) == 3
    assert not bounded_queries(request.question, goal, docs)
    goal['exclusions'] = value('不要检索其他主页')
    assert not bounded_queries(request.question, goal, docs[:1])
