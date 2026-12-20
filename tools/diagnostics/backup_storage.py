"""Inspect and prune timestamped deployment backups without touching other data.

Timestamped snapshots are produced by scripts/deploy.py backup() both before a
release and from the daily timer.  Pruning covers both kinds and always keeps
the newest complete snapshots.
"""
import argparse
import fcntl
import json
import re
import shutil
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

ROOT = Path('/var/backups/yanluai')
LOCK = Path('/run/lock/yanluai-backup.lock')
BACKUP_NAME = re.compile(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}')


class OperationError(ValueError):
    pass


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def backup_root(root=None):
    path = ROOT if root is None else Path(root)
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
        raise OperationError('Unexpected backup root')
    return path


def regular_file_inside(root, relative):
    candidate = PurePosixPath(relative)
    if candidate.is_absolute() or not candidate.parts or any(part in ('.', '..') for part in candidate.parts):
        return False
    current = root
    for part in candidate.parts[:-1]:
        current = current / part
        try:
            if not stat.S_ISDIR(current.lstat().st_mode):
                return False
        except OSError:
            return False
    current = current / candidate.parts[-1]
    try:
        return stat.S_ISREG(current.lstat().st_mode)
    except OSError:
        return False


def complete_backup(path):
    manifest = path / 'backup.json'
    if manifest.is_symlink() or not manifest.is_file():
        return False
    try:
        data = json.loads(manifest.read_text())
    except (OSError, ValueError):
        return False
    files = data.get('files') if isinstance(data, dict) else None
    if not isinstance(files, dict) or not files:
        return False
    for name, digest in files.items():
        if not isinstance(name, str) or not regular_file_inside(path, name):
            return False
        if not isinstance(digest, str) or not re.fullmatch(r'[0-9a-f]{64}', digest):
            return False
    return True


def timestamped_backups(root=None):
    root = backup_root(root)
    entries = []
    for path in sorted(root.iterdir(), key=lambda item: item.name):
        if not BACKUP_NAME.fullmatch(path.name):
            continue
        if path.is_symlink() or not path.is_dir() or path.resolve(strict=True).parent != root:
            raise OperationError(f'Unsafe backup entry: {path.name}')
        entries.append(path)
    return entries


def prune(root=None, keep=3):
    if type(keep) is not int or not 1 <= keep <= 10:
        raise OperationError('keep must be an integer between 1 and 10')
    entries = timestamped_backups(root)
    incomplete = [path.name for path in entries if not complete_backup(path)]
    if incomplete:
        raise OperationError('Incomplete backup directory: ' + ', '.join(incomplete))
    old = entries[:-keep] if len(entries) > keep else []
    for path in old:
        shutil.rmtree(path)
    return {'entries': len(entries), 'kept': [path.name for path in entries[-keep:]],
            'deleted': [path.name for path in old]}


def inspect(root=None, lock_path=None):
    lock_path = LOCK if lock_path is None else Path(lock_path)
    with lock_path.open('a') as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_SH | fcntl.LOCK_NB)
        except BlockingIOError:
            raise OperationError('Backup operation in progress') from None
        try:
            root = backup_root(root)
            entries = []
            for path in sorted(root.iterdir(), key=lambda item: item.name):
                timestamped = BACKUP_NAME.fullmatch(path.name) is not None
                if path.is_symlink():
                    kind, size = 'symlink', path.lstat().st_size
                    complete = False if timestamped else None
                elif path.is_dir():
                    kind = 'dir'
                    if timestamped:
                        size = int(subprocess.check_output(
                            ['du', '-sx', '-B1', str(path)], text=True).split()[0])
                        complete = complete_backup(path)
                    else:
                        size, complete = None, None
                else:
                    kind, size = 'file', path.lstat().st_size
                    complete = False if timestamped else None
                entries.append({'name': path.name, 'kind': kind, 'bytes': size,
                                'timestamped_backup': timestamped, 'complete': complete})
            return entries
        finally:
            fcntl.flock(lock, fcntl.LOCK_UN)


def disk_usage():
    return subprocess.check_output(['df', '-h', '/'], text=True).strip()


def main(argv=None):
    parser = argparse.ArgumentParser()
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('inspect')
    prune_command = commands.add_parser('prune')
    prune_command.add_argument('--keep', type=int, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == 'inspect':
            entries = inspect()
            emit(root=str(backup_root()), entries=entries)
        else:
            with LOCK.open('a') as lock:
                fcntl.flock(lock, fcntl.LOCK_EX)
                emit(**prune(keep=args.keep))
        print(disk_usage(), flush=True)
    except (OperationError, OSError, subprocess.CalledProcessError) as exc:
        print(f'backup storage operation failed: {exc}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
