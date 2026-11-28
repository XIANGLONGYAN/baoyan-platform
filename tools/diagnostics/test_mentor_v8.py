"""Behavior checks for delivery rejection and failed activation rollback."""
import hashlib
import importlib.util
import os
from pathlib import Path
from types import SimpleNamespace
import zipfile

import pytest


@pytest.fixture
def ops(monkeypatch, tmp_path):
    spec = importlib.util.spec_from_file_location('mentor_v8_ops', Path(__file__).with_name('mentor_v8.py'))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, 'HANDOFF', tmp_path / 'handoff')
    monkeypatch.setattr(module, 'LIBRARY', tmp_path / 'active')
    monkeypatch.setattr(module, 'persistent', lambda _: None)
    monkeypatch.setattr(module, 'emit', lambda **_: None)
    module.HANDOFF.mkdir()
    return module


def archive(ops, files):
    path = ops.HANDOFF / ops.ARCHIVE
    with zipfile.ZipFile(path, 'w') as out:
        for name, body in files.items():
            out.writestr(name, body)
    digest = hashlib.sha256(path.read_bytes()).hexdigest()
    (ops.HANDOFF / 'SHA256SUMS.txt').write_text(digest + '  ' + ops.ARCHIVE + '\n')


@pytest.mark.parametrize('name', ['../outside', '/absolute', 'mentor-library/../../outside', 'mentor-library\\outside'])
def test_unsafe_archive_never_extracts(ops, name):
    archive(ops, {name: 'payload'})
    with pytest.raises(ops.OperationError, match='Unsafe archive member'):
        ops.prepare()
    assert not list(ops.HANDOFF.glob('prepared-*'))
    assert not list(ops.HANDOFF.glob('.extract-*'))


def test_bad_delivery_checksum_never_extracts(ops):
    archive(ops, {'mentor-library/current.json': '{}'})
    (ops.HANDOFF / ops.ARCHIVE).write_bytes(b'changed')
    with pytest.raises(ops.OperationError, match='Archive checksum mismatch'):
        ops.prepare()
    assert not list(ops.HANDOFF.glob('prepared-*'))


@pytest.fixture
def built(ops, tmp_path):
    from baoyan.modules.mentor_matching.library.importer import FILES, build, activate, canonical
    source = tmp_path / 'delivery'
    source.mkdir()
    mentor = {'id': 'M1', 'name': '合成导师', 'institution': '合成大学', 'department': '合成院系', 'directions': 'software'}
    contents = {key: [] for key in FILES}
    contents.update(mentors=[mentor], classifications=[{'mentor_id': 'M1', 'name': mentor['name'], 'institution': mentor['institution']}],
                    details=[mentor | {'reviews': []}])
    for key, filename in FILES.items():
        (source / filename).write_text('\n'.join(map(canonical, contents[key])))
    (source / 'SHA256SUMS.txt').write_text('\n'.join(hashlib.sha256((source / name).read_bytes()).hexdigest() + '  ' + name for name in FILES.values()))
    build(source, ops.LIBRARY, ops.VERSION, keywords=[])
    activate(ops.LIBRARY, ops.VERSION)
    return ops.LIBRARY


def test_delivered_database_tampering_is_rejected(ops, built):
    assert ops.validate(built)['search_total'] == 1
    database = built / 'versions' / ops.VERSION / 'mentors.sqlite3'
    database.write_bytes(database.read_bytes() + b'tampered')
    with pytest.raises(ops.OperationError, match='Database checksum mismatch'):
        ops.validate(built)


@pytest.mark.parametrize('previous', [None, b'{"dataset_version":"old-version"}'])
def test_failed_https_restores_previous_pointer(ops, built, monkeypatch, previous):
    pointer = built / 'current.json'
    if previous is None:
        pointer.unlink()
    else:
        pointer.write_bytes(previous)
    monkeypatch.setattr(ops, 'service_probe', lambda *args: {})

    async def failing_https():
        raise ops.OperationError('Public mentor name search failed')

    monkeypatch.setattr(ops, 'verify_https', failing_https)
    with pytest.raises(ops.OperationError, match='Public mentor name search failed'):
        ops.switch_checked(previous, built.parent, SimpleNamespace(pw_uid=os.getuid(), pw_gid=os.getgid()))
    assert (pointer.read_bytes() if pointer.exists() else None) == previous
    assert (built / 'versions' / ops.VERSION / 'mentors.sqlite3').is_file()
