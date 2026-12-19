#!/usr/bin/env python3
"""Build explicit release bundles; install atomically without replacing live data.

The server subcommands run as an operator on Ubuntu using only Python's standard
library. Application processes run as the unprivileged yanluai system account.
"""
import argparse
import base64
from contextlib import contextmanager
from datetime import datetime, timezone
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path, PurePosixPath
import pwd
import re
import secrets
import shutil
import sqlite3
import subprocess
import tarfile
import tempfile
import time
import urllib.request
import uuid
import zipfile

ROOT = Path('/srv/yanluai')
STATE = Path('/var/lib/yanluai')
BACKUPS = Path('/var/backups/yanluai')
PERSONAL_ENV = Path('/etc/yanluai/xhs-personal.env')
PERSONAL_SOCKET = '/run/yanluai-xhs-sessions/service.sock'
UV_VERSION = '0.11.2'
CODEX_VERSION = '0.166.0'
ORIGIN = 'https://yanluai.cn'
# SQLite backups do not contain the binary artifacts referenced by these rows.
# Keep this list explicit so a new private file tree cannot silently be omitted.
BACKUP_FILE_TREES = (
    Path('xhs-app/materials/files'),
    Path('xhs-app/reading'),
    Path('mentor'),
)


def run(args, *, env=None):
    result = subprocess.run([str(v) for v in args], capture_output=True, text=True, env=env)
    if result.returncode:
        raise RuntimeError(f'Command failed: {args[0]}\n{result.stderr[-3000:]}\n{result.stdout[-1000:]}')
    return result.stdout.strip()


def digest(path, algorithm='sha256'):
    h = hashlib.new(algorithm)
    with Path(path).open('rb') as handle:
        for part in iter(lambda: handle.read(1024 * 1024), b''):
            h.update(part)
    return h.hexdigest()


def revision_value(value):
    if not re.fullmatch(r'[0-9a-f]{40}', value):
        raise ValueError('Expected a full Git commit SHA')
    return value


@contextmanager
def lock(name):
    with open('/run/lock/' + name, 'a') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def download(url):
    with urllib.request.urlopen(url, timeout=60) as response:
        return response.read()


def build_package(output, revision):
    revision_value(revision)
    source = Path(__file__).resolve().parent.parent
    if run(['git', '-C', source, 'rev-parse', 'HEAD']) != revision:
        raise ValueError('Release revision does not match this checkout')
    if run(['git', '-C', source, 'status', '--porcelain']):
        raise ValueError('Commit tracked changes before creating a release')
    if not (source / 'frontend/dist/index.html').is_file():
        raise ValueError('Build frontend first')
    output = Path(output).absolute()
    output.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        artifacts = stage / 'artifacts'
        artifacts.mkdir()
        run(['uv', 'export', '--project', source / 'backend', '--frozen', '--extra', 'api', '--extra', 'model', '--extra', 'message-sources',
             '--no-dev', '--no-emit-project', '--format', 'requirements-txt', '--output-file', artifacts / 'requirements.txt'])
        run(['uv', 'build', '--project', source / 'backend', '--wheel', '--out-dir', artifacts])
        wheels = list(artifacts.glob('*.whl'))
        if len(wheels) != 1:
            raise ValueError('Expected exactly one application wheel')
        mentor_runtime = source / 'var/mentor-runtime'
        if (mentor_runtime / 'node').is_file():
            shutil.copytree(mentor_runtime, artifacts / 'mentor-runtime')
        tracked = run(['git', '-C', source, 'ls-files', '-z']).split('\0')
        entries = [name for name in tracked if name in {'backend/pyproject.toml', 'backend/uv.lock'}
                   or name.startswith(('backend/src/', 'scripts/'))]
        for entry in entries:
            src, dest = source / entry, stage / entry
            if src.is_symlink():
                raise ValueError('Release source cannot contain symbolic links')
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dest)
        shutil.copytree(source / 'frontend/dist', stage / 'frontend/dist')
        files = {str(p.relative_to(stage)): digest(p) for p in stage.rglob('*') if p.is_file()}
        manifest = {'revision': revision, 'created_at': datetime.now(timezone.utc).isoformat(),
                    'wheel': str(wheels[0].relative_to(stage)), 'files': files}
        (stage / 'release.json').write_text(json.dumps(manifest, indent=2) + '\n')
        archive = output / f'yanluai-{revision}.tar.gz'
        with tarfile.open(archive, 'w:gz') as bundle:
            for p in sorted(stage.rglob('*')):
                if p.is_file():
                    info = bundle.gettarinfo(str(p), arcname=str(p.relative_to(stage)))
                    info.uid = info.gid = 0
                    info.uname = info.gname = ''
                    info.mode = 0o644
                    with p.open('rb') as content:
                        bundle.addfile(info, content)
        print(json.dumps({'archive': str(archive), 'sha256': digest(archive), 'revision': revision}))


def extract_verified(archive, destination, revision):
    """Reject links, devices, traversal, extra files and mismatched manifests."""
    destination = Path(destination)
    with tarfile.open(archive, 'r:gz') as bundle:
        members = bundle.getmembers()
        if len(members) > 10000 or sum(m.size for m in members) > 1024**3:
            raise ValueError('Release bundle exceeds limits')
        seen = set()
        for member in members:
            parts = PurePosixPath(member.name)
            if (not member.isfile() or parts.is_absolute() or '..' in parts.parts or not parts.parts
                    or member.name in seen or parts.parts[0] not in {'backend', 'frontend', 'scripts', 'artifacts', 'release.json'}):
                raise ValueError('Unsafe release entry')
            seen.add(member.name)
            target = destination.joinpath(*parts.parts)
            target.parent.mkdir(parents=True, exist_ok=True)
            with bundle.extractfile(member) as content, target.open('xb') as handle:
                shutil.copyfileobj(content, handle)
            target.chmod(0o644)
    destination.chmod(0o755)
    for directory in destination.rglob('*'):
        if directory.is_dir():
            directory.chmod(0o755)
    manifest = json.loads((destination / 'release.json').read_text())
    if manifest['revision'] != revision_value(revision):
        raise ValueError('Release revision mismatch')
    actual = {str(p.relative_to(destination)) for p in destination.rglob('*') if p.is_file()} - {'release.json'}
    if actual != set(manifest['files']):
        raise ValueError('Release manifest file list mismatch')
    for name, expected in manifest['files'].items():
        if digest(destination / name) != expected:
            raise ValueError('Release file hash mismatch')
    if manifest['wheel'] not in actual or not manifest['wheel'].endswith('.whl'):
        raise ValueError('Missing application wheel')
    return manifest


def root_only():
    if os.geteuid() != 0:
        raise ValueError('This server operation requires an operator account')
    os.umask(0o077)


