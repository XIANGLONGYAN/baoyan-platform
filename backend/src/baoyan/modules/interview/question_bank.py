"""Private, versioned preparation questions; imports never modify interview history."""
import hashlib
import json
from typing import Annotated, Literal
from uuid import UUID, uuid4
from urllib.parse import urlsplit

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, StringConstraints, field_validator

from .schemas import Input, Track
from .store import Conflict, canonical, now

Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=160)]
SourceKind = Literal['official', 'recollection', 'personal', 'ai']


class QuestionWrite(Input):
    prompt: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=2000)]
    track: Track = 'comprehensive'
    category: Short = ''
    tags: list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=40)]] = Field(default_factory=list, max_length=12)
    school: Short = ''
    year: int | None = Field(default=None, ge=2000, le=2100)
    source_kind: SourceKind = 'personal'
    source_title: Short = ''
    source_url: str = Field(default='', max_length=2000)
    source_quote: str = Field(default='', max_length=6000)
    answer_notes: str = Field(default='', max_length=12000)
    archived: bool = False

    @field_validator('tags')
    @classmethod
    def unique_tags(cls, value):
        return list(dict.fromkeys(value))

    @field_validator('source_url')
    @classmethod
    def public_link(cls, value):
        value = value.strip()
        if value:
            url = urlsplit(value)
            if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
                raise ValueError('来源须为不含账号密码的HTTP或HTTPS链接')
        return value


class QuestionCreate(QuestionWrite):
    request_id: UUID


class QuestionEdit(QuestionCreate):
    expected_revision: int = Field(ge=1)


class ImportQuestion(Input):
    request_id: UUID
    session_id: UUID
    question_number: int = Field(ge=1, le=10)


class FrozenOrigin(Input):
    question_source: dict | None = None
    session_id: UUID
    question_number: int
    session_created_at: str
    profile_revision: int | None
    material: dict | None
    round: dict


class BankQuestion(QuestionWrite):
    id: UUID
    revision: int
    created_at: str
    updated_at: str
    origin: FrozenOrigin | None = None


class QuestionPage(Input):
    items: list[BankQuestion]
    total: int
    offset: int
    limit: int


def init(db):
    db.executescript('''
        CREATE TABLE IF NOT EXISTS interview_questions(
            id TEXT PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS interview_questions_owner ON interview_questions(owner);
        CREATE TABLE IF NOT EXISTS interview_question_versions(
            id TEXT NOT NULL, owner TEXT NOT NULL, revision INTEGER NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(id,revision));
        CREATE TABLE IF NOT EXISTS interview_bank_receipts(
            owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL, body TEXT NOT NULL,
            PRIMARY KEY(owner,request_id));
    ''')


