from uuid import uuid4
import pytest
from test_web import web, HEADERS, signup
from test_interview import feedback, report
from baoyan.modules.interview import service
from baoyan.modules.interview.schemas import Generated, Question
from baoyan.modules.interview.stages import stage_for

BASE='/web-api/interview'


def seed(client, headers=HEADERS):
    def post(path, data):
        r=client.post('/web-api/'+path,headers=headers,json=data)
        r.raise_for_status()
        return r.json()
    doc=post('materials/documents',{'kind':'resume','title':'计算机专项简历','body':'我负责设计数据去重实验并比较检索召回率。'})
    client.patch('/web-api/materials/documents/'+doc['id'],headers=headers,json={
        'expected_revision':1,'title':doc['title'],'body':'我开发了另一套网络测量系统。'}).raise_for_status()
    app=post('applications/projects',{'request_id':str(uuid4()),'data':{'school':'示例大学','department':'计算机学院',
        'program':'推免面试','interview_at':'2027-06-10T09:30:00+08:00','checklist':[
        {'id':str(uuid4()),'title':'申请简历','material_id':doc['id'],'material_revision':1}]}})
    return doc,app


async def fixture_model(session,kind):
    last=session['rounds'][-1]['answer']
    fb=feedback(last)
    fb.retry_prompt='你负责哪一步，用什么指标判断效果？'
    n=len(session['rounds'])
    final=n==session['request']['max_questions']
    stage=stage_for(session,n+1)
    q=None if final else Question(topic=stage[1] if stage else 'research',
        prompt=f'第{n+1}题：如何验证你提到的方法？',purpose='练习依据',evidence_ids=['M1'])
    return Generated(question=q,feedback=fb,report=report() if final else None),{},'synthetic-guided-test'


@pytest.mark.parametrize('goal,medium,length',[('resume','text',3),('full','video',6)])
def test_guided_project_resume_snapshot_and_reanswer(web,monkeypatch,goal,medium,length):
    from baoyan import jobs
    from types import SimpleNamespace
    client,_,_,_,accounts,user=web
    queue=[]
    monkeypatch.setattr(jobs,'build_queue',lambda _:(SimpleNamespace(interview_enqueue=queue.append),None))
    doc,project=seed(client)
    payload=dict(request_id=str(uuid4()),material_id=doc['id'],material_revision=1,application_id=project['id'],
                 application_revision=1,goal=goal,medium=medium)
    start=lambda data:client.post(BASE+'/guided-sessions',json=data,headers=HEADERS)
    assert start({**payload,'application_revision':2}).status_code==409
    r=start(payload)
    assert r.status_code==201,r.text
    record=r.json()
    key=record['id']
    assert start(payload).json()['id']==key
    assert record['preparation']['application']['interview_at']
    assert record['material']['revision']==1 and record['request']['max_questions']==length
    assert record['request']['medium']==('voice' if medium=='video' else 'text')
    assert '示例大学' in record['rounds'][0]['question']['prompt'] and '数据去重' in record['rounds'][0]['question']['prompt']
    assert '另一套' not in str(record['evidence'])
    path=BASE+'/sessions/'+key
    for number in range(1,length+1):
        assert record['rounds'][-1]['number']==number
        r=client.post(path+'/answers',headers=HEADERS,json={'request_id':str(uuid4()),'expected_revision':record['revision'],
                        'question_number':number,'text':'我们用了新的方法，效果提升了很多。'})
        assert r.status_code==202,r.text
        service.execute(queue.pop(),client.app.state.interviews,model=fixture_model)
        record=client.get(path,headers=HEADERS).json()
    assert record['status']=='completed'
    again=path+'/rounds/1/reanswer'
    save=lambda text:client.post(again,headers=HEADERS,json={'text':text})
    second='我负责清洗数据，用召回率比较两个方案。'
    assert save(second).status_code==200
    assert save(second).json()['revision']==record['revision']+1
    assert save('覆盖').status_code==409
    both=client.get(path,headers=HEADERS).json()['rounds'][0]
    assert both['answer']==record['rounds'][0]['answer'] and both['second_answer']==second
    client.post('/web-api/auth/logout',headers=HEADERS)
    signup(client,accounts,'second-guided@example.com')
    assert start({**payload,'request_id':str(uuid4())}).status_code==404
    assert start({**payload,'application_id':None,'application_revision':None,'request_id':str(uuid4())}).status_code==404
    assert save('另一个账号').status_code==404


@pytest.mark.parametrize('change', [{'archived': True}, {'interview_at': None}])
def test_guided_start_requires_scheduled_active_project(web, change):
    client = web[0]
    doc, project = seed(client)
    payload = dict(request_id=str(uuid4()), material_id=doc['id'], material_revision=99,
                   application_id=project['id'], application_revision=1, goal='resume', medium='text')
    missing = client.post(BASE + '/guided-sessions', headers=HEADERS, json=payload)
    assert missing.status_code == 404 and missing.json()['detail']['code'] == 'DOCUMENT_NOT_FOUND'
    result = client.patch('/web-api/applications/projects/' + project['id'], headers=HEADERS,
                          json=dict(request_id=str(uuid4()), expected_revision=1, data={**project['data'], **change}))
    result.raise_for_status()
    payload.update(request_id=str(uuid4()), application_revision=result.json()['revision'], material_revision=1)
    response = client.post(BASE + '/guided-sessions', headers=HEADERS, json=payload)
    assert response.status_code == 409 and response.json()['detail']['code'] == 'APPLICATION_CONTEXT_CHANGED'
