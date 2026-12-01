"""Disposable HTTPS reading verification. Default has no model calls.

--model reads one synthetic PNG, one image-only PDF, and summarizes the PNG.
Optional --xhs-source contains a public SourceRecord (not a cookie or account).
"""
import argparse
import asyncio
from io import BytesIO
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import secrets
from time import monotonic
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from PIL import Image, ImageChops, ImageDraw, ImageFont, ImageStat
from reportlab.pdfgen.canvas import Canvas
from reportlab.lib.utils import ImageReader
from sqlalchemy import delete
from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.reading.store import ReadingStore
from baoyan.modules.reading.schemas import Start
from baoyan.modules.reading import images
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from baoyan.modules.xiaohongshu.schemas import ResearchRequest, ResearchResult, SourceRecord

ORIGIN='https://yanluai.cn'
HEADERS={'Origin':ORIGIN,'X-Workspace-Client':'web'}
BASE='/web-api/reading'
TEXT='合成OCR能力验证（非真实公告）\n报名截止：2027年7月2日 17:30\n研究生入学年份：2028\n方法意向：访谈研究，尚未开展访谈'


def fixtures():
    import baoyan.modules.materials.documents as documents
    image=Image.new('RGB',(1100,380),'white')
    font=ImageFont.truetype(str(Path(documents.__file__).with_name('fonts')/'YanluMaterialSans-Regular.ttf'),34)
    draw=ImageDraw.Draw(image)
    for index,line in enumerate(TEXT.splitlines()):draw.text((35,30+index*75),line,font=font,fill='black')
    output=BytesIO();image.save(output,format='PNG');image.close();png=output.getvalue()
    output=BytesIO();canvas=Canvas(output,pagesize=(660,270));canvas.drawImage(ImageReader(BytesIO(png)),0,21,width=660,height=228);canvas.showPage();canvas.save()
    return [('合成文字图.png',png,'image/png'),('合成扫描页.pdf',output.getvalue(),'application/pdf')]


