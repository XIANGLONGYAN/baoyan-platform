"""Immutable, owner-scoped ZIP snapshots. Uses the existing materials database only."""
import hashlib
from io import BytesIO
import json
import re
from pathlib import PurePosixPath
from uuid import uuid4
from zipfile import ZIP_DEFLATED, ZipFile

from .documents import export_document, filename
from .schemas import CopyContext, DocumentWrite, PackageEntry, PackageRead
from .store import Conflict, GenerationState, now

MAX_PACKAGE_BYTES = 20 * 1024 * 1024
MAX_OWNER_BYTES = 100 * 1024 * 1024
MAX_PACKAGES = 20


def fingerprint(operation, identifier, payload):
    return hashlib.sha256(json.dumps([operation, str(identifier), payload.model_dump(mode='json')],
                                    sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def copy_document(store, owner, identifier, payload):
    digest = fingerprint('material-copy', identifier, payload)
    previous = store.commit_replay(owner, payload.request_id, digest)
    if previous:
        return previous
    source = store.read(owner, identifier, payload.source_revision)
    if source is None:
        raise GenerationState('DOCUMENT_NOT_FOUND')
    # Copies are editable drafts, not new model results or approvals for another target.
    metadata = {key: getattr(source, key) for key in ('profile_revision', 'profile_hash', 'language',
                'evidence', 'evidence_ids', 'missing_information', 'file_origin', 'content', 'template', 'ppt_content', 'form')}
    if source.form:
        # A copy must not silently replace the source application's checklist material on its next save.
        metadata['form'] = source.form.model_copy(update={'application_id': None, 'item_id': None})
    metadata.update(copy_context=CopyContext(source_document_id=source.id, source_revision=source.revision,
        source_title=source.title, target=payload.target, purpose=payload.purpose),
        requirements=payload.target or source.requirements, generation_version='materials.copy.v1')
    return store.commit(owner, payload.request_id, digest,
        DocumentWrite(kind=source.kind, title=payload.title, body=source.body), metadata=metadata)


def init_packages(db):
    db.execute('''CREATE TABLE IF NOT EXISTS material_packages(
      id TEXT PRIMARY KEY, owner TEXT NOT NULL, request_id TEXT NOT NULL, fingerprint TEXT NOT NULL,
      body TEXT NOT NULL, archive BLOB, UNIQUE(owner,request_id))''')


def replay(db, owner, request_id, digest):
    row = db.execute('SELECT fingerprint,body,archive IS NOT NULL AS available FROM material_packages WHERE owner=? AND request_id=?',
                     (owner, str(request_id))).fetchone()
    if row is None:
        return None
    if row['fingerprint'] != digest:
        raise Conflict()
    if not row['available']:
        raise GenerationState('PACKAGE_REMOVED')
    return PackageRead.model_validate_json(row['body'])


def list_packages(store, owner):
    with store.connection() as db:
        rows = db.execute('SELECT body FROM material_packages WHERE owner=? AND archive IS NOT NULL ORDER BY rowid DESC', (owner,)).fetchall()
    return [PackageRead.model_validate_json(row['body']) for row in rows]


def get_package(store, owner, identifier, *, archive=False):
    with store.connection() as db:
        row = db.execute('SELECT body' + (',archive' if archive else '') + ' FROM material_packages WHERE owner=? AND id=? AND archive IS NOT NULL',
                         (owner, str(identifier))).fetchone()
    if row is None:
        raise GenerationState('PACKAGE_NOT_FOUND')
    return (PackageRead.model_validate_json(row['body']), bytes(row['archive'])) if archive else PackageRead.model_validate_json(row['body'])


def delete_package(store, owner, identifier):
    with store.connection() as db:
        result = db.execute("UPDATE material_packages SET archive=NULL,body='{}' WHERE owner=? AND id=? AND archive IS NOT NULL", (owner, str(identifier)))
    if not result.rowcount:
        raise GenerationState('PACKAGE_NOT_FOUND')


def safe_name(value):
    return re.sub(r'[<>:"|?*]', '_', filename(value))[:100].strip(' .') or '材料'


def safe_file_name(value):
    name = re.sub(r'[<>:"|?*]', '_', filename(value))
    suffix = PurePosixPath(name).suffix
    if suffix and len(suffix) <= 16:
        return safe_name(name[:-len(suffix)]) + suffix.rstrip(' .')
    return safe_name(name)


def build_package(store, owner, payload):
    digest = fingerprint('material-package', '', payload)
    with store.connection() as db:
        previous = replay(db, owner, payload.request_id, digest)
    if previous:
        return previous
    identifier, created_at = uuid4(), now()
    entries, warnings, total = [], [], 0
    output = BytesIO()
    with ZipFile(output, 'w', compression=ZIP_DEFLATED) as archive:
        def write(path, content):
            nonlocal total
            total += len(content)
            if total > MAX_PACKAGE_BYTES:
                raise GenerationState('PACKAGE_TOO_LARGE')
            archive.writestr(path, content)
            return hashlib.sha256(content).hexdigest()

        for index, item in enumerate(payload.items, 1):
            if item.source == 'file':
                source = store.file(owner, item.id)
                if source is None:
                    raise GenerationState('FILE_NOT_FOUND')
                path = store.root / 'files' / str(source.id)
                if not path.is_file() or path.is_symlink():
                    raise GenerationState('FILE_NOT_FOUND')
                if source.sha256 != item.sha256:
                    raise GenerationState('PACKAGE_SOURCE_CHANGED')
                with path.open('rb') as stream:
                    content = stream.read(MAX_PACKAGE_BYTES + 1)
                if hashlib.sha256(content).hexdigest() != source.sha256:
                    raise GenerationState('PACKAGE_SOURCE_CHANGED')
                name = f'files/{index:02d}-{safe_file_name(source.filename)}'
                entry = PackageEntry(source='file', id=source.id, title=source.filename, path=name,
                    sha256=write(name, content), bytes=len(content))
                warnings.append(f'{source.filename}：原文件不代表个人事实已经核验。')
                if source.parse_warning:
                    warnings.append(f'{source.filename}：{source.parse_warning}')
            else:
                source = store.read(owner, item.id, item.revision)
                if source is None:
                    raise GenerationState('DOCUMENT_NOT_FOUND')
                if source.kind == 'application_form':
                    from .forms.service import export as export_form
                    content, _ = export_form(store, owner, source, item.format)
                else:
                    content, _ = export_document(source, item.format, store=store, owner=owner)
                name = f'materials/{index:02d}-{safe_name(source.title)}-v{source.revision}.{item.format}'
                snapshot = source.model_dump_json().encode()
                snapshot_path = f'records/{index:02d}.json'
                snapshot_sha256 = write(snapshot_path, snapshot)
                entry = PackageEntry(source='document', id=source.id, revision=source.revision, title=source.title,
                    path=name, sha256=write(name, content), bytes=len(content), reviewed=source.reviewed,
                    profile_revision=source.profile_revision, profile_hash=source.profile_hash,
                    snapshot_path=snapshot_path, snapshot_sha256=snapshot_sha256)
                if not source.reviewed:
                    warnings.append(f'{source.title} v{source.revision}：尚待本人核对全文。')
                if source.missing_information:
                    warnings.append(f'{source.title} v{source.revision}：保留生成时待补项，请检查是否已补齐。')
            entries.append(entry)
        manifest = dict(schema_version='materials.package.v1', id=str(identifier), title=payload.title,
            target=payload.target, created_at=created_at, user_confirmed_selection=True,
            entries=[row.model_dump(mode='json') for row in entries], warnings=warnings)
        write('manifest.json', json.dumps(manifest, ensure_ascii=False, indent=2).encode())
        write('README.txt', '本包固定本人选择的材料版本与原件，不会随源材料更新。\nmanifest.json记录顺序、来源版本、文件校验值与待核对提示。\nrecords/为材料正文和来源快照，包含个人信息，请妥善保存。\n本包不代表已投递，不会改变申请清单或发送状态。\n'.encode())
    content = output.getvalue()
    if len(content) > MAX_PACKAGE_BYTES:
        raise GenerationState('PACKAGE_TOO_LARGE')
    record = PackageRead(id=identifier, title=payload.title, target=payload.target, created_at=created_at,
        entries=entries, warnings=warnings, bytes=len(content), sha256=hashlib.sha256(content).hexdigest())
    with store.connection() as db:
        db.execute('BEGIN IMMEDIATE')
        previous = replay(db, owner, payload.request_id, digest)
        if previous:
            return previous
        counts = db.execute('SELECT count(*),coalesce(sum(length(archive)),0) FROM material_packages WHERE owner=? AND archive IS NOT NULL', (owner,)).fetchone()
        if counts[0] >= MAX_PACKAGES or counts[1] + len(content) > MAX_OWNER_BYTES:
            raise GenerationState('PACKAGE_LIMIT_REACHED')
        db.execute('INSERT INTO material_packages VALUES(?,?,?,?,?,?)',
                   (str(record.id), owner, str(payload.request_id), digest, record.model_dump_json(), content))
    return record
