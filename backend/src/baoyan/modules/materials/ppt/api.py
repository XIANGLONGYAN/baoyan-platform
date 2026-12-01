"""Presentation endpoints mounted under /web-api/materials/ppt."""
import base64
from typing import Literal
from threading import BoundedSemaphore
from uuid import UUID

from fastapi import Depends, HTTPException
from fastapi.responses import Response

from baoyan.model_api import ModelError
from ..resume.api import Limiter
from ..resume.service import fingerprint
from ..schemas import DocumentRead, DocumentWrite
from ..store import Conflict, GenerationState
from . import service, store as ppt_store
from .model import (Model, PptAssisted, PptCreate, PptGenerate, PptRender, PptRendered, PptRevise, PptSave,
                    TEMPLATES, TemplateId, skeleton, to_text)
from .render import page_image, render_pdf, template_preview, validate_layout


class PptTemplate(Model):
    id: TemplateId
    name: str
    kind: Literal['presentation'] = 'presentation'
    preview_url: str


def api_error(error):
    from ..office import OfficeError
    if isinstance(error, OfficeError):
        return HTTPException(error.status, detail={'code': error.code})
    if isinstance(error, Conflict):
        return HTTPException(409, detail={'code': 'DOCUMENT_REVISION_CONFLICT'})
    if isinstance(error, ModelError):
        return HTTPException(error.status, detail={'code': error.code})
    if isinstance(error, GenerationState):
        status = 404 if error.code.endswith('_NOT_FOUND') else 429 if error.code == 'PPT_AI_LIMIT_REACHED' else 409
        return HTTPException(status, detail={'code': error.code})
    return HTTPException(422, detail={'code': str(error) if str(error).startswith(('PPT_', 'PDF_')) else 'MODEL_INVALID_RESULT'})