class QuestionBank:
    def __init__(self, store):
        self.store = store

    def read(self, owner, identifier, revision=None, *, db=None):
        if db is None:
            with self.store.db() as connection:
                return self.read(owner, identifier, revision, db=connection)
        if revision is None:
            row = db.execute('SELECT body FROM interview_questions WHERE owner=? AND id=?', (owner, str(identifier))).fetchone()
        else:
            row = db.execute('SELECT body FROM interview_question_versions WHERE owner=? AND id=? AND revision=?', (owner, str(identifier), revision)).fetchone()
        return BankQuestion.model_validate_json(row[0]) if row else None

    def list(self, owner, query='', scope='active', offset=0, limit=30):
        with self.store.db() as db:
            rows = db.execute('SELECT body FROM interview_questions WHERE owner=? ORDER BY rowid DESC', (owner,)).fetchall()
        # Parameter-free matching: '%' and '_' are literal text, never wildcard SQL.
        items = [BankQuestion.model_validate_json(row[0]) for row in rows]
        items = [r for r in items if (scope == 'all' or r.archived == (scope == 'archived')) and
                 (not query or query.casefold() in '\n'.join([r.prompt, r.category, *r.tags, r.school, r.source_title, r.answer_notes]).casefold())]
        return QuestionPage(items=items[offset:offset+limit], total=len(items), offset=offset, limit=limit)

    def versions(self, owner, identifier):
        with self.store.db() as db:
            return [BankQuestion.model_validate_json(r[0]) for r in db.execute(
                'SELECT body FROM interview_question_versions WHERE owner=? AND id=? ORDER BY revision DESC', (owner, str(identifier)))]

    def save(self, owner, payload, identifier=None):
        operation = 'import' if isinstance(payload, ImportQuestion) else 'edit' if identifier else 'create'
        fingerprint = hashlib.sha256(canonical({'operation': operation, 'id': str(identifier or ''), 'input': payload.model_dump(mode='json')}).encode()).hexdigest()
        with self.store.db() as db:
            db.execute('BEGIN IMMEDIATE')
            receipt = db.execute('SELECT * FROM interview_bank_receipts WHERE owner=? AND request_id=?', (owner, str(payload.request_id))).fetchone()
            if receipt:
                if receipt['fingerprint'] != fingerprint:
                    raise Conflict('BANK_REQUEST_CONFLICT')
                return BankQuestion.model_validate_json(receipt['body'])
            previous = self.read(owner, identifier, db=db) if identifier else None
            if identifier and not previous:
                return None
            if previous and payload.expected_revision != previous.revision:
                raise Conflict('BANK_REVISION_CONFLICT')
            origin = previous.origin if previous else None
            if isinstance(payload, ImportQuestion):
                session = self.store._read(db, payload.session_id, owner)
                if not session:
                    return None
                round = next((r for r in session['rounds'] if r['number'] == payload.question_number), None)
                if not round:
                    return None
                preparation = session.get('preparation') or {}
                question_source = (preparation.get('question') or (preparation.get('parent') or {}).get('question_source')) if round['number'] == 1 else None
                origin = FrozenOrigin(question_source=question_source, session_id=session['id'], question_number=round['number'], session_created_at=session['created_at'],
                                      profile_revision=session['request']['profile_revision'], material=session.get('material'), round=round)
                source = question_source or {}
                data = QuestionWrite(prompt=round['question']['prompt'], track=session['request']['track'], source_kind=source.get('source_kind', 'ai'),
                                     source_title=source.get('source_title', '本人面试练习中的AI题目'), source_url=source.get('source_url', ''), year=source.get('year'), school=source.get('school', '')).model_dump()
            else:
                data = payload.model_dump(include=QuestionWrite.model_fields.keys())
                if origin:
                    data['source_kind'] = (origin.question_source or {}).get('source_kind', 'ai')
            if not previous and db.execute('SELECT count(*) FROM interview_questions WHERE owner=?', (owner,)).fetchone()[0] >= 2000:
                raise Conflict('BANK_LIMIT_REACHED')
            record = BankQuestion(**data, id=previous.id if previous else uuid4(), revision=previous.revision+1 if previous else 1,
                                  created_at=previous.created_at if previous else now(), updated_at=now(), origin=origin)
            body = record.model_dump_json()
            db.execute('INSERT INTO interview_questions VALUES(?,?,?) ON CONFLICT(id) DO UPDATE SET body=excluded.body', (str(record.id), owner, body))
            db.execute('INSERT INTO interview_question_versions VALUES(?,?,?,?)', (str(record.id), owner, record.revision, body))
            db.execute('INSERT INTO interview_bank_receipts VALUES(?,?,?,?)', (owner, str(payload.request_id), fingerprint, body))
            return record


def create_router(store, owner_dependency):
    bank = QuestionBank(store)
    router = APIRouter(prefix='/questions', tags=['interview-preparation'])

    def require(record):
        if record is None:
            raise HTTPException(404, detail={'code': 'BANK_NOT_FOUND'})
        return record

    def save(owner, payload, identifier=None):
        try:
            return require(bank.save(owner, payload, identifier))
        except Conflict as error:
            raise HTTPException(409, detail={'code': str(error)}) from None

    @router.get('', response_model=QuestionPage)
    def listing(owner: str = Depends(owner_dependency), query: str = Query(default='', max_length=160),
                scope: Literal['active', 'archived', 'all'] = 'active', offset: int = Query(default=0, ge=0), limit: int = Query(default=30, ge=1, le=100)):
        return bank.list(owner, query.strip(), scope, offset, limit)

    @router.post('', response_model=BankQuestion, status_code=201)
    def create(payload: QuestionCreate, owner: str = Depends(owner_dependency)):
        return save(owner, payload)

    @router.post('/from-session', response_model=BankQuestion, status_code=201)
    def import_question(payload: ImportQuestion, owner: str = Depends(owner_dependency)):
        return save(owner, payload)

    @router.get('/{identifier}', response_model=BankQuestion)
    def read(identifier: UUID, owner: str = Depends(owner_dependency)):
        return require(bank.read(owner, identifier))

    @router.patch('/{identifier}', response_model=BankQuestion)
    def edit(identifier: UUID, payload: QuestionEdit, owner: str = Depends(owner_dependency)):
        return save(owner, payload, identifier)

    @router.get('/{identifier}/versions', response_model=list[BankQuestion])
    def versions(identifier: UUID, owner: str = Depends(owner_dependency)):
        require(bank.read(owner, identifier))
        return bank.versions(owner, identifier)

    @router.get('/{identifier}/versions/{revision}', response_model=BankQuestion)
    def version(identifier: UUID, revision: int, owner: str = Depends(owner_dependency)):
        return require(bank.read(owner, identifier, revision))

    return router
