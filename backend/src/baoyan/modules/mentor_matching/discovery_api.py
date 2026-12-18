"""Cookie-authenticated owner gateway; workers retain private checkpoints."""
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException

from .discovery import DiscoveryCapabilities, DiscoveryConflict, DiscoveryJob, DiscoveryRequest, DiscoveryResume, SourceSnapshot, audit_only_resume, can_resume_job, needs_page_increase, public_job
from .discovery_engine import NativeSettings, DiscoveryError
from .discovery_scope import check_profile_scope


def create_router(store, profiles, owner_dependency, enqueue, current_user):
    router = APIRouter(prefix='/web-api/mentor-discovery', tags=['mentor-discovery'])

    def require(owner, identifier):
        job = store.get(identifier, owner)
        if not job: raise HTTPException(404, detail={'code': 'DISCOVERY_NOT_FOUND'})
        return job

    def queue(job):
        try: enqueue(job['id'])
        except Exception:
            job.update(status='interrupted', error='QUEUE_UNAVAILABLE', stage='interrupted')
            store.save(job)
        return public_job(job)

    @router.get('/capabilities', response_model=DiscoveryCapabilities)
    def capabilities(user=Depends(current_user)):
        try:
            NativeSettings.from_env()
            ready = True
        except DiscoveryError: ready = False
        return DiscoveryCapabilities(ready=ready, can_view_snapshots=user.is_superuser)

    @router.get('/jobs', response_model=list[DiscoveryJob])
    def jobs(owner: str = Depends(owner_dependency)):
        return [public_job(job, include_faculty=False) for job in store.list(owner)]

    @router.post('/jobs', response_model=DiscoveryJob, status_code=202)
    async def create(payload: DiscoveryRequest, owner: str = Depends(owner_dependency)):
        profile = profiles.read(owner, payload.profile_revision) if payload.profile_revision is not None else None
        if payload.profile_revision is not None and not profile:
            raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
        try:
            old=store.replay(owner,payload)
        except DiscoveryConflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None
        if old:
            return public_job(old)
        data=profile.model_dump(mode='json') if profile else None
        if data:
            await check_profile_scope(payload.question,data)
        try:
            job, replay = store.create(owner, payload, data)
        except DiscoveryConflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None
        # Replaying a durable request never starts a second paid task.
        return public_job(job) if replay else queue(job)

    @router.get('/jobs/{identifier}', response_model=DiscoveryJob)
    def read(identifier: UUID, owner: str = Depends(owner_dependency)):
        return public_job(require(owner, identifier))

    @router.get('/jobs/{identifier}/sources/{source_id}', response_model=SourceSnapshot)
    def source(identifier: UUID, source_id: str, owner: str = Depends(owner_dependency), user=Depends(current_user)):
        job = require(owner, identifier)
        if not user.is_superuser:
            raise HTTPException(403, detail={'code': 'ADMIN_REQUIRED'})
        result = next((s for s in job['result']['sources'] if s['id'] == source_id), None)
        if not result: raise HTTPException(404, detail={'code': 'SOURCE_NOT_FOUND'})
        return result

    @router.post('/jobs/{identifier}/cancel', response_model=DiscoveryJob)
    def cancel(identifier: UUID, owner: str = Depends(owner_dependency)):
        require(owner, identifier)
        return public_job(store.action(owner, identifier))

    @router.post('/jobs/{identifier}/resume', response_model=DiscoveryJob)
    async def resume(identifier: UUID, payload: DiscoveryResume | None = None, owner: str = Depends(owner_dependency)):
        previous=require(owner, identifier)
        requested = payload.max_pages if payload else None
        # Reject ineligible resumes before spending a model call on the profile scope check.
        if not can_resume_job(previous, max_pages=requested):
            raise HTTPException(409, detail={'code': 'DISCOVERY_NOT_RESUMABLE'})
        if needs_page_increase(previous) and not audit_only_resume(previous):
            if requested is None or requested <= previous['request']['max_pages']:
                raise HTTPException(409, detail={'code': 'DISCOVERY_PAGE_LIMIT_INCREASE_REQUIRED'})
        if previous.get('_profile'):
            await check_profile_scope(previous['request']['question'],previous['_profile'])
        try: job = store.action(owner, identifier, resume=True, max_pages=requested)
        except DiscoveryConflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None
        return queue(job)

    return router