def configure_profile_ai(source, env_file=Path('/etc/yanluai/workbench.env')):
    """Install an explicitly supplied secret from a private operator upload.

    Never accept arbitrary environment names or print submitted values. The
    upload lives below /etc/yanluai, not the publicly readable release tree.
    """
    root_only()
    source, env_file = Path(source), Path(env_file)
    if source.is_symlink() or env_file.is_symlink() or not env_file.is_file():
        raise ValueError('Private configuration path is invalid')
    try:
        values = json.loads(source.read_text())
        if set(values) != {'DEEPSEEK_API_KEY', 'DEEPSEEK_MODEL'}:
            raise ValueError('Only the profile model configuration is accepted')
        if not re.fullmatch(r'[A-Za-z0-9_.-]{20,512}', values['DEEPSEEK_API_KEY']):
            raise ValueError('Profile model credential format is invalid')
        if not re.fullmatch(r'[A-Za-z0-9_.:/-]{1,160}', values['DEEPSEEK_MODEL']):
            raise ValueError('Profile model name format is invalid')
        lines = [line for line in env_file.read_text().splitlines()
                 if line.partition('=')[0].strip() not in values]
        text = '\n'.join(lines + [f'{name}={value}' for name, value in values.items()]) + '\n'
        fd, filename = tempfile.mkstemp(prefix='.profile-ai-', dir=env_file.parent)
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, 'w') as handle:
                handle.write(text)
            Path(filename).replace(env_file)
        finally:
            Path(filename).unlink(missing_ok=True)
    finally:
        source.unlink(missing_ok=True)
    print(json.dumps({'profile_ai_configuration': 'installed', 'secrets_logged': False}))


def configure_zhihu_search(source, env_file=Path('/etc/yanluai/workbench.env')):
    """Install one operator-supplied Zhihu secret without changing other settings."""
    root_only()
    source, env_file = Path(source), Path(env_file)
    if (source.is_symlink() or env_file.is_symlink() or not env_file.is_file()
            or source.resolve() == env_file.resolve()):
        raise ValueError('Private configuration path is invalid')
    try:
        values = json.loads(source.read_text())
        if (not isinstance(values, dict) or set(values) != {'ZHIHU_ACCESS_SECRET'}
                or not isinstance(values['ZHIHU_ACCESS_SECRET'], str)
                or not re.fullmatch(r'[A-Za-z0-9_.-]{20,512}', values['ZHIHU_ACCESS_SECRET'])):
            raise ValueError('Only a valid Zhihu search credential is accepted')
        with lock('yanluai-deploy.lock'):
            lines = [line for line in env_file.read_text().splitlines()
                     if line.partition('=')[0].strip() != 'ZHIHU_ACCESS_SECRET']
            text = '\n'.join(lines + [f"ZHIHU_ACCESS_SECRET={values['ZHIHU_ACCESS_SECRET']}"]) + '\n'
            fd, filename = tempfile.mkstemp(prefix='.zhihu-search-', dir=env_file.parent)
            try:
                os.fchmod(fd, 0o600)
                with os.fdopen(fd, 'w') as handle:
                    handle.write(text)
                Path(filename).replace(env_file)
            finally:
                Path(filename).unlink(missing_ok=True)
    finally:
        source.unlink(missing_ok=True)
    print(json.dumps({'zhihu_search_configuration': 'installed', 'secrets_logged': False}))


