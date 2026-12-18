import asyncio
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import Depends, File, Form, HTTPException, UploadFile
from pydantic import ValidationError

from baoyan.model_api import ModelError
from ...profile_intake.store import RevisionConflict
from ..documents import MAX_UPLOAD, MIME, filename
from ..resume.api import Limiter
from ..schemas import DocumentRead, FileRead
from ..store import Conflict, GenerationState
from .native import parse
from .schemas import AnalyzeWrite, FormSave, FormRevise, FormRevised
from . import service


def add_routes(router, store, profiles, applications, owner_dependency):
    limiter = Limiter(30)

    def check(owner):
        if not limiter.allow(owner):
            raise HTTPException(429, detail={'code': 'FORM_RATE_LIMITED'}, headers={'Retry-After': '60'})

    def error(exc):
        if isinstance(exc, ModelError):
            return HTTPException(exc.status, detail={'code': exc.code})
        if isinstance(exc, RevisionConflict):
            return HTTPException(409, detail={'code': 'PROFILE_REVISION_CONFLICT'})
        if isinstance(exc, Conflict):
            return HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'})
        if isinstance(exc, GenerationState):
            return HTTPException(413 if exc.code == 'FILE_STORAGE_LIMIT' else 409, detail={'code': exc.code})
        return HTTPException(422, detail={'code': 'FORM_FIELD_INVALID'})

    @router.post('/forms/upload', response_model=FileRead, status_code=201)
    async def upload_form(file: UploadFile = File(...), request_id: UUID = Form(...), owner: str = Depends(owner_dependency)):
        check(owner)
        try:
            raw = await file.read(MAX_UPLOAD + 1)
            name = filename(file.filename)
            identifier = uuid5(NAMESPACE_URL, 'forms.upload:' + owner + ':' + str(request_id))
            content = await asyncio.to_thread(parse, name, raw, identifier)
            return store.add_file(owner, name, MIME[content.format], raw, '', None, identifier=identifier, category='other')
        except (ModelError, Conflict) as exc:
            raise error(exc) from None
        finally:
            await file.close()

    @router.post('/forms/analyze', response_model=DocumentRead, status_code=201)
    async def analyze_form(payload: AnalyzeWrite, owner: str = Depends(owner_dependency)):
        check(owner)
        try:
            return await service.analyze(store, profiles, applications, owner, payload)
        except (ModelError, Conflict, GenerationState, RevisionConflict) as exc:
            raise error(exc) from None

    @router.post('/forms/revise', response_model=FormRevised)
    async def revise_form(payload: FormRevise, owner: str = Depends(owner_dependency)):
        from ..submission.api import run
        check(owner)
        return await run(store, owner, payload, 'forms-revise',
            lambda: service.revise(store, profiles, owner, payload), FormRevised)

    @router.put('/forms/{identifier}', response_model=DocumentRead)
    def save_form(identifier: UUID, payload: FormSave, owner: str = Depends(owner_dependency)):
        check(owner)
        try:
            return service.save(store, profiles, applications, owner, identifier, payload)
        except (ModelError, Conflict, GenerationState, RevisionConflict, ValidationError, ValueError) as exc:
            raise error(exc) from None

    @router.get('/forms/templates', response_model=list[FileRead])
    def application_templates(application_id: UUID | None = None, owner: str = Depends(owner_dependency)):
        # Existing library forms, plus templates already used for this owner's application.
        service.require_application(applications, owner, application_id, None)
        if application_id:
            ids = set()
            for summary in store.list(owner):
                if summary.kind == 'application_form':
                    document = store.read(owner, summary.id)
                    if document.form and document.form.application_id == application_id:
                        ids.add(document.form.template_file_id)
            return [f for f in store.files(owner) if f.id in ids]
        return [f for f in store.files(owner) if f.filename.lower().endswith(('.docx', '.pdf'))]
