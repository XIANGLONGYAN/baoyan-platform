"""Unified material folders: real owner-scoped SQLite migration and API behavior."""
from uuid import uuid4

from test_web import web, HEADERS
from baoyan.modules.materials.store import MaterialStore

BASE = '/web-api/materials'


def test_documents_folder_is_only_default_and_is_protected(web):
    client, *_ = web
    folders = client.get(BASE + '/files/folders', headers=HEADERS).json()
    assert len(folders) == 1
    folder = folders[0]
    assert (folder['system_key'], folder['name']) == ('documents', '做好的材料')
    path = BASE + '/files/folders/' + folder['id']
    assert client.patch(path, headers=HEADERS, json={'name': '改名'}).status_code == 422
    assert client.delete(path, headers=HEADERS).status_code == 422
    client.app.state.materials.init()
    assert client.get(BASE + '/files/folders', headers=HEADERS).json() == folders


def test_legacy_folders_survive_migration_even_with_reserved_name(tmp_path):
    store = MaterialStore(tmp_path / 'materials')
    store.init()
    identifier = str(uuid4())
    with store.connection() as db:
        db.execute('INSERT INTO file_folder_owners VALUES(?)', ('old',))
        db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)',
                   (identifier, 'old', '做好的材料', 'custom', None, 7, '2026-01-01', None))
        db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)',
                   (str(uuid4()), 'old', '获奖证书', 'system', 'award_certificate', 0, '2026-01-01', None))
        before = dict(db.execute('SELECT * FROM file_folders WHERE id=?', (identifier,)).fetchone())
    store.init()
    store.init()
    with store.connection() as db:
        assert dict(db.execute('SELECT * FROM file_folders WHERE id=?', (identifier,)).fetchone()) == before
        assert db.execute('SELECT COUNT(*) FROM file_folders WHERE owner=?', ('old',)).fetchone()[0] == 3
        assert db.execute("SELECT COUNT(*) FROM file_folders WHERE owner=? AND system_key='documents'", ('old',)).fetchone()[0] == 1
