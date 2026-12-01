"""Certificate extraction is a durable suggestion. Only explicit confirmation creates facts."""
import asyncio
import base64
from datetime import datetime, timezone
import hashlib
import re
from uuid import UUID, NAMESPACE_URL, uuid5

from fastapi import Depends, HTTPException
from pydantic import Field, StrictBool

from baoyan.model_api import ModelConfig, ModelError, private_completion as json_completion
from ..profile_intake.schemas import RecordWrite, ResumeRecord, VersionWrite
from ..profile_intake.store import canonical, RevisionConflict
from ..profile_intake.privacy import sanitize, private_values
from .schemas import Input
from .documents import filename


class RecognitionWrite(Input):
    request_id: UUID
    image_consent: StrictBool = False


class CertificateItem(Input):
    name: str = Field(min_length=1, max_length=300)
    level: str = Field('', max_length=300)
    organization: str = Field('', max_length=300)
    time: str = Field('', max_length=40)
    recipient: str = Field('', max_length=80)


class Extraction(Input):
    items: list[CertificateItem] = Field(default_factory=list, max_length=20)


class Suggestion(CertificateItem):
    record_id: UUID
    confirmed: bool = False
    recipient_mismatch: bool
    suggested_filename: str


class RecognitionRead(Input):
    request_id: UUID
    file_id: UUID
    sha256: str
    items: list[Suggestion]
    requires_confirmation: bool = True
    # Old durable results remain readable; only new recognitions record image consent.
    consented_at: datetime | None = None


class CertificateConfirm(VersionWrite):
    recognition_id: UUID
    item_index: int = Field(ge=0, le=19)
    confirmed: bool
    # Any correction is explicitly user-confirmed, rather than treated as a model fact.
    record: ResumeRecord | None = None


def get_result(profiles, owner, request_id):
    import json
    with profiles.connection() as db:
        row = db.execute('SELECT status,result FROM assist_calls WHERE owner=? AND request_id=?', (owner, str(request_id))).fetchone()
    if row is None or row['status'] != 'succeeded':
        raise ModelError('RECOGNITION_NOT_FOUND', 404)
    try:
        return RecognitionRead.model_validate(json.loads(row['result']))
    except ValueError:
        raise ModelError('RECOGNITION_NOT_FOUND', 404) from None


async def recognize(store, profiles, owner, identifier, payload):
    if payload.image_consent is not True:
        raise ModelError('IMAGE_CONSENT_REQUIRED', 422)
    consented_at = datetime.now(timezone.utc)
    file = store.file(owner, identifier)
    if file is None:
        raise ModelError('FILE_NOT_FOUND', 404)
    if not file.media_type.startswith('image/'):
        raise ModelError('FILE_IMAGE_REQUIRED', 422)
    fingerprint = hashlib.sha256(canonical(['certificate.v1', str(identifier), file.sha256]).encode()).hexdigest()
    day = datetime.now(timezone.utc).date().isoformat()
    state, previous = profiles.reserve_assist(owner, str(payload.request_id), fingerprint, day, 200)
    if state == 'succeeded':
        return RecognitionRead.model_validate(previous)
    if state == 'failed':
        raise ModelError(previous['code'], previous['status'])
    if state == 'running':
        raise ModelError('MODEL_REQUEST_RUNNING', 409)
    if state == 'budget_exhausted':
        raise ModelError('MODEL_DAILY_LIMIT', 429)
    try:
        # Pixels are not redacted: the user must explicitly approve this image before sending it.
        raw = await asyncio.to_thread((store.root / 'files' / str(identifier)).read_bytes)
        result, _, _ = await json_completion(ModelConfig.from_env(),
            '逐字提取证书上的名称、等级、颁发单位、颁发时间、获奖人。不要推断或补写缺失内容。'
            '无法确认的字段留空。只识别证书，非证书返回空items。不得输出电话、邮箱、身份证号、出生日期。',
            {'task': 'extract_certificate'}, Extraction,
            images=['data:' + file.media_type + ';base64,' + base64.b64encode(raw).decode('ascii')])
        latest = profiles.status(owner).latest
        name = latest.basic.name if latest and latest.basic else ''
        values = private_values(latest) if latest else ()
        items = []
        for index, item in enumerate(result.items):
            clean = CertificateItem.model_validate(sanitize(item.model_dump(), values))
            name_parts = [re.sub(r'[\\/:*?"<>|]', '_', x.strip()) for x in (clean.time, clean.name, clean.level) if x.strip()]
            suggested = filename('_'.join(name_parts)[:150] + '.jpg')
            mismatch = bool(name.strip() and clean.recipient.strip() and re.sub(r'\s', '', name) != re.sub(r'\s', '', clean.recipient))
            items.append(Suggestion(**clean.model_dump(), record_id=uuid5(NAMESPACE_URL, f'certificate:{identifier}:{payload.request_id}:{index}'), recipient_mismatch=mismatch, suggested_filename=suggested))
        output = RecognitionRead(request_id=payload.request_id, file_id=identifier, sha256=file.sha256, items=items,
                                 consented_at=consented_at)
        profiles.finish_assist(owner, str(payload.request_id), succeeded=True, result=output.model_dump(mode='json'))
        return output
    except BaseException as error:
        code, status = (error.code, error.status) if isinstance(error, ModelError) else ('MODEL_UNAVAILABLE', 503)
        profiles.finish_assist(owner, str(payload.request_id), succeeded=False, result={'code': code, 'status': status})
        if not isinstance(error, Exception):
            raise
        raise ModelError(code, status) from None