def bootstrap():
    root_only()
    for directory in [ROOT, ROOT / 'releases', ROOT / 'tools', ROOT / 'incoming', ROOT / 'python']:
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o755)
    try:
        user = pwd.getpwnam('yanluai')
    except KeyError:
        run(['useradd', '--system', '--user-group', '--home-dir', STATE, '--shell', '/usr/sbin/nologin', 'yanluai'])
        user = pwd.getpwnam('yanluai')
    for directory in [STATE, STATE / 'accounts', STATE / 'xhs-app', STATE / 'xhs-mcp']:
        directory.mkdir(parents=True, exist_ok=True)
        directory.chmod(0o700)
        os.chown(directory, user.pw_uid, user.pw_gid)
    BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
    BACKUPS.chmod(0o700)
    config_dir = Path('/etc/yanluai')
    config_dir.mkdir(exist_ok=True, mode=0o700)
    env_file = config_dir / 'workbench.env'
    if not env_file.exists():
        values = {
            'ACCOUNT_ENVIRONMENT': 'production', 'ACCOUNT_PUBLIC_ORIGIN': ORIGIN,
            'ACCOUNT_REGISTRATION_MODE': 'closed', 'ACCOUNT_MAIL_BACKEND': 'disabled',
            'ACCOUNT_SECRET': secrets.token_urlsafe(48), 'ACCOUNT_DATA_DIR': str(STATE / 'accounts'),
            'XHS_APP_DATA_DIR': str(STATE / 'xhs-app'), 'XHS_RUNTIME_DIR': str(STATE / 'xhs-mcp'),
            'XHS_COLLECTION_ENABLED': '0',
            'XHS_API_KEY': secrets.token_urlsafe(48),
        }
        fd = os.open(env_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as handle:
            handle.write(''.join(f'{k}={v}\n' for k, v in values.items()))
    env_file.chmod(0o600)
    # The service account must be able to read shared tools/interpreters.
    os.umask(0o022)
    uv = ROOT / 'tools/uv'
    if not uv.is_file():
        metadata = json.loads(download(f'https://pypi.org/pypi/uv/{UV_VERSION}/json'))
        candidates = [v for v in metadata['urls'] if 'manylinux_2_17_x86_64.manylinux2014_x86_64.whl' in v['filename']]
        if len(candidates) != 1:
            raise ValueError('Cannot identify the pinned Linux uv wheel')
        item = candidates[0]
        content = download(item['url'])
        if hashlib.sha256(content).hexdigest() != item['digests']['sha256']:
            raise ValueError('uv checksum mismatch')
        with zipfile.ZipFile(io.BytesIO(content)) as wheel:
            binaries = [name for name in wheel.namelist() if name.endswith('/scripts/uv') or name == 'uv/uv']
            if len(binaries) != 1:
                raise ValueError('Cannot identify uv executable in the verified wheel')
            binary = wheel.read(binaries[0])
            if not binary.startswith(b'\x7fELF'):
                raise ValueError('Expected a Linux uv executable')
            uv.write_bytes(binary)
        uv.chmod(0o755)
    env = {**os.environ, 'UV_PYTHON_INSTALL_DIR': str(ROOT / 'python')}
    run([uv, 'python', 'install', '3.12'], env=env)
    apt_env = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive'}
    if not shutil.which('caddy'):
        run(['apt-get', 'update', '-qq'], env=apt_env)
        run(['apt-get', 'install', '-y', '-qq', 'curl', 'ca-certificates', 'gnupg',
             'debian-keyring', 'debian-archive-keyring', 'apt-transport-https'], env=apt_env)
        key = download('https://dl.cloudsmith.io/public/caddy/stable/gpg.key')
        subprocess.run(['gpg', '--batch', '--yes', '--dearmor', '-o', '/usr/share/keyrings/caddy-stable-archive-keyring.gpg'], input=key, check=True, capture_output=True)
        Path('/usr/share/keyrings/caddy-stable-archive-keyring.gpg').chmod(0o644)
        repo = Path('/etc/apt/sources.list.d/caddy-stable.list')
        repo.write_bytes(download('https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt'))
        repo.chmod(0o644)
        run(['apt-get', 'update', '-qq'], env=apt_env)
        run(['apt-get', 'install', '-y', '-qq', 'caddy'], env=apt_env)
        run(['systemctl', 'stop', 'caddy'])
    print(json.dumps({'bootstrap': 'ready', 'python': run([uv, 'python', 'find', '3.12'], env=env),
                      'caddy': run(['caddy', 'version'])}))


def copy_private_tree(source, target, files):
    """Copy private user artifacts and record their hashes in the backup manifest."""
    source, target = Path(source), Path(target)
    if source.is_symlink():
        raise ValueError('Unsafe private backup source')
    if not source.exists():
        return
    if not source.resolve().is_relative_to(STATE.resolve()):
        raise ValueError('Unsafe private backup source')
    for path in source.rglob('*'):
        try:
            if path.is_symlink():
                raise ValueError('Private backup tree contains a symbolic link')
            if path.is_dir():
                continue
            if not path.exists():
                continue
            if '.deleted' in path.relative_to(STATE).parts:
                continue
            if not path.is_file():
                raise ValueError('Private backup tree contains an unsupported entry')
            # SQLite databases are copied through the backup API above. Copying the
            # live file here would discard committed WAL state in the snapshot.
            if path.suffix == '.sqlite3' or path.name.endswith(('.sqlite3-wal', '.sqlite3-shm')):
                continue
            relative = path.relative_to(STATE)
            destination = target / relative
            destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            shutil.copy2(path, destination)
            destination.chmod(0o600)
            files[str(destination.relative_to(target))] = digest(destination)
        except FileNotFoundError:
            # Atomic writers and recovery moves may replace an entry after rglob.
            continue


@contextmanager
def storage_snapshot_lock():
    path = STATE / 'xhs-app' / '.storage.lock'
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            service_user = pwd.getpwnam('yanluai')
        except KeyError:
            service_user = None
        if service_user is not None and os.geteuid() == 0:
            os.chown(path.parent, service_user.pw_uid, service_user.pw_gid)
            os.chmod(path.parent, 0o700)
            os.fchown(descriptor, service_user.pw_uid, service_user.pw_gid)
            os.fchmod(descriptor, 0o600)
        fcntl.flock(descriptor, fcntl.LOCK_EX)
        yield
    finally:
        fcntl.flock(descriptor, fcntl.LOCK_UN)
        os.close(descriptor)


def repair_artifact_references(target, files):
    """Ensure every committed user artifact has a restorable backup path."""
    missing = []
    materials_db = target / 'xhs-app/materials/materials.sqlite3'
    if materials_db.is_file():
        with sqlite3.connect(materials_db) as db:
            for identifier, body in db.execute('SELECT id,body FROM files'):
                metadata = json.loads(body)
                expected_hash = metadata.get('sha256')
                expected = target / 'xhs-app/materials/files' / identifier
                if expected.is_file() and not expected.is_symlink() and (not expected_hash or digest(expected) == expected_hash):
                    continue
                sources = [STATE / 'xhs-app/materials/files' / identifier]
                sources.extend(sorted((STATE / 'xhs-app/materials/files/.deleted').glob(identifier + '-*'), key=lambda item: item.stat().st_mtime_ns, reverse=True))
                sources.extend(sorted((expected.parent / '.deleted').glob(identifier + '-*'), key=lambda item: item.stat().st_mtime_ns, reverse=True))
                for source in sources:
                    try:
                        if source.is_file() and not source.is_symlink() and (not expected_hash or digest(source) == expected_hash):
                            expected.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                            shutil.copy2(source, expected);expected.chmod(0o600)
                            files[str(expected.relative_to(target))] = digest(expected);break
                    except FileNotFoundError:
                        continue
                else:
                    missing.append(str(expected.relative_to(target)))
    reading_db = target / 'xhs-app/reading/reading.sqlite3'
    if reading_db.is_file():
        with sqlite3.connect(reading_db) as db:
            for job_id, body in db.execute('SELECT job_id,body FROM reading_units'):
                unit = json.loads(body)
                if not unit.get('image_ready'):
                    continue
                expected = target / 'xhs-app/reading' / job_id / (unit['id'] + '.jpg')
                expected_hash = unit.get('preview_sha256')
                if expected.is_file() and not expected.is_symlink() and (not expected_hash or digest(expected) == expected_hash):
                    continue
                sources = [STATE / 'xhs-app/reading' / job_id / (unit['id'] + '.jpg')]
                candidates = sorted((STATE / 'xhs-app/reading/.deleted').glob(job_id + '-*'), key=lambda item: item.stat().st_mtime_ns, reverse=True)
                candidates.extend(sorted((expected.parents[1] / '.deleted').glob(job_id + '-*'), key=lambda item: item.stat().st_mtime_ns, reverse=True))
                sources.extend(folder / (unit['id'] + '.jpg') for folder in candidates)
                recovered = False
                for source in sources:
                    if source.is_file() and not source.is_symlink() and (not expected_hash or digest(source) == expected_hash):
                        expected.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
                        shutil.copy2(source, expected);expected.chmod(0o600)
                        files[str(expected.relative_to(target))] = digest(expected);recovered = True;break
                if not recovered:
                    missing.append(str(expected.relative_to(target)))
    if missing:
        raise RuntimeError('Backup is missing committed artifacts: ' + ', '.join(sorted(missing)))


def _build_backup(target):
    files = {}
    # Uploads publish metadata only after an atomic file replace. Deletes
    # remove metadata before cleanup. Copying artifacts first preserves a
    # recovery copy while a concurrent delete is being committed.
    for relative in BACKUP_FILE_TREES:
        copy_private_tree(STATE / relative, target, files)
    for source in STATE.rglob('*.sqlite3'):
        if source.is_symlink() or not source.resolve().is_relative_to(STATE.resolve()):
            raise ValueError('Unsafe database backup source')
        dest = target / source.relative_to(STATE)
        dest.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        with sqlite3.connect(source.as_uri() + '?mode=ro', uri=True, timeout=30) as src:
            with sqlite3.connect(dest) as out:
                src.backup(out)
                if out.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise RuntimeError('SQLite backup integrity check failed')
        dest.chmod(0o600)
        files[str(dest.relative_to(target))] = digest(dest)
    repair_artifact_references(target, files)
    env = Path('/etc/yanluai/workbench.env')
    if env.is_file():
        destination = target / 'workbench.env'
        shutil.copy2(env, destination)
        destination.chmod(0o600)
        files[str(destination.relative_to(target))] = digest(destination)
    manifest = target / 'backup.json'
    manifest.write_text(json.dumps({'files': files}, indent=2) + '\n')
    manifest.chmod(0o600)
    return target


def backup():
    root_only()
    with lock('yanluai-backup.lock'):
        BACKUPS.mkdir(parents=True, exist_ok=True, mode=0o700)
        target = BACKUPS / (datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ-') + uuid.uuid4().hex[:8])
        target.mkdir(mode=0o700)
        try:
            with storage_snapshot_lock():
                result = _build_backup(target)
        except BaseException:
            shutil.rmtree(target, ignore_errors=True)
            raise
        previous = sorted([p for p in BACKUPS.iterdir() if p.is_dir() and not p.is_symlink()
                           and re.fullmatch(r'\d{8}T\d{6}Z-[0-9a-f]{8}', p.name)])
        for old in previous[:-10]:
            shutil.rmtree(old)
        return result


def configure_xhs_credentials(state, config_dir):
    """Keep the connector identity stable across repeated provisioning."""
    token_file = state / 'auth_token'
    env_file = config_dir / 'xhs-mcp.env'
    if token_file.is_symlink() or env_file.is_symlink():
        raise ValueError('Connector credentials cannot be symbolic links')
    token = token_file.read_text().strip() if token_file.exists() else secrets.token_urlsafe(48)
    if not token.isascii() or len(token) < 32 or any(c.isspace() for c in token):
        raise ValueError('Invalid existing connector credential; preserving it for inspection')
    expected = {'AUTH_TOKEN': token, 'COOKIES_PATH': str(state / 'cookies.json')}
    if env_file.exists():
        values = dict(line.split('=', 1) for line in env_file.read_text().splitlines()
                      if line and not line.startswith('#') and '=' in line)
        if any(values.get(k) != v for k, v in expected.items()):
            raise ValueError('Existing connector environment differs; review before changing it')
    for path, content in [(token_file, token + '\n'),
                          (env_file, ''.join(f'{k}={v}\n' for k, v in expected.items()))]:
        if not path.exists():
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0), 0o600)
            with os.fdopen(fd, 'w') as handle:
                handle.write(content)
        path.chmod(0o600)
    return token_file, env_file