async def run(with_model,xhs_source=None):
    if os.geteuid()!=0:raise RuntimeError('Run as the project deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            name,value=line.split('=',1);os.environ[name.strip()]=value
    public_source=SourceRecord.model_validate_json(Path(xhs_source).read_text()) if xhs_source else None
    if public_source and not with_model:raise ValueError('--xhs-source requires --model')
    user=pwd.getpwnam('yanluai');os.initgroups(user.pw_name,user.pw_gid);os.setgid(user.pw_gid);os.setuid(user.pw_uid)
    root=Path(os.environ['XHS_APP_DATA_DIR']);accounts=Accounts(AccountSettings.from_env())
    store=ReadingStore(root/'reading');materials=MaterialStore(root/'materials');tasks=TaskStore(Settings.from_env().database)
    identities=[(uuid4(),f'reading-smoke-{uuid4().hex}@example.com',secrets.token_urlsafe(32)) for _ in range(2)]
    owners=[str(row[0]) for row in identities];model_runs=[];all_files=[];source_task=None
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier,email,password in identities:
                    session.add(User(id=identifier,email=email,display_name='合成图文部署验收',hashed_password=PasswordHelper().hash(password),is_active=True,is_verified=True,is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN,headers=HEADERS,timeout=45) as client:
                async def login(index):
                    r=await client.post('/web-api/auth/login',data={'username':identities[index][1],'password':identities[index][2]});assert r.status_code==204,'Synthetic login failed'
                async def wait(identifier):
                    deadline=monotonic()+500
                    while monotonic()<deadline:
                        r=await client.get(BASE+'/jobs/'+identifier);assert r.status_code==200
                        job=r.json()
                        if job['status'] not in ('queued','running'):return job
                        await asyncio.sleep(2)
                    raise AssertionError('Reading job still active')
                await login(0)
                assert (await client.get('/reading')).status_code==200
                r=await client.get(BASE+'/capabilities');assert r.status_code==200 and r.headers['cache-control']=='no-store'
                if with_model:assert r.json()['ready'],'Existing model unavailable'
                for name,raw,media in fixtures():
                    r=await client.post('/web-api/materials/files',files={'file':(name,raw,media)});assert r.status_code==201,r.text
                    file=r.json();all_files.append(file['id']);assert file['text']=='','Synthetic PDF must contain images only'
                    r=await client.get(BASE+f"/files/{file['id']}/info");assert r.status_code==200 and r.json()['total_units']==1
                    body={'source_kind':'file','file_id':file['id'],'indices':[1],'request_id':str(uuid4())}
                    if with_model:
                        r=await client.post(BASE+'/jobs',json=body);assert r.status_code==202,r.text
                        job=await wait(r.json()['id']);model_runs.append(job)
                        if job['status']!='succeeded':print(json.dumps({'failed_reading_job':job},ensure_ascii=False),flush=True)
                        assert job['status']=='succeeded' and job['usage']['model_requests']==1,'Actual OCR failed'
                        text=job['units'][0]['text'];normalized=re.sub(r'\s+','',text)
                        assert all(token in normalized for token in ('2027','2028','访谈')) and re.search(r'17[:：]30',normalized),'Dates were not read'
                        assert any(token in normalized for token in ('尚未','未开展')),'Negation was lost'
                    else:
                        # Clearly synthetic seed, never enqueue a paid OCR request in default deployment checks.
                        record=materials.file(owners[0],file['id'])
                        source={'kind':'file','file_id':file['id'],'title':name,'sha256':record.sha256,'media_type':media,'total_units':1,'unit_name':'页图'}
                        seeded,_=store.create(owners[0],Start.model_validate(body),source);unit=store.units(seeded['id'],owners[0])[0]
                        image=images.decode(raw) if media.startswith('image') else images.pdf_page(raw,1)
                        try:pieces,preview,size,resized=images.tiles(image)
                        finally:image.close()
                        store.save_artifact(seeded['id'],unit['id']+'.jpg',preview)
                        store.update_unit(owners[0],unit['id'],status='succeeded',text=TEXT,image_ready=True,width=size[0],height=size[1],tiles=len(pieces),image_sha256=record.sha256)
                        store.progress(seeded['id'],status='succeeded',stage='synthetic-check')
                        job=store.public(store.get(seeded['id'])).model_dump(mode='json')
                    assert (await client.post(BASE+'/jobs',json=body)).json()['id']==job['id'],'Start replay changed job'
                    unit=job['units'][0];r=await client.get(BASE+f"/units/{unit['id']}/image");assert r.status_code==200 and r.content.startswith(b'\xff\xd8') and r.headers['cache-control']=='no-store'
                    if with_model and media=='image/png':
                        r=await client.post(BASE+f"/jobs/{job['id']}/summary",json={'request_id':str(uuid4()),'expected_revision':job['revision'],'question':'分别列出报名截止、入学年份和访谈完成状态，保留原文引用。'});assert r.status_code==202,r.text
                        job=await wait(job['id']);model_runs.append({'phase':'summary',**job})
                        if job['status']!='succeeded':print(json.dumps({'failed_summary_job':job},ensure_ascii=False),flush=True)
                        assert job['status']=='succeeded' and job['summary'] and job['summary']['citations'],'Actual summary failed'
                    correction=unit['text']+'\n合成人工核对：未开展访谈。'
                    r=await client.patch(BASE+f"/units/{unit['id']}",json={'expected_revision':unit['revision'],'corrected_text':correction,'reviewed':True});assert r.status_code==200,r.text
                    r=await client.get(BASE+'/jobs/'+job['id']);job=r.json();assert job['summary'] is None and job['units'][0]['text']==unit['text'] and job['units'][0]['corrected_text']==correction
                    body_export={'request_id':str(uuid4()),'expected_revision':job['revision']}
                    r=await client.post(BASE+f"/jobs/{job['id']}/text-file",json=body_export);assert r.status_code==201,r.text
                    exported=r.json();all_files.append(exported['id']);assert correction in exported['text'] and '本人已核对' in exported['text']
                    assert (await client.post(BASE+f"/jobs/{job['id']}/text-file",json=body_export)).json()['id']==exported['id']
                    downloaded=await client.get(f"/web-api/materials/files/{file['id']}/download")
                    assert downloaded.status_code==200,'Source download failed'
                    assert len(downloaded.content)==file['bytes'],'Stored download size changed'
                    assert hashlib.sha256(downloaded.content).hexdigest()==file['sha256'],'Stored download hash changed'
                    if media.startswith('image/'):
                        # Uploads intentionally become metadata-free JPEGs; verify the
                        # stored file and visible fixture instead of original PNG bytes.
                        with Image.open(BytesIO(downloaded.content)) as actual, Image.open(BytesIO(raw)) as original:
                            assert actual.format=='JPEG' and not actual.getexif(),'Image normalization was not applied'
                            assert actual.size==original.size==(file['width'],file['height']),'Image dimensions changed'
                            difference=ImageChops.difference(actual.convert('RGB'),original.convert('RGB'))
                            assert max(ImageStat.Stat(difference).mean)<5,'Synthetic image content changed'
                    else:
                        assert downloaded.content==raw,'Original PDF bytes changed'
                if public_source:
                    source_task,_=tasks.create(ResearchRequest(mode='collect',keywords=['公开竞品图文验收']),owners[0]);tasks.finish(source_task.id,'succeeded',ResearchResult(sources=[public_source]))
                    r=await client.post(BASE+'/jobs',json={'request_id':str(uuid4()),'source_kind':'xhs','task_id':source_task.id,'note_id':public_source.note_id,'indices':[1]});assert r.status_code==202,r.text
                    xhs_job=await wait(r.json()['id']);model_runs.append({'phase':'xhs',**xhs_job})
                    if xhs_job['status']!='succeeded':print(json.dumps({'failed_xhs_reading':xhs_job},ensure_ascii=False),flush=True)
                    assert xhs_job['status']=='succeeded' and xhs_job['units'][0]['image_ready'] and xhs_job['units'][0]['text'],'Actual XHS image read failed'
                    assert not tasks.get(source_task.id,owners[0]).result.sources[0].images_read,'Original task was rewritten'
                await login(1)
                assert (await client.get(BASE+'/jobs')).json()==[]
                for suffix in ('','/resume','/retry-units','/cancel'):
                    r=await client.request('GET' if not suffix else 'POST',BASE+'/jobs/'+job['id']+suffix,headers={'X-User-Id':owners[0]});assert r.status_code==404
                for path in (f"/files/{file['id']}/info",f"/units/{unit['id']}/image"):
                    assert (await client.get(BASE+path)).status_code==404
                assert (await client.post(BASE+'/jobs',json={**body,'request_id':str(uuid4())})).status_code==404
                assert (await client.patch(BASE+f"/units/{unit['id']}",json={'expected_revision':1,'corrected_text':'越权','reviewed':True})).status_code==404
                client.cookies.clear();assert (await client.get(BASE+'/jobs')).status_code==401
                # Summaries share cumulative usage with their job; count the latest snapshot per ID once.
                latest={j['id']:j for j in model_runs}
                print(json.dumps({'reading_cloud_smoke':'passed','synthetic_files_only':True,'seeded_results':not with_model,'real_model':with_model,'real_xhs_image':bool(public_source),'account_isolation':True,'review_export_replay':True,'usage':{k:sum(j['usage'].get(k,0) for j in latest.values()) for k in ('model_requests','total_tokens')},'model_runs':model_runs},ensure_ascii=False),flush=True)
        finally:
            for owner in owners:
                for job in store.list(owner):
                    if job['status'] in ('queued','running'):store.action(owner,job['id'])
            deadline=monotonic()+95
            while any(j['status'] in ('queued','running') for owner in owners for j in store.list(owner)) and monotonic()<deadline:await asyncio.sleep(2)
            retained=[]
            for owner in owners:
                if any(j['status'] in ('queued','running') for j in store.list(owner)):retained.append(owner);continue
                for job in store.list(owner):store.delete(owner,job['id'])
                for file in materials.files(owner):materials.delete_file(owner,file.id)
                with tasks._connection() as db:db.execute('DELETE FROM research_tasks WHERE owner_id=?',(owner,))
            async with accounts.sessions() as session:
                for identifier,_,_ in identities:
                    if str(identifier) not in retained:
                        await session.execute(delete(AccessToken).where(AccessToken.user_id==identifier));await session.execute(delete(User).where(User.id==identifier))
                await session.commit()
            if retained:print(json.dumps({'cleanup_pending_for_synthetic':retained}),flush=True)


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--model',action='store_true');parser.add_argument('--xhs-source',type=Path)
    args=parser.parse_args();asyncio.run(run(args.model,args.xhs_source))
