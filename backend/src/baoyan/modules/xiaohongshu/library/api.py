from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query

from .schemas import CaptureWrite, Edit, Entry, Item, Kind, SourceKind, Page, SourcePage, Summarize, Summary
from .service import SourceError, capture_source, source_search
from .store import Conflict, UNSPECIFIED_FOLDER


def create_router(store, tasks, notices, owner_dependency, materials=None, message_path=None, *, xhs_link_reader=None):
    router = APIRouter(prefix='/web-api/information-library', tags=['information-library'])

    from .organization import add_routes, check_message
    add_routes(router, store, owner_dependency, message_path, tasks, xhs_link_reader)

    @router.get('/capabilities', response_model=dict[str, bool])
    def capabilities(owner: str = Depends(owner_dependency)):
        from baoyan.model_api import ModelConfig, ModelError
        try:
            ModelConfig.from_env()
            return {'model_configured': True}
        except ModelError:
            return {'model_configured': False}

    @router.get('/saved', response_model=Entry | None)
    def saved(key: str = Query(min_length=1, max_length=250), owner: str = Depends(owner_dependency)):
        result = store.by_key(owner, key)
        return Entry(**result.model_dump(exclude={'snapshot'})) if result else None

    @router.post('/items', response_model=Item, status_code=201)
    def capture(payload: CaptureWrite, owner: str = Depends(owner_dependency), folder: UUID | None = None):
        destination = folder if folder is not None else UNSPECIFIED_FOLDER
        if 'folder_id' in payload.model_fields_set:
            if folder is not None and folder != payload.folder_id:
                raise HTTPException(422, detail={'code': 'LIBRARY_FOLDER_CONFLICT'})
            destination = payload.folder_id
        try:
            snapshot = capture_source(owner, payload, tasks, notices)
            return store.capture(owner, snapshot, folder=destination)
        except SourceError as error:
            raise HTTPException(404 if str(error) == 'LIBRARY_SOURCE_NOT_FOUND' else 409, detail={'code': str(error)}) from None
        except Conflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None

    @router.get('/items', response_model=Page)
    def items(owner: str = Depends(owner_dependency), query: str = Query(default='', max_length=200),
              kind: SourceKind | None = None, folder: str = Query(default='', max_length=40), tag: str = Query(default='', max_length=40), active: bool = True,
              offset: int = Query(default=0, ge=0, le=100000), limit: int = Query(default=20, ge=1, le=50)):
        return store.list(owner, query=query, kind=kind, folder=folder, tag=tag, active=active, offset=offset, limit=limit)

    @router.get('/items/{identifier}', response_model=Item)
    def item(identifier: UUID, owner: str = Depends(owner_dependency)):
        result = store.get(owner, identifier)
        if result is None:
            raise HTTPException(404, detail={'code': 'LIBRARY_ITEM_NOT_FOUND'})
        return result

    @router.patch('/items/{identifier}', response_model=Item)
    def edit(identifier: UUID, payload: Edit, owner: str = Depends(owner_dependency)):
        try:
            result = store.edit(owner, identifier, payload)
        except Conflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None
        if result is None:
            raise HTTPException(404, detail={'code': 'LIBRARY_ITEM_NOT_FOUND'})
        return result

    @router.get('/sources', response_model=SourcePage)
    def sources(owner: str = Depends(owner_dependency), query: str = Query(default='', max_length=200),
                kind: Kind | None = None, offset: int = Query(default=0, ge=0, le=100000),
                limit: int = Query(default=20, ge=1, le=50)):
        return source_search(owner, tasks, notices, store, query=query, kind=kind, offset=offset, limit=limit)

    @router.post('/summaries', response_model=Summary, status_code=201)
    async def summarize(payload: Summarize, owner: str = Depends(owner_dependency)):
        import asyncio
        from baoyan.model_api import ModelError
        from baoyan.modules.materials.store import GenerationState
        from .summary import generate
        try:
            summary, created = store.begin_summary(
                owner, payload, check_message=lambda identifier: check_message(message_path, owner, identifier),
            )
        except Conflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None
        if not created:
            return summary
        try:
            summary = await generate(summary)
        except asyncio.CancelledError:
            summary.status, summary.error = 'interrupted', 'LIBRARY_SUMMARY_INTERRUPTED'
            raise
        except ModelError as error:
            summary.status, summary.error = 'failed', error.code
        except Exception:
            summary.status, summary.error = 'failed', 'LIBRARY_SUMMARY_FAILED'
        finally:
            store.save_summary(owner, summary)
        return summary

    @router.get('/summaries', response_model=list[Summary])
    def summaries(owner: str = Depends(owner_dependency)):
        return store.summaries(owner)

    @router.get('/summaries/{identifier}', response_model=Summary)
    def summary(identifier: UUID, owner: str = Depends(owner_dependency)):
        record = store.summary(owner, identifier)
        if not record:
            raise HTTPException(404, detail={'code': 'LIBRARY_SUMMARY_NOT_FOUND'})
        return record

    from baoyan.modules.materials.schemas import FileRead

    @router.post('/summaries/{identifier}/material', response_model=FileRead)
    def material(identifier: UUID, owner: str = Depends(owner_dependency)):
        from baoyan.model_api import ModelError
        from baoyan.modules.materials.store import GenerationState
        from .summary import export
        if materials is None:
            raise HTTPException(503, detail={'code': 'MATERIALS_NOT_AVAILABLE'})
        record = store.summary(owner, identifier)
        if not record:
            raise HTTPException(404, detail={'code': 'LIBRARY_SUMMARY_NOT_FOUND'})
        try:
            result = export(record, owner, materials)
        except ModelError as error:
            raise HTTPException(error.status, detail={'code': error.code}) from None
        except GenerationState as error:
            raise HTTPException(413 if error.code == 'FILE_STORAGE_LIMIT' else 409, detail={'code': error.code}) from None
        record.material_file_id = result.id
        store.save_summary(owner, record)
        return result

    return router
