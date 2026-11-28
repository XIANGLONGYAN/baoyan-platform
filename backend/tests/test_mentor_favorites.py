from uuid import uuid4
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_mentor_library import installed, delivery
from baoyan.modules.mentor_matching.intents.api import create_router
from baoyan.modules.mentor_matching.intents.store import IntentStore


def test_library_favorites_private_edit_restore_and_version(tmp_path, installed):
    store = IntentStore(tmp_path / 'intents.sqlite3')
    store.init()
    owner = ['A']
    app = FastAPI()
    app.include_router(create_router(store, None, None, None, None, lambda: owner[0], None, library=installed))
    with TestClient(app) as c:
        base = '/web-api/mentor-intents'
        def star(version='v1'):
            return c.post(base, json={'request_id': str(uuid4()), 'library_id': 'M1', 'dataset_version': version})
        row = star().json()
        assert row['origin'] == 'library' and row['dataset_version'] == 'v1'
        assert row['target']['name'] == installed.detail('M1')['name']
        assert star().json()['id'] == row['id']
        prefs = row['preferences'] | {'note': 'private note', 'priority': 5, 'position': 3,
            'personal_info': {'name': 'My name', 'school': 'Private university', 'department': 'Private department', 'email': 'test@example.com', 'custom_fields': {'meeting': 'Friday'}}}
        def edit(previous, preferences):
            return c.patch(base + '/' + row['id'], json={'request_id': str(uuid4()), 'expected_revision': previous['revision'], 'preferences': preferences})
        changed = edit(row, prefs).json()
        for query in ('My name', 'Private university', 'Private department'):
            found = c.get(base, params={'query': query}).json()
            assert [item['id'] for item in found['items']] == [row['id']]
        assert c.get(base, params={'school': 'Private university'}).json()['total'] == 1
        assert c.get(base, params={'school': row['target']['school']}).json()['total'] == 0
        fallback = edit(changed, prefs | {'personal_info': {'name': 'My name'}}).json()
        assert c.get(base, params={'school': row['target']['school'], 'query': row['target']['department']}).json()['total'] == 1
        changed = edit(fallback, prefs).json()
        assert edit(row, prefs).status_code == 409
        assert installed.detail('M1')['name'] == row['target']['name']
        owner[0] = 'B'
        assert c.get(base).json()['total'] == 0
        assert c.get(base + '/' + row['id']).status_code == 404
        assert edit(changed, prefs).status_code == 404
        owner[0] = 'A'
        archived = edit(changed, prefs | {'archived': True}).json()
        assert c.get(base).json()['total'] == 0
        restored = star().json()
        assert restored['id'] == row['id'] and restored['revision'] == archived['revision'] + 1
        assert not restored['preferences']['archived']
        assert restored['preferences']['personal_info']['custom_fields']['meeting'] == 'Friday'
        assert restored['preferences']['note'] == 'private note'
        assert star('missing-version').status_code == 409
        exported = c.post(base + '/export', json={'ids': [row['id']], 'format': 'json'}).json()
        assert exported['items'][0]['preferences']['personal_info']['email'] == 'test@example.com'
        bad = prefs | {'personal_info': {'custom_fields': {'a': 'x' * 4001}}}
        assert edit(restored, bad).status_code == 422


def test_atomic_reorder_and_mentor_relationships(tmp_path, installed):
    store = IntentStore(tmp_path / 'order.sqlite3')
    store.init()
    owner = ['A']
    app = FastAPI()
    app.include_router(create_router(store, None, None, None, None, lambda: owner[0], None, library=installed))
    with TestClient(app) as c:
        base = '/web-api/mentor-intents'
        rows = [c.post(base, json={'request_id': str(uuid4()), 'library_id': m, 'dataset_version': 'v1'}).json() for m in ['M1', 'M2', 'M3']]
        old = {'request_id': str(uuid4()), 'ids': [r['id'] for r in rows[::-1]], 'revisions': {r['id']: r['revision'] for r in rows}}
        result = c.post(base+'/reorder', json=old)
        assert result.status_code == 200, result.text
        ordered = result.json()
        assert [r['preferences']['position'] for r in ordered] == [0, 1, 2]
        assert [r['id'] for r in c.get(base+'?sort=position').json()['items']] == old['ids']
        assert c.post(base+'/reorder', json=old).json() == ordered
        assert c.post(base+'/reorder', json=old | {'ids': old['ids'][::-1]}).status_code == 409
        owner[0] = 'B'
        assert c.post(base+'/reorder', json=old).status_code == 409
        assert c.post(base+'/reorder', json=old | {'ids': old['ids'][::-1]}).status_code == 409
        owner[0] = 'A'
        r = ordered[0]
        preferences = r['preferences'] | {'personal_info': {'mentor_role': '小导', 'related_senior_names': ['张老师'], 'related_junior_names': ['李老师', '王老师']}}
        edited = c.patch(base+'/'+r['id'], json={'request_id': str(uuid4()), 'expected_revision': r['revision'], 'preferences': preferences})
        assert edited.status_code == 200, edited.text
        assert c.get(base+'/'+r['id']).json()['preferences']['personal_info']['related_junior_names'] == ['李老师', '王老师']
        assert c.post(base+'/reorder', json=old).json() == ordered
        request = {'request_id': str(uuid4()), 'ids': old['ids'], 'revisions': {r['id']: r['revision'] for r in ordered}}
        assert c.post(base+'/reorder', json=request).status_code == 409
        assert [r['preferences']['position'] for r in c.get(base+'?sort=position').json()['items']] == [0, 1, 2]
        request['ids'] = request['ids'][:-1]
        assert c.post(base+'/reorder', json=request).status_code == 409
