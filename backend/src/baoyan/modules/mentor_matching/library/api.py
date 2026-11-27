"""Authenticated read APIs. File access does not follow client-supplied paths."""
import json
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import FileResponse

from baoyan.model_api import ModelConfig, ModelError
from .importer import safe_file
from .repository import Library, LibraryError
from .schemas import (Facets, LibraryStatus, MentorDetail, ReviewPage, SearchResult, SourceRead,
                      RecommendationStart, RecommendationRead, Compare, Comparison)
from .recommendations import Recommendations


def create_router(library: Library, owner_dependency, user_dependency, profiles=None, tasks=None, enqueue=None):
    router = APIRouter(prefix='/web-api/mentor-library', tags=['mentor-library'])

    def run(function, *args, **kwargs):
        try:
            return function(*args, **kwargs)
        except LibraryError as exc:
            raise HTTPException(exc.status, detail={'code': exc.code}) from None

    def public(job):
        value = {k: v for k, v in job.items() if not k.startswith('_')}
        # Early development snapshots predate explicit retrieval metadata; never invent their version.
        for field in ('normalization_version', 'retrieval_version'):
            value.setdefault(field, 'unrecorded')
        return RecommendationRead.model_validate(value)

    def dispatch(job):
        if job['status'] == 'queued':
            try:
                if enqueue is None:
                    raise RuntimeError('queue not configured')
                enqueue(job['id'])
            except Exception:
                job = tasks.update(job['id'], lambda j: j.update(status='interrupted', stage='interrupted',
                    error='QUEUE_UNAVAILABLE', can_resume=True), expected={'queued'})
        return job

    @router.post('/recommendations', response_model=RecommendationRead, status_code=202)
    def recommend(payload: RecommendationStart, owner=Depends(owner_dependency)):
        profile = profiles.read(owner, payload.profile_revision) if profiles else None
        if profile is None:
            raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
        job, duplicate = run(tasks.create, owner, payload, library, profile)
        return public(dispatch(job) if not duplicate else job)

    @router.get('/recommendations', response_model=list[RecommendationRead])
    def history(page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), owner=Depends(owner_dependency)):
        return [public(j) for j in run(tasks.history, owner, page_size, (page-1)*page_size)]

    @router.get('/recommendations/{identifier}', response_model=RecommendationRead)
    def recommendation(identifier: str, owner=Depends(owner_dependency)):
        return public(run(tasks.get, identifier, owner))

    @router.post('/recommendations/{identifier}/compare', response_model=Comparison)
    def compare(identifier: str, payload: Compare, owner=Depends(owner_dependency)):
        job = run(tasks.get, identifier, owner)
        ids = payload.mentor_ids
        candidates = {c['mentor']['id']: c for c in job['candidates'] + job['pending_candidates']}
        if len(ids) != len(set(ids)) or not set(ids) <= set(candidates):
            raise HTTPException(422, detail={'code': 'INVALID_COMPARISON'})
        return {'recommendation_id': identifier, 'dataset_version': job['dataset_version'],
                'profile_revision': job['profile_revision'], 'candidates': [candidates[i] for i in ids]}

    @router.post('/recommendations/{identifier}/cancel', response_model=RecommendationRead)
    def cancel(identifier: str, owner=Depends(owner_dependency)):
        def change(j):
            j['_cancel'] = True
            if j['status'] != 'running':
                j.update(status='cancelled', stage='cancelled', explanation_status='cancelled', can_resume=False)
        return public(run(tasks.update, identifier, change, owner=owner, expected={'queued','running','interrupted','partial'}))

    @router.post('/recommendations/{identifier}/resume', response_model=RecommendationRead)
    def resume(identifier: str, owner=Depends(owner_dependency)):
        def change(j):
            if not j['can_resume'] or j.get('_cancel') or j['usage'].get('model_requests', 0) >= 2:
                raise LibraryError('RECOMMENDATION_NOT_RESUMABLE', 409)
            j.update(status='queued', stage='explaining', error=None, can_resume=False, explanation_status='pending')
        job = run(tasks.update, identifier, change, owner=owner, expected={'interrupted','partial'})
        return public(dispatch(job))

    @router.get('/status', response_model=LibraryStatus)
    def status(owner=Depends(owner_dependency)):
        metadata = run(library.metadata)
        try:
            ModelConfig.from_env()
            configured = True
        except ModelError:
            configured = False
        return LibraryStatus(ready=True, dataset_version=metadata['dataset_version'], counts=metadata['counts'], explanation_configured=configured)

    @router.get('/facets', response_model=Facets)
    def facets(dataset_version: str | None = None, owner=Depends(owner_dependency)):
        return run(library.facets, dataset_version)

    @router.get('/mentors', response_model=SearchResult)
    def search(name: str = Query('', max_length=150), institution: str = Query('', max_length=500),
               department: str = Query('', max_length=500), scope: Literal['domestic', 'foreign', 'unknown', 'all'] = 'all',
               dataset_version: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
               owner=Depends(owner_dependency)):
        return run(library.search, name=name, institution=institution, department=department, scope=scope,
                   version=dataset_version, page=page, page_size=page_size)

    @router.get('/mentors/{mentor_id}', response_model=MentorDetail)
    def detail(mentor_id: str, dataset_version: str | None = None, owner=Depends(owner_dependency)):
        return run(library.detail, mentor_id, dataset_version)

    @router.get('/mentors/{mentor_id}/reviews', response_model=ReviewPage)
    def reviews(mentor_id: str, dataset_version: str | None = None, page: int = Query(1, ge=1),
                page_size: int = Query(20, ge=1, le=100), owner=Depends(owner_dependency)):
        version = run(library.version, dataset_version)
        rows = run(library.records, mentor_id, version, 'reviews')
        allowed = {'source', 'source_url', 'source_school', 'source_department', 'source_review_id',
                   'source_teacher_id', 'source_status', 'identity_match_method', 'source_locator',
                   'source_locations', 'available_review_fields', 'review_date', 'statement_type',
                   'privacy_flags', 'privacy_notice', 'same_text_other_identities'}
        def sanitize(value):
            if isinstance(value, dict):
                return {k: sanitize(v) for k, v in value.items() if not k.startswith('derived_sentiment')}
            if isinstance(value, list):
                return [sanitize(v) for v in value]
            return value
        items = []
        for row in rows[(page-1)*page_size:page*page_size]:
            review = row['data']
            data = sanitize({k: v for k, v in review.items() if k in allowed})
            body = review.get('text')
            if review.get('display_permission') == 'authenticated_display' and isinstance(body, str) and body.strip():
                data.update(text=body, display_permission='authenticated_display')
            items.append(row | {'data': data})
        return {'dataset_version': version, 'total': len(rows), 'items': items}

    @router.get('/sources/{source_id}', response_model=SourceRead)
    def source(source_id: str, dataset_version: str | None = None, owner=Depends(owner_dependency)):
        version = run(library.version, dataset_version)
        rows = run(library.query, version, "SELECT * FROM records WHERE id=:id AND kind IN ('review_sources','directory','admissions')", {'id': source_id})
        if not rows:
            raise HTTPException(404, detail={'code': 'SOURCE_NOT_FOUND'})
        row = rows[0]
        return {'id': row['id'], 'kind': row['kind'], 'mentor_id': row['mentor_id'], 'data': json.loads(row['body'])}

    @router.get('/attachments/{attachment_id}')
    def attachment(attachment_id: str, dataset_version: str | None = None, user=Depends(user_dependency)):
        if not getattr(user, 'is_superuser', False):
            raise HTTPException(403, detail={'code': 'ATTACHMENT_RESTRICTED'})
        version = run(library.version, dataset_version)
        rows = run(library.query, version, 'SELECT * FROM attachments WHERE id=:id', {'id': attachment_id})
        if not rows:
            raise HTTPException(404, detail={'code': 'ATTACHMENT_NOT_FOUND'})
        try:
            path = safe_file(library.root / 'versions' / version, rows[0]['path'])
        except ValueError:
            raise HTTPException(503, detail={'code': 'ATTACHMENT_UNAVAILABLE'}) from None
        return FileResponse(path, filename=path.name, headers={'Cache-Control': 'no-store'})

    return router
