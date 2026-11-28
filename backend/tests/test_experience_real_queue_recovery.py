"""Exercise real task persistence and Huey; only the external collector/model are substitutes."""
import asyncio
from threading import Event,Thread
from fastapi.testclient import TestClient
import pytest
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.xiaohongshu.schemas import ResearchRequest,ResearchResult,Issue,ExecutionOutcome,SourceRecord
from baoyan.modules.information_search import xhs_queue,experience_sessions
from baoyan.modules.information_search.xhs import XhsSearchUnavailable

@pytest.mark.parametrize('code',['LOGIN_REQUIRED','VERIFICATION_REQUIRED','UPSTREAM_TIMEOUT','UPSTREAM_RATE_LIMITED'])
@pytest.mark.parametrize('warning_only',[False,True])
def test_promotion_is_owner_bound_and_only_clear_login(tmp_path,code,warning_only):
 store=TaskStore(tmp_path/'tasks.sqlite3')
 task,_=store.create(ResearchRequest(mode='collect',keywords=['面试']),'alice',evidence_only=True)
 assert store.get(task.id,'alice') is None and store.list('alice')==[]
 assert not store.expose_login_recovery(task.id,'alice')
 issue=Issue(code=code,message='controlled upstream')
 store.finish(task.id,'partial' if warning_only else 'failed',ResearchResult(warnings=[issue] if warning_only else []),None if warning_only else issue)
 assert not store.expose_login_recovery(task.id,'bob')
 assert store.expose_login_recovery(task.id,'alice') == (code=='LOGIN_REQUIRED')
 reopened=TaskStore(store.path)
 assert (reopened.get(task.id,'alice') is not None)==(code=='LOGIN_REQUIRED')
 assert reopened.get(task.id,'bob') is None
 if code=='LOGIN_REQUIRED':
  assert reopened.list('alice')[0].id==task.id
  assert reopened.login_retry_state(task.id,'alice')[1]
 else:
  assert reopened.list('alice')==[]

@pytest.mark.parametrize(('code','warning_only'), [('LOGIN_REQUIRED',False),('VERIFICATION_REQUIRED',False),('UPSTREAM_TIMEOUT',False),('LOGIN_REQUIRED',True),('VERIFICATION_REQUIRED',True)])
def test_wait_finally_retains_only_promoted_login_record(tmp_path,code,warning_only):
 store=TaskStore(tmp_path/'tasks.sqlite3')
 def enqueue(identifier):
  assert store.claim(identifier)
  issue=Issue(code=code,message='controlled')
  store.finish(identifier,'partial' if warning_only else 'failed',ResearchResult(warnings=[issue] if warning_only else []),None if warning_only else issue)
 with pytest.raises(XhsSearchUnavailable) as caught:
  asyncio.run(xhs_queue.search_queued_xhs(store,enqueue,'alice','面试',retain_login_recovery=True))
 if code=='LOGIN_REQUIRED':
  identifier=caught.value.recovery_task_id
  record=TaskStore(store.path).get(identifier,'alice')
  assert (record.result.warnings[0].code if warning_only else record.error.code)==code
 else:
  assert not getattr(caught.value,'recovery_task_id',None)
  with store._connection() as db:
   assert db.execute('SELECT COUNT(*) FROM research_tasks').fetchone()[0]==0

def test_cookie_round_huey_login_recovery_reuses_original_task(tmp_path,monkeypatch):
 from baoyan.accounts import AccountSettings
 from baoyan.web import create_web_app
 from baoyan.jobs import build_queue
 from baoyan.modules.xiaohongshu.settings import Settings
 from baoyan.modules.xiaohongshu.research import engine
 from baoyan.modules.xiaohongshu.connector import XiaohongshuClient
 from test_web import ORIGIN,HEADERS,signup
 settings=Settings(tmp_path/'data','synthetic-key');settings.data_dir.mkdir()
 store=TaskStore(settings.database);huey,_=build_queue(settings)
 async def blocked(owner,query):raise XhsSearchUnavailable('LOGIN_REQUIRED',[])
 async def terms(*args,**kwargs):return '面试'
 class Probe:
  async def __aenter__(self):return self
  async def __aexit__(self,*args):pass
  async def check_login(self):return {'status':'logged_in'}
 async def recovered(request,*,on_progress,connector_factory):
  return ExecutionOutcome(status='succeeded',result=ResearchResult(sources=[SourceRecord(note_id='a'*24,title='面试原任务',source_url='https://www.xiaohongshu.com/explore/'+'a'*24,text='同ID面试正文',detail_read=True,fetched_at='2026-11-28T00:00:00Z')]))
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
   response=client.post('/web-api/information-search/experience-round',headers=HEADERS,json={'session_id':'00000000-0000-4000-8000-000000000001','query':'只查小红书面试'})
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
   payload={'session_id':'00000000-0000-4000-8000-000000000001','round':0,'task_id':identifier}
   restored=client.post('/web-api/information-search/experience-recover',headers=HEADERS,json=payload)
   assert restored.status_code==200,restored.text
   assert restored.json()['sources'][0]['read_text']=='同ID面试正文'
   assert restored.json()['recovery_tasks']==[]
   assert client.post('/web-api/information-search/experience-recover',headers=HEADERS,json=payload).json()==restored.json()
   assert executed==[identifier,identifier]
 finally:stop.set();worker.join(timeout=5)



def test_cancelled_login_record_is_never_promoted(tmp_path):
 store=TaskStore(tmp_path/'tasks.sqlite3')
 task,_=store.create(ResearchRequest(mode='collect',keywords=['面试']),'alice',evidence_only=True)
 store.finish(task.id,'failed',ResearchResult(),Issue(code='LOGIN_REQUIRED',message='controlled'))
 with store._connection(write=True) as db:db.execute('UPDATE research_tasks SET cancel_requested=1 WHERE id=?',(task.id,))
 assert not store.expose_login_recovery(task.id,'alice')
 assert store.get(task.id,'alice') is None and store.list('alice')==[]
