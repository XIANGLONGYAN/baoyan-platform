"""Offline real Cookie/SQLite/archive checks; no model or external network."""
import hashlib
from io import BytesIO
import json
from uuid import uuid4
from zipfile import ZipFile

from baoyan.modules.materials import packages
from baoyan.modules.materials.store import MaterialStore
from test_web import HEADERS, signup, web
from test_materials import BASE, create


def upload(client, content=b'synthetic original', name='original.txt'):
    response = client.post(BASE + '/files', headers=HEADERS, files={'file': (name, content)})
    assert response.status_code == 201, response.text
    return response.json()


def package_payload(document, file=None):
    items = [{'source': 'document', 'id': document['id'], 'revision': document['revision'], 'format': 'txt'}]
    if file:
        items.append({'source': 'file', 'id': file['id'], 'sha256': file['sha256']})
    return {'request_id': str(uuid4()), 'title': '合成目标材料包', 'target': '合成大学', 'items': items, 'confirmed': True}


def test_copy_pins_source_preserves_history_and_replays_after_source_changes(web):
    client, *_ = web
    source = create(client)
    client.patch(f"{BASE}/documents/{source['id']}", headers=HEADERS,
        json={'expected_revision': 1, 'title': '新标题', 'body': '后来更新的正文', 'reviewed': True}).raise_for_status()
    payload = {'request_id': str(uuid4()), 'source_revision': 1, 'title': '目标副本', 'target': '合成新目标', 'purpose': 'short'}
    url = f"{BASE}/documents/{source['id']}/copies"
    response = client.post(url, headers=HEADERS, json=payload)
    assert response.status_code == 201, response.text
    copy = response.json()
    assert copy['id'] != source['id'] and copy['body'] == source['body'] and not copy['reviewed']
    assert copy['copy_context']['source_revision'] == 1 and copy['copy_context']['target'] == '合成新目标'
    assert copy['model'] is None and copy['usage'] == {} and copy['language'] == source['language']
    assert client.post(url, headers=HEADERS, json=payload).json() == copy
    assert client.post(url, headers=HEADERS, json={**payload, 'target': 'changed'}).status_code == 409
    assert client.get(f"{BASE}/documents/{source['id']}/versions/1", headers=HEADERS).json()['body'] == source['body']
    client.delete(f"{BASE}/documents/{source['id']}", headers=HEADERS).raise_for_status()
    assert client.post(url, headers=HEADERS, json=payload).json() == copy
    client.delete(f"{BASE}/documents/{copy['id']}", headers=HEADERS).raise_for_status()
    assert client.post(url, headers=HEADERS, json=payload).status_code == 409


def test_package_freezes_actual_bytes_and_snapshot_survives_source_edit_delete_and_restart(web):
    client, *_ = web
    source, file = create(client), upload(client, '合成原件'.encode(), '../original.txt')
    payload = package_payload(source, file)
    response = client.post(BASE + '/packages', headers=HEADERS, json=payload)
    assert response.status_code == 201, response.text
    record = response.json()
    url = f"{BASE}/packages/{record['id']}"
    result = client.get(url + '/download', headers=HEADERS)
    assert result.status_code == 200 and result.headers['cache-control'] == 'no-store'
    assert hashlib.sha256(result.content).hexdigest() == record['sha256']
    with ZipFile(BytesIO(result.content)) as archive:
        manifest = json.loads(archive.read('manifest.json'))
        assert manifest['target'] == '合成大学' and manifest['user_confirmed_selection']
        assert len(manifest['entries']) == 2
        for entry in manifest['entries']:
            body = archive.read(entry['path'])
            assert hashlib.sha256(body).hexdigest() == entry['sha256']
            assert len(body) == entry['bytes'] and not entry['path'].startswith('/') and '..' not in entry['path'].split('/')
            if entry['source'] == 'document':
                snapshot = archive.read(entry['snapshot_path'])
                assert hashlib.sha256(snapshot).hexdigest() == entry['snapshot_sha256']
                assert json.loads(snapshot)['body'] == source['body']
                assert '本人完成基线实验' in body.decode()
            else:
                assert body == '合成原件'.encode()
        assert record['warnings']
    client.patch(f"{BASE}/documents/{source['id']}", headers=HEADERS,
        json={'expected_revision': 1, 'title': '变更', 'body': '变更正文', 'reviewed': True}).raise_for_status()
    client.delete(f"{BASE}/files/{file['id']}", headers=HEADERS).raise_for_status()
    client.delete(f"{BASE}/documents/{source['id']}", headers=HEADERS).raise_for_status()
    assert client.post(BASE + '/packages', headers=HEADERS, json=payload).json() == record
    assert client.get(url + '/download', headers=HEADERS).content == result.content
    reopened = MaterialStore(client.app.state.materials.root); reopened.init()
    owner = client.get('/web-api/auth/me', headers=HEADERS).json()['id']
    assert packages.get_package(reopened, owner, record['id'], archive=True)[1] == result.content
    assert client.post(BASE + '/packages', headers=HEADERS, json={**payload, 'title': 'different'}).status_code == 409
    assert client.delete(url, headers=HEADERS).status_code == 204
    assert client.get(url, headers=HEADERS).status_code == 404
    assert client.get(url + '/download', headers=HEADERS).status_code == 404
    assert client.post(BASE + '/packages', headers=HEADERS, json=payload).status_code == 409
    assert client.get(BASE + '/packages', headers=HEADERS).json() == []


