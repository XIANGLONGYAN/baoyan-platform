"""Real SQLite/API folder lifecycle, old data, semantic categories and owner boundaries."""
import json
import sqlite3
from uuid import uuid4

from test_web import web, HEADERS, signup
from baoyan.modules.materials.store import MaterialStore

BASE = '/web-api/materials/files'


def folders(client):
    response = client.get(BASE + '/folders', headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json()


def create(client, name='申请附件', token=None):
    return client.post(BASE + '/folders', headers=HEADERS, json={'name': name, 'request_id': token or str(uuid4())})


def upload(client, name='证书.txt', **data):
    response = client.post(BASE, headers=HEADERS, data=data, files={'file': (name, b'fictional', 'text/plain')})
    assert response.status_code == 201, response.text
    return response.json()


def test_folder_lifecycle_replay_names_protection_and_semantics(web):
    client, *_ = web
    defaults = {f['system_key']: f for f in folders(client)}
    assert len(defaults) == 5 and all(f['kind'] == 'system' and f['file_count'] == 0 for f in defaults.values())
    token = str(uuid4())
    custom = create(client, '  申请附件  ', token).json()
    assert custom['name'] == '申请附件' and custom['kind'] == 'custom'
    assert create(client, '申请附件', token).json() == custom
    assert create(client, '不同名称', token).json()['detail']['code'] == 'FOLDER_REQUEST_CONFLICT'
    assert create(client).json()['detail']['code'] == 'FOLDER_NAME_EXISTS'
    for name in ['', '   ', '长' * 41]:
        assert create(client, name).status_code == 422
    path = BASE + '/folders/' + custom['id']
    assert client.patch(path, headers=HEADERS, json={'name': '其他'}).json()['detail']['code'] == 'FOLDER_NAME_EXISTS'
    assert client.patch(path, headers=HEADERS, json={'name': '报名附件'}).json()['name'] == '报名附件'
    assert create(client, '申请附件', token).json() == custom
    assert len([f for f in folders(client) if f['kind'] == 'custom']) == 1
    # Uploading into custom folders intentionally keeps the forms photo meaning `other`.
    upload_token = str(uuid4())
    photo = upload(client, '证件照.txt', folder_id=custom['id'], request_id=upload_token)
    assert upload(client, '证件照.txt', folder_id=custom['id'], request_id=upload_token) == photo
    conflict = client.post(BASE, headers=HEADERS, data={'folder_id': defaults['other']['id'], 'request_id': upload_token},
                           files={'file': ('证件照.txt', b'fictional', 'text/plain')})
    assert conflict.status_code == 409
    assert photo['category'] == 'other' and photo['folder_id'] == custom['id']
    assert next(f for f in folders(client) if f['id'] == custom['id'])['file_count'] == 1
    file_path = BASE + '/' + photo['id']
    moved = client.patch(file_path, headers=HEADERS, json={'folder_id': defaults['language_score']['id']}).json()
    assert moved['category'] == 'language_score'
    renamed = client.patch(file_path, headers=HEADERS, json={'filename': '新文件名.txt'}).json()
    assert renamed['folder_id'] == moved['folder_id']
    # Legacy category mutation still changes the semantic folder.
    legacy = client.patch(file_path, headers=HEADERS, json={'category': 'other'}).json()
    assert legacy['folder_id'] == defaults['other']['id'] and legacy['category'] == 'other'
    client.patch(file_path, headers=HEADERS, json={'folder_id': custom['id']})
    assert client.delete(path, headers=HEADERS).status_code == 204
    assert create(client, '申请附件', token).json() == custom
    assert not any(f['kind'] == 'custom' for f in folders(client))
    saved = next(f for f in client.get(BASE, headers=HEADERS).json() if f['id'] == photo['id'])
    assert saved['folder_id'] == defaults['other']['id'] and saved['category'] == 'other'
    for key in ('resume', 'other'):
        assert client.patch(BASE + '/folders/' + defaults[key]['id'], headers=HEADERS, json={'name': '重命名' + key}).status_code == 200


def test_every_folder_can_be_deleted_without_losing_files(web):
    client, *_ = web
    defaults = {f['system_key']: f for f in folders(client)}
    resume = upload(client, '我的简历.txt', request_id=str(uuid4()))
    other = upload(client, '杂项.txt', request_id=str(uuid4()))
    assert resume['folder_id'] == defaults['resume']['id'] and other['folder_id'] == defaults['other']['id']
    client.put('/web-api/materials/current-resume', headers=HEADERS, json={'file_id': resume['id']})
    # Contract: no folder is protected, every example folder deletes with 204 (never FOLDER_PROTECTED).
    for key in ('award_certificate', 'transcript', 'language_score'):
        response = client.delete(BASE + '/folders/' + defaults[key]['id'], headers=HEADERS)
        assert response.status_code == 204 and 'FOLDER_PROTECTED' not in response.text
    # 简历 can be deleted; its files go to 其他 and the current resume mark survives.
    assert client.delete(BASE + '/folders/' + defaults['resume']['id'], headers=HEADERS).status_code == 204
    moved = {f['id']: f for f in client.get(BASE, headers=HEADERS).json()}
    assert moved[resume['id']]['folder_id'] == defaults['other']['id']
    assert client.get('/web-api/materials/current-resume', headers=HEADERS).json()['id'] == resume['id']
    # 其他 can be deleted too: its files land in a recreated 其他, nothing is lost.
    assert client.delete(BASE + '/folders/' + defaults['other']['id'], headers=HEADERS).status_code == 204
    remaining = folders(client)
    fallback = [f for f in remaining if f['system_key'] == 'other']
    assert len(fallback) == 1 and fallback[0]['id'] != defaults['other']['id'] and fallback[0]['name'] == '其他'
    files = {f['id']: f for f in client.get(BASE, headers=HEADERS).json()}
    assert {files[resume['id']]['folder_id'], files[other['id']]['folder_id']} == {fallback[0]['id']}
    # Deleting every folder keeps files: a 其他 holding them is recreated, never an orphan file.
    for folder in folders(client):
        assert client.delete(BASE + '/folders/' + folder['id'], headers=HEADERS).status_code == 204
    left = folders(client)
    assert [f['system_key'] for f in left] == ['other'] and left[0]['file_count'] == 2
    # With no folder left at all, the next upload recreates 其他 instead of failing.
    for f in client.get(BASE, headers=HEADERS).json():
        if f['id'] != resume['id']:
            assert client.delete(BASE + '/' + f['id'], headers=HEADERS).status_code == 204
    client.put('/web-api/materials/current-resume', headers=HEADERS, json={'file_id': resume['id']})
    assert client.delete(BASE + '/folders/' + left[0]['id'], headers=HEADERS).status_code == 204
    late = upload(client, '最后上传.txt', request_id=str(uuid4()))
    assert next(f for f in folders(client) if f['id'] == late['folder_id'])['system_key'] == 'other'
    client.app.state.materials.init()
    stored = client.get(BASE, headers=HEADERS).json()
    assert {f['id'] for f in stored} >= {resume['id'], late['id']}
    assert all(any(f['folder_id'] == g['id'] for g in folders(client)) for f in stored)


def test_deleted_examples_fallback_upload_compatibility_and_links(web):
    client, *_ = web
    defaults = {f['system_key']: f for f in folders(client)}
    f = upload(client)
    assert f['folder_id'] == defaults['award_certificate']['id']
    # A profile link and current resume pointer survive folder deletion/movement.
    from test_profile_portfolio import put, version
    record = dict(id=str(uuid4()), category='honor', name='获奖记录', file_ids=[f['id']])
    put(client, '/records/' + record['id'], version(0, record=record))
    client.put('/web-api/materials/current-resume', headers=HEADERS, json={'file_id': f['id']})
    for key in ('award_certificate', 'transcript', 'language_score'):
        assert client.delete(BASE + '/folders/' + defaults[key]['id'], headers=HEADERS).status_code == 204
    client.app.state.materials.init()
    assert len(folders(client)) == 2
    for name, data in [('证书.txt', {}), ('成绩单.txt', {}), ('雅思.txt', {}), ('附件.txt', {'category': 'transcript'})]:
        fallback = upload(client, name, **data)
        assert fallback['folder_id'] == defaults['other']['id'] and fallback['category'] == 'other'
    current = client.get('/web-api/materials/current-resume', headers=HEADERS).json()
    assert current['id'] == f['id'] and current['current_resume'] and current['category'] == 'other'
    assert client.delete(BASE + '/' + f['id'], headers=HEADERS).status_code == 409
    # Explicit folder wins over the compatible category hint.
    resume = upload(client, '证书.txt', category='other', folder_id=defaults['resume']['id'], request_id=str(uuid4()))
    assert resume['category'] == 'resume'


def test_folder_owner_boundary(web):
    client, _, _, _, account_dir, _ = web
    a = create(client).json()
    f = upload(client, folder_id=a['id'])
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'folder-b@example.org')
    b = folders(client)
    assert len(b) == 5 and a['id'] not in {x['id'] for x in b}
    for method, payload in [('PATCH', {'name': '窃取'}), ('DELETE', None)]:
        assert client.request(method, BASE + '/folders/' + a['id'], headers=HEADERS, json=payload).status_code == 404
    assert client.post(BASE, headers=HEADERS, data={'folder_id': a['id']}, files={'file': ('a.txt', b'a', 'text/plain')}).status_code == 404
    own = upload(client)
    assert client.patch(BASE + '/' + own['id'], headers=HEADERS, json={'folder_id': a['id']}).status_code == 404
    assert client.patch(BASE + '/' + f['id'], headers=HEADERS, json={'folder_id': b[0]['id']}).status_code == 404
    assert create(client).status_code == 201


