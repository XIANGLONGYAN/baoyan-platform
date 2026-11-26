from uuid import uuid4

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from baoyan.modules.mentor_matching.intents.api import create_router
from baoyan.modules.mentor_matching.intents.store import IntentStore
from baoyan.modules.mentor_matching.intents.schemas import Create


def test_library_favorite_identity_restore_and_owner_isolation(tmp_path):
    store = IntentStore(tmp_path / 'intents.sqlite3')
    store.init()
    class Library:
        def detail(self, identifier, version):
            assert identifier == 'stable-id' and version == 'v1'
            return dict(id=identifier, name='同名导师', institution='甲大学', department='化学系',
                        directions='吸附', dataset_version=version, warnings=['招生未核验'])
    owner = ['alice']
    app = FastAPI()
    app.include_router(create_router(store, None, None, None, None, lambda: owner[0], None, library=Library()))
    with TestClient(app) as client:
        def save():
            response = client.post('/web-api/mentor-intents', json=dict(request_id=str(uuid4()), library_id='stable-id', dataset_version='v1'))
            assert response.status_code == 201, response.text
            return response.json()
        first = save()
        assert save()['id'] == first['id']
        def archive(row, value):
            response = client.patch('/web-api/mentor-intents/' + row['id'], json=dict(request_id=str(uuid4()), expected_revision=row['revision'], preferences={**row['preferences'], 'archived': value}))
            assert response.status_code == 200, response.text
            return response.json()
        archived = archive(first, True)
        assert client.get('/web-api/mentor-intents').json()['total'] == 0
        restored = archive(archived, False)
        assert restored['id'] == first['id']
        assert client.get('/web-api/mentor-intents').json()['total'] == 1
        owner[0] = 'bob'
        assert client.get('/web-api/mentor-intents').json()['total'] == 0
        assert client.get('/web-api/mentor-intents/' + first['id']).status_code == 404
        assert save()['id'] != first['id']
    assert IntentStore(store.path).get('alice', first['id'])['library_id'] == 'stable-id'


def test_library_target_requires_version_and_single_origin():
    with pytest.raises(ValueError):
        Create(request_id=uuid4(), library_id='stable-id')
    with pytest.raises(ValueError):
        Create(request_id=uuid4(), library_id='stable-id', dataset_version='v1', discovery_id=uuid4(), candidate_index=0)
