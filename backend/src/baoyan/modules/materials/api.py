import asyncio
import base64
from io import BytesIO
from typing import Literal
from uuid import UUID, uuid5, NAMESPACE_URL
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from . import service, packages
from .file_library import FileCategory, FileEdit, normalize, thumbnail, IMAGE_EXTENSIONS, MAX_IMAGE_INPUT
from pathlib import PurePosixPath
from .documents import MAX_UPLOAD, MIME, export_document, filename, read_document
from .schemas import (Capabilities, KINDS, CurrentResumeWrite, DocumentRead, DocumentSummary, DocumentWrite, EditWrite,
                      FileRead, GenerateWrite, CopyWrite, PackageWrite, PackageRead, PdfPreview)
from .store import Conflict, GenerationState, MaterialStore
from .resume.api import add_routes as add_resume_routes
from .resume.assist import add_routes as add_assist_routes
from .ppt.api import add_routes as add_ppt_routes


def create_router(store: MaterialStore, profiles, owner_dependency, applications=None):
    router = APIRouter(prefix='/web-api/materials', tags=['materials'])

    def require_document(owner, identifier, revision=None):
        record = store.read(owner, identifier, revision)
        if record is None:
            raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
        return record

    def expansion_error(error):
        from .office import OfficeError
        if isinstance(error, OfficeError):
            return HTTPException(error.status, detail={'code': error.code})
        if isinstance(error, service.MaterialError):
            return HTTPException(error.status, detail={'code': error.code})
        if isinstance(error, Conflict):
            return HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'})
        if isinstance(error, GenerationState):
            status = {'PACKAGE_TOO_LARGE': 413, 'PACKAGE_LIMIT_REACHED': 429, 'FILE_STORAGE_LIMIT': 413}.get(error.code, 409)
            if error.code.endswith('_NOT_FOUND'):
                status = 404
            return HTTPException(status, detail={'code': error.code})
        if isinstance(error, ValueError) and str(error) == 'PDF_GLYPH_UNSUPPORTED':
            return HTTPException(422, detail={'code': 'PDF_GLYPH_UNSUPPORTED'})
        return HTTPException(503, detail={'code': 'PACKAGE_BUILD_FAILED'})

    @router.get('/capabilities', response_model=Capabilities)
    def capabilities(owner: str = Depends(owner_dependency)):
        try:
            service.ModelConfig.from_env()
            ready = True
        except service.MaterialError:
            ready = False
        return Capabilities(generation_ready=ready, kinds=KINDS, upload_limit_bytes=MAX_UPLOAD,
                            file_formats=list(MIME) + ['heic', 'heif'], export_formats=['md', 'txt', 'docx', 'pdf', 'pptx'])

    from .templates.api import add_routes as add_template_library_routes
    add_template_library_routes(router, owner_dependency)

    from .folders import add_routes as add_folder_routes
    add_folder_routes(router, store, owner_dependency)

    @router.get('/files', response_model=list[FileRead])
    def files(owner: str = Depends(owner_dependency)):
        return store.files(owner)

    @router.post('/files', response_model=FileRead, status_code=201)
    async def upload(file: UploadFile = File(), current_resume: bool = Form(False), category: FileCategory | None = Form(None),
                     request_id: UUID | None = Form(None), folder_id: UUID | None = Form(None), owner: str = Depends(owner_dependency)):
        try:
            name = filename(file.filename)
            is_image = PurePosixPath(name).suffix.lower().lstrip('.') in IMAGE_EXTENSIONS
            limit = MAX_IMAGE_INPUT if is_image else MAX_UPLOAD
            data = await file.read(limit + 1)
            if len(data) > limit:
                raise HTTPException(413, detail={'code': 'FILE_TOO_LARGE'})
            name, data, width, height = await asyncio.to_thread(normalize, name, data)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, detail={'code': 'FILE_TOO_LARGE'})
            media_type, text, warning = await asyncio.to_thread(read_document, name, data)
            return store.add_file(owner, name, media_type, data, text, warning, current_resume=current_resume,
                                  identifier=uuid5(NAMESPACE_URL, 'source-upload:' + owner + ':' + str(request_id)) if request_id else None,
                                  category=category, folder_id=folder_id, width=width, height=height)
        except HTTPException:
            raise
        except Conflict:
            raise HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'}) from None
        except GenerationState as error:
            status = 404 if error.code.endswith('_NOT_FOUND') else 413 if error.code == 'FILE_STORAGE_LIMIT' else 429
            raise HTTPException(status, detail={'code': error.code}) from None
        except Exception:
            raise HTTPException(422, detail={'code': 'FILE_PARSE_FAILED'}) from None
        finally:
            await file.close()

    @router.patch('/files/{identifier}', response_model=FileRead)
    def edit_file(identifier: UUID, payload: FileEdit, owner: str = Depends(owner_dependency)):
        try:
            record = store.edit_file(owner, identifier, payload.category, filename(payload.filename) if payload.filename else None, payload.folder_id)
        except GenerationState as error:
            raise HTTPException(404, detail={'code': error.code}) from None
        if record is None:
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        return record

    @router.get('/files/{identifier}/thumbnail')
    def file_thumbnail(identifier: UUID, owner: str = Depends(owner_dependency)):
        record = store.file(owner, identifier)
        if record is None:
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        if not record.media_type.startswith('image/'):
            raise HTTPException(422, detail={'code': 'PREVIEW_UNAVAILABLE'})
        try:
            data = thumbnail((store.root / 'files' / str(identifier)).read_bytes())
        except (OSError, ValueError):
            raise HTTPException(422, detail={'code': 'PREVIEW_UNAVAILABLE'}) from None
        return Response(data, media_type='image/jpeg', headers={'Cache-Control': 'no-store'})

    @router.get('/current-resume', response_model=FileRead | None)
    def current_resume(owner: str = Depends(owner_dependency)):
        return store.current_resume(owner)

    @router.put('/current-resume', response_model=FileRead)
    def mark_current_resume(payload: CurrentResumeWrite, owner: str = Depends(owner_dependency)):
        record = store.set_current_resume(owner, payload.file_id)
        if record is None:
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        return record

    @router.get('/files/{identifier}/download')
    def download_file(identifier: UUID, owner: str = Depends(owner_dependency)):
        record = store.file(owner, identifier)
        if record is None:
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        path = store.root / 'files' / str(identifier)
        if not path.is_file() or path.is_symlink():
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        return FileResponse(path, filename=record.filename, media_type=record.media_type)

    @router.delete('/files/{identifier}', status_code=204)
    def delete_file(identifier: UUID, owner: str = Depends(owner_dependency)):
        # Serialize deletion with profile writes. A link cannot appear between the check and deletion.
        from ..profile_intake.schemas import ProfileRead
        with profiles.connection() as guard:
            guard.execute('BEGIN IMMEDIATE')
            row = guard.execute('SELECT body FROM profiles WHERE owner=? ORDER BY revision DESC LIMIT 1', (owner,)).fetchone()
            latest = ProfileRead.model_validate_json(row['body']) if row else None
            if latest and any(identifier in r.file_ids for r in latest.resume_records or []):
                raise HTTPException(409, detail={'code': 'FILE_IN_USE'})
            try:
                if not store.delete_file(owner, identifier):
                    raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
            except GenerationState as error:
                raise HTTPException(409, detail={'code': error.code}) from None

    @router.get('/documents', response_model=list[DocumentSummary])
    def documents(owner: str = Depends(owner_dependency)):
        return store.list(owner)

    @router.post('/documents', response_model=DocumentRead, status_code=201)
    def create(payload: DocumentWrite, owner: str = Depends(owner_dependency)):
        if payload.kind == 'submission_package':
            raise HTTPException(422, detail={'code': 'SUBMISSION_PLAN_REQUIRED'})
        if payload.kind == 'application_form':
            raise HTTPException(422, detail={'code': 'FORM_TEMPLATE_REQUIRED'})
        try:
            return store.create(owner, payload)
        except GenerationState as error:
            raise HTTPException(404, detail={'code': error.code}) from None

    @router.post('/generate', response_model=DocumentRead)
    async def generate(payload: GenerateWrite, owner: str = Depends(owner_dependency)):
        try:
            return await service.generate(store, profiles, owner, payload)
        except Conflict:
            raise HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'}) from None
        except GenerationState as error:
            raise HTTPException(404 if error.code == 'FOLDER_NOT_FOUND' else 409, detail={'code': error.code}) from None
        except service.MaterialError as error:
            raise HTTPException(error.status, detail={'code': error.code}) from None

    @router.get('/documents/{identifier}', response_model=DocumentRead)
    def document(identifier: UUID, owner: str = Depends(owner_dependency)):
        return require_document(owner, identifier)

    @router.post('/documents/{identifier}/copies', response_model=DocumentRead, status_code=201)
    def copy(identifier: UUID, payload: CopyWrite, owner: str = Depends(owner_dependency)):
        try:
            return packages.copy_document(store, owner, identifier, payload)
        except (Conflict, GenerationState) as error:
            raise expansion_error(error) from None

    @router.get('/packages', response_model=list[PackageRead])
    def package_list(owner: str = Depends(owner_dependency)):
        return packages.list_packages(store, owner)

    @router.post('/packages', response_model=PackageRead, status_code=201)
    def package_create(payload: PackageWrite, owner: str = Depends(owner_dependency)):
        try:
            return packages.build_package(store, owner, payload)
        except (Conflict, GenerationState, ValueError, OSError, service.MaterialError) as error:
            raise expansion_error(error) from None

    @router.get('/packages/{identifier}', response_model=PackageRead)
    def package_read(identifier: UUID, owner: str = Depends(owner_dependency)):
        try:
            return packages.get_package(store, owner, identifier)
        except GenerationState as error:
            raise expansion_error(error) from None

    @router.get('/packages/{identifier}/download')
    def package_download(identifier: UUID, owner: str = Depends(owner_dependency)):
        try:
            record, content = packages.get_package(store, owner, identifier, archive=True)
        except GenerationState as error:
            raise expansion_error(error) from None
        return Response(content, media_type='application/zip', headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(packages.safe_name(record.title) + '.zip', safe=''),
            'Cache-Control': 'no-store'})

    @router.delete('/packages/{identifier}', status_code=204)
    def package_delete(identifier: UUID, owner: str = Depends(owner_dependency)):
        try:
            packages.delete_package(store, owner, identifier)
        except GenerationState as error:
            raise expansion_error(error) from None

    @router.patch('/documents/{identifier}', response_model=DocumentRead)
    def edit(identifier: UUID, payload: EditWrite, owner: str = Depends(owner_dependency)):
        if require_document(owner, identifier).kind == 'application_form' and any(
                getattr(payload, key) is not None for key in ('title', 'body', 'reviewed')):
            raise HTTPException(422, detail={'code': 'FORM_EDITOR_REQUIRED'})
        try:
            result = store.edit(owner, identifier, payload)
        except Conflict:
            raise HTTPException(409, detail={'code': 'DOCUMENT_REVISION_CONFLICT'}) from None
        except GenerationState as error:
            raise HTTPException(404, detail={'code': error.code}) from None
        if result is None:
            raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
        return result

    @router.delete('/documents/{identifier}', status_code=204)
    def delete(identifier: UUID, owner: str = Depends(owner_dependency)):
        if not store.delete(owner, identifier):
            raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})

    @router.get('/documents/{identifier}/versions', response_model=list[DocumentSummary])
    def versions(identifier: UUID, owner: str = Depends(owner_dependency)):
        require_document(owner, identifier)
        return store.versions(owner, identifier)

    @router.get('/documents/{identifier}/versions/{revision}', response_model=DocumentRead)
    def version(identifier: UUID, revision: int, owner: str = Depends(owner_dependency)):
        return require_document(owner, identifier, revision)

    @router.get('/documents/{identifier}/preview', response_model=PdfPreview)
    def preview(identifier: UUID, revision: int = Query(ge=1), page: int = Query(1, ge=1, le=80),
                owner: str = Depends(owner_dependency)):
        record = require_document(owner, identifier, revision)
        from pypdf import PdfReader
        from ..reading.images import pdf_page, encode
        try:
            if record.kind == 'application_form':
                from .forms.service import export as export_form
                content, _ = export_form(store, owner, record, 'pdf')
            else:
                content, _ = export_document(record, 'pdf', store=store, owner=owner)
            page_count = len(PdfReader(BytesIO(content)).pages)
            if page_count > 80:
                raise HTTPException(422, detail={'code': 'PREVIEW_TOO_MANY_PAGES'})
            if page > page_count:
                raise HTTPException(422, detail={'code': 'PREVIEW_PAGE_RANGE'})
            image = pdf_page(content, page)
            try:
                encoded = base64.b64encode(encode(image, 85)).decode('ascii')
            finally:
                image.close()
        except service.MaterialError as error:
            raise HTTPException(error.status, detail={'code': error.code}) from None
        except ValueError as error:
            from .office import OfficeError
            if isinstance(error, OfficeError):
                raise HTTPException(error.status, detail={'code': error.code}) from None
            if str(error) == 'PDF_GLYPH_UNSUPPORTED':
                raise HTTPException(422, detail={'code': 'PDF_GLYPH_UNSUPPORTED'}) from None
            raise HTTPException(422, detail={'code': 'PREVIEW_UNAVAILABLE'}) from None
        return PdfPreview(document_id=record.id, revision=record.revision, page=page,
                          page_count=page_count, image='data:image/jpeg;base64,' + encoded)

    @router.get('/documents/{identifier}/export/{format}')
    def export(identifier: UUID, format: Literal['md', 'txt', 'docx', 'pdf', 'pptx'],
               revision: int | None = Query(None, ge=1), owner: str = Depends(owner_dependency)):
        record = require_document(owner, identifier, revision)
        if record.kind == 'application_form':
            from .forms.service import export as export_form
            try:
                content, media_type = export_form(store, owner, record, format)
            except service.MaterialError as error:
                raise HTTPException(error.status, detail={'code': error.code}) from None
            return Response(content, media_type=media_type, headers={
                'Content-Disposition': "attachment; filename*=UTF-8''" + quote(filename(record.title) + '.' + format, safe=''),
                'Cache-Control': 'no-store'})
        try:
            content, media_type = export_document(record, format, store=store, owner=owner)
        except ValueError as error:
            from .office import OfficeError
            if isinstance(error, OfficeError):
                raise HTTPException(error.status, detail={'code': error.code}) from None
            if str(error) == 'PDF_GLYPH_UNSUPPORTED' or str(error).startswith(('RESUME_', 'PPT_', 'TEMPLATE_')):
                raise HTTPException(422, detail={'code': str(error)}) from None
            raise
        output_name = filename(record.title) + f'-v{record.revision}.' + format
        return Response(content, media_type=media_type, headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(output_name, safe=''), 'Cache-Control': 'no-store'})

    from .certificates import add_routes as add_certificate_routes
    from .forms.api import add_routes as add_form_routes
    add_form_routes(router, store, profiles, applications, owner_dependency)
    add_certificate_routes(router, store, profiles, owner_dependency)
    add_resume_routes(router, store, profiles, owner_dependency)
    add_assist_routes(router, store, profiles, applications, owner_dependency)
    add_ppt_routes(router, store, profiles, applications, owner_dependency)
    from .submission.api import add_routes as add_submission_routes
    from .smart import add_routes as add_smart_routes
    add_submission_routes(router, store, profiles, applications, owner_dependency)
    add_smart_routes(router, store, profiles, applications, owner_dependency)
    return router
