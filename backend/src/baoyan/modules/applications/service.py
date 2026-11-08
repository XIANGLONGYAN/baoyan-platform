from fastapi import HTTPException
from .schemas import MaterialReference


def bind_context(profiles,materials,owner,data):
    data = data.model_copy(deep=True)
    profile = profiles.read(owner, data.profile_revision) if data.profile_revision else None
    if data.profile_revision and not profile: raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
    refs = []
    for item in data.checklist:
        if item.material_id:
            document = materials.read(owner, item.material_id, item.material_revision)
            if not document: raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
            item.material_revision = document.revision
            refs.append(MaterialReference(item_id=item.id, material_id=document.id, revision=document.revision, title=document.title))
    return data, refs, profile.profile_hash if profile else None
