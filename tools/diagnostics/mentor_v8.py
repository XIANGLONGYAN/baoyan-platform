"""Prepare/activate the owner's fixed private v8 delivery without logging record bodies."""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import secrets
import shutil
import sqlite3
import stat
import subprocess
import uuid
import zipfile

HANDOFF = Path('/var/lib/yanluai/private-handoff/mentor-v8')
ARCHIVE = 'mentor-library-v8-20261126-163939.zip'
VERSION = 'all-review-indexed-20261126-v8'
LIBRARY = Path('/var/lib/yanluai/xhs-app/mentor-library')


class OperationError(ValueError):
    pass


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def checksum(path):
    with path.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def persistent(path):
    real = path.resolve(strict=True)
    if real != path or path.is_symlink():
        raise OperationError('Unexpected storage symlink')
    mount = subprocess.check_output(['findmnt', '-n', '-o', 'TARGET,SOURCE,FSTYPE', '-T', str(real)], text=True).strip()
    if mount.split()[-1] in ('overlay', 'tmpfs', 'ramfs'):
        raise OperationError('Persistent disk required')
    emit(storage=str(real), mount=mount)


def paths():
    persistent(HANDOFF)
    source = HANDOFF / ARCHIVE
    lines = (HANDOFF / 'SHA256SUMS.txt').read_text().splitlines()
    entries = [line.split(None, 1) for line in lines if line.strip()]
    expected = [parts[0] for parts in entries if len(parts) == 2 and parts[1].lstrip('*') == ARCHIVE]
    if len(expected) != 1 or not re.fullmatch('[a-fA-F0-9]{64}', expected[0]):
        raise OperationError('Missing unique archive checksum')
    actual = checksum(source)
    if actual != expected[0].lower():
        raise OperationError('Archive checksum mismatch')
    return source, actual, HANDOFF / ('prepared-' + actual[:16])


def validate(root):
    from baoyan.modules.mentor_matching.library.repository import Library
    from baoyan.modules.mentor_matching.library.importer import safe_file
    pointer = json.loads(safe_file(root, 'current.json').read_text(encoding='utf-8-sig'))
    if pointer.get('dataset_version') != VERSION:
        raise OperationError('Unexpected delivered version')
    version = root / 'versions' / VERSION
    manifest = json.loads(safe_file(version, 'manifest.json').read_text(encoding='utf-8-sig'))
    database = safe_file(version, 'mentors.sqlite3')
    if not manifest.get('ready') or manifest.get('dataset_version') != VERSION:
        raise OperationError('Version is not ready')
    if checksum(database) != manifest.get('database_sha256'):
        raise OperationError('Database checksum mismatch')
    with closing(sqlite3.connect(database.as_uri() + '?mode=ro', uri=True)) as connection:
        connection.execute('PRAGMA query_only=ON')
        if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise OperationError('SQLite integrity failure')
        if connection.execute('PRAGMA foreign_key_check').fetchone():
            raise OperationError('SQLite foreign key failure')
        attachment_count = 0
        for relative, expected in connection.execute('SELECT path, sha256 FROM attachments'):
            if checksum(safe_file(version, relative)) != expected:
                raise OperationError('Attachment checksum mismatch')
            attachment_count += 1
        review_permissions = dict(connection.execute("SELECT coalesce(json_extract(body, '$.display_permission'),'unspecified'), count(*) FROM records WHERE kind='reviews' GROUP BY 1"))
    library = Library(root)
    metadata = library.metadata()
    if metadata.get('schema_version') != 1 or metadata.get('dataset_version') != VERSION:
        raise OperationError('Incompatible library schema')
    page = library.search(page_size=1)
    if page['total'] < 1 or page['total'] != metadata['counts']['mentors']:
        raise OperationError('Mentor count mismatch')
    first = page['items'][0]
    library.detail(first['id'])
    named = library.search(name=first['name'], institution=first['institution'], department=first['department'], page_size=100)
    if first['id'] not in {row['id'] for row in named['items']}:
        raise OperationError('Name query failed')
    return {'dataset_version': VERSION, 'database_sha256': checksum(database), 'counts': metadata['counts'],
            'search_total': page['total'], 'attachments_verified': attachment_count,
            'review_permission_counts': review_permissions, 'schema_version': 1}


