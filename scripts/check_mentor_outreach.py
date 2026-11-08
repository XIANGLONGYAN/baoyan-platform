"""Disposable HTTPS checks. Default uses explicit fixtures and no model calls.

--model uses a fresh public Tsinghua profile and optional verified paper URL.
No actual mentor communication is sent.
"""
import argparse,asyncio,hashlib,json,os,pwd,re,secrets
from pathlib import Path
from time import monotonic
from urllib.parse import urlsplit,parse_qs
from uuid import uuid4
import httpx2 as httpx
from sqlalchemy import delete
from fastapi_users.password import PasswordHelper
from baoyan.accounts import Accounts,AccountSettings,User,AccessToken
from baoyan.modules.profile_intake.store import ProfileStore
from baoyan.modules.profile_intake.context import profile_facts
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.materials.schemas import DocumentWrite,MentorContext,Evidence
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.mentor_matching.discovery import DiscoveryStore,DiscoveryRequest
from baoyan.modules.mentor_matching.discovery_engine import Report,verified_report
from baoyan.modules.mentor_matching.outreach.store import OutreachStore
from baoyan.modules.mentor_matching.outreach.schemas import Start,ResearchResult,Paper,Quote
from baoyan.web_sources import NativeSettings,NativeWeb
from check_materials import profile

ORIGIN='https://yanluai.cn'
HEADERS={'Origin':ORIGIN,'X-Workspace-Client':'web'}
BASE='/web-api/mentor-outreach'
PUBLIC_PROFILE='https://www.cs.tsinghua.edu.cn/info/1121/7037.htm'
TEXT='合成大学 张老师。研究平台治理。\n合成论文甲：平台治理研究\n作者：合成大学 张老师\n发表年份：2025\n摘要：分析平台劳动者的协作机制。'


def snippet(text,token):
    index=text.find(token);assert index>=0,'Public profile identity was not found in read text'
    return text[max(0,index-8):index+len(token)+70]


