import pytest
import asyncio
from threading import Event,Thread
from fastapi.testclient import TestClient
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.xiaohongshu.schemas import ResearchRequest,ResearchResult,Issue,ExecutionOutcome,SourceRecord
from baoyan.modules.information_search import xhs_queue,experience_sessions
from baoyan.modules.information_search.xhs import XhsSearchUnavailable
@pytest.mark.parametrize('long_body',[False,True,'invalid'])
def test_workflow_cookie_huey_recovery_reuses_original_task(tmp_path,monkeypatch,long_body):
 from baoyan.accounts import AccountSettings
 from baoyan.web import create_web_app
 from baoyan.jobs import build_queue
 from baoyan.modules.xiaohongshu.settings import Settings
 from baoyan.modules.xiaohongshu.research import engine
 from baoyan.modules.xiaohongshu.connector import XiaohongshuClient
 from test_web import ORIGIN,HEADERS,signup
 from test_search_workflow import Fixture
 from baoyan.modules.information_search import workflow_model
 from uuid import uuid4
 f=Fixture();original_model=f.model
 recovered_text=('public interview background. '*1500+'\nApplicants must submit a research proposal.') if long_body else 'public interview 同ID面试正文'
 async def recover_model(stage,data,choice,schema):
  answer=await original_model(stage,data,choice,schema)
  if stage=='assess' and long_body=='invalid':return {'items':[]}
  if stage=='assess' and long_body:
   view=data['documents_with_paragraph_ids'][0];item=answer['items'][0]
   found=next((part for part in view['paragraphs'] if 'Applicants must submit' in part['text']),None)
   item.update(read_priority='high',coverage='complete' if found else 'partial',satisfies_goal=bool(found),next_read_segments=[] if found else [view['unread_segments'][-1]['paragraph_id']])
   item['evidence'][0].update(paragraph_id=found['paragraph_id'] if found else view['paragraphs'][0]['paragraph_id'],quote='Applicants must submit a research proposal.' if found else '')
  return answer
 monkeypatch.setattr(workflow_model,'model_json',recover_model)
 settings=Settings(tmp_path/'data','synthetic-key');settings.data_dir.mkdir()
 store=TaskStore(settings.database);huey,_=build_queue(settings)
 note_url='https://www.xiaohongshu.com/explore/'+'a'*24
 candidate=dict(platform='xiaohongshu', title='public interview', url=note_url,
                read_status='excerpt_only', excerpt='')
 async def blocked(owner,query):
  raise XhsSearchUnavailable('LOGIN_REQUIRED',[candidate])
 async def terms(*args,**kwargs):return '面试'
 class Probe:
  async def __aenter__(self):return self
  async def __aexit__(self,*args):pass
  async def check_login(self):return {'status':'logged_in'}
 async def recovered(request,*,on_progress,connector_factory):
  return ExecutionOutcome(status='succeeded',result=ResearchResult(sources=[SourceRecord(note_id='a'*24,title='public interview',source_url='https://www.xiaohongshu.com/explore/'+'a'*24,text=recovered_text,detail_read=True,fetched_at='2026-11-28T00:00:00Z')]))
 monkeypatch.setattr(xhs_queue,'search_xhs',blocked)
 monkeypatch.setattr(experience_sessions,'search_terms',terms)
 monkeypatch.setattr(engine,'run_research',recovered)
 monkeypatch.setattr(XiaohongshuClient,'from_env',Probe)
 account_dir=tmp_path/'accounts'
 app=create_web_app(settings,store=store,account_settings=AccountSettings(data_dir=account_dir,public_origin=ORIGIN))
 stop=Event();executed=[]
 def consume():
  while not stop.is_set():
   task=huey.dequeue()
   if task is None:stop.wait(.01);continue
   executed.append(task.args[0]);huey.execute(task)
 worker=Thread(target=consume,daemon=True);worker.start()
 try:
  with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',12345)) as client:
   owner=signup(client,account_dir)
   assert client.patch('/web-api/information-search/experience-preferences',headers=HEADERS,json={'interests':['面试']}).status_code==200
   task=str(uuid4());turn=str(uuid4());route=f'/web-api/information-search/workflow/tasks/{task}/turns/{turn}'
   response=client.post('/web-api/information-search/workflow/turns',headers=HEADERS,json=dict(task_id=task,turn_id=turn,expected_scope_version=0,question='只查小红书 interview',model_choice='deepseek-flash'))
   assert response.status_code==200,response.text
   assert [item['url'] for item in response.json()['xiaohongshu_candidates']]==[note_url]
   identifier,=response.json()['recovery_tasks'];path='/web-api/xhs/tasks/'+identifier
   assert executed==[identifier]
   assert TaskStore(store.path).get(identifier,owner['id']).error.code=='LOGIN_REQUIRED'
   assert client.get(path,headers=HEADERS).json()['login_retry_available']
   with TestClient(app,base_url=ORIGIN,client=('127.0.0.1',12346)) as other:
    signup(other,account_dir,'other-recovery@example.org')
    assert other.get(path,headers=HEADERS).status_code==404
    assert other.post(path+'/retry-login',headers=HEADERS).status_code==404
   retry=client.post(path+'/retry-login',headers=HEADERS)
   assert retry.status_code==202,retry.text
   import time
   deadline=time.monotonic()+10
   while time.monotonic()<deadline and store.get(identifier,owner['id']).status!='succeeded':time.sleep(.02)
   assert store.get(identifier,owner['id']).status=='succeeded'
   assert executed==[identifier,identifier]
   assert client.post(path+'/retry-login',headers=HEADERS).status_code==202
   payload={'task_id':identifier}
   restored=client.post(route+'/recover',headers=HEADERS,json=payload)
   if long_body=='invalid':
    assert restored.status_code==502,restored.text
    unchanged=client.get(route,headers=HEADERS).json()
    assert unchanged['recovery_tasks']==[identifier] and unchanged['cards']==[]
    from baoyan.modules.information_search.workflow_store import WorkflowStore
    import json
    workflow=WorkflowStore(next(settings.data_dir.rglob('experience-rounds.sqlite3')))
    data=json.loads(workflow.turn(owner['id'],task,turn)['data'])
    assert data['budget']['calls']>=4
    assert executed==[identifier,identifier]
    return
   assert restored.status_code==200,restored.text
   assert restored.json()['cards'][0]['read_text']==recovered_text
   assert restored.json()['xiaohongshu_candidates']==[]
   assert restored.json()['recovery_tasks']==[]
   assert 'xiaohongshu' not in restored.json()['platform_status']
   assert client.post(route+'/recover',headers=HEADERS,json=payload).json()==restored.json()
   assert executed==[identifier,identifier]
 finally:stop.set();worker.join(timeout=5)
