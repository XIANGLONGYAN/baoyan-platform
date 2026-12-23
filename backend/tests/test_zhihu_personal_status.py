from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from baoyan.modules.information_search import api

PATH = '/web-api/information-search/zhihu-personal-status'


def client_for(path, owner='account'):
    app = FastAPI()

    def current_owner():
        if not owner:
            raise HTTPException(401)
        return owner

    app.include_router(api.create_router(path, None, current_owner,
                                         xhs_search=None, collection_enabled=False))
    return TestClient(app)


def test_zhihu_personal_status_is_confirmed_and_persisted(tmp_path):
    path = str(tmp_path / 'private.sqlite3')
    with client_for(path) as client:
        assert client.get(PATH).json() == {'status': 'unknown', 'confirmed': False, 'updated_at': None}
        saved = client.put(PATH, json={'status': 'logged_in'})
        assert saved.status_code == 200
        assert saved.json()['status'] == 'logged_in'
        assert saved.json()['confirmed'] is True
        assert saved.json()['updated_at']
        assert client.get(PATH).json()['status'] == 'logged_in'

        changed = client.put(PATH, json={'status': 'not_logged_in'})
        assert changed.status_code == 200
        assert changed.json()['status'] == 'not_logged_in'
        assert client.get(PATH).json()['status'] == 'not_logged_in'

    with client_for(path) as client:
        assert client.get(PATH).json()['status'] == 'not_logged_in'


def test_zhihu_personal_status_is_private_to_owner(tmp_path):
    path = str(tmp_path / 'private.sqlite3')
    with client_for(path, owner='alice') as client:
        client.put(PATH, json={'status': 'logged_in'})
    with client_for(path, owner='bob') as client:
        assert client.get(PATH).json()['status'] == 'unknown'
        client.put(PATH, json={'status': 'not_logged_in'})
        assert client.get(PATH).json()['status'] == 'not_logged_in'
    with client_for(path, owner='alice') as client:
        assert client.get(PATH).json()['status'] == 'logged_in'
    with client_for(path, owner=None) as client:
        assert client.get(PATH).status_code == 401
        assert client.put(PATH, json={'status': 'logged_in'}).status_code == 401


def test_zhihu_personal_status_rejects_invalid_values(tmp_path):
    with client_for(str(tmp_path / 'private.sqlite3')) as client:
        assert client.put(PATH, json={'status': 'unknown'}).status_code == 422
        assert client.put(PATH, json={'status': 'maybe'}).status_code == 422
        assert client.put(PATH, json={}).status_code == 422
