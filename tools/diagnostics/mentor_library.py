"""Read-only production library diagnosis; never log environment or record bodies."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pwd
import stat
import subprocess


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def describe(path):
    try:
        info = path.lstat()
        return {"path": str(path), "exists": True, "mode": stat.filemode(info.st_mode),
                "uid": info.st_uid, "gid": info.st_gid, "symlink": path.is_symlink()}
    except OSError as error:
        return {"path": str(path), "exists": False, "error_type": type(error).__name__}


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


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        emit(diagnostic_error_type=type(error).__name__, raw_exception_logged=False)
        raise SystemExit(1)
