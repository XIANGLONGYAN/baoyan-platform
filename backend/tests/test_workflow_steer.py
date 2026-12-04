import asyncio
import json
from uuid import uuid4
import httpx
import pytest
from fastapi import HTTPException
from baoyan.modules.information_search.workflow_models import TurnRequest, SteerRequest
from test_search_workflow import Fixture, body, setup


@pytest.mark.asyncio
async def test_atomic_steering_during_live_request(tmp_path):
    fixture = Fixture()
    owner, app, runtime = setup(tmp_path, fixture)
    old = body(question='original')
    entered, release = asyncio.Event(), asyncio.Event()
    async def runner(stage, data, choice, schema):
        if stage == 'interpret' and data['question'] == 'original':
            entered.set()
            await release.wait()
        return await fixture.model(stage, data, choice, schema)
    runtime.runner = runner
    base = f"/w/workflow/tasks/{old['task_id']}/turns/"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as c:
        running = asyncio.create_task(c.post('/w/workflow/turns', json=old))
        await asyncio.wait_for(entered.wait(), 3)
        payload = {'turn_id':str(uuid4()), 'question':'more precise', 'model_choice':'deepseek-flash'}
        url = base+old['turn_id']+'/steer'
        owner[0]='other'
        assert (await c.post(url,json=payload)).status_code == 404
        owner[0]='alice'
        assert (await c.post(url,json={**payload,'question':'x'*1001})).status_code == 422
        response = await c.post(url,json=payload)
        assert response.json()['state'] == 'interpreting'
        assert response.json()['turn_id'] == payload['turn_id']
        assert (await c.get(base+payload['turn_id'])).json()['state'] == 'completed'
        assert (await c.post(url,json=payload)).json()['state'] == 'completed'
        assert (await c.post(url,json={**payload,'turn_id':str(uuid4())})).status_code == 409
        assert (await c.post(url,json={**payload,'question':'changed'})).status_code == 409
        release.set()
        assert (await running).json()['state'] == 'cancelled'
        new_context = next(d for stage,d in fixture.calls if stage=='interpret' and d['question']=='more precise')
        assert new_context['steering_context']['original_question']=='original'


def test_successive_steer_cancel_and_scope(tmp_path):
    _,_,r=setup(tmp_path,Fixture())
    source=TurnRequest(**body())
    old,_=r.store.start('alice',source)
    scope={'goals':[{'goal_id':'g1'}]}
    r.store.write('alice',source.task_id,source.turn_id,old['claim'],'planning',{'scope':scope})
    first=SteerRequest(turn_id=uuid4(),question='first')
    mid,_=r.store.steer('alice',source.task_id,source.turn_id,first)
    second=SteerRequest(turn_id=uuid4(),question='second')
    row,_=r.store.steer('alice',source.task_id,first.turn_id,second)
    data=json.loads(row['data'])
    assert data['draft_scope']==scope
    assert data['steering_context']['recent_supplements']==['first']
    with pytest.raises(HTTPException):
        r.store.write('alice',source.task_id,first.turn_id,mid['claim'],'completed',{})
    r.store.cancel('alice',source.task_id,second.turn_id)
    with pytest.raises(HTTPException):
        r.store.steer('alice',source.task_id,second.turn_id,SteerRequest(turn_id=uuid4(),question='third'))
