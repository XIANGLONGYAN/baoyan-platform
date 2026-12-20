"""Production library diagnosis plus a disposable synthetic mentor probe; never log secrets or real record bodies."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pwd
import re
import stat
import subprocess
import tarfile
import zipfile


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def describe(path):
    try:
        info = path.lstat()
        return {"path": str(path), "exists": True, "mode": stat.filemode(info.st_mode),
                "uid": info.st_uid, "gid": info.st_gid, "symlink": path.is_symlink()}
    except OSError as error:
        return {"path": str(path), "exists": False, "error_type": type(error).__name__}


def inspect_mentor_runtime():
    """Report mentor node storage metadata and sanitized journal matches, never data bodies."""
    properties = subprocess.check_output(
        ['systemctl', 'show', 'yanluai-mentor', '--property=MainPID,User,Group,ActiveState,SubState,NRestarts'], text=True)
    values = dict(line.split('=', 1) for line in properties.splitlines() if '=' in line)
    emit(service='yanluai-mentor', **values)
    pid = int(values.get('MainPID') or 0)
    settings = {}
    if pid:
        try:
            raw = Path(f'/proc/{pid}/environ').read_bytes()
        except OSError as error:
            raw = b''
            emit(service='yanluai-mentor', environ_error_type=type(error).__name__)
        for item in raw.split(b'\0'):
            key, sep, value = item.partition(b'=')
            if not sep:
                continue
            name = key.decode(errors='replace')
            if name == 'MENTOR_DATA_DIR':
                settings[name] = value.decode(errors='replace')
            elif name in ('DEEPSEEK_API_KEY', 'ACCOUNT_SECRET'):
                settings[name + '_set'] = bool(value)
            elif name in ('DEMO_MODE', 'AI_ENABLED'):
                settings[name] = value.decode(errors='replace')
    emit(service='yanluai-mentor', path_settings=settings)
    directory = Path(settings.get('MENTOR_DATA_DIR') or '/var/lib/yanluai/mentor')
    emit(mentor_runtime=describe(directory))
    if not directory.is_dir() or directory.is_symlink():
        return
    paths = sorted(directory.iterdir())
    entries = []
    for path in paths[:50]:
        try:
            info = path.lstat()
            entries.append({'name': path.name, 'bytes': info.st_size if stat.S_ISREG(info.st_mode) else None,
                            'mode': stat.filemode(info.st_mode), 'uid': info.st_uid, 'symlink': path.is_symlink()})
        except OSError as error:
            entries.append({'name': path.name, 'error_type': type(error).__name__})
    emit(mentor_runtime_files=entries, mentor_runtime_file_count=len(paths),
         mentor_runtime_listing_limited=len(paths) > 50, record_bodies_logged=False)
    try:
        log = subprocess.check_output(
            ['journalctl', '-u', 'yanluai-mentor', '--no-pager', '--since', '24 hours ago', '-n', '200', '-o', 'cat'],
            text=True, errors='replace', stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        log = ''
    interesting = [line[:300] for line in log.splitlines()
                   if re.search(r'listening|Error|Exception|ENOMEM|Killed|string|heap|ENOSPC', line, re.I)]
    emit(mentor_journal_matches=interesting[-5:])


def probe_mentor_start(release):
    """Reuse the release's synthetic profile check and capture the mentor start response."""
    import asyncio
    import importlib.util
    import sys
    script = release / 'scripts/check_profile_intake.py'
    spec = importlib.util.spec_from_file_location('live_profile_check', script)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)

    async def probe(client):
        response = await client.post('/web-api/mentor-matching/start', json={'profile_revision': 1})
        emit(mentor_start_status=response.status_code, mentor_start_body=response.text[:600])
        if response.status_code != 200:
            return
        run_id = response.json().get('id')
        if not run_id:
            return
        detail = await client.get('/web-api/mentor-matching/runs/' + str(run_id))
        try:
            payload = detail.json()
            emit(mentor_run_status=detail.status_code, mentor_run_state=payload.get('status'),
                 mentor_run_error=str(payload.get('error') or '')[:300])
        except ValueError:
            emit(mentor_run_status=detail.status_code, mentor_run_body=detail.text[:300])

    module.check_legacy_mentor = probe
    try:
        asyncio.run(module.smoke('legacy-mentor'))
    except Exception as error:
        emit(mentor_probe_error_type=type(error).__name__, mentor_probe_error=str(error)[:300])