def test_package_validation_failure_has_no_partial_result_and_size_limit(web, monkeypatch):
    client, *_ = web
    source, file = create(client), upload(client)
    valid = package_payload(source, file)
    invalids = [{**valid, 'confirmed': False}, {**valid, 'items': []}, {**valid, 'items': [valid['items'][0]] * 2},
                {**valid, 'items': [{'source': 'document', 'id': source['id']}]},
                {**valid, 'items': [{'source': 'file', 'id': file['id']}]}, {**valid, 'owner': 'other'}]
    for payload in invalids:
        assert client.post(BASE + '/packages', headers=HEADERS, json=payload).status_code == 422
    changed = package_payload(source, file); changed['items'][1]['sha256'] = '0' * 64
    assert client.post(BASE + '/packages', headers=HEADERS, json=changed).status_code == 409
    missing = package_payload(source); missing['items'][0]['revision'] = 999
    assert client.post(BASE + '/packages', headers=HEADERS, json=missing).status_code == 404
    monkeypatch.setattr(packages, 'MAX_PACKAGE_BYTES', 5)
    assert client.post(BASE + '/packages', headers=HEADERS, json=valid).status_code == 413
    assert client.get(BASE + '/packages', headers=HEADERS).json() == []
    assert client.get(f"{BASE}/files/{file['id']}/download", headers=HEADERS).content == b'synthetic original'


def test_package_limits_and_broken_backing_files_do_not_publish(web, monkeypatch):
    client, *_ = web
    source, file = create(client), upload(client)
    monkeypatch.setattr(packages, 'MAX_PACKAGES', 0)
    assert client.post(BASE + '/packages', headers=HEADERS, json=package_payload(source)).status_code == 429
    monkeypatch.setattr(packages, 'MAX_PACKAGES', 20)
    backing = client.app.state.materials.root / 'files' / file['id']
    backing.write_bytes(b'corrupt')
    assert client.post(BASE + '/packages', headers=HEADERS, json=package_payload(source, file)).status_code == 409
    assert client.get(BASE + '/packages', headers=HEADERS).json() == []


def test_copies_packages_and_downloads_cannot_cross_accounts(web):
    client, _, _, _, account_dir, first_user = web
    source, file = create(client), upload(client)
    payload = package_payload(source, file)
    record = client.post(BASE + '/packages', headers=HEADERS, json=payload).json()
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'package-second@example.com')
    spoof = {**HEADERS, 'X-User-Id': first_user['id']}
    for path in [f"packages/{record['id']}", f"packages/{record['id']}/download", f"documents/{source['id']}/preview?revision=1"]:
        assert client.get(BASE + '/' + path, headers=spoof).status_code == 404
    assert client.delete(f"{BASE}/packages/{record['id']}", headers=spoof).status_code == 404
    assert client.get(BASE + '/packages', headers=spoof).json() == []
    assert client.post(BASE + '/packages', headers=spoof, json=payload).status_code == 404
    assert client.post(f"{BASE}/documents/{source['id']}/copies", headers=spoof,
        json={'request_id': str(uuid4()), 'source_revision': 1, 'title': 'stolen'}).status_code == 404
    client.cookies.clear()
    assert client.get(BASE + '/packages', headers=HEADERS).status_code == 401


