"""Unified material folders: real owner-scoped SQLite migration and API behavior."""
from uuid import uuid4

from test_web import web, HEADERS
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.materials.schemas import DocumentWrite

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


def test_mixed_items_move_delete_and_partial_edit(web):
    client, *_ = web
    default = client.get(BASE + '/folders', headers=HEADERS).json()[0]
    custom = client.post(BASE + '/folders', headers=HEADERS, json={'name': '投递'}).json()
    doc = client.post(BASE + '/documents', headers=HEADERS,
                      json={'kind': 'research_plan', 'title': '旧类型仍可编辑', 'body': '计划开展研究'}).json()
    assert doc['folder_id'] == default['id']
    moved = client.patch(BASE + '/documents/' + doc['id'], headers=HEADERS,
                         json={'expected_revision': 1, 'folder_id': custom['id']}).json()
    assert moved['folder_id'] == custom['id'] and moved['body'] == doc['body'] and moved['revision'] == 2
    file = client.post(BASE + '/files', headers=HEADERS, data={'folder_id': custom['id']},
                       files={'file': ('成绩单.txt', b'synthetic', 'text/plain')}).json()
    path = BASE + '/folders/' + custom['id'] + '/items'
    items = client.get(path, headers=HEADERS).json()
    assert [i['kind'] for i in items] == ['file', 'document']
    assert items[0]['filename'] == '成绩单.txt' and items[1]['material_kind'] == 'research_plan'
    counts = {f['id']: f for f in client.get(BASE + '/folders', headers=HEADERS).json()}
    assert counts[custom['id']]['item_count'] == 2 and counts[custom['id']]['file_count'] == 1
    # A rename updates file time and makes it newest in the mixed listing.
    client.patch(BASE + '/documents/' + doc['id'], headers=HEADERS, json={'expected_revision': 2, 'title': '新题目'})
    assert client.get(path, headers=HEADERS).json()[0]['id'] == doc['id']
    client.patch(BASE + '/files/' + file['id'], headers=HEADERS, json={'filename': '新成绩单.txt'})
    assert client.get(path, headers=HEADERS).json()[0]['id'] == file['id']
    assert client.delete(BASE + '/folders/' + custom['id'], headers=HEADERS).status_code == 204
    assert client.get(path, headers=HEADERS).status_code == 404
    items = client.get(BASE + '/folders/' + default['id'] + '/items', headers=HEADERS).json()
    assert {i['id'] for i in items} == {doc['id'], file['id']}
    assert client.get(BASE + '/documents/' + doc['id'], headers=HEADERS).json()['folder_id'] == default['id']
    assert client.get(BASE + '/files/' + file['id'] + '/download', headers=HEADERS).content == b'synthetic'


def test_document_migration_does_not_undo_a_later_move(tmp_path):
    store = MaterialStore(tmp_path / 'materials')
    store.init()
    document = store.create('old', DocumentWrite(kind='custom', title='老材料'))
    with store.connection() as db:
        for table in ('documents', 'versions'):
            db.execute(f"UPDATE {table} SET body=json_remove(body,'$.folder_id')")
    store.init()
    assert store.read('old', document.id).folder_id == document.folder_id
    assert store.read('old', document.id, 1).folder_id == document.folder_id
    target = str(uuid4())
    with store.connection() as db:
        db.execute('INSERT INTO file_folders VALUES(?,?,?,?,?,?,?,?)', (target, 'old', '自建', 'custom', None, 2, '2026-01-01', None))
        db.execute("UPDATE documents SET body=json_set(body,'$.folder_id',?)", (target,))
    store.init()
    assert str(store.read('old', document.id).folder_id) == target


def test_unified_folder_owner_boundaries(web):
    from test_web import signup
    client, _, _, _, account_dir, _ = web
    foreign = client.get(BASE + '/folders', headers=HEADERS).json()[0]['id']
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'unified-folder-b@example.org')
    assert client.get(BASE + '/folders/' + foreign + '/items', headers=HEADERS).status_code == 404
    assert client.post(BASE + '/documents', headers=HEADERS,
                       json={'kind': 'custom', 'title': '无权限', 'folder_id': foreign}).status_code == 404
    own = client.post(BASE + '/documents', headers=HEADERS, json={'kind': 'custom', 'title': '本人'}).json()
    assert client.patch(BASE + '/documents/' + own['id'], headers=HEADERS,
                        json={'expected_revision': 1, 'folder_id': foreign}).status_code == 404
    assert client.get(BASE + '/documents/' + own['id'], headers=HEADERS).json()['revision'] == 1
