from typing import Annotated, Literal
from uuid import UUID
from fastapi import APIRouter, Depends, HTTPException, Query
from .schemas import Create, Edit, ProjectRead, ProjectPage, Version, MaterialReference, ReminderPage, Compare
from .store import Conflict


def create_router(store, profiles, materials, owner_dependency):
    router = APIRouter(prefix='/web-api/applications', tags=['applications'])

    def require(owner, identifier, revision=None):
        record = store.read(owner, identifier, revision)
        if not record: raise HTTPException(404, detail={'code': 'APPLICATION_NOT_FOUND'})
        return record

    def bind(owner, data):
        data = data.model_copy(deep=True)
        profile = profiles.read(owner, data.profile_revision) if data.profile_revision else None
        if data.profile_revision and not profile: raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
        refs = []
        for item in data.checklist:
            if item.material_id:
                document = materials.read(owner, item.material_id, item.material_revision)
                if not document: raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
                item.material_revision = document.revision
                refs.append(MaterialReference(item_id=item.id, material_id=document.id, revision=document.revision, title=document.title))
        return data, refs, profile.profile_hash if profile else None

    @router.get('/projects', response_model=ProjectPage)
    def projects(owner: str = Depends(owner_dependency), offset: int = Query(default=0, ge=0), limit: int = Query(default=100, ge=1, le=100),
                 scope: Literal['active', 'archived', 'all'] = 'active', query: str = Query(default='', max_length=160)):
        return store.list(owner, offset=offset, limit=limit, archived={'active': False, 'archived': True, 'all': None}[scope], query=query)

    @router.post('/projects', response_model=ProjectRead, status_code=201)
    def create(payload: Create, owner: str = Depends(owner_dependency)):
        try:
            replay = store.replay(owner, payload)
            if replay: return replay
            return store.write(owner, payload, *bind(owner, payload.data))
        except Conflict as error: raise HTTPException(409, detail={'code': str(error)}) from None

    @router.get('/compare', response_model=Compare)
    def compare(ids: Annotated[list[UUID], Query(min_length=2, max_length=6)], owner: str = Depends(owner_dependency)):
        if len(set(ids)) != len(ids): raise HTTPException(422, detail={'code': 'COMPARE_DISTINCT_PROJECTS_REQUIRED'})
        records = [require(owner, identifier) for identifier in ids]
        if any(r.data.offer is None for r in records): raise HTTPException(422, detail={'code': 'OFFER_REQUIRED'})
        return Compare(projects=records)

    @router.get('/reminders', response_model=ReminderPage)
    def reminders(owner: str = Depends(owner_dependency), horizon_days: int = Query(default=14, ge=1, le=365), include_dismissed: bool = False):
        return store.reminders(owner, horizon_days=horizon_days, include_dismissed=include_dismissed)

    @router.post('/reminders/{identifier}/dismiss', status_code=204)
    def dismiss(identifier: str, owner: str = Depends(owner_dependency)):
        if not store.dismiss(owner, identifier): raise HTTPException(404, detail={'code': 'REMINDER_NOT_FOUND'})

    @router.post('/reminders/{identifier}/restore', status_code=204)
    def restore(identifier: str, owner: str = Depends(owner_dependency)):
        if not store.dismiss(owner, identifier, False): raise HTTPException(404, detail={'code': 'REMINDER_NOT_FOUND'})

    @router.get('/projects/{identifier}', response_model=ProjectRead)
    def read(identifier: UUID, owner: str = Depends(owner_dependency)):
        return require(owner, identifier)

    @router.patch('/projects/{identifier}', response_model=ProjectRead)
    def edit(identifier: UUID, payload: Edit, owner: str = Depends(owner_dependency)):
        require(owner, identifier)
        try:
            replay = store.replay(owner, payload, identifier)
            if replay: return replay
            return store.write(owner, payload, *bind(owner, payload.data), identifier=identifier)
        except Conflict as error: raise HTTPException(409, detail={'code': str(error)}) from None

    @router.get('/projects/{identifier}/versions', response_model=list[Version])
    def versions(identifier: UUID, owner: str = Depends(owner_dependency), before: int | None = Query(default=None, ge=1)):
        require(owner, identifier)
        return store.versions(owner, identifier, before)

    @router.get('/projects/{identifier}/versions/{revision}', response_model=ProjectRead)
    def version(identifier: UUID, revision: int, owner: str = Depends(owner_dependency)):
        return require(owner, identifier, revision)

    return router