def add_routes(router, store, profiles, applications, owner_dependency):
    render_limiter, slots = Limiter(120), BoundedSemaphore(4)

    def target(owner, payload):
        if payload.item_id and not payload.application_id:
            raise HTTPException(422, detail={'code': 'APPLICATION_NOT_FOUND'})
        if payload.application_id:
            project = applications.read(owner, payload.application_id) if applications else None
            if project is None:
                raise HTTPException(404, detail={'code': 'APPLICATION_NOT_FOUND'})
            if payload.item_id and not any(item.id == payload.item_id for item in project.data.checklist):
                raise HTTPException(404, detail={'code': 'CHECKLIST_ITEM_NOT_FOUND'})
            return {key: getattr(project.data, key) for key in ('school', 'department', 'program', 'cycle')}
        return None

    def replay(owner, result):
        record = store.read(owner, result['document_id'], result['revision'])
        if record is None:
            raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
        return record

    @router.get('/ppt/templates', response_model=list[PptTemplate])
    def templates(owner: str = Depends(owner_dependency)):
        from ..templates.registry import registry
        return [PptTemplate(id=e.meta.id, name=e.meta.name, preview_url=f'/web-api/materials/template-library/{e.meta.id}/images/thumbnail.png') for e in registry().values() if e.meta.kind == 'ppt'] + [PptTemplate(id=key, name=name, preview_url=f'/web-api/materials/ppt/templates/{key}/preview')
                for key, name in TEMPLATES.items()]

    @router.get('/ppt/templates/{template}/preview', response_class=Response)
    def preview(template: str, owner: str = Depends(owner_dependency)):
        if template not in TEMPLATES:
            from ..templates.registry import get
            try:
                return Response(get(template, 'ppt').file('thumbnail.png').read_bytes(), media_type='image/png')
            except ValueError:
                raise HTTPException(404, detail={'code': 'TEMPLATE_NOT_FOUND'}) from None
        return Response(template_preview(template), media_type='image/png')

    @router.post('/ppt/render', response_model=PptRendered)
    def render(payload: PptRender, owner: str = Depends(owner_dependency)):
        if not render_limiter.allow(owner):
            raise HTTPException(429, detail={'code': 'RENDER_RATE_LIMITED'}, headers={'Retry-After': '10'})
        legacy = payload.template in TEMPLATES
        acquired = slots.acquire(timeout=15) if legacy else False
        if legacy and not acquired:
            raise HTTPException(503, detail={'code': 'RENDER_BUSY'})
        try:
            if payload.template in TEMPLATES:
                pdf, pages, missing = render_pdf(payload.content, payload.template)
            else:
                from ..templates.engine import render_pdf as file_pdf
                pdf, pages, missing = file_pdf(payload.content, payload.template, store.root)
            page = min(payload.page, pages)
            image, width, height = page_image(pdf, page, payload.width)
            return PptRendered(template=payload.template, page=page, page_count=pages, width=width, height=height,
                               image='data:image/png;base64,' + base64.b64encode(image).decode(), missing_glyphs=missing)
        except ValueError as error:
            raise api_error(error) from None
        finally:
            if acquired:
                slots.release()

    @router.post('/ppt', response_model=DocumentRead, status_code=201)
    def create(payload: PptCreate, owner: str = Depends(owner_dependency)):
        target(owner, payload)
        try:
            content = payload.content or skeleton()
            validate_layout(content, payload.template)
            return store.commit(owner, payload.request_id, fingerprint('ppt-create', payload),
                                DocumentWrite(kind='presentation', title=payload.title, body=to_text(content)),
                                metadata={'ppt_content': content, 'template': payload.template, 'application_id': payload.application_id})
        except (ValueError, GenerationState) as error:
            raise api_error(error) from None

    @router.put('/ppt/{identifier}', response_model=DocumentRead)
    def save(identifier: UUID, payload: PptSave, owner: str = Depends(owner_dependency)):
        try:
            validate_layout(payload.content, payload.template)
            return ppt_store.save(store, owner, identifier, payload)
        except (ValueError, GenerationState) as error:
            raise api_error(error) from None

    @router.post('/ppt/from-profile', response_model=DocumentRead, status_code=201)
    async def from_profile(payload: PptGenerate, owner: str = Depends(owner_dependency)):
        application = target(owner, payload)
        try:
            old = ppt_store.reserve(store, owner, payload.request_id, 'generate', fingerprint('ppt-generate', payload))
            if old is not None:
                return replay(owner, old)
        except (Conflict, GenerationState) as error:
            raise api_error(error) from None
        try:
            profile = profiles.status(owner).latest
            if profile is None:
                raise ModelError('PROFILE_NOT_FOUND', 404)
            content, facts, model, usage = await service.generate(payload, profile, application)
            return ppt_store.generated(store, owner, payload, content, profile, facts, model, usage)
        except BaseException as error:
            code = error.code if isinstance(error, ModelError) else str(error) if isinstance(error, ValueError) else 'PPT_AI_INTERRUPTED'
            ppt_store.finish(store, owner, payload.request_id, error=code)
            if isinstance(error, ValueError):
                raise api_error(error) from None
            raise

    @router.post('/ppt/revise', response_model=PptAssisted)
    async def revise(payload: PptRevise, owner: str = Depends(owner_dependency)):
        document = store.read(owner, payload.document_id)
        if document is None:
            raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
        if document.kind != 'presentation' or document.ppt_content is None:
            raise HTTPException(422, detail={'code': 'PPT_KIND_REQUIRED'})
        if not any(slide.id == payload.slide_id for slide in payload.content.slides):
            raise HTTPException(422, detail={'code': 'PPT_SLIDE_NOT_FOUND'})
        try:
            previous = ppt_store.reserve(store, owner, payload.request_id, 'revise', fingerprint('ppt-revise', payload))
            if previous is not None:
                return PptAssisted.model_validate(previous)
        except (Conflict, GenerationState) as error:
            raise api_error(error) from None
        try:
            slide = await service.revise(payload, profiles.status(owner).latest)
            content = payload.content.model_copy(deep=True)
            content.slides = [slide if s.id == slide.id else s for s in content.slides]
            # Either template remains exportable after adoption.
            for template in TEMPLATES:
                validate_layout(content, template)
            result = PptAssisted(slide=slide)
            ppt_store.finish(store, owner, payload.request_id, result.model_dump(mode='json'))
            return result
        except BaseException as error:
            code = error.code if isinstance(error, ModelError) else str(error) if isinstance(error, ValueError) else 'PPT_AI_INTERRUPTED'
            ppt_store.finish(store, owner, payload.request_id, error=code)
            if isinstance(error, ValueError):
                raise api_error(error) from None
            raise
