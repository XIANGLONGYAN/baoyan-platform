"""Disposable HTTPS resume review verification; --model runs one real analysis."""
import argparse,asyncio,json,os,pwd,secrets
from pathlib import Path
from time import monotonic
from uuid import uuid4
import httpx2 as httpx
from sqlalchemy import delete
from fastapi_users.password import PasswordHelper
from baoyan.accounts import Accounts,AccountSettings,User,AccessToken
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.materials.revision.store import RevisionStore
from baoyan.modules.materials.revision.schemas import Start,Analysis,Proposal,Basis
from baoyan.modules.materials.revision import service
from baoyan.modules.profile_intake.store import ProfileStore
from baoyan.modules.profile_intake.context import profile_facts
from check_materials import profile

ORIGIN='https://yanluai.cn';HEADERS={'Origin':ORIGIN,'X-Workspace-Client':'web'};BASE='/web-api/resume-review'
BODY='# 教育背景\n合成部署大学，计算机与交叉研究专业，本科起止时间待补。\n\n# 项目经历\n- 做过一个合成验收项目，参与合成数据整理、基线实验与结果核对，未提供量化结果、论文或奖项。\n\n# 研究意向\n- 想继续学习机器学习与数据分析，愿意接受编程与算法方法，尚未开展访谈。\n'