def prepare():
    source, digest, prepared = paths()
    with zipfile.ZipFile(source) as archive:
        members = archive.infolist()
        if not members or len(members) > 2000:
            raise OperationError('Unexpected archive size')
        seen = set()
        for member in members:
            relative = PurePosixPath(member.filename)
            if (relative.is_absolute() or '..' in relative.parts or '\\' in member.filename
                    or not relative.parts or relative.parts[0] != 'mentor-library'
                    or stat.S_ISLNK(member.external_attr >> 16) or member.filename in seen):
                raise OperationError('Unsafe archive member')
            seen.add(member.filename)
        expanded = sum(member.file_size for member in members)
        if expanded > 4 * 1024**3 or shutil.disk_usage(HANDOFF).free < expanded * 3 + 512 * 1024**2:
            raise OperationError('Insufficient persistent storage')
        emit(archive_sha256=digest, archive_bytes=source.stat().st_size, expanded_bytes=expanded, members=len(members))
        if not prepared.exists():
            partial = HANDOFF / ('.extract-' + uuid.uuid4().hex)
            partial.mkdir(mode=0o700)
            archive.extractall(partial)  # Every member was validated above; bundled scripts are never executed.
            partial.rename(prepared)
    root = prepared / 'mentor-library'
    report = validate(root)
    handoff_manifest = root / 'handoff-manifest.json'
    if handoff_manifest.is_file():
        value = json.loads(handoff_manifest.read_text(encoding='utf-8-sig'))
        emit(handoff_manifest_keys=sorted(value) if isinstance(value, dict) else [],
             handoff_verifier_executed=False)
    (prepared / 'validated.json').write_text(json.dumps(report), encoding='utf-8')
    emit(prepared=str(root), validation=report, production_changed=False)


def service_probe(release, root, username):
    account = pwd.getpwnam(username)

    def identity():
        os.initgroups(account.pw_name, account.pw_gid)
        os.setgid(account.pw_gid)
        os.setuid(account.pw_uid)

    code = "from pathlib import Path; import json,sys; from baoyan.modules.mentor_matching.library.repository import Library; l=Library(Path(sys.argv[1])); m=l.metadata(sys.argv[2]); print(json.dumps({'dataset_version':m['dataset_version'],'total':l.search(version=sys.argv[2],page_size=1)['total']}))"
    result = subprocess.run([str(release / 'backend/.venv/bin/python'), '-B', '-c', code, str(root), VERSION],
                            cwd=release, env={'PATH': '/usr/bin:/bin', 'PYTHONDONTWRITEBYTECODE': '1'},
                            preexec_fn=identity, text=True, capture_output=True, timeout=45)
    if result.returncode:
        raise OperationError('Service identity cannot read prepared version')
    return json.loads(result.stdout)


