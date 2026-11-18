import hashlib
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from baoyan.web_sources import NativeSettings, WebError
from ..applications.schemas import Create, ProjectData, ProjectRead
from .schemas import Start, Job, Notice, NoticePage, WatchWrite, WatchEdit, Watch, Adopt, Capabilities, SourceSnapshot, Source, Phase
from .store import Conflict, public_job, public_notice, public_watch, dump
from .service import DOMAINS


def create_router(store,profiles,applications,owner_dependency,enqueue,user_dependency=None):
    router=APIRouter(prefix='/web-api/notices',tags=['official-notices'])
    from .bulletins import create_router as bulletin_router
    def unavailable_user():
        raise HTTPException(403,detail={'code':'ADMIN_REQUIRED'})
    router.include_router(bulletin_router(store,user_dependency or unavailable_user))
    from .following import create_router as following_router
    router.include_router(following_router(store, owner_dependency, enqueue))

    def profile(owner,revision):
        record=profiles.read(owner,revision) if revision else None
        if revision and not record:raise HTTPException(404,detail={'code':'PROFILE_NOT_FOUND'})
        return record.model_dump(mode='json') if record else None

    def require(owner,identifier,revision=None):
        record=store.notice(owner,identifier,revision)
        if not record:raise HTTPException(404,detail={'code':'NOTICE_NOT_FOUND'})
        return record

    def queued(job):
        try:enqueue(job['id'])
        except Exception:job.update(status='interrupted',stage='interrupted',error='QUEUE_UNAVAILABLE');store.save(job)
        return public_job(job)

    @router.get('/capabilities',response_model=Capabilities)
    def capabilities(owner:str=Depends(owner_dependency)):
        try:NativeSettings.from_env();ready=True
        except WebError:ready=False
        return Capabilities(ready=ready,domains=list(DOMAINS))

    @router.post('/jobs',response_model=Job,status_code=202)
    def start(payload:Start,owner:str=Depends(owner_dependency)):
        try:
            job,replay=store.create(owner,payload,profile(owner,payload.criteria.profile_revision))
            return public_job(job) if replay else queued(job)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None

    @router.get('/jobs',response_model=list[Job])
    def jobs(owner:str=Depends(owner_dependency)):return [public_job(j) for j in store.jobs(owner)]

    @router.get('/jobs/{identifier}',response_model=Job)
    def job(identifier:UUID,owner:str=Depends(owner_dependency)):
        result=store.get(identifier,owner)
        if not result:raise HTTPException(404,detail={'code':'NOTICE_JOB_NOT_FOUND'})
        return public_job(result)

    @router.get('/jobs/{identifier}/sources',response_model=list[Source])
    def job_sources(identifier:UUID,owner:str=Depends(owner_dependency)):
        result=store.get(identifier,owner)
        if not result:raise HTTPException(404,detail={'code':'NOTICE_JOB_NOT_FOUND'})
        return [{key:source[key] for key in Source.model_fields} for source in result['_state'].get('sources',{}).values()]

    @router.get('/jobs/{identifier}/sources/{index}',response_model=SourceSnapshot)
    def job_source(identifier:UUID,index:int,owner:str=Depends(owner_dependency)):
        result=store.get(identifier,owner)
        if not result:raise HTTPException(404,detail={'code':'NOTICE_JOB_NOT_FOUND'})
        sources=list(result['_state'].get('sources',{}).values())
        if index<0 or index>=len(sources):raise HTTPException(404,detail={'code':'SOURCE_NOT_FOUND'})
        return {key:sources[index][key] for key in SourceSnapshot.model_fields}

    @router.post('/jobs/{identifier}/cancel',response_model=Job)
    def cancel(identifier:UUID,owner:str=Depends(owner_dependency)):
        result=store.action(owner,identifier)
        if not result:raise HTTPException(404,detail={'code':'NOTICE_JOB_NOT_FOUND'})
        return public_job(result)

    @router.post('/jobs/{identifier}/resume',response_model=Job)
    def resume(identifier:UUID,owner:str=Depends(owner_dependency)):
        try:result=store.action(owner,identifier,True)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
        if not result:raise HTTPException(404,detail={'code':'NOTICE_JOB_NOT_FOUND'})
        return queued(result)

    @router.get('/records',response_model=NoticePage)
    def records(owner:str=Depends(owner_dependency),offset:int=Query(default=0,ge=0),limit:int=Query(default=30,ge=1,le=100),entry_year:int|None=Query(default=None,ge=2000,le=2100),include_unknown:bool=True,query:str=Query(default='',max_length=160),unread:bool=False,phase:Phase|None=None):
        return store.list(owner,offset=offset,limit=limit,entry_year=entry_year,include_unknown=include_unknown,query=query,unread=unread,phase=phase)

    @router.get('/records/{identifier}',response_model=Notice)
    def record(identifier:UUID,owner:str=Depends(owner_dependency)):return public_notice(require(owner,identifier))

    @router.get('/records/{identifier}/source',response_model=SourceSnapshot)
    def source(identifier:UUID,owner:str=Depends(owner_dependency),revision:int|None=Query(default=None,ge=1)):
        source=require(owner,identifier,revision)['source']
        return {key:source[key] for key in SourceSnapshot.model_fields}

    @router.get('/records/{identifier}/versions',response_model=list[Notice])
    def versions(identifier:UUID,owner:str=Depends(owner_dependency)):
        require(owner,identifier);return store.versions(owner,identifier)

    @router.post('/records/{identifier}/read',status_code=204)
    def read(identifier:UUID,owner:str=Depends(owner_dependency)):
        if not store.read_notice(owner,identifier):raise HTTPException(404,detail={'code':'NOTICE_NOT_FOUND'})

    @router.get('/watches',response_model=list[Watch])
    def watches(owner:str=Depends(owner_dependency)):return [public_watch(w) for w in store.watches(owner)]

    @router.post('/watches',response_model=Watch,status_code=201)
    def create_watch(payload:WatchWrite,owner:str=Depends(owner_dependency)):
        try:return public_watch(store.save_watch(owner,payload,profile(owner,payload.criteria.profile_revision)))
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None

    @router.patch('/watches/{identifier}',response_model=Watch)
    def edit_watch(identifier:UUID,payload:WatchEdit,owner:str=Depends(owner_dependency)):
        try:result=store.save_watch(owner,payload,profile(owner,payload.criteria.profile_revision),identifier)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
        if not result:raise HTTPException(404,detail={'code':'WATCH_NOT_FOUND'})
        return public_watch(result)

    @router.post('/records/{identifier}/application',response_model=ProjectRead,status_code=201)
    def adopt(identifier:UUID,payload:Adopt,owner:str=Depends(owner_dependency)):
        record=require(owner,identifier)
        fingerprint=hashlib.sha256(dump({'notice':str(identifier),'payload':payload.model_dump(mode='json')}).encode()).hexdigest()
        with store.db() as db:
            old=db.execute('SELECT * FROM notice_imports WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
        if old:
            if old['fingerprint']!=fingerprint:raise HTTPException(409,detail={'code':'NOTICE_REQUEST_CONFLICT'})
            if old['project_id']:return applications.read(owner,old['project_id'])
        if record['revision']!=payload.notice_revision:raise HTTPException(409,detail={'code':'NOTICE_REVISION_CHANGED'})
        selected=profiles.read(owner,payload.profile_revision) if payload.profile_revision else None
        if payload.profile_revision and not selected:raise HTTPException(404,detail={'code':'PROFILE_NOT_FOUND'})
        data=ProjectData(school=payload.school,department=payload.department,program=payload.program,profile_revision=payload.profile_revision,deadline=payload.deadline,
            cycle={'summer_camp':'夏令营','pre_admission':'预推免','september':'九月推免'}.get(record['data']['phase'],'其他'),source_url=record['source']['url'],
            notes=f"来源公告v{record['revision']}：{record['data']['title']}\n原文时间线索：{record['data'].get('deadline_quote') or '未提供'}\n本人已核对后保存，通知后续更新不会自动覆盖这份申请。")
        create=Create(request_id=payload.request_id,data=data)
        try:project=applications.write(owner,create,data,[],selected.profile_hash if selected else None)
        except Exception:raise HTTPException(409,detail={'code':'APPLICATION_IMPORT_FAILED'}) from None
        with store.db() as db:
            db.execute('INSERT OR IGNORE INTO notice_imports VALUES(?,?,?,?,?)',(owner,str(payload.request_id),fingerprint,str(project.id),dump(payload.model_dump(mode='json'))))
            current=store.notice(owner,identifier)
            current['imported_project']=str(project.id)
            db.execute('UPDATE notices SET body=? WHERE owner=? AND id=?',(dump(current),owner,str(identifier)))
        return project

    return router
