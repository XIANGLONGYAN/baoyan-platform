"""Structured resume routes, mounted on the materials router (prefix /web-api/materials)."""
import base64
from functools import lru_cache
from threading import BoundedSemaphore, Lock
import time
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import Response

from ...profile_intake.context import profile_facts
from ..schemas import DocumentRead, DocumentWrite, FileOrigin
from ..store import Conflict, GenerationState
from . import service, store as resume_store
from .model import TEMPLATE_NAMES, sample, skeleton, to_markdown
from .schemas import (ExtractRead, ExtractWrite, ProfileDraftWrite, RenderRead, RenderWrite, ResumeCreate, ResumeSave,
                      TemplateRead)
from .templates import page_image, render_pdf

RENDERS_PER_MINUTE = 120
RENDER_SLOTS = 4


class Limiter:
    """Sliding one-minute window per owner, in process memory."""

    def __init__(self, limit, window=60.0):
        self.limit, self.window, self.hits, self.lock = limit, window, {}, Lock()

    def allow(self, owner):
        moment = time.monotonic()
        with self.lock:
            if len(self.hits) > 5000:
                self.hits = {k: v for k, v in self.hits.items() if v and moment - v[-1] < self.window}
            hits = [t for t in self.hits.get(owner, ()) if moment - t < self.window]
            allowed = len(hits) < self.limit
            if allowed:
                hits.append(moment)
            self.hits[owner] = hits
            return allowed


@lru_cache(maxsize=4)
def template_preview(template):
    pdf, _, _ = render_pdf(sample(template), template, title='【示例】简历模板')
    return page_image(pdf, 1)[0]


def state_error(error):
    if isinstance(error, Conflict):
        return HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'})
    status = 404 if error.code.endswith('_NOT_FOUND') else 422 if error.code == 'RESUME_KIND_REQUIRED' else 409
    return HTTPException(status, detail={'code': error.code})


