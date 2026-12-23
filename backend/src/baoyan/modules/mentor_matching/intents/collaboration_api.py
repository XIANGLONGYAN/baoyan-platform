from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException
from baoyan.web_sources import NativeSettings,WebError
from ..discovery import SourceSnapshot
from .collaboration_schemas import NetworkConfirm,NetworkJob,NetworkStart
from .store import Conflict


def create_router(store,intents,owner_dependency,enqueue):
    router=APIRouter()
    def require(owner,intent_id,job_id=None):
        if not intents.get(owner,intent_id):raise HTTPException(404,detail={'code':'INTENT_NOT_FOUND'})
        if job_id is None:return
        job=store.get(job_id,owner)
        if not job or job['intent_id']!=str(intent_id):raise HTTPException(404,detail={'code':'NETWORK_NOT_FOUND'})
        return job
    def dispatch(job):
        try:enqueue(job['id'])
        except Exception:
            job.update(status='failed',stage='stopped',error='NETWORK_QUEUE_UNAVAILABLE');store.save(job)
        return store.public(job)
    @router.get('/{intent_id}/collaboration-network',response_model=list[NetworkJob])
    def listing(intent_id:UUID,owner:str=Depends(owner_dependency)):
        require(owner,intent_id);return [store.public(j) for j in store.listing(owner,intent_id)]
    @router.post('/{intent_id}/collaboration-network',response_model=NetworkJob,status_code=202)
    def create(intent_id:UUID,payload:NetworkStart,owner:str=Depends(owner_dependency)):
        require(owner,intent_id)
        try:
            NativeSettings.from_env()
            job,replay=store.create(owner,intent_id,payload)
            if job is None:raise HTTPException(404,detail={'code':'INTENT_NOT_FOUND'})
            return store.public(job) if replay else dispatch(job)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
        except WebError as error:raise HTTPException(503,detail={'code':error.code}) from None
    @router.get('/{intent_id}/collaboration-network/{job_id}',response_model=NetworkJob)
    def read(intent_id:UUID,job_id:UUID,owner:str=Depends(owner_dependency)):
        return store.public(require(owner,intent_id,job_id))
    @router.post('/{intent_id}/collaboration-network/{job_id}/confirm',response_model=NetworkJob)
    def confirm(intent_id:UUID,job_id:UUID,payload:NetworkConfirm,owner:str=Depends(owner_dependency)):
        require(owner,intent_id,job_id)
        try:
            job=store.confirm(owner,job_id,payload.decision,payload.author_id)
            return dispatch(job) if payload.decision=='confirm' else store.public(job)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.post('/{intent_id}/collaboration-network/{job_id}/{action}',response_model=NetworkJob)
    def action(intent_id:UUID,job_id:UUID,action:str,owner:str=Depends(owner_dependency)):
        if action not in ('cancel','resume'):raise HTTPException(404)
        require(owner,intent_id,job_id)
        try:
            job=store.action(owner,job_id,resume=action=='resume')
            return dispatch(job) if action=='resume' else store.public(job)
        except Conflict as error:raise HTTPException(409,detail={'code':str(error)}) from None
    @router.get('/{intent_id}/collaboration-network/{job_id}/sources/{source_id}',response_model=SourceSnapshot)
    def source(intent_id:UUID,job_id:UUID,source_id:str,owner:str=Depends(owner_dependency)):
        job=require(owner,intent_id,job_id);s=next((s for s in job['sources'] if s['id']==source_id),None)
        if not s:raise HTTPException(404,detail={'code':'NETWORK_SOURCE_NOT_FOUND'})
        return SourceSnapshot(**s)
    return router
