"""Authenticated file-template catalog, images and original downloads."""
import re
from urllib.parse import quote

from fastapi import Depends, HTTPException
from fastapi.responses import FileResponse

from .registry import TemplateMeta, get, registry


def add_routes(router, owner_dependency):
    registry()  # Scan once at app assembly, before any request validates a template id.

    def require(identifier):
        try:
            return get(identifier)
        except ValueError:
            raise HTTPException(404, detail={'code': 'TEMPLATE_NOT_FOUND'}) from None

    @router.get('/template-library', response_model=list[TemplateMeta])
    def library(owner: str = Depends(owner_dependency)):
        return [entry.meta for entry in registry().values()]

    @router.get('/template-library/{identifier}/images/{name}')
    def image(identifier: str, name: str, owner: str = Depends(owner_dependency)):
        entry = require(identifier)
        if name != 'thumbnail.png' and not re.fullmatch(r'preview-[1-7]\.png', name):
            raise HTTPException(404, detail={'code': 'TEMPLATE_NOT_FOUND'})
        try:
            return FileResponse(entry.file(name), media_type='image/png', headers={'Cache-Control': 'no-store'})
        except ValueError:
            raise HTTPException(404, detail={'code': 'TEMPLATE_NOT_FOUND'}) from None

    @router.get('/template-library/{identifier}/download')
    def download(identifier: str, owner: str = Depends(owner_dependency)):
        from ..documents import MIME
        entry = require(identifier)
        extension = entry.download_name.rsplit('.', 1)[-1]
        return FileResponse(entry.file(entry.download_name), media_type=MIME.get(extension, 'application/zip'), headers={
            'Content-Disposition': "attachment; filename*=UTF-8''" + quote(entry.meta.name + '.' + extension, safe=''),
            'Cache-Control': 'no-store'})
