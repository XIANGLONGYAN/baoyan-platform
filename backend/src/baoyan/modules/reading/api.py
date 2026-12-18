import json
from uuid import UUID,uuid5,NAMESPACE_URL
from fastapi import APIRouter,Depends,HTTPException
from fastapi.responses import FileResponse
from ..materials.schemas import FileRead
from ..materials.documents import MAX_TEXT,filename
from .schemas import Start,Job,Unit,Review,Summarize,Export,FileInfo,Capabilities,XhsInfo
from .store import Conflict
from ..materials.store import GenerationState
from .service import file_bytes,info
from baoyan.model_api import ModelConfig,ModelError


def create_router(store,materials,tasks,owner_dependency,enqueue):
    router=APIRouter(prefix='/web-api/reading',tags=['reading'])
    def require(owner,identifier):
        job=store.get(identifier,owner)
        if not job:raise HTTPException(404,detail={'code':'READING_NOT_FOUND'})
        return job
    def file_source(owner,identifier):
        record=materials.file(owner,identifier)
        if not record:raise HTTPException(404,detail={'code':'FILE_NOT_FOUND'})
        source={'kind':'file','file_id':str(record.id),'title':record.filename,'media_type':record.media_type,'sha256':record.sha256}
        try:count,label=info(record,file_bytes(materials,source))
        except Exception:raise HTTPException(422,detail={'code':'READING_FORMAT_UNSUPPORTED'}) from None
        source.update(total_units=count,unit_name=label);return source
    def xhs_source(owner,task_id,note_id):
        task=tasks.get(task_id,owner)
        if not task:raise HTTPException(404,detail={'code':'SOURCE_NOT_FOUND'})
        source=next((s for s in task.result.sources if s.note_id==note_id),None)
        if not source:raise HTTPException(404,detail={'code':'SOURCE_NOT_FOUND'})
        return {'kind':'xhs','title':source.title,'source_url':source.source_url,'image_urls':list(source.image_urls),'total_units':len(source.image_urls),'unit_name':'笔记图片','text':source.text or ''}
    def queued(job):
        try:enqueue(job['id'])
        except Exception:job=store.progress(job['id'],status='interrupted',stage='interrupted',error='QUEUE_UNAVAILABLE')
        return store.public(job)
    @router.get('/capabilities',response_model=Capabilities)
    def capabilities(owner:str=Depends(owner_dependency)):
        try:ModelConfig.from_env();ready=True
        except ModelError:ready=False
        return Capabilities(ready=ready)
    @router.get('/files/{identifier}/info',response_model=FileInfo)
    def inspect_file(identifier:UUID,owner:str=Depends(owner_dependency)):
        source=file_source(owner,identifier);return FileInfo(id=identifier,title=source['title'],media_type=source['media_type'],total_units=source['total_units'],unit_name=source['unit_name'],supported=True)
    @router.get('/xhs/{task_id}/{note_id}',response_model=XhsInfo)
    def inspect_xhs(task_id:str,note_id:str,owner:str=Depends(owner_dependency)):
        source=xhs_source(owner,task_id,note_id);return {k:source[k] for k in ('title','source_url','total_units','unit_name')}
    @router.post('/jobs',response_model=Job,status_code=202)
    def start(payload:Start,owner:str=Depends(owner_dependency)):
        try:
            old=store.replay(owner,payload)
            if old:return store.public(old)
            source=file_source(owner,payload.file_id) if payload.source_kind=='file' else xhs_source(owner,payload.task_id,payload.note_id)
            if any(n>source['total_units'] for n in payload.indices):raise HTTPException(422,detail={'code':'READING_PAGE_RANGE'})
            job,replay=store.create(owner,payload,source);return store.public(job) if replay else queued(job)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.get('/jobs',response_model=list[Job])
    def jobs(owner:str=Depends(owner_dependency)):return [store.public(j) for j in store.list(owner)]
    @router.get('/jobs/{identifier}',response_model=Job)
    def get(identifier:UUID,owner:str=Depends(owner_dependency)):return store.public(require(owner,identifier))
    @router.post('/jobs/{identifier}/cancel',response_model=Job)
    def cancel(identifier:UUID,owner:str=Depends(owner_dependency)):
        require(owner,identifier);return store.public(store.action(owner,identifier))
    @router.post('/jobs/{identifier}/resume',response_model=Job)
    def resume(identifier:UUID,owner:str=Depends(owner_dependency)):
        require(owner,identifier)
        try:return queued(store.action(owner,identifier,True))
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.post('/jobs/{identifier}/retry-units',response_model=Job)
    def retry_units(identifier:UUID,owner:str=Depends(owner_dependency)):
        require(owner,identifier)
        try:return queued(store.action(owner,identifier,True,True))
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.delete('/jobs/{identifier}',status_code=204)
    def delete(identifier:UUID,owner:str=Depends(owner_dependency)):
        try:
            if not store.delete(owner,identifier):raise HTTPException(404,detail={'code':'READING_NOT_FOUND'})
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.get('/units/{identifier}/image')
    def image(identifier:UUID,owner:str=Depends(owner_dependency)):
        unit=store.unit(owner,identifier)
        if not unit:raise HTTPException(404,detail={'code':'READING_NOT_FOUND'})
        path=store.folder(unit[0])/(str(identifier)+'.jpg')
        if not unit[1]['image_ready'] or not path.is_file() or path.is_symlink():raise HTTPException(404,detail={'code':'IMAGE_NOT_READY'})
        return FileResponse(path,media_type='image/jpeg')
    @router.patch('/units/{identifier}',response_model=Unit)
    def review(identifier:UUID,payload:Review,owner:str=Depends(owner_dependency)):
        try:
            unit=store.review(owner,identifier,payload)
            if not unit:raise HTTPException(404,detail={'code':'READING_NOT_FOUND'})
            return unit
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.post('/jobs/{identifier}/summary',response_model=Job,status_code=202)
    def summarize(identifier:UUID,payload:Summarize,owner:str=Depends(owner_dependency)):
        require(owner,identifier)
        try:
            job,replay=store.summarize(owner,identifier,payload);return store.public(job) if replay else queued(job)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.post('/jobs/{identifier}/text-file',response_model=FileRead,status_code=201)
    def export(identifier:UUID,payload:Export,owner:str=Depends(owner_dependency)):
        job=require(owner,identifier);fingerprint=store._fingerprint(payload,identifier)
        with store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            receipt=db.execute('SELECT * FROM reading_actions WHERE owner=? AND request_id=?',(owner,str(payload.request_id))).fetchone()
            if receipt:
                if receipt['fingerprint']!=fingerprint or receipt['kind']!='export':raise HTTPException(409,detail={'code':'READING_REQUEST_CONFLICT'})
                if receipt['result_id']:
                    file=materials.file(owner,receipt['result_id'])
                    if not file:raise HTTPException(404,detail={'code':'READING_EXPORT_REMOVED'})
                    return file
            file_id=uuid5(NAMESPACE_URL,'yanlu-reading:'+owner+':'+str(payload.request_id))
            if receipt:
                existing=materials.file(owner,file_id)
                if existing:
                    db.execute('UPDATE reading_actions SET result_id=? WHERE owner=? AND request_id=?',(str(existing.id),owner,str(payload.request_id)));return existing
            job=json.loads(db.execute('SELECT body FROM reading_jobs WHERE owner=? AND id=?',(owner,str(identifier))).fetchone()[0])
            if job['revision']!=payload.expected_revision:raise HTTPException(409,detail={'code':'READING_REVISION_CONFLICT'})
            if job['status'] in ('queued','running'):raise HTTPException(409,detail={'code':'READING_BUSY'})
            units=[json.loads(r[0]) for r in db.execute('SELECT body FROM reading_units WHERE owner=? AND job_id=? ORDER BY rowid',(owner,str(identifier)))]
            parts=[f"【识别稿，需对照原图核对】{job['title']}\n本次选择{len(units)}/{job['total_units']}页图，未选择部分未读取。"]
            for unit in units:
                text=unit['corrected_text'] if unit['corrected_text'] is not None else unit['text']
                parts.append(f"\n## {unit['label']} · {'本人已核对' if unit['reviewed'] else '模型识别，未核对'}\n{text or '未取得可读文字'}")
            text='\n'.join(parts)
            if not any((u['corrected_text'] if u['corrected_text'] is not None else u['text']).strip() for u in units):raise HTTPException(409,detail={'code':'READING_NO_TEXT'})
            db.execute('INSERT OR IGNORE INTO reading_actions VALUES(?,?,?,?,?,?)',(owner,str(payload.request_id),fingerprint,'export',str(identifier),None))
        file_id=uuid5(NAMESPACE_URL,'yanlu-reading:'+owner+':'+str(payload.request_id))
        try:
            file=materials.add_file(owner,filename(job['title']+'.识别稿.txt'),'text/plain',text.encode(),text[:MAX_TEXT],'模型识别或人工修订稿，请对照原图核对；不自动确认学生事实。'+('材料提取区仅保留前45000字，全文见文件下载。' if len(text)>MAX_TEXT else ''),identifier=file_id)
        except GenerationState as error:
            raise HTTPException(413 if error.code == 'FILE_STORAGE_LIMIT' else 409, detail={'code': error.code}) from None
        with store.db() as db:db.execute('UPDATE reading_actions SET result_id=? WHERE owner=? AND request_id=?',(str(file.id),owner,str(payload.request_id)))
        return file
    return router