# This deployment script runs outside the release and cannot import a
# possibly older application. Accept one exact, reviewed line from the probe.
PERSONAL_PROBE_STAGES = frozenset({
    'login_dom_inspection_failed',
    'login_domestic_document_timeout',
    'login_domestic_dom_timeout',
    'login_domestic_navigation_failed',
    'login_initial_document_timeout',
    'login_initial_dom_timeout',
    'login_initial_navigation_failed',
    'login_qr_hidden',
    'login_qr_source_missing',
    'login_regional_redirect_repeated',
    'login_signal_unstable',
    'login_signals_conflict',
    'login_unexpected_origin',
    'login_browser_start_failed',
    'login_page_open_failed',
    'probe_busy',
    'probe_connection_failed',
    'probe_incompatible_server',
    'probe_transport_failed',
    'probe_upstream_timeout',
    'probe_verification_required',
    'probe_upstream_error',
    'probe_login_required',
    'probe_rate_limited',
    'probe_inconclusive',
})


def probe_personal_collector():
    # Service UID, pinned release Python, same owner-client path as the worker.
    # In particular, never use run() here: its error includes raw process output.
    try:
        result = subprocess.run(
            ['timeout', '--kill-after=5', '75', 'runuser', '-u', 'yanluai', '--', 'env',
             f'XHS_SESSION_SOCKET={PERSONAL_SOCKET}', str(ROOT / 'current/backend/.venv/bin/python'),
             '-I', '-B', '-m', 'baoyan.modules.xiaohongshu.sessions'],
            timeout=90, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    except subprocess.TimeoutExpired:
        raise RuntimeError('Personal collector browser probe failed [probe_process_timeout]') from None
    if result.returncode == 0:
        return
    failure = 'probe_process_timeout' if result.returncode == 124 else 'probe_process_failed'
    if result.returncode == 1:
        for stage in PERSONAL_PROBE_STAGES:
            if result.stderr == f'XHS deployment probe failed [{stage}]\n'.encode('ascii'):
                failure = stage
                break
    raise RuntimeError(f'Personal collector browser probe failed [{failure}]')


def verify_personal_routing():
    if not PERSONAL_ENV.exists():
        return
    expected = f'XHS_SESSION_SOCKET={PERSONAL_SOCKET}'.encode()
    for unit in ('yanluai-web', 'yanluai-worker'):
        pid = int(run(['systemctl', 'show', '--property=MainPID', '--value', unit]))
        if pid <= 0 or expected not in (Path('/proc') / str(pid) / 'environ').read_bytes().split(b'\x00'):
            raise RuntimeError(f'{unit} has not loaded personal session routing')
    probe_personal_collector()


def enable_personal_sessions():
    root_only()
    with lock('yanluai-deploy.lock'):
        configured = PERSONAL_ENV.exists()
        binary = STATE / 'xhs-mcp/bin/xiaohongshu-mcp-linux-amd64'
        if not os.access(binary, os.X_OK) or not (STATE / 'xhs-mcp/cache').is_dir():
            raise ValueError('Run prepare-xhs before enabling personal collectors')
        run(['systemctl', 'start', 'yanluai-xhs-sessions'])
        try:
            probe_personal_collector()
            if not configured:
                with PERSONAL_ENV.open('x') as stream:
                    stream.write(f'XHS_SESSION_SOCKET={PERSONAL_SOCKET}\n')
            run(['systemctl', 'restart', 'yanluai-web', 'yanluai-worker'])
            verify_personal_routing()
            run(['systemctl', 'enable', 'yanluai-xhs-sessions'])
        except Exception:
            if not configured:
                PERSONAL_ENV.unlink(missing_ok=True)
                run(['systemctl', 'stop', 'yanluai-xhs-sessions'])
                run(['systemctl', 'reset-failed', 'yanluai-web', 'yanluai-worker'])
                run(['systemctl', 'restart', 'yanluai-web', 'yanluai-worker'])
            raise


def prepare_official_browser():
    """Install the release-matched Chromium and verify access as the service user."""
    root_only()
    python = ROOT / 'current/backend/.venv/bin/python'
    if not python.is_file():
        raise ValueError('Deploy the workbench before preparing its browser')
    cache = ROOT / 'tools/official-browser'
    env = {**os.environ, 'PLAYWRIGHT_BROWSERS_PATH': str(cache), 'DEBIAN_FRONTEND': 'noninteractive'}
    previous_mask = os.umask(0o022)
    try:
        cache.mkdir(parents=True, exist_ok=True)
        run([python, '-m', 'playwright', 'install', '--with-deps', '--no-shell', 'chromium'], env=env)
        # Repair root-only files from an earlier setup; only the installer may write here.
        run(['chmod', '-R', 'u=rwX,go=rX', cache])
    finally:
        os.umask(previous_mask)
    smoke = """from playwright.sync_api import sync_playwright
from baoyan.modules.information_search.browser import browser_executable
with sync_playwright() as p:
    browser = p.chromium.launch(executable_path=browser_executable() or p.chromium.executable_path,
                                chromium_sandbox=True)
    page = browser.new_page()
    page.set_content('<main id="result"></main><script>result.textContent="ready"</script>')
    assert page.locator('main').inner_text() == 'ready'
    browser.close()
"""
    run(['runuser', '-u', 'yanluai', '--', 'env', f'PLAYWRIGHT_BROWSERS_PATH={cache}',
         python, '-c', smoke])
    print(json.dumps({'official_browser': 'ready'}))


def prepare_xhs(artifact=None):
    """Install the pinned private connector without enabling public collection."""
    root_only()
    current = ROOT / 'current'
    interpreter = current / 'backend/.venv/bin/python'
    if not interpreter.is_file():
        raise ValueError('Deploy the workbench before preparing its connector')
    state = STATE / 'xhs-mcp'
    if state.is_symlink():
        raise ValueError('Connector state cannot be a symbolic link')
    state.mkdir(parents=True, exist_ok=True, mode=0o700)
    user = pwd.getpwnam('yanluai')
    state.chmod(0o700)
    os.chown(state, user.pw_uid, user.pw_gid)
    config_dir = Path('/etc/yanluai')
    config_dir.mkdir(exist_ok=True, mode=0o700)
    token_file, _ = configure_xhs_credentials(state, config_dir)
    os.chown(token_file, user.pw_uid, user.pw_gid)
    apt_env = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive', 'NEEDRESTART_MODE': 'l'}
    run(['apt-get', 'update', '-qq'], env=apt_env)
    run(['apt-get', 'install', '-y', '-qq', '--no-install-recommends',
         'libnss3', 'libatk1.0-0', 'libatk-bridge2.0-0', 'libcups2', 'libdrm2',
         'libxkbcommon0', 'libxcomposite1', 'libxdamage1', 'libxfixes3', 'libxrandr2',
         'libgbm1', 'libasound2', 'libpango-1.0-0', 'libcairo2', 'libgtk-3-0',
         'libx11-xcb1', 'libxshmfence1', 'libxss1', 'fonts-noto-cjk'], env=apt_env)
    install_env = {'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
                   'XHS_RUNTIME_DIR': str(state)}
    run(['runuser', '-u', 'yanluai', '--', interpreter,
         current / 'scripts/xhs_service.py', 'install', *(['--binary', str(artifact.resolve())] if artifact else [])], env=install_env)
    unit = Path(__file__).parent / 'systemd/yanluai-xhs-mcp.service'
    target = Path('/etc/systemd/system') / unit.name
    shutil.copy2(unit, target)
    target.chmod(0o644)
    run(['systemd-analyze', 'verify', target])
    run(['systemctl', 'daemon-reload'])
    run(['systemctl', 'enable', '--now', 'yanluai-xhs-mcp'])
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    for _ in range(150):
        try:
            with opener.open('http://127.0.0.1:18060/health', timeout=2) as response:
                health = json.load(response)
            if health.get('success') is True and health.get('data', {}).get('status') == 'healthy':
                print(json.dumps({'connector': 'ready', 'port': '127.0.0.1:18060',
                                  'login': 'not_checked', 'public_collection_changed': False}))
                return
        except (OSError, ValueError):
            pass
        time.sleep(2)
    raise RuntimeError('Connector is not ready; inspect its private service journal')


def extract_codex_runtime(archive, destination):
    """Preserve the official runtime layout while rejecting links and traversal."""
    destination = Path(destination)
    with tarfile.open(archive, 'r:gz') as bundle:
        members = bundle.getmembers()
        if len(members) > 2000 or sum(m.size for m in members) > 1024**3:
            raise ValueError('Codex runtime exceeds installation limits')
        seen = set()
        for member in members:
            path = PurePosixPath(member.name)
            if (path.is_absolute() or '..' in path.parts or not path.parts
                    or path.parts[0] != 'package' or member.name in seen
                    or not (member.isfile() or member.isdir())):
                raise ValueError('Unsafe Codex runtime entry')
            seen.add(member.name)
        destination.mkdir(parents=True, exist_ok=True)
        destination.chmod(0o755)
        for member in members:
            target = destination.joinpath(*PurePosixPath(member.name).parts[1:])
            if member.isdir():
                target.mkdir(parents=True, exist_ok=True)
                target.chmod(0o755)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                with bundle.extractfile(member) as source, target.open('xb') as output:
                    shutil.copyfileobj(source, output)
                target.chmod(0o755 if member.mode & 0o111 else 0o644)
    for directory in destination.rglob('*'):
        if directory.is_dir():
            directory.chmod(0o755)
    binary = destination / 'vendor/x86_64-unknown-linux-musl/bin/codex'
    if not binary.is_file():
        raise ValueError('Missing native Codex executable')
    with binary.open('rb') as handle:
        if handle.read(4) != b'\x7fELF':
            raise ValueError('Expected a native Linux Codex executable')
    binary.chmod(0o755)
    return binary


def prepare_codex():
    """Install the official native CLI; login remains an operator action."""
    root_only()
    tools = ROOT / 'tools'
    tools.mkdir(parents=True, exist_ok=True)
    tools.chmod(0o755)
    binary, receipt = tools / 'codex', tools / 'codex-install.json'
    reusable = False
    if binary.is_file() and receipt.is_file():
        previous = json.loads(receipt.read_text())
        reusable = previous.get('version') == CODEX_VERSION and previous.get('sha256') == digest(binary)
    if not reusable:
        package_version = CODEX_VERSION + '-linux-x64'
        metadata = json.loads(download('https://registry.npmjs.org/@openai%2Fcodex/' + package_version))
        dist = metadata['dist']
        if metadata['name'] != '@openai/codex' or metadata['version'] != package_version:
            raise ValueError('Codex package identity mismatch')
        expected_url = f'https://registry.npmjs.org/@openai/codex/-/codex-{package_version}.tgz'
        if dist['tarball'] != expected_url or not dist['integrity'].startswith('sha512-'):
            raise ValueError('Unexpected official Codex distribution')
        expected = base64.b64decode(dist['integrity'].removeprefix('sha512-'), validate=True)
        with tempfile.TemporaryDirectory(prefix='.codex-', dir=tools) as directory:
            archive, staged = Path(directory) / 'package.tgz', Path(directory) / 'runtime'
            run(['curl', '--fail', '--silent', '--show-error', '--location', '--max-time', '240',
                 '--output', archive, dist['tarball']])
            if digest(archive, 'sha512') != expected.hex():
                raise ValueError('Codex package integrity check failed')
            executable = extract_codex_runtime(archive, staged)
            version = run([executable, '--version'])
            if version != 'codex-cli ' + CODEX_VERSION:
                raise ValueError('Installed Codex version differs from the pinned release')
            runtime = tools / ('codex-' + package_version)
            if runtime.exists():
                raise ValueError('Codex runtime directory exists; preserving it for inspection')
            staged.rename(runtime)
            link = tools / '.codex-next'
            link.unlink(missing_ok=True)
            link.symlink_to(runtime / executable.relative_to(staged))
            link.replace(binary)
        receipt.write_text(json.dumps({'version': CODEX_VERSION, 'sha256': digest(binary)}) + '\n')
        receipt.chmod(0o644)
    directory = STATE / '.codex'
    if directory.is_symlink():
        raise ValueError('Codex state cannot be a symbolic link')
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory.chmod(0o700)
    user = pwd.getpwnam('yanluai')
    os.chown(directory, user.pw_uid, user.pw_gid)
    print(json.dumps({'codex_version': CODEX_VERSION, 'binary': str(binary),
                      'login': 'not_checked', 'public_model_configuration_changed': False}))


# Headless LibreOffice turns filled Word/PPT templates into PDF and preview images. No office process runs as a
# service: the application starts one per conversion.
#
# Ubuntu 22.04's own LibreOffice 7.3 aborts (signal 6) on every PPTX it opens headless, whatever the VCL backend, so the
# official build the templates were verified with is installed under /opt instead, pinned by version and SHA-256 and
# signed by the LibreOffice Build Team (key C2839ECAD9408FBE9531C3E9F434A1EFAFEEAEA3). Only the 14 packages a headless
# Writer/Impress conversion needs are installed; the GTK, KDE, Java and media integrations are left out.
OFFICE_RELEASE = {
    'version': '26.2.7.3-3',
    'url': 'https://downloadarchive.documentfoundation.org/libreoffice/old/26.2.7.3/deb/x86_64/'
           'LibreOffice_26.2.7.3_Linux_x86-64_deb.tar.gz',
    'sha256': '8cd04a88396a9230264ff784ec89cc090cbfd0960c192483ba2b80fa53939416',
    'bytes': 218_569_368,
}
OFFICE_DEBS = ('libreoffice26.2-ure', 'libobasis26.2-ooofonts', 'libobasis26.2-core', 'libobasis26.2-images',
               'libreoffice26.2', 'libobasis26.2-writer', 'libreoffice26.2-writer', 'libobasis26.2-impress',
               'libreoffice26.2-impress', 'libobasis26.2-draw', 'libreoffice26.2-draw', 'libobasis26.2-graphicfilter',
               'libobasis26.2-en-us', 'libreoffice26.2-en-us')
SOFFICE = Path('/opt/libreoffice26.2/program/soffice')
# fonts-noto-cjk gives Chinese glyphs and fontconfig indexes them; the rest are the system libraries the official build
# links against and does not bundle (X11 client libraries are needed even headless).
OFFICE_PACKAGES = ('fonts-noto-cjk', 'fontconfig', 'libfontconfig1', 'libfreetype6', 'libx11-6', 'libx11-xcb1',
                   'libxcb1', 'libxext6', 'libxinerama1', 'libxrandr2', 'libxrender1', 'libsm6', 'libice6', 'libcairo2',
                   'libcups2', 'libdbus-1-3', 'libnss3', 'libnspr4', 'libglib2.0-0', 'libavahi-client3',
                   'libavahi-common3', 'zlib1g')
OFFICE_SMOKE = r'''
import json, subprocess, sys, tempfile
from pathlib import Path
from docx import Document
from pptx import Presentation
import pypdfium2

SAMPLE = '研路模板转换自检'
def fail(stage, result=None, **extra):
    detail = {'stage': stage, **extra}
    if result is not None:
        detail.update(returncode=result.returncode, stderr=result.stderr[-1500:], stdout=result.stdout[-500:])
    # stderr: run() keeps 3000 characters of it, but only 1000 of stdout.
    print(json.dumps(detail, ensure_ascii=False), file=sys.stderr)
    sys.exit(1)
import os
SOFFICE = os.environ.get('BAOYAN_SOFFICE', 'soffice')
version = subprocess.run([SOFFICE, '--headless', '--version'], capture_output=True, text=True, timeout=120)
fonts = subprocess.run(['fc-list', ':lang=zh', 'family'], capture_output=True, text=True).stdout
if not fonts.strip():
    fail('fonts')
with tempfile.TemporaryDirectory() as work:
    work = Path(work)
    document = Document()
    document.add_paragraph(SAMPLE)
    document.save(work / 'writer.docx')
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[0]).shapes.title.text = SAMPLE
    deck.save(work / 'impress.pptx')
    # One file per run, so a failure names the component that failed.
    for name in ('writer.docx', 'impress.pptx'):
        result = subprocess.run([SOFFICE, '--headless', '--norestore', '--nolockcheck',
                                 '-env:UserInstallation=' + (work / 'profile').as_uri(), '--convert-to', 'pdf',
                                 '--outdir', str(work), str(work / name)],
                                capture_output=True, text=True, timeout=180, cwd=work)
        pdf_path = work / (name.rsplit('.', 1)[0] + '.pdf')
        if result.returncode or not pdf_path.is_file():
            fail('convert ' + name, result, version=version.stdout.strip()[-200:])
        pdf = pypdfium2.PdfDocument(pdf_path)
        try:
            text = pdf[0].get_textpage().get_text_range()
        finally:
            pdf.close()
        if SAMPLE not in text.replace(' ', ''):
            fail('text ' + name)
print(json.dumps({'stage': 'passed', 'version': version.stdout.strip()[-200:]}, ensure_ascii=False))
'''


def missing_packages(packages):
    missing = []
    for name in packages:
        result = subprocess.run(['dpkg-query', '-W', '-f=${Status}', name], capture_output=True, text=True)
        if result.returncode or result.stdout.strip() != 'install ok installed':
            missing.append(name)
    return missing


def ensure_office():
    """Install headless LibreOffice once. Runs before the release changes, so a failure keeps the live site."""
    missing = missing_packages(OFFICE_PACKAGES)
    if missing:
        apt_env = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive', 'NEEDRESTART_MODE': 'l'}
        wait = ['-o', 'DPkg::Lock::Timeout=300']
        run(['apt-get', *wait, 'update', '-qq'], env=apt_env)
        run(['apt-get', *wait, 'install', '-y', '-qq', '--no-install-recommends', *missing], env=apt_env)
        if still := missing_packages(OFFICE_PACKAGES):
            raise RuntimeError('Office packages are still missing: ' + ', '.join(still))
    return missing


def office_release_installed():
    for name in OFFICE_DEBS:
        result = subprocess.run(['dpkg-query', '-W', '-f=${Status}|${Version}', name], capture_output=True, text=True)
        if result.returncode or result.stdout.strip() != 'install ok installed|' + OFFICE_RELEASE['version']:
            return False
    return SOFFICE.is_file()


def ensure_office_release():
    """Install the pinned official LibreOffice build once. Reports instead of raising: a download outage must not
    block unrelated releases, and the office check after it shows whether conversion works."""
    if office_release_installed():
        return {'ok': True, 'installed': False, 'version': OFFICE_RELEASE['version']}
    work = ROOT / 'office-download'
    try:
        if work.is_symlink():
            raise ValueError('Office download directory cannot be a symbolic link')
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(mode=0o755, parents=True)
        archive, digest, size = work / 'office.tar.gz', hashlib.sha256(), 0
        with urllib.request.urlopen(OFFICE_RELEASE['url'], timeout=60) as response, archive.open('wb') as target:
            while chunk := response.read(1 << 20):
                size += len(chunk)
                if size > OFFICE_RELEASE['bytes']:
                    raise ValueError('Office download is larger than the pinned release')
                digest.update(chunk)
                target.write(chunk)
        if size != OFFICE_RELEASE['bytes'] or digest.hexdigest() != OFFICE_RELEASE['sha256']:
            raise ValueError('Office download does not match the pinned SHA-256')
        wanted = {f"{name}_{OFFICE_RELEASE['version']}_amd64.deb": name for name in OFFICE_DEBS}
        debs = {}
        with tarfile.open(archive) as bundle:
            for member in bundle.getmembers():
                parts = PurePosixPath(member.name).parts
                # Only <top>/DEBS/<pinned name>; the file lands under a fixed flat name, never an archive-chosen path.
                if not (member.isfile() and len(parts) == 3 and parts[1] == 'DEBS' and parts[2] in wanted
                        and parts[0] not in ('', '.', '..')):
                    continue
                if parts[2] in debs:
                    raise ValueError('Office archive repeats ' + parts[2])
                target = work / parts[2]
                with bundle.extractfile(member) as source, target.open('wb') as output:
                    shutil.copyfileobj(source, output)
                debs[parts[2]] = str(target)
        if len(debs) != len(wanted):
            raise ValueError('Office archive lacks some of the pinned packages')
        apt_env = {**os.environ, 'DEBIAN_FRONTEND': 'noninteractive', 'NEEDRESTART_MODE': 'l'}
        run(['apt-get', '-o', 'DPkg::Lock::Timeout=300', 'install', '-y', '-qq', '--no-install-recommends',
             *sorted(debs.values())], env=apt_env)
        if not office_release_installed():
            raise RuntimeError('The pinned LibreOffice packages are not installed after apt-get')
        return {'ok': True, 'installed': True, 'version': OFFICE_RELEASE['version']}
    except (OSError, ValueError, RuntimeError, tarfile.TarError) as error:
        return {'ok': False, 'installed': False, 'error': f'{type(error).__name__}: {error}'[-2000:]}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# Every deploy uploads a ~150 MB archive and its deploy script to ROOT/incoming; nothing ever removed them.
# ext4 keeps ~5% for root, so a nearly full disk still lets root deploy while the service user cannot write.
INCOMING_KEEP = 3
MIN_SERVICE_FREE = 1_500_000_000
INCOMING_FILE = re.compile(r'yanluai-([0-9a-f]{40})\.tar\.gz|deploy-([0-9a-f]{40})\.py')


def disk_free():
    stats = os.statvfs(ROOT if ROOT.exists() else '/')
    return {'service_user_free_bytes': stats.f_bavail * stats.f_frsize,
            'root_free_bytes': stats.f_bfree * stats.f_frsize, 'total_bytes': stats.f_blocks * stats.f_frsize}


def prune_incoming(revision):
    """Keep this revision's upload and the newest few others; other files in incoming are left alone."""
    incoming = ROOT / 'incoming'
    if not incoming.is_dir() or incoming.is_symlink():
        return []
    uploads = {}
    for path in incoming.iterdir():
        match = INCOMING_FILE.fullmatch(path.name)
        if match and path.is_file() and not path.is_symlink():
            uploads.setdefault(match[1] or match[2], []).append(path)
    others = sorted((sha for sha in uploads if sha != revision),
                    key=lambda sha: max(p.stat().st_mtime for p in uploads[sha]), reverse=True)
    removed = []
    for sha in others[INCOMING_KEEP:]:
        for path in uploads[sha]:
            path.unlink(missing_ok=True)
            removed.append(path.name)
    return removed


def free_space(revision):
    """Remove stale uploads and the apt download cache, then refuse to deploy onto a disk the service cannot write."""
    removed = prune_incoming(revision)
    run(['apt-get', 'clean'])
    free = disk_free()
    if free['service_user_free_bytes'] < MIN_SERVICE_FREE:
        raise RuntimeError(f"Only {free['service_user_free_bytes'] / 1e9:.2f} GB is free for the service user "
                           f"({free['root_free_bytes'] / 1e9:.2f} GB for root); free disk space before deploying")
    return removed, free


def office_smoke(python):
    """Convert a Chinese Word and PPT file as the service user, with its own writable temp and home.

    The result is reported, not enforced: no live feature uses LibreOffice yet, and a broken converter must
    not block unrelated releases. Callers that need it must check `ok`.
    """
    work = STATE / 'office-smoke'
    if work.is_symlink():
        raise ValueError('Office smoke directory cannot be a symbolic link')
    shutil.rmtree(work, ignore_errors=True)
    work.mkdir(mode=0o700, parents=True)
    user = pwd.getpwnam('yanluai')
    os.chown(work, user.pw_uid, user.pw_gid)
    try:
        output = run(['runuser', '-u', 'yanluai', '--', 'env', f'TMPDIR={work}', f'HOME={work}',
                      f'XDG_CACHE_HOME={work / "cache"}', f'BAOYAN_SOFFICE={SOFFICE}', python, '-B', '-c', OFFICE_SMOKE])
        return {'ok': True, 'detail': (output or '')[-500:]}
    except RuntimeError as error:
        return {'ok': False, 'detail': str(error)[-4000:], 'disk': disk_free()}
    finally:
        shutil.rmtree(work, ignore_errors=True)


# Route registration imports modules that are not loaded by importing baoyan.web.
# Use the release interpreter and disposable databases before switching current.
WEB_STARTUP = r'''
import asyncio
import os
from pathlib import Path
import secrets
import sys
import tempfile

import baoyan.modules.xiaohongshu.worker
from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

async def check():
    with tempfile.TemporaryDirectory(prefix="web-startup-", dir=sys.argv[1]) as folder:
        root = Path(folder)
        os.environ["BAOYAN_MESSAGE_DB"] = str(root / "messages.sqlite3")
        os.environ["MENTOR_LIBRARY_DIR"] = str(root / "mentor-library")
        app = create_web_app(Settings(root, secrets.token_urlsafe(32), collection_enabled=False),
                             account_settings=AccountSettings(root / "accounts"))
        async with app.router.lifespan_context(app):
            print("web startup passed")

asyncio.run(check())
'''


def restore_release(current, previous):
    link = current.with_name('.next')
    link.symlink_to(previous)
    link.replace(current)
    services = ['yanluai-mentor', 'yanluai-web', 'yanluai-worker']
    # The failed candidate may have exhausted systemd's start limit.
    run(['systemctl', 'reset-failed', *services])
    run(['systemctl', 'restart', *services])
    check_health(previous.name)
    run(['systemctl', 'is-active', '--quiet', *services])


def check_health(revision):
    for _ in range(40):
        try:
            request = urllib.request.Request('http://127.0.0.1:18080/health', headers={'Host': 'yanluai.cn'})
            with urllib.request.urlopen(request, timeout=2) as response:
                data = json.load(response)
            if data.get('revision') == revision and data.get('status') == 'ok':
                run(['systemctl', 'is-active', '--quiet', 'yanluai-worker'])
                return
        except Exception:
            pass
        time.sleep(1)
    raise RuntimeError('New release health check failed')


def install(archive, revision):
    root_only()
    revision_value(revision)
    with lock('yanluai-deploy.lock'):
        pruned, free_before = free_space(revision)
        installed_office = ensure_office()
        office_release = ensure_office_release()
        releases = ROOT / 'releases'
        releases.mkdir(parents=True, exist_ok=True)
        release = releases / revision
        current = ROOT / 'current'
        previous = current.resolve() if current.is_symlink() else None
        if release.exists():
            if current.is_symlink() and previous == release:
                check_health(revision)
                verify_personal_routing()
                print(json.dumps({'revision': revision, 'status': 'already-active'}))
                return
            raise ValueError('Release directory already exists; preserving it for inspection')
        stage = releases / ('.staging-' + uuid.uuid4().hex)
        stage.mkdir(mode=0o755)
        try:
            manifest = extract_verified(archive, stage, revision)
            stage.rename(release)
        finally:
            if stage.exists():
                shutil.rmtree(stage)
        # Venv shebangs contain absolute paths: build only after the final rename.
        uv = ROOT / 'tools/uv'
        env = {**os.environ, 'UV_PYTHON_INSTALL_DIR': str(ROOT / 'python'), 'UV_LINK_MODE': 'copy'}
        venv = release / 'backend/.venv'
        env['UV_PROJECT_ENVIRONMENT'] = str(venv)
        env.pop('VIRTUAL_ENV', None)
        os.umask(0o022)
        run([uv, 'venv', '--python', '3.12', venv], env=env)
        run([uv, 'pip', 'install', '--python', venv / 'bin/python', '--require-hashes', '-r', release / 'artifacts/requirements.txt'], env=env)
        run([uv, 'pip', 'install', '--python', venv / 'bin/python', '--no-deps', release / manifest['wheel']], env=env)
        # A cache entry can carry restrictive modes from a previous operator install. Keep each
        # release independent and verify it as the actual service user before changing current.
        run(['chmod', '-R', 'u=rwX,go=rX', venv])
        run(['runuser', '-u', 'yanluai', '--', venv / 'bin/python', '-I', '-B', '-c', WEB_STARTUP, STATE])
        # Convert real Chinese Word and PPT files as the service user before this release goes live.
        office_check = office_smoke(venv / 'bin/python')
        mentor_runtime = release / 'artifacts/mentor-runtime'
        if (mentor_runtime / 'node').is_file():
            (mentor_runtime / 'node').chmod(0o755)
            module = release / 'backend/src/baoyan/modules/mentor_matching/node'
            (module / 'node_modules').symlink_to(mentor_runtime / 'node_modules', target_is_directory=True)
            # Current code is installed as a wheel, so expose the same private
            # runtime location to the package's Node launcher as well.
            mentor_data = STATE / 'mentor'
            mentor_data.mkdir(mode=0o700, exist_ok=True)
            mentor_data.chmod(0o700)
            service_user = pwd.getpwnam('yanluai')
            os.chown(mentor_data, service_user.pw_uid, service_user.pw_gid)
            env_file = Path('/etc/yanluai/workbench.env')
            lines = env_file.read_text().splitlines()
            if not any(line.startswith('MENTOR_DATA_DIR=') for line in lines):
                with env_file.open('a') as handle:
                    handle.write(f'\nMENTOR_DATA_DIR={mentor_data}\n')
        snapshot = backup()
        for unit in (release / 'scripts/systemd').glob('yanluai-*'):
            shutil.copy2(unit, Path('/etc/systemd/system') / unit.name)
        caddy_config = Path('/etc/caddy/Caddyfile')
        shutil.copy2(release / 'scripts/Caddyfile', caddy_config)
        caddy_config.chmod(0o644)
        run(['caddy', 'validate', '--config', caddy_config])
        run(['systemctl', 'daemon-reload'])
        link = ROOT / '.next'
        link.unlink(missing_ok=True)
        link.symlink_to(release)
        link.replace(current)
        try:
            run(['systemctl', 'enable', 'yanluai-web', 'yanluai-worker', 'yanluai-mentor', 'yanluai-backup.timer'])
            run(['systemctl', 'restart', 'yanluai-mentor', 'yanluai-web', 'yanluai-worker'])
            check_health(revision)
            verify_personal_routing()
        except Exception:
            if previous is not None:
                restore_release(current, previous)
            else:
                run(['systemctl', 'stop', 'yanluai-web', 'yanluai-worker'])
            raise
        run(['systemctl', 'start', 'yanluai-backup.timer'])
        run(['systemctl', 'enable', 'caddy'])
        if subprocess.run(['systemctl', 'is-active', '--quiet', 'caddy']).returncode == 0:
            run(['systemctl', 'reload', 'caddy'])
        else:
            run(['systemctl', 'start', 'caddy'])
        (ROOT / 'last-deployment.json').write_text(json.dumps({'revision': revision, 'backup': str(snapshot)}) + '\n')
        keep = {release, previous}
        old = sorted([p for p in releases.iterdir() if p.is_dir() and re.fullmatch(r'[0-9a-f]{40}', p.name)],
                     key=lambda p: p.stat().st_mtime, reverse=True)
        keep.update(old[:3])
        for path in old:
            if path not in keep:
                shutil.rmtree(path)
        print(json.dumps({'revision': revision, 'status': 'active', 'backup': str(snapshot),
                          'office_packages_installed': installed_office, 'office_release': office_release, 'office_check': office_check, 'incoming_pruned': len(pruned),
                          'disk_before': free_before, 'disk_after': disk_free()}))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    pack = commands.add_parser('package')
    pack.add_argument('--output-dir', default='var/releases')
    pack.add_argument('--revision', required=True)
    commands.add_parser('bootstrap')
    commands.add_parser('backup')
    commands.add_parser('enable-xhs-sessions')
    xhs = commands.add_parser('prepare-xhs')
    xhs.add_argument('--binary', type=Path)
    commands.add_parser('prepare-official-browser')
    commands.add_parser('prepare-codex')
    profile_ai = commands.add_parser('configure-profile-ai')
    profile_ai.add_argument('--file', type=Path, required=True)
    zhihu_search = commands.add_parser('configure-zhihu-search')
    zhihu_search.add_argument('--file', type=Path, required=True)
    deploy = commands.add_parser('install')
    deploy.add_argument('--archive', type=Path, required=True)
    deploy.add_argument('--revision', required=True)
    args = parser.parse_args()
    if args.command == 'package':
        build_package(args.output_dir, args.revision)
    elif args.command == 'bootstrap':
        bootstrap()
    elif args.command == 'backup':
        print(json.dumps({'backup': str(backup())}))
    elif args.command == 'enable-xhs-sessions':
        enable_personal_sessions()
    elif args.command == 'prepare-xhs':
        prepare_xhs(args.binary)
    elif args.command == 'prepare-official-browser':
        prepare_official_browser()
    elif args.command == 'prepare-codex':
        prepare_codex()
    elif args.command == 'configure-profile-ai':
        configure_profile_ai(args.file)
    elif args.command == 'configure-zhihu-search':
        configure_zhihu_search(args.file)
    else:
        install(args.archive, args.revision)


if __name__ == '__main__':
    main()
