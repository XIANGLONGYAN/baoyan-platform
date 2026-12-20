import fcntl
import importlib.util
import json
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    'backup_storage_diagnostics', Path(__file__).resolve().parents[1] / 'backup_storage.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)

STAMPS = [
    '20261217T200000Z-aaaaaaaa',
    '20261218T200000Z-bbbbbbbb',
    '20261219T200000Z-cccccccc',
    '20261220T061245Z-dddddddd',
]
MANIFEST = json.dumps({'files': {'workbench.env': 'a' * 64}}) + '\n'


def make_backups(root, names=STAMPS):
    root.mkdir()
    for name in names:
        (root / name).mkdir()
        (root / name / 'backup.json').write_text(MANIFEST)
    return root


def test_prune_keeps_only_newest_timestamped_backups_and_other_entries(tmp_path):
    root = make_backups(tmp_path / 'yanluai')
    (root / 'collector-qr').mkdir()
    (root / 'collector-qr' / 'backup').write_text('keep')
    (root / 'mentor-v8').mkdir()
    (root / 'notes.txt').write_text('keep')
    result = module.prune(root, keep=2)
    assert result == {'entries': 4, 'kept': STAMPS[-2:], 'deleted': STAMPS[:2]}
    assert sorted(path.name for path in root.iterdir()) == sorted(
        ['collector-qr', 'mentor-v8', 'notes.txt'] + STAMPS[-2:])
    assert (root / 'collector-qr' / 'backup').read_text() == 'keep'


def test_prune_does_not_delete_when_keep_exceeds_entries(tmp_path):
    root = make_backups(tmp_path / 'yanluai', STAMPS[:2])
    result = module.prune(root, keep=5)
    assert result['deleted'] == [] and result['kept'] == STAMPS[:2]
    assert all((root / name).is_dir() for name in STAMPS[:2])


@pytest.mark.parametrize('keep', [1, 10])
def test_prune_accepts_keep_boundaries(tmp_path, keep):
    root = make_backups(tmp_path / 'yanluai', STAMPS)
    result = module.prune(root, keep=keep)
    assert result['kept'] == STAMPS[-keep:]
    assert sorted(path.name for path in root.iterdir()) == sorted(STAMPS[-keep:])


@pytest.mark.parametrize('keep', [0, 11, -1, True])
def test_prune_rejects_invalid_keep(tmp_path, keep):
    root = make_backups(tmp_path / 'yanluai')
    with pytest.raises(module.OperationError):
        module.prune(root, keep=keep)
    assert all((root / name).is_dir() for name in STAMPS)


@pytest.mark.parametrize('manifest', [None, '', '{"files": {', '{}', '{"files": []}',
                                      '{"files": {"../escape": "' + 'a' * 64 + '"}}',
                                      '{"files": {"workbench.env": "not-a-digest"}}'])
def test_prune_rejects_incomplete_backup_without_deleting_complete_backup(tmp_path, manifest):
    root = make_backups(tmp_path / 'yanluai', STAMPS[:1])
    incomplete = root / STAMPS[1]
    incomplete.mkdir()
    if manifest is not None:
        (incomplete / 'backup.json').write_text(manifest)
    with pytest.raises(module.OperationError, match='Incomplete backup directory'):
        module.prune(root, keep=1)
    assert (root / STAMPS[0] / 'backup.json').read_text() == MANIFEST
    assert incomplete.is_dir()


def test_prune_rejects_symlinked_backup_entry_without_touching_target(tmp_path):
    root = make_backups(tmp_path / 'yanluai')
    target = tmp_path / 'outside'
    target.mkdir()
    (target / 'keep.txt').write_text('keep')
    (root / '20261221T200000Z-eeeeeeee').symlink_to(target, target_is_directory=True)
    with pytest.raises(module.OperationError):
        module.prune(root, keep=1)
    assert (target / 'keep.txt').read_text() == 'keep'
    assert all((root / name).is_dir() for name in STAMPS)


def test_prune_rejects_symlinked_manifest(tmp_path):
    root = make_backups(tmp_path / 'yanluai', STAMPS[:1])
    manifest = root / STAMPS[0] / 'backup.json'
    other = tmp_path / 'manifest.json'
    other.write_text(MANIFEST)
    manifest.unlink()
    manifest.symlink_to(other)
    with pytest.raises(module.OperationError, match='Incomplete backup directory'):
        module.prune(root, keep=1)


def test_prune_rejects_timestamp_named_regular_file(tmp_path):
    root = make_backups(tmp_path / 'yanluai', STAMPS[:1])
    (root / '20261221T200000Z-eeeeeeee').write_text('not a directory')
    with pytest.raises(module.OperationError, match='Unsafe backup entry'):
        module.prune(root, keep=1)


def test_backup_root_rejects_symlink(tmp_path):
    target = tmp_path / 'real'
    make_backups(target)
    link = tmp_path / 'yanluai'
    link.symlink_to(target, target_is_directory=True)
    with pytest.raises(module.OperationError):
        module.backup_root(link)


def test_inspect_marks_timestamped_backups_and_other_names(tmp_path):
    root = make_backups(tmp_path / 'yanluai', STAMPS[:1])
    (root / 'collector-qr').mkdir()
    (root / 'collector-qr' / 'nested').write_text('x')
    (root / 'extra.txt').write_text('x')
    entries = module.inspect(root, lock_path=tmp_path / 'backup.lock')
    by_name = {entry['name']: entry for entry in entries}
    assert by_name[STAMPS[0]]['timestamped_backup'] is True
    assert by_name[STAMPS[0]]['complete'] is True
    assert by_name[STAMPS[0]]['kind'] == 'dir'
    assert by_name['collector-qr']['timestamped_backup'] is False
    assert by_name['collector-qr']['bytes'] is None
    assert by_name['extra.txt']['kind'] == 'file'


def test_inspect_reports_busy_while_backup_lock_is_held(tmp_path):
    root = make_backups(tmp_path / 'yanluai')
    lock_path = tmp_path / 'backup.lock'
    with lock_path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        with pytest.raises(module.OperationError, match='Backup operation in progress'):
            module.inspect(root, lock_path=lock_path)


def test_main_returns_failure_for_invalid_keep(tmp_path, monkeypatch, capsys):
    root = make_backups(tmp_path / 'yanluai')
    monkeypatch.setattr(module, 'ROOT', root)
    monkeypatch.setattr(module, 'LOCK', tmp_path / 'backup.lock')
    assert module.main(['prune', '--keep', '0']) == 1
    assert 'keep must be an integer' in capsys.readouterr().err
    assert all((root / name).is_dir() for name in STAMPS)
