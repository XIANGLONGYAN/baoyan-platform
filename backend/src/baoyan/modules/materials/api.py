import asyncio
from typing import Literal
from uuid import UUID
from urllib.parse import quote

from fastapi import APIRouter, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse, Response

from . import service
from .documents import MAX_UPLOAD, MIME, export_document, filename, read_document
from .schemas import Capabilities, KINDS, DocumentRead, DocumentSummary, DocumentWrite, EditWrite, FileRead, GenerateWrite
from .store import Conflict, GenerationState, MaterialStore


def create_router(store: MaterialStore, profiles, owner_dependency):
    router = APIRouter(prefix='/web-api/materials', tags=['materials'])

    def require_document(owner, identifier, revision=None):
        record = store.read(owner, identifier, revision)
        if record is None:
            raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
        return record

    @router.get('/capabilities', response_model=Capabilities)
    def capabilities(owner: str = Depends(owner_dependency)):
        try:
            service.ModelConfig.from_env()
            ready = True
        except service.MaterialError:
            ready = False
        return Capabilities(generation_ready=ready, kinds=KINDS, upload_limit_bytes=MAX_UPLOAD,
                            file_formats=list(MIME), export_formats=['md', 'txt', 'docx', 'pdf', 'pptx'])

    @router.get('/files', response_model=list[FileRead])
    def files(owner: str = Depends(owner_dependency)):
        return store.files(owner)

    @router.post('/files', response_model=FileRead, status_code=201)
    async def upload(file: UploadFile = File(), owner: str = Depends(owner_dependency)):
        try:
            data = await file.read(MAX_UPLOAD + 1)
            name = filename(file.filename)
            if len(data) > MAX_UPLOAD:
                raise HTTPException(413, detail={'code': 'FILE_TOO_LARGE'})
            media_type, text, warning = await asyncio.to_thread(read_document, name, data)
            return store.add_file(owner, name, media_type, data, text, warning)
        except HTTPException:
            raise
        except GenerationState as error:
            raise HTTPException(429, detail={'code': error.code}) from None
        except Exception:
            raise HTTPException(422, detail={'code': 'FILE_PARSE_FAILED'}) from None
        finally:
            await file.close()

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
        if not store.delete_file(owner, identifier):
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})

    @router.get('/documents', response_model=list[DocumentSummary])
    def documents(owner: str = Depends(owner_dependency)):
        return store.list(owner)

    @router.post('/documents', response_model=DocumentRead, status_code=201)
    def create(payload: DocumentWrite, owner: str = Depends(owner_dependency)):
        return store.create(owner, payload)

    @router.post('/generate', response_model=DocumentRead)
    async def generate(payload: GenerateWrite, owner: str = Depends(owner_dependency)):
        try:
            return await service.generate(store, profiles, owner, payload)
        except Conflict:
            raise HTTPException(409, detail={'code': 'MATERIAL_REQUEST_CONFLICT'}) from None
        except GenerationState as error:
            raise HTTPException(409, detail={'code': error.code}) from None
        except service.MaterialError as error:
            raise HTTPException(error.status, detail={'code': error.code}) from None

    @router.get('/documents/{identifier}', response_model=DocumentRead)
    def document(identifier: UUID, owner: str = Depends(owner_dependency)):
        return require_document(owner, identifier)

    @router.patch('/documents/{identifier}', response_model=DocumentRead)
    def edit(identifier: UUID, payload: EditWrite, owner: str = Depends(owner_dependency)):
        try:
            result = store.edit(owner, identifier, payload)
        except Conflict:
            raise HTTPException(409, detail={'code': 'DOCUMENT_REVISION_CONFLICT'}) from None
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

    @router.get('/documents/{identifier}/export/{format}')
    def export(identifier: UUID, format: Literal['md', 'txt', 'docx', 'pdf', 'pptx'],
               revision: int | None = Query(None, ge=1), owner: str = Depends(owner_dependency)):
        record = require_document(owner, identifier, revision)
        try:
            content, media_type = export_document(record, format)
        except ValueError as error:
            if str(error) == 'PDF_GLYPH_UNSUPPORTED':
                raise HTTPException(422, detail={'code': 'PDF_GLYPH_UNSUPPORTED'}) from None
            raise
        output_name = filename(record.title) + f'-v{record.revision}.' + format
        return Response(content, media_type=media_type, headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(output_name, safe=''), 'Cache-Control': 'no-store'})

    return router
