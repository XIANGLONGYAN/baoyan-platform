"""Disposable-account official notice verification; --model runs one due subscription."""
import argparse
import asyncio
from datetime import datetime, timezone, timedelta
import hashlib
import json
import os
from pathlib import Path
import pwd
import secrets
from time import monotonic
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.official_notices.schemas import Start, Criteria, Extracted, PageExtraction
from baoyan.modules.official_notices.store import NoticeStore, dump
from baoyan.modules.official_notices.service import validate, dispatch_due
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.profile_intake.store import ProfileStore
from check_materials import profile

ORIGIN='https://yanluai.cn'
HEADERS={'Origin':ORIGIN,'X-Workspace-Client':'web'}
BASE='/web-api/notices'


def synthetic_source(day=1):
    text=f'合成大学2027年接收推荐免试研究生通知\n发布时间：2026年9月1日\n申请截止时间：2027年7月{day}日17:00。\n申请人须取得推免资格。'
    source={'url':'https://synthetic.edu.cn/synthetic-deployment','title':'合成大学2027年接收推荐免试研究生通知','text':text,'sha256':hashlib.sha256(text.encode()).hexdigest(),'fetched_at':datetime.now(timezone.utc).isoformat(),'text_truncated':False}
    data=Extracted(title=source['title'],school='合成大学',department='合成院系',phase='general',identity_evidence=[source['title']],entry_year=2027,year_quote=source['title'],published_on='2026-09-01',published_quote='发布时间：2026年9月1日',deadline_date=f'2027-07-{day:02}',deadline_time='17:00',deadline_quote=f'申请截止时间：2027年7月{day}日17:00。',requirements=['申请人须取得推免资格。'],summary='合成部署检查，不代表实际通知。',fit_note='待核对',profile_fact_ids=[])
    return source,*validate(PageExtraction(notice=data,follow_refs=[]),source,[])


