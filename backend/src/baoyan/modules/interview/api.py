from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query

from baoyan.model_api import ModelConfig, ModelError
from .schemas import Start, Action, Answer, Session, SessionSummary, Capabilities
from .store import Conflict, public


def create_router(store, profiles, materials, owner_dependency, enqueue, applications):
    router = APIRouter(prefix='/web-api/interview', tags=['interview'])
    from .guided import create_router as guided_router
    router.include_router(guided_router(store, materials, applications, owner_dependency))
    from .video import create_router as video_router
    router.include_router(video_router(store, owner_dependency, enqueue))
    from .question_bank import create_router as bank_router
    router.include_router(bank_router(store, owner_dependency))

    def require(owner, identifier):
        record = store.read(owner, identifier)
        if not record: raise HTTPException(404, detail={'code': 'INTERVIEW_NOT_FOUND'})
        return record

    def queued(result):
        record, identifier = result
        if not record: raise HTTPException(404, detail={'code': 'INTERVIEW_NOT_FOUND'})
        if identifier:
            try: enqueue(identifier)
            except Exception:
                store.finish(identifier, error='QUEUE_UNAVAILABLE')
                record = store.read(record['_owner'], record['id'])
        return public(record)

    from .preparation import create_router as preparation_router
    router.include_router(preparation_router(store, profiles, materials, owner_dependency, queued))

    @router.get('/capabilities', response_model=Capabilities)
    def capabilities(owner: str = Depends(owner_dependency)):
        try: ModelConfig.from_env(); ready = True
        except ModelError: ready = False
        return Capabilities(ready=ready)

    @router.get('/sessions', response_model=list[SessionSummary])
    def sessions(owner: str = Depends(owner_dependency), offset: int = Query(default=0, ge=0), limit: int = Query(default=50, ge=1, le=100)):
        return [SessionSummary(**{key: row[key] for key in SessionSummary.model_fields}) for row in store.list(owner, offset, limit)]

    @router.post('/sessions', response_model=Session, status_code=202)
    def start(payload: Start, owner: str = Depends(owner_dependency)):
        try:
            previous = store.replay(owner, payload)
            if previous: return public(previous)
            profile = profiles.read(owner, payload.profile_revision)
            if not profile: raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
            document = materials.read(owner, payload.material_id) if payload.material_id else None
            if payload.material_id and not document: raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
            if document and len(document.body) > 24000: raise HTTPException(422, detail={'code': 'INTERVIEW_MATERIAL_TOO_LARGE'})
            from .service import context
            import json
            if len(json.dumps([f.model_dump() for f in context({'_profile': profile.model_dump(mode='json'), '_material': document.model_dump(mode='json') if document else None})], ensure_ascii=False)) > 65000:
                raise HTTPException(422, detail={'code': 'INTERVIEW_CONTEXT_TOO_LARGE'})
            return queued(store.create(owner, payload, profile.model_dump(mode='json'), document.model_dump(mode='json') if document else None))
        except Conflict as error: raise HTTPException(409, detail={'code': str(error)}) from None

    @router.get('/sessions/{identifier}', response_model=Session)
    def session(identifier: UUID, owner: str = Depends(owner_dependency)):
        return public(require(owner, identifier))

    @router.post('/sessions/{identifier}/answers', response_model=Session, status_code=202)
    def answer(identifier: UUID, payload: Answer, owner: str = Depends(owner_dependency)):
        try: return queued(store.submit(owner, identifier, payload, 'answer'))
        except Conflict as error: raise HTTPException(409, detail={'code': str(error)}) from None

    @router.post('/sessions/{identifier}/finish', response_model=Session, status_code=202)
    def finish(identifier: UUID, payload: Action, owner: str = Depends(owner_dependency)):
        try: return queued(store.submit(owner, identifier, payload, 'finish'))
        except Conflict as error: raise HTTPException(409, detail={'code': str(error)}) from None

    @router.post('/sessions/{identifier}/{action}', response_model=Session)
    def state(identifier: UUID, action: Literal['pause', 'resume', 'retry', 'cancel'], payload: Action, owner: str = Depends(owner_dependency)):
        try: return queued(store.state(owner, identifier, payload, action))
        except Conflict as error: raise HTTPException(409, detail={'code': str(error)}) from None

    return router
