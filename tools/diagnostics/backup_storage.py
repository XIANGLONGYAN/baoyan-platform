"""Inspect and prune timestamped local deployment backups without touching other data."""
import argparse
import fcntl
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path('/var/backups/yanluai')
LOCK = Path('/run/lock/yanluai-backup.lock')
BACKUP_NAME = re.compile(r'[0-9]{8}T[0-9]{6}Z-[0-9a-f]{8}')


class OperationError(ValueError):
    pass


def emit(**values):
    print(json.dumps(values, ensure_ascii=False), flush=True)


def backup_root(root=ROOT):
    path = Path(root)
    if path.is_symlink() or not path.is_dir() or path.resolve(strict=True) != path:
        raise OperationError('Unexpected backup root')
    return path


def timestamped_backups(root=ROOT):
    root = backup_root(root)
    entries = []
    for path in sorted(root.iterdir(), key=lambda item: item.name):
        if not BACKUP_NAME.fullmatch(path.name):
            continue
        if path.is_symlink() or not path.is_dir() or path.resolve(strict=True).parent != root:
            raise OperationError(f'Unsafe backup entry: {path.name}')
        entries.append(path)
    return entries


def prune(root=ROOT, keep=3):
    if type(keep) is not int or not 1 <= keep <= 10:
        raise OperationError('keep must be an integer between 1 and 10')
    entries = timestamped_backups(root)
    old = entries[:-keep] if len(entries) > keep else []
    for path in old:
        shutil.rmtree(path)
    return {'entries': len(entries), 'kept': [path.name for path in entries[-keep:]],
            'deleted': [path.name for path in old]}


def inspect(root=ROOT):
    root = backup_root(root)
    entries = []
    for path in sorted(root.iterdir(), key=lambda item: item.name):
        if path.is_symlink():
            kind, size = 'symlink', path.lstat().st_size
        elif path.is_dir():
            kind = 'dir'
            size = int(subprocess.check_output(['du', '-sx', '-B1', str(path)], text=True).split()[0])
        else:
            kind, size = 'file', path.lstat().st_size
        entries.append({'name': path.name, 'kind': kind, 'bytes': size,
                        'timestamped_backup': bool(BACKUP_NAME.fullmatch(path.name))})
    return entries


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
            root = backup_root()
            emit(root=str(root), entries=inspect(root))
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