async def run(with_model,paper_url):
    if os.geteuid()!=0:raise RuntimeError('Run as the existing deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            k,v=line.split('=',1);os.environ[k.strip()]=v
    user=pwd.getpwnam('yanluai');os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
    root=Path(os.environ['XHS_APP_DATA_DIR']);accounts=Accounts(AccountSettings.from_env())
    profiles=ProfileStore(root/'profile-intake.sqlite3');materials=MaterialStore(root/'materials');applications=ApplicationStore(root/'applications.sqlite3');discoveries=DiscoveryStore(root/'mentor-discovery.sqlite3');outreach=OutreachStore(root/'mentor-outreach.sqlite3')
    identities=[(uuid4(),f'outreach-smoke-{uuid4().hex}@example.com',secrets.token_urlsafe(32)) for _ in range(2)];owners=[str(r[0]) for r in identities]
    job=None;doc=None;seed_fetches=0
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier,email,password in identities:session.add(User(id=identifier,email=email,display_name='合成导师联系部署验收',hashed_password=PasswordHelper().hash(password),is_active=True,is_verified=True,is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN,headers=HEADERS,timeout=110) as client:
                async def login(index):
                    r=await client.post('/web-api/auth/login',data={'username':identities[index][1],'password':identities[index][2]});assert r.status_code==204,'Synthetic login failed'
                async def wait(identifier):
                    deadline=monotonic()+500
                    while monotonic()<deadline:
                        r=await client.get(BASE+'/jobs/'+identifier);assert r.status_code==200
                        row=r.json()
                        if row['status'] not in ('queued','running'):return row
                        await asyncio.sleep(2)
                    raise AssertionError('Preparation still active')
                await login(0)
                assert (await client.get('/mentor-outreach')).status_code==200
                assert (await client.get(BASE+'/capabilities')).status_code==200
                r=await client.post('/web-api/profile-intake/confirm',json={'student_profile':profile(),'expected_revision':0,'request_id':str(uuid4()),'confirmed':True,'data_processing_consent':True});assert r.status_code==200
                pinned=r.json();facts=profile_facts(profiles.read(owners[0],1))
                if with_model:
                    seed_fetches=1;source=await NativeWeb(NativeSettings.from_env()).read(PUBLIC_PROFILE)
                    name,school,department='刘知远','清华大学','计算机科学与技术系'
                    identity=[{'source_id':'S1','quote':snippet(source['text'],token)} for token in (name,school)]
                    research=[{'source_id':'S1','quote':snippet(source['text'],'知识图谱')}]
                    email=next(iter(re.findall(r'[A-Za-z0-9._%+-]+@tsinghua\.edu\.cn',source['text'])),None)
                else:
                    source={'url':'https://synthetic.edu.cn/teacher','title':'合成大学 张老师','text':TEXT,'sha256':hashlib.sha256(TEXT.encode()).hexdigest(),'fetched_at':'2026-11-08T00:00:00Z','text_truncated':False}
                    name,school,department='张老师','合成大学','社会学系';identity=[{'source_id':'S1','quote':'合成大学 张老师'}];research=[{'source_id':'S1','quote':'研究平台治理'}];email=None
                source['id']='S1'
                raw=Report.model_validate({'summary':'公开官网资料作为验收入口，不是本轮新增导师筛选模型结果','clarifications':[],'candidates':[{'name':name,'school':school,'department':department,'identity_evidence':identity,'research_evidence':research,'fit_reason':'仅用于合成学生的准备流程验收','preparation':'核对论文作者与内容','profile_fact_ids':[],'email':email,'unknowns':['当年招生安排未知']} ]})
                verified=verified_report(raw,[source],facts);assert len(verified['candidates'])==1,'Public target identity evidence failed'
                discovery,_=discoveries.create(owners[0],DiscoveryRequest(request_id=uuid4(),profile_revision=1,question='合成账号公开导师准备验收'),pinned)
                discovery['status']='succeeded';discovery['stage']='complete';discovery['result'].update(verified,sources=[source]);discoveries.save(discovery)
                body={'request_id':str(uuid4()),'discovery_id':discovery['id'],'candidate_index':0,'profile_revision':1,'max_searches':1,'max_pages':2,'paper_urls':[paper_url] if paper_url else []}
                if with_model:
                    r=await client.post(BASE+'/jobs',json=body);assert r.status_code==202,r.text
                    job=await wait(r.json()['id'])
                    print(json.dumps({'preparation_result':job},ensure_ascii=False),flush=True)
                    assert job['status']=='succeeded' and job['papers'],'Real preparation did not produce papers'
                    paper_source_ids={s['id'] for s in job['sources'] if s['url']==paper_url or (urlsplit(s['url']).hostname=='export.arxiv.org' and parse_qs(urlsplit(s['url']).query).get('id_list')==[paper_url.rstrip('/').rsplit('/',1)[-1]])} if paper_url else {s['id'] for s in job['sources']}
                    chosen=next((p for p in job['papers'] if p['title_evidence']['source_id'] in paper_source_ids and p['author_evidence'] and ('Zhiyuan Liu' in p['author_evidence']['quote'] or '刘知远' in p['author_evidence']['quote'])),None)
                    assert chosen,'No author excerpt matching the public professor; cannot attest the draft'
                    if paper_url:assert any(s['id'] in paper_source_ids for s in job['sources']),'Explicit paper or official metadata not actually read'
                else:
                    target=verified['candidates'][0]
                    for quote in target['identity_evidence']+target['research_evidence']:quote['source_id']='DS1'
                    seeded,_=outreach.create(owners[0],Start.model_validate(body),pinned,target,[{**source,'id':'DS1'},{**source,'id':'W1','url':'https://synthetic.edu.cn/paper'}])
                    chosen=Paper(id='P1',title='合成论文甲：平台治理研究',title_evidence=Quote(source_id='W1',quote='合成论文甲：平台治理研究'),author_evidence=Quote(source_id='W1',quote='作者：合成大学 张老师'),published_year=2025,date_evidence=Quote(source_id='W1',quote='发表年份：2025'),content_level='abstract',content_evidence=[Quote(source_id='W1',quote='分析平台劳动者的协作机制')],fit_note='合成部署检查',profile_fact_ids=[facts[0].id],unknowns=['合成结果，不代表真实模型效果']).model_dump(mode='json')
                    seeded.update(status='succeeded',stage='synthetic-check',papers=[chosen]);outreach.save(seeded);job=outreach.public(seeded).model_dump(mode='json')
                assert (await client.post(BASE+'/jobs',json=body)).json()['id']==job['id'],'Duplicate start changed job'
                for source_meta in job['sources']:
                    r=await client.get(BASE+f"/jobs/{job['id']}/sources/{source_meta['id']}");assert r.status_code==200 and r.json()['text'] and r.headers['cache-control']=='no-store'
                draft_body={'request_id':str(uuid4()),'paper_ids':[chosen['id']],'target_confirmed':True,'paper_author_confirmed':True,'requirements':'仅合成验收。本人只接受相关方法、尚未开展访谈，保留计划时态；不要虚构已读论文。'}
                if with_model:
                    r=await client.post(BASE+f"/jobs/{job['id']}/drafts",json=draft_body)
                    if r.status_code!=200:print(json.dumps({'draft_error':r.json()},ensure_ascii=False),flush=True)
                    assert r.status_code==200,'Real draft generation failed';doc=r.json()
                    assert doc['mentor_context']['preparation_id']==job['id'] and doc['profile_revision']==1
                    assert (await client.post(BASE+f"/jobs/{job['id']}/drafts",json=draft_body)).json()['id']==doc['id']
                    assert not any(term in doc['body'] for term in ('通读了','研读了','精读了','熟练掌握访谈','已完成访谈')),'Unsupported reading or completed-method claim'
                    assert not any(term in doc['body'] for term in ('随信','见附件','附上','未独立核实','未独立验证','未提供获奖')),'Internal audit or non-existent attachment leaked into email body'
                    assert not re.search(r'^#{1,3} ',doc['body'],re.MULTILINE),'Draft should read as a letter, not a sectioned report'
                else:
                    context=MentorContext(preparation_id=job['id'],discovery_id=discovery['id'],candidate_index=0,mentor_name=name,school=school,paper_ids=['P1'],source_refs=['DS1','W1'])
                    doc=materials.create(owners[0],DocumentWrite(kind='outreach',title='合成导师联系草稿',body='只用于合成部署检查，尚未发送。'),mentor_context=context,profile_revision=1,profile_hash=pinned['profile_hash']).model_dump(mode='json')
                assert (await client.get(BASE+f"/jobs/{job['id']}/drafts")).json()[0]['id']==doc['id']
                edited=await client.patch('/web-api/materials/documents/'+doc['id'],json={'expected_revision':doc['revision'],'title':doc['title'],'body':doc['body']+'\n合成人工核对补充。','reviewed':True});assert edited.status_code==200
                adopt={'request_id':str(uuid4()),'material_id':doc['id'],'material_revision':1,'confirmed':True}
                r=await client.post(BASE+f"/jobs/{job['id']}/application",json=adopt);assert r.status_code==201,r.text
                project=r.json();assert project['material_refs'][0]['revision']==1 and project['data']['contacts'][0]['kind']=='draft' and project['data']['cycle']==''
                assert (await client.post(BASE+f"/jobs/{job['id']}/application",json=adopt)).json()==project
                append={**adopt,'request_id':str(uuid4()),'material_revision':2,'project_id':project['id'],'expected_revision':1}
                r=await client.post(BASE+f"/jobs/{job['id']}/application",json=append);assert r.status_code==201 and len(r.json()['data']['contacts'])==2
                assert (await client.post(BASE+f"/jobs/{job['id']}/application",json=append)).json()['revision']==2
                await login(1)
                assert (await client.get(BASE+'/jobs')).json()==[]
                for suffix in ('','/drafts','/sources/'+job['sources'][0]['id']):assert (await client.get(BASE+'/jobs/'+job['id']+suffix)).status_code==404
                assert (await client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4())})).status_code==404
                assert (await client.post(BASE+f"/jobs/{job['id']}/drafts",json=draft_body)).status_code==404
                assert (await client.post(BASE+f"/jobs/{job['id']}/application",json=adopt)).status_code==404
                client.cookies.clear();assert (await client.get(BASE+'/jobs')).status_code==401
                print(json.dumps({'mentor_outreach_cloud_smoke':'passed','synthetic_student_only':True,'seeded_results':not with_model,'real_model':with_model,'public_profile_seed_fetches':seed_fetches,'account_isolation':True,'draft_version_handoff':True,'usage':{k:job['usage'].get(k,0)+doc.get('usage',{}).get(k,0) for k in ('search_requests','fetch_requests','metadata_requests','model_requests','total_tokens')},'preparation':job,'draft':doc},ensure_ascii=False),flush=True)
        finally:
            for owner in owners:
                for row in outreach.list(owner):
                    if row['status'] in ('queued','running'):outreach.action(owner,row['id'])
            deadline=monotonic()+95
            while any(j['status'] in ('queued','running') for owner in owners for j in outreach.list(owner)) and monotonic()<deadline:await asyncio.sleep(2)
            retained=[]
            for owner in owners:
                if any(j['status'] in ('queued','running') for j in outreach.list(owner)):retained.append(owner);continue
                for row in outreach.list(owner):outreach.delete(owner,row['id'])
                for row in materials.list(owner):materials.delete(owner,row.id)
                with materials.connection() as db:db.execute('DELETE FROM generations WHERE owner=?',(owner,))
                with applications.db() as db:
                    for table in ('application_projects','application_versions','application_requests','application_dismissals'):db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))
                with discoveries.db() as db:db.execute('DELETE FROM discovery_jobs WHERE owner=?',(owner,))
                with profiles.connection() as db:
                    for table in ('profiles','drafts','questionnaire_drafts','assist_calls'):db.execute('DELETE FROM '+table+' WHERE owner=?',(owner,))
            async with accounts.sessions() as session:
                for identifier,_,_ in identities:
                    if str(identifier) not in retained:
                        await session.execute(delete(AccessToken).where(AccessToken.user_id==identifier));await session.execute(delete(User).where(User.id==identifier))
                await session.commit()
            if retained:print(json.dumps({'cleanup_pending_for_synthetic':retained}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--model',action='store_true');parser.add_argument('--paper-url',default='')
    args=parser.parse_args();asyncio.run(run(args.model,args.paper_url))
