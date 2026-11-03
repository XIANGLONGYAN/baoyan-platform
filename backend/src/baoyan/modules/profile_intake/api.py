"""Browser routes; ownership always comes from the verified workspace session."""
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Path

from .schemas import DraftRead, DraftWrite, ProfileRead, ProfileStatus, ProfileWrite, StudentProfile, ValidationRead, profile_issues
from .store import ProfileStore, RevisionConflict


def create_router(store: ProfileStore, owner_dependency: Callable) -> APIRouter:
    router = APIRouter(prefix="/web-api/profile-intake", tags=["profile-intake"])

    @router.get("", response_model=ProfileStatus)
    def status(owner: str = Depends(owner_dependency)):
        return store.status(owner)

    @router.get("/revisions/{revision}", response_model=ProfileRead)
    def revision(revision: int = Path(ge=1), owner: str = Depends(owner_dependency)):
        result = store.read(owner, revision)
        if result is None:
            raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND"})
        return result

    @router.post("/validate", response_model=ValidationRead)
    def validate(payload: StudentProfile, owner: str = Depends(owner_dependency)):
        issues = profile_issues(payload)
        return ValidationRead(complete=not issues, issues=issues)

    @router.post("/draft", response_model=DraftRead)
    def draft(payload: DraftWrite, owner: str = Depends(owner_dependency)):
        try:
            return store.draft(owner, payload)
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REVISION_CONFLICT"}) from None

    @router.post("/confirm", response_model=ProfileRead)
    def confirm(payload: ProfileWrite, owner: str = Depends(owner_dependency)):
        issues = profile_issues(payload.student_profile)
        if issues:
            raise HTTPException(422, detail={"code": "PROFILE_INCOMPLETE", "issues": [i.model_dump() for i in issues]})
        try:
            return store.confirm(owner, payload)
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REVISION_CONFLICT"}) from None

    return router
