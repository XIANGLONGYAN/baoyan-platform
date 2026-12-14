"""Browser routes; ownership always comes from the verified workspace session."""
from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Path
from uuid import UUID
from .schemas import BasicWrite, RecordWrite, VersionWrite
from pydantic import ValidationError

from .schemas import DraftRead, DraftWrite, ProfileRead, ProfileStatus, ProfileWrite, StudentProfile, ValidationRead, profile_issues
from .store import ProfileStore, RevisionConflict
from .original import (AssistWrite, Operation, OriginalConfirmWrite, OriginalDraftRead, OriginalDraftWrite,
                       OriginalRevisionRead, OriginalStateRead, confirmed_student, original_issues, private_state)
from . import assist
from .original import ReviewReply, ReviewTurn
from .review import review_payload, InvalidCorrection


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

    def edit(owner, payload, operation, identifier=None):
        if operation == 'record' and payload.record.id != identifier:
            raise HTTPException(422, detail={'code': 'RECORD_ID_MISMATCH'})
        try:
            return store.edit_portfolio(owner, payload, operation, identifier)
        except RevisionConflict:
            raise HTTPException(409, detail={'code': 'PROFILE_REVISION_CONFLICT'}) from None
        except KeyError as error:
            raise HTTPException(404, detail={'code': error.args[0]}) from None
        except ValueError:
            raise HTTPException(422, detail={'code': 'PROFILE_INVALID_RECORD'}) from None

    @router.put('/basic', response_model=ProfileRead)
    def basic(payload: BasicWrite, owner: str = Depends(owner_dependency)):
        return edit(owner, payload, 'basic')

    @router.put('/records/{identifier}', response_model=ProfileRead)
    def record(identifier: UUID, payload: RecordWrite, owner: str = Depends(owner_dependency)):
        return edit(owner, payload, 'record', identifier)

    @router.delete('/records/{identifier}', response_model=ProfileRead)
    def delete_record(identifier: UUID, payload: VersionWrite, owner: str = Depends(owner_dependency)):
        return edit(owner, payload, 'delete', identifier)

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
        if issues and not payload.allow_incomplete:
            raise HTTPException(422, detail={"code": "PROFILE_INCOMPLETE", "issues": [i.model_dump() for i in issues]})
        try:
            return store.confirm(owner, payload, [i.field for i in issues])
        except InvalidCorrection:
            raise HTTPException(422, detail={"code": "INVALID_PROFILE_CORRECTION"}) from None
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REVISION_CONFLICT"}) from None

    @router.post("/original/visit", status_code=204)
    def original_visit(owner: str = Depends(owner_dependency)):
        store.record_visit(owner)

    @router.get("/original/state", response_model=OriginalStateRead)
    def original_state(owner: str = Depends(owner_dependency)):
        state, revision, draft_revision, latest = store.original_state(owner)
        # Reuse existing timestamps; no schema migration or change to the shared store.
        with store.connection() as connection:
            draft = connection.execute("SELECT updated_at FROM questionnaire_drafts WHERE owner=?", (owner,)).fetchone()
            source = connection.execute("SELECT body FROM profiles WHERE owner=? ORDER BY revision DESC", (owner,)).fetchall()
        records = (ProfileRead.model_validate_json(row["body"]) for row in source)
        questionnaire = next((record for record in records if record.questionnaire_state is not None), None)
        dates = [date for date in (draft[0] if draft else None, questionnaire.created_at if questionnaire else None) if date]
        completion = (state or {}).get("completion", {})
        newer_draft = bool(draft and (not questionnaire or draft[0] > questionnaire.created_at))
        # A complete but unconfirmed draft still needs Continue so its answers can be saved.
        complete = bool(questionnaire and not newer_draft and (
            completion.get("is_complete") is True if isinstance(completion, dict) and "is_complete" in completion
            else not original_issues(questionnaire.student_profile)))
        return OriginalStateRead(state=state, profile_revision=revision, draft_revision=draft_revision, latest=latest,
                                 ai=assist.status(), last_saved_at=max(dates) if dates else None, questionnaire_complete=complete)

    @router.post("/original/draft", response_model=OriginalDraftRead)
    def original_draft(payload: OriginalDraftWrite, owner: str = Depends(owner_dependency)):
        try:
            return store.original_draft(owner, payload.state, payload.expected_revision)
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REVISION_CONFLICT", "message": "草稿已由其他页面更新，请先读取最新版本。"}) from None

    @router.post("/original/confirm", response_model=ProfileRead)
    def original_confirm(payload: OriginalConfirmWrite, owner: str = Depends(owner_dependency)):
        raw = payload.profile.get("student_profile")
        if not isinstance(raw, dict):
            raise HTTPException(422, detail={"code": "PROFILE_INCOMPLETE", "message": "缺少可核对的个人画像。"})
        try:
            student = confirmed_student(raw, allow_incomplete=payload.allow_incomplete)
        except (ValueError, TypeError, ValidationError):
            raise HTTPException(422, detail={"code": "PROFILE_INCOMPLETE", "message": "个人画像格式不正确，请核对成绩、年份和选项。"}) from None
        issues = original_issues(student)
        if issues and not payload.allow_incomplete:
            raise HTTPException(422, detail={"code": "PROFILE_INCOMPLETE", "message": issues[0].message, "issues": [i.model_dump() for i in issues]})
        # Preserve source snapshots separately from normalized downstream fields.
        original_profile = {k: v for k, v in payload.profile.items() if k not in {"token", "key", "collection", "credentials"}}
        try:
            return store.confirm(owner, ProfileWrite(student_profile=student, expected_revision=payload.expected_revision,
                                  request_id=payload.request_id, confirmed=True, data_processing_consent=True,
                                  allow_incomplete=payload.allow_incomplete,
                                  original_profile=original_profile, questionnaire_state=private_state(payload.state),
                                  review_changes=payload.review_changes),
                                 [i.field for i in issues],
                                 merge_questionnaire=True)
        except InvalidCorrection:
            raise HTTPException(422, detail={"code": "INVALID_PROFILE_CORRECTION"}) from None
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REVISION_CONFLICT", "message": "个人画像已更新，请先读取最新内容。"}) from None

    @router.get("/original/revisions/{revision}", response_model=OriginalRevisionRead)
    def original_revision(revision: int = Path(ge=1), owner: str = Depends(owner_dependency)):
        record = store.read(owner, revision)
        if record is None:
            raise HTTPException(404, detail={"code": "PROFILE_NOT_FOUND", "message": "没有找到这份个人画像。"})
        return OriginalRevisionRead(record=record, state=record.questionnaire_state, profile=record.original_profile)

    @router.post("/review", response_model=ReviewReply)
    async def review(turn: ReviewTurn, owner: str = Depends(owner_dependency)):
        try:
            payload = review_payload(turn, store, owner)
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REVISION_CONFLICT"}) from None
        except (ValueError, TypeError):
            raise HTTPException(422, detail={"code": "INVALID_REVIEW_INPUT"}) from None
        try:
            request = AssistWrite(payload=payload, consent=turn.consent, request_id=turn.request_id)
            return await assist.execute(store, owner, "profile-review", request)
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REQUEST_CONFLICT"}) from None
        except assist.AssistanceError as error:
            raise HTTPException(error.status, detail={"code": error.code, "message": error.message}) from None
        except (ValueError, TypeError):
            raise HTTPException(422, detail={"code": "INVALID_REVIEW_INPUT"}) from None

    @router.post("/assist/{operation}", response_model=dict)
    async def assistance(operation: Operation, payload: AssistWrite, owner: str = Depends(owner_dependency)):
        try:
            return await assist.execute(store, owner, operation, payload)
        except RevisionConflict:
            raise HTTPException(409, detail={"code": "PROFILE_REQUEST_CONFLICT", "message": "同一请求编号不能用于不同内容。"}) from None
        except assist.AssistanceError as error:
            raise HTTPException(error.status, detail={"code": error.code, "message": error.message}) from None

    return router
