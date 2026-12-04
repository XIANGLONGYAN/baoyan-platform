"""Small unified listing projections; never expose file text or generation context."""
import json
from typing import Literal
from uuid import UUID

from .schemas import Input, Kind


class FolderItem(Input):
    kind: Literal['document', 'file']
    id: UUID
    title: str
    material_kind: Kind | None = None
    filename: str | None = None
    media_type: str | None = None
    bytes: int | None = None
    revision: int | None = None
    reviewed: bool | None = None
    updated_at: str


def items_for(db, owner, folder_id):
    items = []
    for table in ('documents', 'files'):
        rows = db.execute(f"SELECT body FROM {table} WHERE owner=? AND json_extract(body,'$.folder_id')=?",
                          (owner, folder_id)).fetchall()
        for row in rows:
            value = json.loads(row['body'])
            if table == 'documents':
                items.append(FolderItem(kind='document', id=value['id'], title=value['title'],
                                        material_kind=value['kind'], revision=value['revision'],
                                        reviewed=value['reviewed'], updated_at=value['updated_at']))
            else:
                items.append(FolderItem(kind='file', id=value['id'], title=value['filename'],
                                        filename=value['filename'], media_type=value['media_type'], bytes=value['bytes'],
                                        updated_at=value.get('updated_at') or value['created_at']))
    return sorted(items, key=lambda item: (item.updated_at, str(item.id)), reverse=True)