async def run(with_model):
    if os.geteuid()!=0:raise RuntimeError('Run as the existing deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k,v=line.split('=',1);os.environ[k.strip()]=v
    user=pwd.getpwnam('yanluai');os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
    accounts=Accounts(AccountSettings.from_env());root=Path(os.environ['XHS_APP_DATA_DIR']);materials=MaterialStore(root/'materials');profiles=ProfileStore(root/'profile-intake.sqlite3');store=RevisionStore(root/'material-revisions.sqlite3')
    identities=[(uuid4(),f'review-smoke-{uuid4().hex}@example.com',secrets.token_urlsafe(32)) for _ in range(2)];owners=[str(i[0]) for i in identities];job=None
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier,email,password in identities:session.add(User(id=identifier,email=email,display_name='合成简历逐条修改验收',hashed_password=PasswordHelper().hash(password),is_active=True,is_verified=True,is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN,headers=HEADERS,timeout=45) as client:
                async def login(index):
                    r=await client.post('/web-api/auth/login',data={'username':identities[index][1],'password':identities[index][2]});assert r.status_code==204
                async def wait(identifier):
                    deadline=monotonic()+300
                    while monotonic()<deadline:
                        r=await client.get(BASE+'/jobs/'+identifier);assert r.status_code==200
                        row=r.json()
                        if row['status'] not in ('queued','running'):return row
                        await asyncio.sleep(2)
                    raise AssertionError('Review still active')
                await login(0)
                assert (await client.get('/resume-review')).status_code==200
                r=await client.post('/web-api/profile-intake/confirm',json={'student_profile':profile(),'expected_revision':0,'request_id':str(uuid4()),'confirmed':True,'data_processing_consent':True});assert r.status_code==200
                pinned=r.json()
                r=await client.post('/web-api/materials/files',files={'file':('合成原简历.txt',BODY.encode(),'text/plain')});assert r.status_code==201
                file=r.json();import_body={'request_id':str(uuid4()),'file_id':file['id'],'title':'合成原简历'}
                r=await client.post(BASE+'/import',json=import_body);assert r.status_code==201,r.text
                source=r.json();assert source['body']==BODY and source['file_origin']['sha256']==file['sha256']
                assert (await client.post(BASE+'/import',json=import_body)).json()['id']==source['id']
                r=await client.get(BASE+f"/sources/{source['id']}?revision=1");assert r.status_code==200
                blocks=r.json()['blocks'];assert len(blocks)==6
                body={'request_id':str(uuid4()),'document_id':source['id'],'document_revision':1,'profile_revision':1,'requirements':'面向研究型项目，改善项目条目的清晰度，突出本人行动；未提供的数值、技能和结果不要添加。'}
                if with_model:
                    r=await client.post(BASE+'/jobs',json=body);assert r.status_code==202
                    job=await wait(r.json()['id']);print(json.dumps({'real_review_analysis':job},ensure_ascii=False),flush=True)
                    assert job['status']=='succeeded' and job['suggestions'],'Real analysis did not produce usable suggestions'
                else:
                    record=materials.read(owners[0],source['id']);facts=service.evidence_for(profile_facts(profiles.read(owners[0],1)),record,blocks)
                    raw,_=store.create(owners[0],Start.model_validate(body),record.model_dump(mode='json'),pinned,blocks,[f.model_dump() for f in facts])
                    plan=Analysis(suggestions=[Proposal(block_id=4,replacement='- 参与合成验收项目中的数据整理、基线实验与结果核对；量化结果、论文及奖项未提供。',reason='合成界面与接口验证，保留未提供状态。',basis=[Basis(evidence_id='B4',quote='参与合成数据整理、基线实验与结果核对')],questions=[])],questions=['合成部署检查，不代表真实模型效果。'])
                    raw['suggestions'],raw['questions']=service.validate(plan,raw);raw.update(status='succeeded',stage='synthetic-check');store.save(raw);job=store.public(raw).model_dump(mode='json')
                assert (await client.post(BASE+'/jobs',json=body)).json()['id']==job['id']
                assert (await client.get('/web-api/materials/documents/'+source['id'])).json()['body']==BODY
                suggestion=job['suggestions'][0]
                choice={'expected_revision':job['revision'],'decision':'accepted','edited_replacement':None,'facts_confirmed':True}
                r=await client.patch(BASE+f"/jobs/{job['id']}/suggestions/{suggestion['id']}",json=choice);assert r.status_code==200,r.text;job=r.json()
                preview=await client.get(BASE+f"/jobs/{job['id']}/preview");assert preview.status_code==200 and preview.json()['body']!=BODY
                assert preview.headers['cache-control']=='no-store'
                r=await client.patch(BASE+f"/jobs/{job['id']}/suggestions/{suggestion['id']}",json={**choice,'expected_revision':job['revision'],'decision':'pending','facts_confirmed':False});assert r.status_code==200;job=r.json()
                assert (await client.get(BASE+f"/jobs/{job['id']}/preview")).json()['body']==BODY
                edited=suggestion['replacement']+'（合成人工核对补充）'
                r=await client.patch(BASE+f"/jobs/{job['id']}/suggestions/{suggestion['id']}",json={**choice,'expected_revision':job['revision'],'edited_replacement':edited});assert r.status_code==200;job=r.json()
                apply={'request_id':str(uuid4()),'expected_revision':job['revision'],'mode':'new_version','title':'合成修改后的简历','facts_confirmed':True}
                r=await client.post(BASE+f"/jobs/{job['id']}/apply",json=apply);assert r.status_code==200,r.text
                saved=r.json();assert saved['id']==source['id'] and saved['revision']==2 and saved['revision_context']['manual_ids']==[suggestion['id']] and edited in saved['body']
                assert (await client.get('/web-api/materials/documents/'+source['id']+'/versions/1')).json()['body']==BODY
                assert (await client.post(BASE+f"/jobs/{job['id']}/apply",json=apply)).json()==saved
                r=await client.patch('/web-api/materials/documents/'+source['id'],json={'expected_revision':2,'title':saved['title'],'body':saved['body']+'\n合成其他编辑更新','reviewed':False});assert r.status_code==200
                assert (await client.post(BASE+f"/jobs/{job['id']}/apply",json=apply)).json()['revision']==2
                assert (await client.post(BASE+f"/jobs/{job['id']}/apply",json={**apply,'request_id':str(uuid4())})).status_code==409
                copy_body={**apply,'request_id':str(uuid4()),'mode':'copy'}
                r=await client.post(BASE+f"/jobs/{job['id']}/apply",json=copy_body);assert r.status_code==200,r.text
                copy=r.json();assert copy['id']!=source['id'] and copy['revision']==1 and copy['body']==saved['body']
                assert (await client.post(BASE+f"/jobs/{job['id']}/apply",json=copy_body)).json()['id']==copy['id']
                exported=await client.get('/web-api/materials/documents/'+copy['id']+'/export/md');assert exported.status_code==200 and saved['body'] in exported.text
                assert (await client.get('/web-api/materials/files/'+file['id']+'/download')).content==BODY.encode()
                await login(1)
                assert (await client.get(BASE+'/jobs')).json()==[]
                for suffix in ('','/preview'):assert (await client.get(BASE+'/jobs/'+job['id']+suffix)).status_code==404
                assert (await client.get(BASE+f"/sources/{source['id']}?revision=1")).status_code==404
                assert (await client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4())})).status_code==404
                assert (await client.post(BASE+'/import',json={**import_body,'request_id':str(uuid4())})).status_code==404
                assert (await client.patch(BASE+f"/jobs/{job['id']}/suggestions/{suggestion['id']}",json=choice)).status_code==404
                assert (await client.post(BASE+f"/jobs/{job['id']}/apply",json=apply)).status_code==404
                client.cookies.clear();assert (await client.get(BASE+'/jobs')).status_code==401
                print(json.dumps({'resume_review_cloud_smoke':'passed','synthetic_student_only':True,'real_model':with_model,'seeded_results':not with_model,'source_unchanged_before_commit':True,'choice_undo_manual_preview':True,'immutable_version_and_replay':True,'copy_and_stale_source':True,'isolation':True,'usage':job['usage'],'analysis':job},ensure_ascii=False),flush=True)
        finally:
            for owner in owners:
                for row in store.list(owner):
                    if row['status'] in ('queued','running'):store.action(owner,row['id'])
            deadline=monotonic()+95
            while any(j['status'] in ('queued','running') for owner in owners for j in store.list(owner)) and monotonic()<deadline:await asyncio.sleep(2)
            retained=[]
            for owner in owners:
                if any(j['status'] in ('queued','running') for j in store.list(owner)):retained.append(owner);continue
                for row in store.list(owner):store.delete(owner,row['id'])
                for row in materials.list(owner):materials.delete(owner,row.id)
                for file in materials.files(owner):materials.delete_file(owner,file.id)
                with materials.connection() as db:
                    for table in ('material_commits','generations'):db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))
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
