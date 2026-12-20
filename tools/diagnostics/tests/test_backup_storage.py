import importlib.util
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


def make_backups(root, names=STAMPS):
    root.mkdir()
    for name in names:
        (root / name).mkdir()
        (root / name / 'backup.json').write_text('{}\n')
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


@pytest.mark.parametrize('keep', [0, 11, -1, True])
def test_prune_rejects_invalid_keep(tmp_path, keep):
    root = make_backups(tmp_path / 'yanluai')
    with pytest.raises(module.OperationError):
        module.prune(root, keep=keep)
    assert all((root / name).is_dir() for name in STAMPS)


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
    (root / 'extra.txt').write_text('x')
    entries = module.inspect(root)
    by_name = {entry['name']: entry for entry in entries}
    assert by_name[STAMPS[0]]['timestamped_backup'] is True
    assert by_name[STAMPS[0]]['kind'] == 'dir'
    assert by_name['collector-qr']['timestamped_backup'] is False
    assert by_name['extra.txt']['kind'] == 'file'
