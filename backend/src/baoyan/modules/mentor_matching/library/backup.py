"""Offline complete private snapshot/restore; writable jobs use SQLite's backup API."""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3

from .importer import canonical, safe_file


def snapshot(library: Path, jobs: Path, target: Path):
    library, jobs, target = library.resolve(), jobs.resolve(), target.resolve()
    if target.exists() or target.is_relative_to(library) or library.is_relative_to(target):
        raise ValueError('Backup target must be new and outside the library')
    if not (library / 'current.json').is_file() or not jobs.is_file():
        raise ValueError('Both library and task database must exist')
    # The operator must not run an import/version cleanup while taking this snapshot.
    for path in library.rglob('*'):
        if path.is_symlink():
            raise ValueError('Library backup cannot follow symlinks')
    target.mkdir(parents=True, mode=0o700)
    try:
        shutil.copytree(library, target / 'library')
        with closing(sqlite3.connect(jobs.as_uri() + '?mode=ro', uri=True)) as source:
            with closing(sqlite3.connect(target / 'recommendations.sqlite3')) as dest:
                source.backup(dest)
                dest.commit()
                dest.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                dest.execute('PRAGMA journal_mode=DELETE')
                if dest.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
                    raise ValueError('Task backup integrity failure')
        checksums = {}
        for path in target.rglob('*'):
            if path.is_file():
                path.chmod(0o600)
                checksums[path.relative_to(target).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
        (target / 'backup-manifest.json').write_text(canonical({'format': 1, 'files': checksums}), encoding='utf-8')
        (target / 'backup-manifest.json').chmod(0o600)
    except Exception:
        # Keep a failed snapshot visibly incomplete; never overwrite the source or a prior backup.
        raise
    return checksums


def restore(snapshot_dir: Path, target: Path):
    snapshot_dir, target = snapshot_dir.resolve(), target.resolve()
    if target.exists() or target.is_relative_to(snapshot_dir) or snapshot_dir.is_relative_to(target):
        raise ValueError('Restore target must be a new independent directory')
    manifest = json.loads(safe_file(snapshot_dir, 'backup-manifest.json').read_text(encoding='utf-8'))
    if manifest.get('format') != 1 or not manifest.get('files'):
        raise ValueError('Invalid backup manifest')
    actual = {p.relative_to(snapshot_dir).as_posix() for p in snapshot_dir.rglob('*') if p.is_file() and p != snapshot_dir / 'backup-manifest.json'}
    if actual != set(manifest['files']):
        raise ValueError('Backup file set mismatch')
    for relative, expected in manifest['files'].items():
        if hashlib.sha256(safe_file(snapshot_dir, relative).read_bytes()).hexdigest() != expected:
            raise ValueError('Backup checksum mismatch')
    target.mkdir(parents=True, mode=0o700)
    shutil.copytree(snapshot_dir / 'library', target / 'library')
    shutil.copy2(snapshot_dir / 'recommendations.sqlite3', target / 'recommendations.sqlite3')
    return target


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('operation', choices=['snapshot', 'restore'])
    parser.add_argument('--library', type=Path)
    parser.add_argument('--jobs', type=Path)
    parser.add_argument('--snapshot', type=Path)
    parser.add_argument('--target', type=Path, required=True)
    args = parser.parse_args()
    if args.operation == 'snapshot':
        if not args.library or not args.jobs:
            parser.error('snapshot requires --library and --jobs')
        snapshot(args.library, args.jobs, args.target)
    else:
        if not args.snapshot:
            parser.error('restore requires --snapshot')
        restore(args.snapshot, args.target)


if __name__ == '__main__':
    main()
