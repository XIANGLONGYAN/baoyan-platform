import asyncio
from threading import Event,Thread
from fastapi.testclient import TestClient
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.xiaohongshu.schemas import ResearchRequest,ResearchResult,Issue,ExecutionOutcome,SourceRecord
from baoyan.modules.information_search import xhs_queue,experience_sessions
from baoyan.modules.information_search.xhs import XhsSearchUnavailable
def test_workflow_cookie_huey_recovery_reuses_original_task(tmp_path,monkeypatch):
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
 f=Fixture();monkeypatch.setattr(workflow_model,'model_json',f.model)
 settings=Settings(tmp_path/'data','synthetic-key');settings.data_dir.mkdir()
 store=TaskStore(settings.database);huey,_=build_queue(settings)
 async def blocked(owner,query):raise XhsSearchUnavailable('LOGIN_REQUIRED',[])
 async def terms(*args,**kwargs):return '面试'
 class Probe:
  async def __aenter__(self):return self
  async def __aexit__(self,*args):pass
  async def check_login(self):return {'status':'logged_in'}
 async def recovered(request,*,on_progress,connector_factory):
  return ExecutionOutcome(status='succeeded',result=ResearchResult(sources=[SourceRecord(note_id='a'*24,title='public interview',source_url='https://www.xiaohongshu.com/explore/'+'a'*24,text='public interview 同ID面试正文',detail_read=True,fetched_at='2026-11-28T00:00:00Z')]))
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
   assert restored.status_code==200,restored.text
   assert restored.json()['cards'][0]['read_text']=='public interview 同ID面试正文'
   assert restored.json()['recovery_tasks']==[]
   assert 'xiaohongshu' not in restored.json()['platform_status']
   assert client.post(route+'/recover',headers=HEADERS,json=payload).json()==restored.json()
   assert executed==[identifier,identifier]
 finally:stop.set();worker.join(timeout=5)