def inspect_handoff():
    """Inspect only file metadata and approved manifest fields, never data bodies."""
    handoff = Path('/var/lib/yanluai/private-handoff/mentor-v8')
    emit(handoff=describe(handoff))
    if not handoff.is_dir() or handoff.is_symlink():
        return
    entries = 0
    for current, dirs, files in os.walk(handoff, followlinks=False):
        depth = len(Path(current).relative_to(handoff).parts)
        dirs[:] = sorted(dirs) if depth < 4 else []
        for name in sorted(files):
            path = Path(current) / name
            if path.is_symlink():
                continue
            entries += 1
            emit(handoff_file=str(path.relative_to(handoff)), bytes=path.stat().st_size)
            if ('manifest' in name.lower() or name == 'current.json') and path.suffix == '.json' and path.stat().st_size < 2_000_000:
                try:
                    body = json.loads(path.read_text(encoding='utf-8-sig'))
                    if isinstance(body, dict):
                        safe = {k: v for k, v in body.items() if k in ('ready', 'schema_version') and isinstance(v, (int, bool))}
                        for key in ('dataset_version', 'database_sha256'):
                            value = body.get(key)
                            if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_-]{1,80}', value):
                                safe[key] = value
                        safe['counts'] = {k: v for k, v in body.get('counts', {}).items() if isinstance(v, int)} if isinstance(body.get('counts'), dict) else {}
                        emit(manifest_file=str(path.relative_to(handoff)), manifest_keys=sorted(body), safe_metadata=safe)
                except (ValueError, OSError):
                    emit(manifest_file=str(path.relative_to(handoff)), readable_json=False)
            if depth == 0 and (name.endswith(('.tar.gz', '.tgz', '.tar', '.zip'))):
                if name.endswith('.zip'):
                    with zipfile.ZipFile(path) as archive:
                        names = archive.namelist()
                else:
                    with tarfile.open(path, 'r:*') as archive:
                        names = []
                        for index, member in enumerate(archive):
                            names.append(member.name)
                            if index >= 1999:
                                break
                emit(archive_file=name, member_paths=names[:60], listing_limited=len(names) > 60)
            if entries >= 100:
                emit(handoff_listing_limited=True)
                return
    emit(handoff_file_count=entries)


def main():
    if os.geteuid() != 0:
        raise RuntimeError("Requires the authorized deployment operator")
    emit(collected_at=datetime.now(timezone.utc).isoformat(), read_only=True)
    release = Path('/srv/yanluai/current').resolve(strict=True)
    emit(release=str(release))
    for unit in ('yanluai-web', 'yanluai-worker'):
        properties = subprocess.check_output(
            ['systemctl', 'show', unit, '--property=MainPID,User,Group,ActiveState'], text=True)
        values = dict(line.split('=', 1) for line in properties.splitlines() if '=' in line)
        pid = int(values['MainPID'])
        if not pid:
            emit(service=unit, active=values['ActiveState'], process_missing=True)
            continue
        # Read only the running process's two relevant path settings, never print other fields.
        environment = {}
        for item in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0'):
            key, sep, value = item.partition(b'=')
            if sep and key in (b'MENTOR_LIBRARY_DIR', b'XHS_APP_DATA_DIR'):
                environment[key.decode()] = value.decode()
        data = environment.get('XHS_APP_DATA_DIR')
        root = environment.get('MENTOR_LIBRARY_DIR') or (str(Path(data) / 'mentor-library') if data else None)
        emit(service=unit, pid=pid, user=values['User'], active=values['ActiveState'],
             path_settings=environment, effective_library=root)
        if root is None:
            continue
        directory = Path(root)
        emit(service=unit, root=describe(directory), pointer=describe(directory / 'current.json'),
             versions=describe(directory / 'versions'),
             blocked_by_systemd_protect_home=str(directory.resolve()).startswith(('/home/', '/root/')))
        account = pwd.getpwnam(values['User'])

        def service_identity():
            os.initgroups(account.pw_name, account.pw_gid)
            os.setgid(account.pw_gid)
            os.setuid(account.pw_uid)

        code = '''
import json, sys
from pathlib import Path
from baoyan.modules.mentor_matching.library.repository import Library, LibraryError
try:
    library = Library(Path(sys.argv[1]))
    metadata = library.metadata()
    result = {"ready": True, "dataset_version": metadata["dataset_version"],
              "counts": metadata["counts"], "search_total": library.search(page_size=1)["total"]}
except LibraryError as error:
    result = {"ready": False, "error_code": error.code}
except Exception as error:
    result = {"ready": False, "error_type": type(error).__name__}
print(json.dumps(result))
'''
        result = subprocess.run([str(release / 'backend/.venv/bin/python'), '-B', '-c', code, root],
                                cwd=release, env={'PYTHONDONTWRITEBYTECODE': '1', 'PATH': '/usr/bin:/bin'},
                                preexec_fn=service_identity, capture_output=True, text=True, timeout=30)
        if result.returncode:
            emit(service=unit, probe_exit=result.returncode, raw_stderr_logged=False)
        else:
            emit(service=unit, service_user_probe=json.loads(result.stdout))
    # Bounded metadata inventory of managed state/staging, excluding runtime and user files.
    excluded = {'releases', 'tools', '.venv', 'node_modules', 'xhs-sessions', 'uploads', 'materials'}
    visited, matches = 0, []
    for base in ('/var/lib/yanluai', '/srv/yanluai/incoming'):
        for current, dirs, files in os.walk(base, followlinks=False):
            visited += 1
            depth = len(Path(current).relative_to(base).parts)
            dirs[:] = sorted(d for d in dirs if d not in excluded and not d.startswith('.')) if depth < 5 else []
            for filename in files:
                if filename == 'mentors.sqlite3' or (filename == 'current.json' and 'mentor' in current.lower()):
                    matches.append(describe(Path(current) / filename))
            if visited >= 1500 or len(matches) >= 30:
                break
        if visited >= 1500 or len(matches) >= 30:
            break
    emit(managed_storage_matches=matches[:30], directories_visited=visited,
         inventory_limited=visited >= 1500 or len(matches) >= 30, record_bodies_logged=False)
    inspect_handoff()
    inspect_mentor_runtime()
    probe_mentor_start(release)


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        emit(diagnostic_error_type=type(error).__name__, raw_exception_logged=False)
        raise SystemExit(1)
