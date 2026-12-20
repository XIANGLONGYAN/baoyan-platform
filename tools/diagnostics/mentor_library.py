"""Read-only production library diagnosis; never log environment or record bodies."""
import codecs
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


def stream_stats(path):
    """Return content-shape metadata without retaining or printing any bytes."""
    decoder = codecs.getincrementaldecoder('utf-8')('replace')
    total = lines = max_line = chars = current = 0
    with path.open('rb') as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b''):
            total += len(chunk)
            chars += len(decoder.decode(chunk))
            start = 0
            while True:
                index = chunk.find(b'\n', start)
                if index == -1:
                    current += len(chunk) - start
                    break
                current += index - start
                max_line = max(max_line, current)
                current = 0
                lines += 1
                start = index + 1
    if current:
        max_line = max(max_line, current)
        lines += 1
    chars += len(decoder.decode(b'', final=True))
    return {'bytes': total, 'lines': lines, 'max_line_bytes': max_line, 'chars': chars}


def inspect_mentor_runtime():
    """Report mentor node storage metadata and sanitized journal categories, never data bodies."""
    try:
        properties = subprocess.check_output(
            ['systemctl', 'show', 'yanluai-mentor', '--property=MainPID,User,Group,ActiveState,SubState,NRestarts'],
            text=True)
        values = dict(line.split('=', 1) for line in properties.splitlines() if '=' in line)
        emit(service='yanluai-mentor', **values)
    except Exception as error:
        emit(service='yanluai-mentor', error_type=type(error).__name__)
    directory = Path('/var/lib/yanluai/mentor')
    try:
        emit(mentor_runtime=describe(directory))
        safe_directory = directory.is_dir() and not directory.is_symlink()
    except Exception as error:
        emit(mentor_runtime_error_type=type(error).__name__)
        safe_directory = False
    if safe_directory:
        try:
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
        except Exception as error:
            emit(mentor_runtime_files_error_type=type(error).__name__)
        try:
            runs = directory / 'runs.jsonl'
            if runs.is_file() and not runs.is_symlink():
                emit(mentor_runs_stats=stream_stats(runs))
        except Exception as error:
            emit(mentor_runs_stats_error_type=type(error).__name__)
    patterns = {
        'listening': r'Mentor internal runtime listening',
        'err_string_too_long': r'ERR_STRING_TOO_LONG|Cannot create a string longer',
        'invalid_string_length': r'Invalid string length',
        'range_error': r'\bRangeError\b',
        'heap_out_of_memory': r'heap out of memory',
        'enospc': r'ENOSPC|no space left',
        'uncaught': r'uncaught|Unhandled',
    }
    try:
        process = subprocess.Popen(
            ['journalctl', '-u', 'yanluai-mentor', '--no-pager', '--since', '24 hours ago', '-o', 'cat'],
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, errors='replace')
        counts = {label: 0 for label in patterns}
        rows = 0
        with process:
            for line in process.stdout:
                rows += 1
                for label, pattern in patterns.items():
                    if re.search(pattern, line, re.I):
                        counts[label] += 1
        if process.returncode:
            raise subprocess.CalledProcessError(process.returncode, process.args)
        emit(mentor_journal_line_count=rows, mentor_journal_categories=counts,
             mentor_journal_window='24h', record_bodies_logged=False)
    except Exception as error:
        emit(mentor_journal_error_type=type(error).__name__)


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


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        emit(diagnostic_error_type=type(error).__name__, raw_exception_logged=False)
        raise SystemExit(1)
