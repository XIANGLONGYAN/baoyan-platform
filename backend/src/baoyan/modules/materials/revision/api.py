import hashlib
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from ...profile_intake.context import profile_facts
from ..schemas import DocumentRead,DocumentWrite,RevisionContext,FileOrigin
from ..store import Conflict as MaterialConflict,GenerationState
from .schemas import Start,Job,Choice,Apply,Preview,History,Import,SourceInfo
from .store import Conflict,dump
from . import service


def create_router(store,materials,profiles,owner_dependency,enqueue):
    router=APIRouter(prefix='/web-api/resume-review',tags=['resume-review'])
    def require(owner,identifier):
        job=store.get(identifier,owner)
        if not job:raise HTTPException(404,detail={'code':'REVISION_NOT_FOUND'})
        return job
    def queued(job):
        try:enqueue(job['id'])
        except Exception:job.update(status='interrupted',stage='interrupted',error='QUEUE_UNAVAILABLE');store.save(job)
        return store.public(job)
    def failure(error):
        if isinstance(error,MaterialConflict):return HTTPException(409,detail={'code':'DOCUMENT_REVISION_CONFLICT'})
        if isinstance(error,GenerationState):return HTTPException(404 if error.code=='DOCUMENT_NOT_FOUND' else 409,detail={'code':error.code})
        return HTTPException(409,detail={'code':str(error)})
    @router.post('/import',response_model=DocumentRead,status_code=201)
    def import_file(payload:Import,owner:str=Depends(owner_dependency)):
        fingerprint=hashlib.sha256(dump({'operation':'resume-import','body':payload.model_dump(mode='json')}).encode()).hexdigest()
        try:
            old=materials.commit_replay(owner,payload.request_id,fingerprint)
            if old:return old
            file=materials.file(owner,payload.file_id)
            if not file:raise HTTPException(404,detail={'code':'FILE_NOT_FOUND'})
            if not file.text.strip():raise HTTPException(422,detail={'code':'FILE_TEXT_UNAVAILABLE'})
            if len(file.text)>40000:raise HTTPException(422,detail={'code':'REVISION_SOURCE_TOO_LARGE'})
            origin=FileOrigin(file_id=file.id,filename=file.filename,sha256=file.sha256,warning=file.parse_warning)
            return materials.commit(owner,payload.request_id,fingerprint,DocumentWrite(kind='resume',title=payload.title,body=file.text),metadata={'file_origin':origin})
        except (MaterialConflict,GenerationState) as error:raise failure(error) from None
    @router.get('/sources/{identifier}',response_model=SourceInfo)
    def inspect_source(identifier:UUID,revision:int=Query(ge=1),owner:str=Depends(owner_dependency)):
        document=materials.read(owner,identifier,revision)
        if not document:raise HTTPException(404,detail={'code':'DOCUMENT_NOT_FOUND'})
        if document.kind!='resume':raise HTTPException(422,detail={'code':'REVISION_RESUME_REQUIRED'})
        return SourceInfo(document=document,blocks=service.blocks(document.body))
    @router.post('/jobs',response_model=Job,status_code=202)
    def create(payload:Start,owner:str=Depends(owner_dependency)):
        try:
            old=store.replay(owner,payload)
            if old:return store.public(old)
            source=materials.read(owner,payload.document_id,payload.document_revision)
            if not source:raise HTTPException(404,detail={'code':'DOCUMENT_NOT_FOUND'})
            if source.kind!='resume':raise HTTPException(422,detail={'code':'REVISION_RESUME_REQUIRED'})
            profile=profiles.read(owner,payload.profile_revision)
            if not profile:raise HTTPException(404,detail={'code':'PROFILE_NOT_FOUND'})
            blocks=service.blocks(source.body)
            if not blocks or len(blocks)>160:raise HTTPException(422,detail={'code':'REVISION_SOURCE_TOO_LARGE'})
            if any(i>len(blocks) for i in payload.block_ids):raise HTTPException(422,detail={'code':'REVISION_BLOCK_RANGE'})
            evidence=service.evidence_for(profile_facts(profile),source,blocks)
            if len(dump([e.model_dump() for e in evidence]))+len(source.body)>100000:raise HTTPException(422,detail={'code':'MATERIAL_CONTEXT_TOO_LARGE'})
            job,replay=store.create(owner,payload,source.model_dump(mode='json'),profile.model_dump(mode='json'),blocks,[e.model_dump() for e in evidence])
            return store.public(job) if replay else queued(job)
        except Conflict as error:raise failure(error) from None
    @router.get('/jobs',response_model=list[History])
    def history(owner:str=Depends(owner_dependency)):
        return [History(id=j['id'],title=j['title'],source_revision=j['request']['document_revision'],revision=j['revision'],status=j['status'],created_at=j['created_at']) for j in store.list(owner)]
    @router.get('/jobs/{identifier}',response_model=Job)
    def get(identifier:UUID,owner:str=Depends(owner_dependency)):return store.public(require(owner,identifier))
    @router.post('/jobs/{identifier}/cancel',response_model=Job)
    def cancel(identifier:UUID,owner:str=Depends(owner_dependency)):
        require(owner,identifier);return store.public(store.action(owner,identifier))
    @router.post('/jobs/{identifier}/resume',response_model=Job)
    def resume(identifier:UUID,owner:str=Depends(owner_dependency)):
        require(owner,identifier)
        try:return queued(store.action(owner,identifier,True))
        except Conflict as error:raise failure(error) from None
    @router.patch('/jobs/{identifier}/suggestions/{suggestion_id}',response_model=Job)
    def choice(identifier:UUID,suggestion_id:UUID,payload:Choice,owner:str=Depends(owner_dependency)):
        require(owner,identifier)
        try:
            row=store.choice(owner,identifier,suggestion_id,payload)
            if not row:raise HTTPException(404,detail={'code':'REVISION_SUGGESTION_NOT_FOUND'})
            return store.public(row)
        except Conflict as error:raise failure(error) from None
    @router.get('/jobs/{identifier}/preview',response_model=Preview)
    def preview(identifier:UUID,owner:str=Depends(owner_dependency)):
        try:return service.preview(require(owner,identifier))
        except Conflict as error:raise failure(error) from None
    @router.post('/jobs/{identifier}/apply',response_model=DocumentRead)
    def apply(identifier:UUID,payload:Apply,owner:str=Depends(owner_dependency)):
        require(owner,identifier)
        def frozen(job):
            result=service.preview(job)
            if not result.accepted_ids:raise Conflict('REVISION_NOTHING_ACCEPTED')
            context=RevisionContext(review_id=identifier,source_document_id=job['request']['document_id'],source_revision=job['request']['document_revision'],choice_revision=job['revision'],accepted_ids=[str(i) for i in result.accepted_ids],manual_ids=[str(i) for i in result.manual_ids],mode=payload.mode)
            return {'body':result.body,'title':payload.title,'context':context.model_dump(mode='json'),'profile_revision':job['request']['profile_revision'],'profile_hash':job['profile_hash'],'evidence':job['evidence'],'model':job.get('_model'),'requirements':job['request']['requirements'],'language':job['request']['language'],'file_origin':job['_source'].get('file_origin'),'questions':job['questions'],'basis_ids':sorted({b['evidence_id'] for suggestion in job['suggestions'] if suggestion['decision']=='accepted' for b in suggestion['basis']})}
        try:
            data=store.freeze(owner,identifier,payload,frozen)
            fingerprint=hashlib.sha256(dump({'operation':'resume-review-apply','request':payload.model_dump(mode='json'),'review':str(identifier),'frozen':data}).encode()).hexdigest()
            metadata={'profile_revision':data['profile_revision'],'profile_hash':data['profile_hash'],'evidence':data['evidence'],'evidence_ids':data['basis_ids'],'model':data['model'],'requirements':data['requirements'],'language':data['language'],'generation_version':'material-review.v1','usage':{},'revision_context':RevisionContext.model_validate(data['context']),'file_origin':FileOrigin.model_validate(data['file_origin']) if data['file_origin'] else None,'missing_information':(['本版本由本人逐条选择或手工修订，不代表原文及全部事实已自动验证。']+data['questions'])[:25]}
            return materials.commit(owner,payload.request_id,fingerprint,DocumentWrite(kind='resume',title=data['title'],body=data['body']),identifier=data['context']['source_document_id'] if payload.mode=='new_version' else None,expected_revision=data['context']['source_revision'],metadata=metadata)
        except (Conflict,MaterialConflict,GenerationState) as error:raise failure(error) from None
    @router.delete('/jobs/{identifier}',status_code=204)
    def delete(identifier:UUID,owner:str=Depends(owner_dependency)):
        try:
            if not store.delete(owner,identifier):raise HTTPException(404,detail={'code':'REVISION_NOT_FOUND'})
        except Conflict as error:raise failure(error) from None
    return router