def test_legacy_material_rows_survive_additive_package_table_and_copy_metadata_default(web):
    client, *_, user = web
    source = create(client)
    store = client.app.state.materials
    with store.connection() as db:
        old = dict(source); old.pop('copy_context', None)
        old_body = json.dumps(old, ensure_ascii=False)
        db.execute('UPDATE documents SET body=? WHERE id=?', (old_body, source['id']))
        db.execute('UPDATE versions SET body=? WHERE id=?', (old_body, source['id']))
        db.execute('DROP TABLE material_packages')
    reopened = MaterialStore(store.root); reopened.init()
    assert reopened.read(user['id'], source['id'], 1).body == source['body']
    assert reopened.read(user['id'], source['id']).copy_context is None
    with reopened.connection() as db:
        assert db.execute('SELECT body FROM versions WHERE id=?', (source['id'],)).fetchone()[0] == old_body
    assert packages.list_packages(reopened, user['id']) == []


def test_concurrent_package_retries_publish_one_archive(web):
    from concurrent.futures import ThreadPoolExecutor
    from baoyan.modules.materials.schemas import PackageWrite
    client, *_, user = web
    source = create(client)
    payload = PackageWrite.model_validate(package_payload(source))
    store = client.app.state.materials
    with ThreadPoolExecutor(max_workers=2) as executor:
        results = list(executor.map(lambda _: packages.build_package(store, user['id'], payload), range(2)))
    assert results[0] == results[1]
    assert len(packages.list_packages(store, user['id'])) == 1


def test_package_cannot_follow_symlink_or_lose_long_file_extension(web):
    client, *_ = web
    source, file = create(client), upload(client, name='合成' * 70 + '.txt')
    payload = package_payload(source, file)
    result = client.post(BASE + '/packages', headers=HEADERS, json=payload)
    assert result.status_code == 201
    assert result.json()['entries'][1]['path'].endswith('.txt')
    backing = client.app.state.materials.root / 'files' / file['id']
    target = backing.with_name('unregistered-test-source')
    backing.rename(target); backing.symlink_to(target)
    response = client.post(BASE + '/packages', headers=HEADERS, json={**payload, 'request_id': str(uuid4())})
    assert response.status_code == 404


def test_pdf_preview_renders_pinned_saved_pages_and_does_not_change_material(web):
    import base64
    from PIL import Image
    client, *_ = web
    source = create(client, body='\n'.join(f'合成项目第{i}行：本人参与数据整理。' for i in range(180)))
    client.patch(f"{BASE}/documents/{source['id']}", headers=HEADERS,
        json={'expected_revision': 1, 'title': source['title'], 'body': '新版本只有一行。', 'reviewed': False}).raise_for_status()
    url = f"{BASE}/documents/{source['id']}/preview"
    response = client.get(url + '?revision=1', headers=HEADERS)
    assert response.status_code == 200, response.text
    first = response.json()
    assert first['revision'] == 1 and first['page'] == 1 and first['page_count'] > 1
    assert response.headers['cache-control'] == 'no-store'
    image_bytes = base64.b64decode(first['image'].split(',', 1)[1])
    with Image.open(BytesIO(image_bytes)) as image:
        assert image.format == 'JPEG' and image.width > 500 and image.height > image.width
    second = client.get(url + '?revision=1&page=2', headers=HEADERS).json()
    assert second['image'] != first['image'] and second['page'] == 2
    latest = client.get(url + '?revision=2', headers=HEADERS).json()
    assert latest['page_count'] == 1
    assert client.get(url + '?revision=2&page=2', headers=HEADERS).status_code == 422
    assert client.get(url + '?revision=999', headers=HEADERS).status_code == 404
    assert client.get(url, headers=HEADERS).status_code == 422
    assert client.get(f"{BASE}/documents/{source['id']}/versions/1", headers=HEADERS).json()['body'] == source['body']
    client.cookies.clear()
    assert client.get(url + '?revision=1', headers=HEADERS).status_code == 401
