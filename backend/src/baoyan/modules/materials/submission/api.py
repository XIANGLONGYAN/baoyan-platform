import asyncio
import hashlib
from urllib.parse import quote
from uuid import UUID, uuid5, NAMESPACE_URL

from fastapi import Depends, HTTPException
from fastapi.responses import Response
from baoyan.model_api import ModelError
from ...applications.schemas import Edit, ProjectRead
from ...applications.service import bind_context
from ...applications.store import Conflict as ApplicationConflict
from ..resume.service import request_data
from ..schemas import CopyWrite, DocumentRead, DocumentWrite
from ..packages import copy_document, safe_name
from ..store import Conflict, GenerationState, now
from . import service, store as receipts
from .schemas import (RequirementsWrite, MaterialLinkWrite, SubmissionCopyWrite, SubmissionPlanWrite,
                      SubmissionPlanRead, SubmissionExportWrite, SubmissionExportRead, SubmissionDocumentWrite)


def failure(error):
    from ..office import OfficeError
    if isinstance(error, OfficeError):
        return HTTPException(error.status, detail={'code': error.code})
    if isinstance(error, HTTPException):
        return error
    if isinstance(error, ModelError):
        return HTTPException(error.status, detail={'code': error.code})
    if isinstance(error, ApplicationConflict):
        return HTTPException(409, detail={'code': str(error)})
    if isinstance(error, Conflict):
        return HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'})
    if isinstance(error, GenerationState):
        status = 413 if error.code == 'FILE_STORAGE_LIMIT' else 429 if error.code == 'ASSIST_LIMIT_REACHED' else 409
        return HTTPException(status, detail={'code': error.code})
    return HTTPException(422, detail={'code': str(error) if str(error).startswith(('PDF_', 'RESUME_', 'PPT_')) else 'SUBMISSION_BUILD_FAILED'})


async def run(store, owner, payload, operation, build, result_type, *, ai=True, extra=''):
    try:
        previous = receipts.reserve(store, owner, payload.request_id, operation,
                                    [str(extra), request_data(operation, payload)], ai=ai)
        if previous is not None:
            return result_type.model_validate(previous)
    except (Conflict, GenerationState) as error:
        raise failure(error) from None
    try:
        result = await build()
        receipts.finish(store, owner, payload.request_id, result)
        return result
    except BaseException as error:
        code = error.code if isinstance(error, (ModelError, GenerationState)) else str(error) if isinstance(error, ApplicationConflict) else 'SUBMISSION_INTERRUPTED'
        receipts.finish(store, owner, payload.request_id, error=code)
        if isinstance(error, (ValueError, ModelError, HTTPException, OSError)):
            raise failure(error) from None
        raise


def associate(store, owner, document_id, application_id):
    with store.connection() as db:
        db.execute('INSERT INTO document_applications VALUES(?,?,?) ON CONFLICT(owner,document_id) DO UPDATE SET application_id=excluded.application_id',
                   (str(document_id), owner, str(application_id)))


def link(store, profiles, applications, owner, payload):
    record = store.read(owner, payload.document_id, payload.revision)
    if record is None:
        raise ModelError('DOCUMENT_NOT_FOUND', 404)
    project = service.require_project(applications, owner, payload.application_id)
    if payload.item_id:
        for attempt in range(2):
            data = project.data.model_copy(deep=True)
            item = next((i for i in data.checklist if i.id == payload.item_id), None)
            if item is None:
                raise ModelError('CHECKLIST_ITEM_NOT_FOUND', 404)
            item.material_id, item.material_revision, item.done = record.id, record.revision, True
            write = Edit(request_id=payload.request_id, expected_revision=project.revision, data=data)
            data, refs, profile_hash = bind_context(profiles, store, owner, data)
            try:
                project = applications.write(owner, write, data, refs, profile_hash, payload.application_id)
                break
            except ApplicationConflict as error:
                if attempt or str(error) != 'APPLICATION_REVISION_CONFLICT':
                    raise
                project = service.require_project(applications, owner, payload.application_id)
    associate(store, owner, record.id, project.id)
    return project