async def run(with_model):
    if os.geteuid()!=0:raise RuntimeError('Run as the project deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key,value=line.split('=',1);os.environ[key.strip()]=value
    user=pwd.getpwnam('yanluai');os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
    accounts=Accounts(AccountSettings.from_env());root=Path(os.environ['XHS_APP_DATA_DIR'])
    store=NoticeStore(root/'official-notices.sqlite3');applications=ApplicationStore(root/'applications.sqlite3');profiles=ProfileStore(root/'profile-intake.sqlite3')
    identities=[(uuid4(),f'notices-smoke-{uuid4().hex}@example.com',secrets.token_urlsafe(32)) for _ in range(2)]
    owners=[str(row[0]) for row in identities];real_job=None;real_records=[]
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier,email,password in identities:
                    session.add(User(id=identifier,email=email,display_name='合成公告部署验收',hashed_password=PasswordHelper().hash(password),is_active=True,is_verified=True,is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN,headers=HEADERS,timeout=30) as client:
                async def login(index):
                    response=await client.post('/web-api/auth/login',data={'username':identities[index][1],'password':identities[index][2]})
                    assert response.status_code==204,'Synthetic login failed'
                async def wait(identifier):
                    deadline=monotonic()+500
                    while monotonic()<deadline:
                        response=await client.get(f'{BASE}/jobs/{identifier}');assert response.status_code==200
                        job=response.json()
                        if job['status'] not in ('queued','running'):return job
                        await asyncio.sleep(2)
                    raise AssertionError('Notice job did not leave active state in time')
                await login(0)
                assert (await client.get('/notices')).status_code==200
                caps=await client.get(BASE+'/capabilities');assert caps.status_code==200 and caps.headers['cache-control']=='no-store'
                confirmed=await client.post('/web-api/profile-intake/confirm',json={'student_profile':profile(),'expected_revision':0,'request_id':str(uuid4()),'confirmed':True,'data_processing_consent':True});assert confirmed.status_code==200
                criteria={'schools':['上海交通大学'] if with_model else ['合成大学'],'topic':'硕士研究生推免招生','entry_year':2027,'profile_revision':1,'max_searches':1,'max_pages':2}
                watch_body={'request_id':str(uuid4()),'name':'合成部署持续关注','criteria':criteria,'interval_hours':24,'enabled':False}
                response=await client.post(BASE+'/watches',json=watch_body);assert response.status_code==201
                watch=response.json();watch_id=watch['id']
                assert (await client.post(BASE+'/watches',json=watch_body)).json()==watch
                if with_model:
                    assert caps.json()['ready'],'Native provider unavailable'
                    enabled=await client.patch(f'{BASE}/watches/{watch_id}',json={**watch_body,'request_id':str(uuid4()),'expected_revision':watch['revision'],'enabled':True});assert enabled.status_code==200
                    watch=enabled.json()
                    # Only this run's synthetic watch is made due, avoiding any real user schedule change.
                    with store.db() as db:
                        private=json.loads(db.execute('SELECT body FROM notice_watches WHERE owner=? AND id=?',(owners[0],watch_id)).fetchone()[0]);private['next_run_at']=(datetime.now(timezone.utc)-timedelta(seconds=1)).isoformat()
                        db.execute('UPDATE notice_watches SET body=? WHERE owner=? AND id=?',(dump(private),owners[0],watch_id))
                    from baoyan.jobs import build_queue
                    from baoyan.modules.xiaohongshu.settings import Settings
                    queue,_=build_queue(Settings.from_env())
                    triggered=dispatch_due(store,queue.notice_enqueue,only_owner=owners[0])
                    current=store.watches(owners[0])[0]
                    identifier=triggered[0] if triggered else current['last_job_id']
                    assert identifier,'Due subscription did not produce a job'
                    assert dispatch_due(store,queue.notice_enqueue,only_owner=owners[0])==[],'Due tick duplicated the job'
                    paused=await client.patch(f'{BASE}/watches/{watch_id}',json={**watch_body,'request_id':str(uuid4()),'expected_revision':watch['revision'],'enabled':False});assert paused.status_code==200
                    real_job=await wait(identifier)
                    if real_job['status']!='succeeded':print(json.dumps({'failed_notice_job':real_job},ensure_ascii=False),flush=True)
                    assert real_job['status']=='succeeded' and real_job['notice_ids'],'Live official discovery produced no notice'
                    for notice_id in real_job['notice_ids']:
                        record=await client.get(f'{BASE}/records/{notice_id}');assert record.status_code==200
                        real_records.append(record.json())
                    assert real_job['watch_id']==watch_id and real_job['usage']['search_requests']>0 and real_job['usage']['model_requests']>0
                    assert not (await client.get(BASE+'/watches')).json()[0]['enabled'],'Synthetic watch left enabled'
                else:
                    source,data,warnings=synthetic_source()
                    record,_=store.upsert(owners[0],source,data,warnings,None)
                    identifier=record['id']
                    payload=Start(request_id=uuid4(),criteria=Criteria.model_validate(criteria));job,_=store.create(owners[0],payload,confirmed.json())
                    cancelled=await client.post(f"{BASE}/jobs/{job['id']}/cancel");assert cancelled.status_code==200 and cancelled.json()['status']=='cancelled'
                # Deterministic notice updates exercise versions without depending on a live school changing now.
                source,data,warnings=synthetic_source()
                first,_=store.upsert(owners[0],source,data,warnings,None);notice_id=first['id']
                response=await client.get(BASE+'/records?entry_year=2027&phase=general&include_unknown=false');assert response.status_code==200
                assert any(n['id']==notice_id for n in response.json()['items'])
                snapshot=await client.get(f'{BASE}/records/{notice_id}/source?revision=1');assert snapshot.status_code==200 and snapshot.json()['text']==source['text']
                assert (await client.post(f'{BASE}/records/{notice_id}/read')).status_code==204
                source2,data2,warnings2=synthetic_source(2);second,_=store.upsert(owners[0],source2,data2,warnings2,None)
                assert second['revision']==2 and (await client.get(f'{BASE}/records/{notice_id}')).json()['unread']
                versions=await client.get(f'{BASE}/records/{notice_id}/versions');assert versions.status_code==200 and [v['revision'] for v in versions.json()]==[2,1]
                assert versions.json()[1]['data']['deadline_date']=='2027-07-01'
                adopt={'request_id':str(uuid4()),'notice_revision':2,'confirmed':True,'school':'合成大学','department':'合成院系','program':'合成导入申请','deadline':'2027-07-02T17:00:00+08:00','profile_revision':1}
                imported=await client.post(f'{BASE}/records/{notice_id}/application',json=adopt);assert imported.status_code==201
                project=imported.json();assert project['data']['source_url']==source['url'] and project['data']['profile_revision']==1
                assert (await client.post(f'{BASE}/records/{notice_id}/application',json=adopt)).json()['id']==project['id']
                assert (await client.post(f'{BASE}/records/{notice_id}/application',json={**adopt,'request_id':str(uuid4()),'notice_revision':1})).status_code==409
                assert (await client.post(f'{BASE}/records/{notice_id}/application',json={**adopt,'request_id':str(uuid4()),'confirmed':False})).status_code==422
                await login(1)
                assert (await client.get(BASE+'/records')).json()['total']==0 and (await client.get(BASE+'/jobs')).json()==[] and (await client.get(BASE+'/watches')).json()==[]
                for suffix in ('','/source','/versions'):
                    assert (await client.get(f'{BASE}/records/{notice_id}{suffix}',headers={'X-User-Id':owners[0]})).status_code==404
                assert (await client.post(f'{BASE}/records/{notice_id}/application',json=adopt)).status_code==404
                assert (await client.patch(f'{BASE}/watches/{watch_id}',json={**watch_body,'request_id':str(uuid4()),'expected_revision':1})).status_code==404
                client.cookies.clear();assert (await client.get(BASE+'/records')).status_code==401
                print(json.dumps({'official_notices_cloud_smoke':'passed','synthetic_only':True,'account_isolation':True,'versions_and_change_tracking':True,'application_import':True,'real_model':with_model,'scheduled_job':real_job,'real_records':real_records},ensure_ascii=False),flush=True)
        finally:
            # Stop future runs first; retain active synthetic jobs until their current request stops.
            for watch in store.watches(owners[0]):
                with store.db() as db:
                    private=json.loads(db.execute('SELECT body FROM notice_watches WHERE owner=? AND id=?',(owners[0],watch['id'])).fetchone()[0]);private['enabled']=False
                    db.execute('UPDATE notice_watches SET body=? WHERE owner=? AND id=?',(dump(private),owners[0],watch['id']))
            for owner in owners:
                for job in store.jobs(owner):
                    if job['status'] in ('queued','running'):store.action(owner,job['id'])
            deadline=monotonic()+95
            while any(j['status'] in ('queued','running') for owner in owners for j in store.jobs(owner)) and monotonic()<deadline:await asyncio.sleep(2)
            retained=[]
            for owner in owners:
                if any(j['status'] in ('queued','running') for j in store.jobs(owner)):retained.append(owner);continue
                with store.db() as db:
                    for table in ('notice_jobs','notices','notice_versions','notice_watches','watch_requests','notice_imports'):db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))
                with applications.db() as db:
                    for table in ('application_projects','application_versions','application_requests','application_dismissals'):db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))
                with profiles.connection() as db:
                    for table in ('profiles','drafts','questionnaire_drafts','assist_calls'):db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))
            async with accounts.sessions() as session:
                for identifier,_,_ in identities:
                    if str(identifier) not in retained:
                        await session.execute(delete(AccessToken).where(AccessToken.user_id==identifier));await session.execute(delete(User).where(User.id==identifier))
                await session.commit()
            if retained:print(json.dumps({'cleanup_pending_for_synthetic':retained}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--model',action='store_true');asyncio.run(run(parser.parse_args().model))