async def verify_https():
    import httpx2 as httpx
    from fastapi_users.password import PasswordHelper
    from sqlalchemy import delete
    from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
    accounts = Accounts(AccountSettings.from_env())
    identifier = uuid.uuid4()
    email = 'mentor-v8-check-' + uuid.uuid4().hex + '@example.com'
    password = secrets.token_urlsafe(32)
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                session.add(User(id=identifier, email=email, display_name='合成导师库验收账号',
                    hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            headers = {'Origin': 'https://yanluai.cn', 'X-Workspace-Client': 'web'}
            async with httpx.AsyncClient(base_url='https://yanluai.cn', headers=headers, timeout=20, trust_env=False) as client:
                anonymous = await client.get('/web-api/mentor-library/status')
                if anonymous.status_code != 401:
                    raise OperationError('Unauthenticated library access must be denied')
                login = await client.post('/web-api/auth/login', data={'username': email, 'password': password})
                if login.status_code != 204:
                    raise OperationError('Synthetic login failed')
                status_response = await client.get('/web-api/mentor-library/status')
                page = await client.get('/web-api/mentor-library/mentors', params={'page_size': 1})
                if status_response.status_code != 200 or page.status_code != 200:
                    raise OperationError('Public library queries failed')
                status_body, page_body = status_response.json(), page.json()
                if not status_body.get('ready') or status_body.get('dataset_version') != VERSION or page_body.get('total', 0) < 1:
                    raise OperationError('Public library version mismatch')
                first = page_body['items'][0]
                named = await client.get('/web-api/mentor-library/mentors', params={'name': first['name'],
                    'institution': first['institution'], 'department': first['department'], 'page_size': 100})
                if named.status_code != 200 or first['id'] not in {row['id'] for row in named.json()['items']}:
                    raise OperationError('Public mentor name search failed')
                detail = await client.get('/web-api/mentor-library/mentors/' + first['id'])
                reviews = await client.get('/web-api/mentor-library/mentors/' + first['id'] + '/reviews')
                if detail.status_code != 200 or reviews.status_code != 200:
                    raise OperationError('Public mentor detail or reviews failed')
                emit(https_verified=True, anonymous_status=anonymous.status_code, login_status=login.status_code,
                     status_http=status_response.status_code, search_http=named.status_code,
                     detail_http=detail.status_code, reviews_http=reviews.status_code,
                     dataset_version=status_body['dataset_version'], mentor_total=page_body['total'], record_bodies_logged=False)
        finally:
            async with accounts.sessions() as session:
                await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                await session.execute(delete(User).where(User.id == identifier))
                await session.commit()
            emit(synthetic_account_removed=True)


def switch_checked(previous, release, account):
    from baoyan.modules.mentor_matching.library.importer import activate as switch_version
    pointer = LIBRARY / 'current.json'
    try:
        switch_version(LIBRARY, VERSION)
        os.chown(pointer, account.pw_uid, account.pw_gid)
        pointer.chmod(0o640)
        active = validate(LIBRARY)
        service_probe(release, LIBRARY, 'yanluai')
        asyncio.run(verify_https())
        return active
    except Exception:
        if pointer.exists() and json.loads(pointer.read_text()).get('dataset_version') == VERSION:
            if previous is None:
                pointer.unlink()
            else:
                rollback = LIBRARY / ('.rollback-' + uuid.uuid4().hex)
                rollback.write_bytes(previous)
                os.chown(rollback, account.pw_uid, account.pw_gid)
                rollback.chmod(0o640)
                os.replace(rollback, pointer)
        raise


def activate():
    _, digest, prepared = paths()
    source = prepared / 'mentor-library'
    report = validate(source)
    persistent(LIBRARY.parent)
    release = Path('/srv/yanluai/current').resolve(strict=True)
    users = set()
    for unit in ('yanluai-web', 'yanluai-worker'):
        raw = subprocess.check_output(['systemctl', 'show', unit, '--property=MainPID,User,ActiveState'], text=True)
        props = dict(line.split('=', 1) for line in raw.splitlines() if '=' in line)
        if props['ActiveState'] != 'active' or not int(props['MainPID']):
            raise OperationError('Application services must be active')
        fields = {}
        for item in Path('/proc/' + props['MainPID'] + '/environ').read_bytes().split(b'\0'):
            key, _, value = item.partition(b'=')
            if key in (b'MENTOR_LIBRARY_DIR', b'XHS_APP_DATA_DIR'):
                fields[key.decode()] = value.decode()
            if unit == 'yanluai-web' and key.startswith(b'ACCOUNT_'):
                os.environ[key.decode()] = value.decode()
        effective = fields.get('MENTOR_LIBRARY_DIR') or str(Path(fields['XHS_APP_DATA_DIR']) / 'mentor-library')
        if effective != str(LIBRARY):
            raise OperationError('Service library path changed')
        users.add(props['User'])
    if users != {'yanluai'}:
        raise OperationError('Unexpected service identity')
    account = pwd.getpwnam('yanluai')
    LIBRARY.mkdir(mode=0o750, exist_ok=True)
    if LIBRARY.resolve() != LIBRARY:
        raise OperationError('Unexpected active library symlink')
    pointer = LIBRARY / 'current.json'
    previous = pointer.read_bytes() if pointer.exists() else None
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ') + '-' + uuid.uuid4().hex[:8]
    backup = Path('/var/backups/yanluai/mentor-v8') / stamp
    backup.mkdir(parents=True, mode=0o700)
    persistent(backup)
    if previous is not None:
        shutil.copytree(LIBRARY, backup / 'library', symlinks=True)
    jobs = LIBRARY.parent / 'mentor-recommendations.sqlite3'
    if jobs.exists():
        with closing(sqlite3.connect(jobs.as_uri() + '?mode=ro', uri=True)) as connection:
            with closing(sqlite3.connect(backup / 'mentor-recommendations.sqlite3')) as target:
                connection.backup(target)
                if target.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise OperationError('Task backup integrity failure')
    (backup / 'activation.json').write_text(json.dumps({'prior_pointer_present': previous is not None,
        'archive_sha256': digest, 'release': str(release), 'new_version': VERSION}))
    versions = LIBRARY / 'versions'
    versions.mkdir(mode=0o750, exist_ok=True)
    target = versions / VERSION
    if not target.exists():
        temporary = versions / ('.install-' + uuid.uuid4().hex)
        shutil.copytree(source / 'versions' / VERSION, temporary)
        for item in [temporary, *temporary.rglob('*')]:
            if item.is_symlink():
                raise OperationError('Unexpected symlink in version')
            os.chown(item, account.pw_uid, account.pw_gid)
            item.chmod(0o750 if item.is_dir() else 0o640)
        temporary.rename(target)
    for directory in (LIBRARY, versions):
        os.chown(directory, account.pw_uid, account.pw_gid)
        directory.chmod(0o750)
    if checksum(target / 'mentors.sqlite3') != report['database_sha256']:
        raise OperationError('Installed version differs')
    emit(service_user_probe=service_probe(release, LIBRARY, 'yanluai'), backup=str(backup))
    if Path('/srv/yanluai/current').resolve(strict=True) != release or (pointer.read_bytes() if pointer.exists() else None) != previous:
        raise OperationError('Deployment or data pointer changed concurrently')
    active = switch_checked(previous, release, account)
    emit(activated=active, previous_pointer_present=previous is not None, services_restarted=False)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['prepare', 'activate'])
    args = parser.parse_args()
    try:
        if os.geteuid() != 0:
            raise OperationError('Authorized deployment operator required')
        os.umask(0o077)
        persistent(HANDOFF)
        with (HANDOFF / '.activation.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            (prepare if args.operation == 'prepare' else activate)()
    except Exception as error:
        emit(operation=args.operation, error_type=type(error).__name__,
             error_code=str(error) if isinstance(error, OperationError) else None, raw_exception_logged=False)
        raise SystemExit(1)