def confirm(store, profiles, owner, identifier, payload):
    if not payload.confirmed:
        raise ModelError('RECOGNITION_CONFIRM_REQUIRED', 422)
    result = get_result(profiles, owner, payload.recognition_id)
    file = store.file(owner, identifier)
    if file is None or result.file_id != identifier or file.sha256 != result.sha256:
        raise ModelError('FILE_NOT_FOUND', 404)
    if payload.item_index >= len(result.items):
        raise ModelError('RECOGNITION_ITEM_NOT_FOUND', 404)
    item = result.items[payload.item_index]
    identifier_record = item.record_id
    record = payload.record or ResumeRecord(id=identifier_record, category='competition', name=item.name,
        organization=item.organization, level=item.level,
        end_month=item.time if re.fullmatch(r'20\d{2}-(0[1-9]|1[0-2])', item.time) else '',
        description=[f'颁发时间：{item.time}'] if item.time else [])
    if record.id != identifier_record:
        raise ModelError('RECORD_ID_MISMATCH', 422)
    record = record.model_copy(deep=True)
    record.file_ids = list(dict.fromkeys([*record.file_ids, identifier]))
    # Stable record ID also prevents duplication if a user confirms again with a new request ID.
    return profiles.edit_portfolio(owner, RecordWrite(expected_revision=payload.expected_revision, request_id=payload.request_id, record=record), 'record', record.id)


def add_routes(router, store, profiles, owner_dependency):
    from ..profile_intake.schemas import ProfileRead

    def error(exc):
        if isinstance(exc, RevisionConflict):
            return HTTPException(409, detail={'code': 'PROFILE_REQUEST_CONFLICT'})
        if isinstance(exc, KeyError):
            return HTTPException(404, detail={'code': exc.args[0]})
        if isinstance(exc, ModelError):
            return HTTPException(exc.status, detail={'code': exc.code})
        return HTTPException(422, detail={'code': 'PROFILE_INVALID_RECORD'})

    def with_confirmation(owner, result):
        latest = profiles.status(owner).latest
        ids = {r.id for r in latest.resume_records or []} if latest else set()
        for item in result.items:
            item.confirmed = item.record_id in ids
        result.requires_confirmation = any(not item.confirmed for item in result.items)
        return result

    @router.get('/files/{identifier}/recognitions', response_model=list[RecognitionRead])
    def recognitions(identifier: UUID, owner: str = Depends(owner_dependency)):
        if store.file(owner, identifier) is None:
            raise HTTPException(404, detail={'code': 'FILE_NOT_FOUND'})
        import json
        with profiles.connection() as db:
            rows = db.execute("SELECT result FROM assist_calls WHERE owner=? AND status='succeeded' ORDER BY rowid DESC", (owner,)).fetchall()
        results = []
        for row in rows:
            try:
                value = RecognitionRead.model_validate(json.loads(row['result']))
            except (ValueError, TypeError):
                continue
            if value.file_id == identifier:
                results.append(with_confirmation(owner, value))
        return results

    @router.post('/files/{identifier}/recognize', response_model=RecognitionRead)
    async def extract_certificate(identifier: UUID, payload: RecognitionWrite, owner: str = Depends(owner_dependency)):
        try:
            return await recognize(store, profiles, owner, identifier, payload)
        except (RevisionConflict, ModelError) as exc:
            raise error(exc) from None

    @router.get('/files/{identifier}/recognitions/{request_id}', response_model=RecognitionRead)
    def recognition(identifier: UUID, request_id: UUID, owner: str = Depends(owner_dependency)):
        try:
            result = get_result(profiles, owner, request_id)
            if result.file_id != identifier or store.file(owner, identifier) is None:
                raise ModelError('RECOGNITION_NOT_FOUND', 404)
            return with_confirmation(owner, result)
        except ModelError as exc:
            raise error(exc) from None

    @router.post('/files/{identifier}/confirm-recognition', response_model=ProfileRead)
    def confirm_certificate(identifier: UUID, payload: CertificateConfirm, owner: str = Depends(owner_dependency)):
        try:
            return confirm(store, profiles, owner, identifier, payload)
        except (RevisionConflict, ModelError, KeyError, ValueError) as exc:
            raise error(exc) from None