def test_old_database_migration_is_idempotent_preserves_bytes_ids_and_meanings(tmp_path):
    root = tmp_path / 'materials'; root.mkdir(); (root / 'files').mkdir()
    db = sqlite3.connect(root / 'materials.sqlite3')
    db.execute('CREATE TABLE files(id TEXT PRIMARY KEY, owner TEXT NOT NULL, body TEXT NOT NULL)')
    old = []
    for key in ('award_certificate', 'transcript', 'language_score', 'resume', 'other'):
        identifier = str(uuid4()); data = key.encode(); (root / 'files' / identifier).write_bytes(data)
        record = dict(id=identifier, filename=key + '.txt', media_type='text/plain', bytes=len(data), sha256='a'*64, created_at='2026-01-01', text=key, category=key)
        db.execute('INSERT INTO files VALUES(?,?,?)', (identifier, 'old-owner', json.dumps(record)))
        old.append(record)
    db.commit(); db.close()
    store = MaterialStore(root); store.init(); store.init()
    files = store.files('old-owner')
    with store.connection() as db:
        rows = db.execute('SELECT * FROM file_folders WHERE owner=?', ('old-owner',)).fetchall()
        assert len(rows) == 5
        by_id = {r['id']: r['system_key'] for r in rows}
        assert db.execute('SELECT COUNT(*) FROM file_folder_owners').fetchone()[0] == 1
    for f in files:
        previous = next(r for r in old if r['id'] == str(f.id))
        assert f.category == by_id[str(f.folder_id)] == previous['category']
        assert (root / 'files' / str(f.id)).read_bytes() == previous['category'].encode()
        assert f.text == previous['text'] and f.filename == previous['filename']


def test_forms_photo_candidates_keep_custom_folder_category_semantics(web):
    from io import BytesIO
    from PIL import Image
    from baoyan.modules.materials.forms.service import photo_candidates
    client, *_, user = web
    custom = create(client).json()
    image = BytesIO()
    with Image.new('RGB', (100, 150), 'white') as im:
        im.save(image, 'PNG')
    response = client.post(BASE, headers=HEADERS, data={'folder_id': custom['id']},
                           files={'file': ('证件照.png', image.getvalue(), 'image/png')})
    assert response.status_code == 201, response.text
    photo = response.json()
    assert photo['category'] == 'other' and photo['folder_id'] == custom['id']
    assert [str(f.id) for f in photo_candidates(client.app.state.materials, user['id'])] == [photo['id']]
    assert photo_candidates(client.app.state.materials, 'another-owner') == []
