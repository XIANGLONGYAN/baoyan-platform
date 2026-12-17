"""An additive start contract; legacy Start serialization and receipts stay unchanged."""
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import Field, model_validator

from .schemas import Round, Start, Session, SessionSummary
from .question_bank import QuestionBank
from .store import Conflict


class PreparedStart(Start):
    material_revision: int | None = Field(default=None, ge=1)
    question_id: UUID | None = None
    question_revision: int | None = Field(default=None, ge=1)
    previous_session_id: UUID | None = None
    previous_question_number: int | None = Field(default=None, ge=1, le=10)
    review_step_index: int | None = Field(default=None, ge=0, le=5)
    mode: Literal['quick', 'structured'] = 'quick'

    @model_validator(mode='after')
    def complete_references(self):
        if self.material_revision is not None and self.material_id is None:
            raise ValueError('材料版本需要材料ID')
        if (self.question_id is None) != (self.question_revision is None):
            raise ValueError('选择题库题时必须指定版本')
        if (self.previous_question_number is not None or self.review_step_index is not None) and self.previous_session_id is None:
            raise ValueError('重练题号或复盘项需要原会话ID')
        if self.question_id and self.previous_question_number is not None:
            raise ValueError('首题只能从题库或历史题选择其一')
        if self.mode == 'structured' and (self.max_questions < 6 or self.question_id or self.previous_question_number is not None):
            raise ValueError('完整环节需至少6题，且不能指定首题')
        return self


def create_router(store, profiles, materials, owner_dependency, queued):
    router = APIRouter(tags=['interview-preparation'])

    @router.post('/prepared-sessions', response_model=Session, status_code=202)
    def start(payload: PreparedStart, owner: str = Depends(owner_dependency)):
        try:
            previous = store.replay(owner, payload)
            if previous:
                from .store import public
                return public(previous)
            profile = profiles.read(owner, payload.profile_revision)
            if not profile:
                raise HTTPException(404, detail={'code': 'PROFILE_NOT_FOUND'})
            document = materials.read(owner, payload.material_id, payload.material_revision) if payload.material_id else None
            if payload.material_id and not document:
                raise HTTPException(404, detail={'code': 'DOCUMENT_NOT_FOUND'})
            if document and len(document.body) > 24000:
                raise HTTPException(422, detail={'code': 'INTERVIEW_MATERIAL_TOO_LARGE'})
            from .service import context
            import json
            if len(json.dumps([f.model_dump() for f in context({'_profile': profile.model_dump(mode='json'), '_material': document.model_dump(mode='json') if document else None})], ensure_ascii=False)) > 65000:
                raise HTTPException(422, detail={'code': 'INTERVIEW_CONTEXT_TOO_LARGE'})
            preparation = {'mode': payload.mode, 'question': None, 'parent': None, 'review_step': None,
                           'medium': 'video' if payload.medium == 'voice' else 'text'}
            if payload.question_id:
                bank = QuestionBank(store)
                current = bank.read(owner, payload.question_id)
                question = bank.read(owner, payload.question_id, payload.question_revision)
                if not current or not question:
                    raise HTTPException(404, detail={'code': 'BANK_NOT_FOUND'})
                if current.archived:
                    raise Conflict('BANK_QUESTION_ARCHIVED')
                # Answer notes are deliberately not supplied to the interviewer.
                preparation['question'] = question.model_dump(mode='json', include={'id', 'revision', 'prompt', 'source_kind', 'source_title', 'source_url', 'year', 'school'})
            if payload.previous_session_id:
                parent = store.read(owner, payload.previous_session_id)
                if not parent:
                    raise HTTPException(404, detail={'code': 'INTERVIEW_NOT_FOUND'})
                round = next((r for r in parent['rounds'] if r['number'] == payload.previous_question_number), None) if payload.previous_question_number else None
                if payload.previous_question_number and not round:
                    raise HTTPException(404, detail={'code': 'INTERVIEW_NOT_FOUND'})
                source = parent.get('preparation') or {}
                question_source = (source.get('question') or (source.get('parent') or {}).get('question_source')) if payload.previous_question_number == 1 else None
                preparation['parent'] = {'session_id': parent['id'], 'question_number': payload.previous_question_number, 'round': Round.model_validate(round).model_dump(mode='json') if round else None, 'question_source': question_source}
                if payload.review_step_index is not None:
                    steps = (parent.get('report') or {}).get('next_steps', [])
                    if payload.review_step_index >= len(steps):
                        raise HTTPException(422, detail={'code': 'INTERVIEW_REVIEW_STEP_NOT_FOUND'})
                    preparation['review_step'] = steps[payload.review_step_index]
            return queued(store.create(owner, payload, profile.model_dump(mode='json'), document.model_dump(mode='json') if document else None, preparation=preparation))
        except Conflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None

    @router.get('/sessions/{identifier}/practice-links', response_model=list[SessionSummary])
    def links(identifier: UUID, owner: str = Depends(owner_dependency)):
        if not store.read(owner, identifier):
            raise HTTPException(404, detail={'code': 'INTERVIEW_NOT_FOUND'})
        with store.db() as db:
            rows = db.execute('SELECT s.body FROM interview_practice_links l JOIN interview_sessions s ON s.id=l.child_id AND s.owner=l.owner WHERE l.owner=? AND l.parent_id=? ORDER BY l.rowid', (owner, str(identifier))).fetchall()
        import json
        return [SessionSummary(**{key: value for key, value in json.loads(r[0]).items() if key in SessionSummary.model_fields}) for r in rows]

    return router