def add_routes(router, store, profiles, applications, owner_dependency):
    @router.post('/submission/applications/{identifier}/requirements', response_model=ProjectRead)
    async def requirements(identifier: UUID, payload: RequirementsWrite, owner: str = Depends(owner_dependency)):
        return await run(store, owner, payload, 'requirements',
            lambda: service.requirements(store, profiles, applications, owner, identifier, payload), ProjectRead, extra=identifier)

    @router.post('/submission/links', response_model=ProjectRead)
    async def link_material(payload: MaterialLinkWrite, owner: str = Depends(owner_dependency)):
        async def build():
            return link(store, profiles, applications, owner, payload)
        return await run(store, owner, payload, 'link', build, ProjectRead, ai=False)

    @router.post('/submission/documents/{identifier}/copies', response_model=DocumentRead)
    async def copy(identifier: UUID, payload: SubmissionCopyWrite, owner: str = Depends(owner_dependency)):
        async def build():
            project = service.require_project(applications, owner, payload.application_id)
            record = copy_document(store, owner, identifier, CopyWrite(request_id=payload.request_id,
                source_revision=payload.source_revision, title=payload.title, target=' '.join(filter(None,[project.data.school,project.data.department,project.data.program]))))
            form = getattr(record, 'form', None)
            if form is not None:
                # F stores the layout/output references in document JSON; copy them without reflow.
                form.application_id, form.item_id = project.id, None
            # CopyContext.target is a short application label. Keep the complete school notice
            # in requirements rather than forcing it through the legacy copy endpoint's 2000 limit.
            record.requirements = project.data.material_requirements
            with store.connection() as db:
                db.execute('UPDATE documents SET body=? WHERE owner=? AND id=?', (store._json(record),owner,str(record.id)))
                db.execute('UPDATE versions SET body=? WHERE owner=? AND id=? AND revision=?', (store._json(record),owner,str(record.id),record.revision))
            associate(store, owner, record.id, project.id)
            return store.read(owner, record.id)
        return await run(store, owner, payload, 'copy', build, DocumentRead, ai=False, extra=identifier)

    @router.post('/submission/applications/{identifier}/plans', response_model=SubmissionPlanRead)
    async def plan(identifier: UUID, payload: SubmissionPlanWrite, owner: str = Depends(owner_dependency)):
        return await run(store, owner, payload, 'plan',
            lambda: service.plan_submission(store, profiles, applications, owner, identifier, payload), SubmissionPlanRead, extra=identifier)

    @router.post('/submission/plans', response_model=SubmissionPlanRead)
    async def general_plan(payload: SubmissionPlanWrite, owner: str = Depends(owner_dependency)):
        return await run(store, owner, payload, 'general-plan',
            lambda: service.plan_submission(store, profiles, applications, owner, payload.application_id, payload), SubmissionPlanRead)

    @router.get('/submission/plans/{identifier}', response_model=SubmissionPlanRead)
    def read_plan(identifier: UUID, owner: str = Depends(owner_dependency)):
        try:
            return service.read_plan(store, owner, identifier)
        except ModelError as error:
            raise failure(error) from None

    async def save_package(payload, owner, identifier=None):
        async def build():
            source = service.read_plan(store, owner, payload.plan_id)
            if source.application_id:
                service.require_project(applications, owner, source.application_id)
            if identifier:
                old = store.read(owner, identifier)
                if old is None or old.kind != 'submission_package':
                    raise ModelError('DOCUMENT_NOT_FOUND', 404)
                if payload.expected_revision != old.revision:
                    raise ModelError('DOCUMENT_REVISION_CONFLICT', 409)
            elif payload.expected_revision is not None:
                raise ModelError('DOCUMENT_REVISION_CONFLICT', 409)
            plan = source.model_copy(deep=True)
            if payload.entries is not None:
                # Manual changes may remove/reorder sources and rename them, never introduce references.
                allowed = {e.model_dump_json(exclude={'name'}) for e in source.entries}
                if any(e.model_dump_json(exclude={'name'}) not in allowed for e in payload.entries):
                    raise ModelError('SUBMISSION_INVALID_PLAN', 422)
                plan.entries = payload.entries
            plan.format = payload.format or plan.format
            service.validate_plan(store, profiles, owner, plan)
            plan.id = uuid5(NAMESPACE_URL, f'submission-snapshot:{owner}:{payload.request_id}')
            with store.connection() as db:
                db.execute('INSERT OR IGNORE INTO submission_plans VALUES(?,?,?,?)',
                    (str(plan.id), owner, str(plan.application_id) if plan.application_id else '', plan.model_dump_json()))
            record = store.commit(owner, payload.request_id,
                service.hashlib.sha256(payload.model_dump_json().encode()).hexdigest(),
                DocumentWrite(kind='submission_package', title=payload.title,
                    body='\n'.join([*(e.name for e in plan.entries), *('缺少：' + m for m in plan.missing)])),
                identifier=identifier, expected_revision=payload.expected_revision,
                metadata={'submission_plan_id': plan.id, 'requirements': plan.requirements})
            if plan.application_id:
                associate(store, owner, record.id, plan.application_id)
            return store.read(owner, record.id)
        return await run(store, owner, payload, 'save-package', build, DocumentRead, ai=False, extra=identifier or '')

    @router.post('/submission/documents', response_model=DocumentRead, status_code=201)
    async def create_package(payload: SubmissionDocumentWrite, owner: str = Depends(owner_dependency)):
        return await save_package(payload, owner)

    @router.put('/submission/documents/{identifier}', response_model=DocumentRead)
    async def edit_package(identifier: UUID, payload: SubmissionDocumentWrite, owner: str = Depends(owner_dependency)):
        return await save_package(payload, owner, identifier)

    @router.post('/submission/exports', response_model=SubmissionExportRead)
    async def export(payload: SubmissionExportWrite, owner: str = Depends(owner_dependency)):
        async def build():
            plan = service.read_plan(store, owner, payload.plan_id)
            project = service.require_project(applications, owner, plan.application_id) if plan.application_id else None
            format = payload.format or plan.format
            limit = min(payload.max_bytes or plan.max_bytes, plan.max_bytes)
            content, included = await asyncio.to_thread(service.assemble, store, profiles, owner, plan, format, limit)
            record = SubmissionExportRead(id=uuid5(NAMESPACE_URL, f'submission-export:{owner}:{payload.request_id}'),
                application_id=plan.application_id, plan_id=plan.id, created_at=now(),
                filename=safe_name(project.data.school + '提交材料' if project else '提交文件包') + '.' + format, format=format,
                bytes=len(content), sha256=hashlib.sha256(content).hexdigest(), included=included, missing=plan.missing)
            with store.connection() as db:
                db.execute('INSERT INTO submission_exports VALUES(?,?,?,?,?)',
                    (str(record.id), owner, str(record.application_id) if record.application_id else '', record.model_dump_json(), content))
            return record
        return await run(store, owner, payload, 'export', build, SubmissionExportRead, ai=False)

    @router.get('/submission/applications/{identifier}/exports', response_model=list[SubmissionExportRead])
    def exports(identifier: UUID, owner: str = Depends(owner_dependency)):
        try:
            service.require_project(applications, owner, identifier)
        except ModelError as error:
            raise failure(error) from None
        with store.connection() as db:
            return [SubmissionExportRead.model_validate_json(row[0]) for row in db.execute(
                'SELECT body FROM submission_exports WHERE owner=? AND application_id=? ORDER BY rowid DESC', (owner, str(identifier))).fetchall()]

    @router.get('/submission/exports/{identifier}/download')
    def download(identifier: UUID, owner: str = Depends(owner_dependency)):
        with store.connection() as db:
            row = db.execute('SELECT body,content FROM submission_exports WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
        if row is None:
            raise HTTPException(404, detail={'code': 'SUBMISSION_EXPORT_NOT_FOUND'})
        record = SubmissionExportRead.model_validate_json(row['body'])
        return Response(bytes(row['content']), media_type='application/pdf' if record.format == 'pdf' else 'application/zip',
            headers={'Content-Disposition': "attachment; filename*=UTF-8''" + quote(record.filename, safe=''), 'Cache-Control':'no-store'})