def add_routes(router, store, profiles, owner_dependency):
    limiter, slots = Limiter(RENDERS_PER_MINUTE), BoundedSemaphore(RENDER_SLOTS)

    @router.get('/templates', response_model=list[TemplateRead])
    def templates(owner: str = Depends(owner_dependency)):
        from ..templates.registry import registry
        return [TemplateRead(id=e.meta.id, name=e.meta.name) for e in registry().values() if e.meta.kind == 'resume_docx'] + [TemplateRead(id=key, name=name) for key, name in TEMPLATE_NAMES.items()]

    @router.get('/templates/{template}/preview', response_class=Response,
                responses={200: {'content': {'image/png': {}}, 'description': 'Page 1 of the fictional sample'}})
    def preview_template(template: str, owner: str = Depends(owner_dependency)):
        if template not in TEMPLATE_NAMES:
            from ..templates.registry import get
            try:
                return Response(get(template, 'resume_docx').file('thumbnail.png').read_bytes(), media_type='image/png')
            except ValueError:
                raise HTTPException(404, detail={'code': 'TEMPLATE_NOT_FOUND'}) from None
        # Rendered once per process; the browser boundary marks every API response no-store.
        return Response(template_preview(template), media_type='image/png')

    @router.post('/resume/render', response_model=RenderRead)
    def render(payload: RenderWrite, owner: str = Depends(owner_dependency)):
        if not limiter.allow(owner):
            raise HTTPException(429, detail={'code': 'RENDER_RATE_LIMITED'}, headers={'Retry-After': '10'})
        legacy = payload.template in TEMPLATE_NAMES
        acquired = slots.acquire(timeout=15) if legacy else False
        if legacy and not acquired:
            raise HTTPException(503, detail={'code': 'RENDER_BUSY'})
        try:
            if payload.template in TEMPLATE_NAMES:
                pdf, pages, missing = render_pdf(payload.content, payload.template)
            else:
                from ..templates.engine import render_pdf as file_pdf, owner_photo
                from ..templates.registry import get
                photo = owner_photo(store, owner) if get(payload.template).meta.photo else None
                pdf, pages, missing = file_pdf(payload.content, payload.template, store.root, photo)
            page = max(1, min(payload.page, pages))
            image, width, height = page_image(pdf, page, payload.width)
        except ValueError as error:
            from ..office import OfficeError
            if isinstance(error, OfficeError):
                raise HTTPException(error.status, detail={'code': error.code}) from None
            raise HTTPException(422, detail={'code': str(error) if str(error).startswith('RESUME_') else 'RENDER_FAILED'}) from None
        finally:
            if acquired:
                slots.release()
        return RenderRead(template=payload.template, page=page, page_count=pages, width=width, height=height,
                          image='data:image/png;base64,' + base64.b64encode(image).decode('ascii'), missing_glyphs=missing)

    @router.post('/resume', response_model=DocumentRead, status_code=201)
    def create(payload: ResumeCreate, owner: str = Depends(owner_dependency)):
        digest = service.fingerprint('resume-create', payload)
        try:
            previous = store.commit_replay(owner, payload.request_id, digest)
            if previous:
                return previous
            content = payload.content or skeleton()
            metadata = {'content': content, 'template': payload.template}
            if payload.source_file_id:
                file = store.file(owner, payload.source_file_id)
                if file is None:
                    raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
                metadata['file_origin'] = FileOrigin(file_id=file.id, filename=file.filename, sha256=file.sha256,
                                                     warning=file.parse_warning)
            return store.commit(owner, payload.request_id, digest,
                                DocumentWrite(kind='resume', title=payload.title, body=to_markdown(content)), metadata=metadata)
        except (Conflict, GenerationState) as error:
            raise state_error(error) from None

    @router.put('/resume/{identifier}', response_model=DocumentRead)
    def save(identifier: UUID, payload: ResumeSave, owner: str = Depends(owner_dependency)):
        try:
            return store.save_resume(owner, identifier, expected_revision=payload.expected_revision, title=payload.title,
                                     template=payload.template, content=payload.content,
                                     body=to_markdown(payload.content), reviewed=payload.reviewed)
        except Conflict:
            raise HTTPException(409, detail={'code': 'DOCUMENT_REVISION_CONFLICT'}) from None
        except GenerationState as error:
            raise state_error(error) from None

    @router.post('/resume/from-profile', response_model=DocumentRead, status_code=201)
    async def from_profile(payload: ProfileDraftWrite, owner: str = Depends(owner_dependency)):
        latest = profiles.status(owner).latest
        if latest is None:
            raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
        try:
            existing = store.reserve(owner, payload.request_id, service.fingerprint('resume-from-profile', payload))
        except (Conflict, GenerationState) as error:
            raise state_error(error) from None
        if existing:
            return store.read(owner, existing)
        try:
            content, missing, model, usage = await service.from_profile(latest, payload.template)
            title = payload.title or (content.basics.name + '简历' if content.basics.name else '简历')
            return store.generated(owner, payload.request_id,
                                   DocumentWrite(kind='resume', title=title, body=to_markdown(content)),
                                   profile_revision=latest.profile_revision, profile_hash=latest.profile_hash,
                                   evidence=profile_facts(latest), missing_information=missing, model=model,
                                   usage=usage, content=content, template=payload.template,
                                   generation_version='resume.profile.v1')
        except BaseException as error:
            store.failed(owner, payload.request_id, error.code if isinstance(error, service.ModelError) else 'GENERATION_INTERRUPTED')
            if isinstance(error, service.ModelError):
                raise HTTPException(error.status, detail={'code': error.code}) from None
            raise

    @router.post('/resume/extract', response_model=ExtractRead)
    async def extract(payload: ExtractWrite, owner: str = Depends(owner_dependency)):
        file = store.file(owner, payload.file_id)
        if file is None:
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        if not file.text.strip():
            raise HTTPException(422, detail={'code': 'FILE_TEXT_UNAVAILABLE'})
        if len(file.text) > service.MAX_SOURCE:
            raise HTTPException(422, detail={'code': 'RESUME_SOURCE_TOO_LARGE'})
        try:
            service.ModelConfig.from_env()
            previous = resume_store.reserve_extraction(store, owner, payload.request_id,
                                                       service.fingerprint('resume-extract', payload, file.sha256))
        except service.ModelError as error:
            raise HTTPException(error.status, detail={'code': error.code}) from None
        except (Conflict, GenerationState) as error:
            raise state_error(error) from None
        if previous:
            return previous
        try:
            content, missing, model, usage = await service.extract(file.text)
            result = ExtractRead(file_id=file.id, filename=file.filename, sha256=file.sha256, content=content,
                                 missing_information=missing, model=model, usage=usage)
            resume_store.finish_extraction(store, owner, payload.request_id, result)
            return result
        except BaseException as error:
            code = error.code if isinstance(error, service.ModelError) else 'MODEL_INVALID_RESULT' if isinstance(error, ValueError) else 'EXTRACTION_INTERRUPTED'
            resume_store.finish_extraction(store, owner, payload.request_id, error=code)
            if isinstance(error, (service.ModelError, ValueError)):
                raise HTTPException(getattr(error, 'status', 503), detail={'code': code}) from None
            raise
