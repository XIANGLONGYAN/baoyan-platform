"""Current resume mark: one per owner, owner-checked, derived on read, old databases upgrade."""
import sqlite3
from uuid import uuid4

from test_web import HEADERS, signup, web
from baoyan.modules.materials.schemas import FileRead
from baoyan.modules.materials.store import MaterialStore

BASE = '/web-api/materials'


def upload(client, name, content, current=None):
    data = {'current_resume': current} if current is not None else None
    response = client.post(BASE + '/files', files={'file': (name, content, 'text/plain')}, data=data, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def flagged(client):
    return [f['id'] for f in client.get(BASE + '/files', headers=HEADERS).json() if f['current_resume']]


def test_upload_marks_and_replaces_current_resume(web):
    client, *_ = web
    assert client.get(BASE + '/current-resume', headers=HEADERS).json() is None
    plain = upload(client, 'notes.txt', b'synthetic notes')
    assert plain['current_resume'] is False and flagged(client) == []
    first = upload(client, 'cv-1.txt', b'synthetic resume one', 'true')
    assert first['current_resume'] is True
    current = client.get(BASE + '/current-resume', headers=HEADERS).json()
    assert current['id'] == first['id'] and current['current_resume'] is True and current['filename'] == 'cv-1.txt'
    second = upload(client, 'cv-2.txt', b'synthetic resume two', 'true')
    assert flagged(client) == [second['id']]
    assert client.get(f"{BASE}/files", headers=HEADERS).json()[-1]['id'] == plain['id']
    assert {f['id'] for f in client.get(BASE + '/files', headers=HEADERS).json()} == {plain['id'], first['id'], second['id']}
    marked = client.put(BASE + '/current-resume', json={'file_id': first['id']}, headers=HEADERS)
    assert marked.status_code == 200 and marked.json()['id'] == first['id'] and marked.json()['current_resume'] is True
    assert flagged(client) == [first['id']]
    assert client.put(BASE + '/current-resume', json={'file_id': str(uuid4())}, headers=HEADERS).status_code == 404
    assert client.put(BASE + '/current-resume', json={'file_id': 'not-a-uuid'}, headers=HEADERS).status_code == 422
    assert client.delete(f"{BASE}/files/{first['id']}", headers=HEADERS).status_code == 204
    assert client.get(BASE + '/current-resume', headers=HEADERS).json() is None and flagged(client) == []


def test_other_owner_cannot_mark_or_read_current_resume(web):
    client, _, _, _, account_dir, first_user = web
    mine = upload(client, 'cv.txt', b'synthetic private resume', 'true')
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'resume-other@example.com')
    headers = {**HEADERS, 'X-User-Id': first_user['id']}
    assert client.get(BASE + '/current-resume', headers=headers).json() is None
    assert client.put(BASE + '/current-resume', json={'file_id': mine['id']}, headers=headers).status_code == 404
    assert client.get(BASE + '/current-resume', headers=headers).json() is None
    theirs = upload(client, 'other.txt', b'other synthetic resume', 'true')
    owner = client.app.state.materials
    assert str(owner.current_resume(first_user['id']).id) == mine['id']
    assert owner.set_current_resume(first_user['id'], theirs['id']) is None
    assert str(owner.current_resume(first_user['id']).id) == mine['id']
    client.cookies.clear()
    assert client.get(BASE + '/current-resume', headers=HEADERS).status_code == 401
    assert client.put(BASE + '/current-resume', json={'file_id': theirs['id']}, headers=HEADERS).status_code == 401


def test_existing_materials_database_gains_current_resume_table(tmp_path):
    root = tmp_path / 'materials'
    store = MaterialStore(root)
    store.init()
    with sqlite3.connect(store.path) as db:
        db.execute('DROP TABLE current_resumes')
        # A row written before current_resume existed has no such key in its body.
        body = FileRead(id=uuid4(), filename='old.txt', media_type='text/plain', bytes=3, sha256='0' * 64,
                        created_at='2026-11-01T00:00:00+00:00', text='old').model_dump_json(exclude={'current_resume'})
        db.execute('INSERT INTO files VALUES(?,?,?)', (str(FileRead.model_validate_json(body).id), 'synthetic-owner', body))
    reopened = MaterialStore(root)
    reopened.init()
    reopened.init()
    [old] = reopened.files('synthetic-owner')
    assert old.current_resume is False and reopened.current_resume('synthetic-owner') is None
    assert reopened.set_current_resume('synthetic-owner', old.id).current_resume is True
    assert reopened.files('synthetic-owner')[0].current_resume is True
    with sqlite3.connect(reopened.path) as db:
        assert 'current_resume' not in db.execute('SELECT body FROM files').fetchone()[0]
