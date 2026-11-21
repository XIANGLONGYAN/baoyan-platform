"""Real sessions, versioned private state and timezone/reminder boundaries."""
from datetime import datetime, timezone, timedelta
from uuid import uuid4
import pytest
from test_web import HEADERS, signup, web
from test_profile_intake import submission
from baoyan.modules.applications.schemas import Create, Edit, ProjectData
from baoyan.modules.applications.store import ApplicationStore

BASE = '/web-api/applications'


def create(client, **data):
    payload = {'request_id': str(uuid4()), 'data': {'school': '合成大学', 'program': '合成夏令营', **data}}
    response = client.post(BASE + '/projects', json=payload, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json(), payload


def edit(client, row, **changes):
    payload = {'request_id': str(uuid4()), 'expected_revision': row['revision'], 'data': {**row['data'], **changes}}
    response = client.patch(f"{BASE}/projects/{row['id']}", json=payload, headers=HEADERS)
    assert response.status_code == 200, response.text
    return response.json(), payload


def test_writes_replay_exact_versions_reject_stale_edits_and_reopen_archives(web):
    client, *_ = web
    row, body = create(client)
    identifier = row['id']
    assert client.post(BASE + '/projects', json=body, headers=HEADERS).json() == row
    assert client.post(BASE + '/projects', json={**body, 'data': {'school': '其他条件'}}, headers=HEADERS).status_code == 409
    updated, mutation = edit(client, row, stage='submitted', notes='合成已提交记录')
    assert updated['revision'] == 2
    assert client.patch(f'{BASE}/projects/{identifier}', json=mutation, headers=HEADERS).json() == updated
    stale = {**mutation, 'request_id': str(uuid4())}
    assert client.patch(f'{BASE}/projects/{identifier}', json=stale, headers=HEADERS).status_code == 409
    assert client.get(f'{BASE}/projects/{identifier}/versions/1', headers=HEADERS).json() == row
    archived, _ = edit(client, updated, archived=True)
    assert archived['change'] == 'archived' and client.get(BASE + '/projects', headers=HEADERS).json()['items'] == []
    assert client.get(BASE + '/projects?scope=archived', headers=HEADERS).json()['total'] == 1
    reopened, _ = edit(client, archived, archived=False)
    assert reopened['change'] == 'reopened'
    versions = client.get(f'{BASE}/projects/{identifier}/versions?before=4', headers=HEADERS).json()
    assert [r['revision'] for r in versions] == [3, 2, 1]
    restored, _ = edit(client, reopened, **row['data'])
    assert restored['revision'] == 5 and restored['data']['stage'] == 'planning'
    assert client.get(f'{BASE}/projects/{identifier}/versions/2', headers=HEADERS).json()['data']['notes'] == '合成已提交记录'


def test_material_and_profile_references_pin_owned_versions_and_replay_after_material_delete(web):
    client, *_ = web
    profile = client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS).json()
    doc = client.post('/web-api/materials/documents', json={'kind': 'resume', 'title': '合成申请简历', 'body': '本人负责基线实验。'}, headers=HEADERS).json()
    item = {'id': str(uuid4()), 'title': '个人简历', 'material_id': doc['id']}
    row, body = create(client, profile_revision=1, checklist=[item])
    assert row['profile_hash'] == profile['profile_hash'] and row['data']['checklist'][0]['material_revision'] == 1
    assert row['material_refs'][0]['title'] == doc['title']
    client.patch('/web-api/materials/documents/' + doc['id'], json={'expected_revision': 1, 'title': doc['title'], 'body': '合成修改后的材料'}, headers=HEADERS)
    assert client.get(BASE + '/projects/' + row['id'], headers=HEADERS).json()['material_refs'][0]['revision'] == 1
    refreshed, _ = edit(client, row, checklist=[{**row['data']['checklist'][0], 'material_revision': None}])
    assert refreshed['material_refs'][0]['revision'] == 2
    client.delete('/web-api/materials/documents/' + doc['id'], headers=HEADERS)
    assert client.post(BASE + '/projects', json=body, headers=HEADERS).json() == row
    assert client.post(BASE + '/projects', json={**body, 'request_id': str(uuid4())}, headers=HEADERS).status_code == 404


def test_timezone_required_duplicate_item_ids_and_credentials_in_links_rejected(web):
    client, *_ = web
    for fields in [{'deadline': '2027-07-01T23:59:00'}, {'source_url': 'javascript:alert(1)'}, {'source_url': 'https://user:password@example.com/'}]:
        response = client.post(BASE + '/projects', json={'request_id': str(uuid4()), 'data': {'school': '合成大学', **fields}}, headers=HEADERS)
        assert response.status_code == 422
    item = {'id': str(uuid4()), 'title': '简历'}
    assert client.post(BASE + '/projects', json={'request_id': str(uuid4()), 'data': {'school': '合成大学', 'checklist': [item, item]}}, headers=HEADERS).status_code == 422
    row, _ = create(client, deadline='2027-07-01T23:59:00+08:00')
    assert datetime.fromisoformat(row['data']['deadline']).astimezone(timezone.utc).hour == 15


def test_reminders_follow_beijing_day_and_dismissal_does_not_hide_changed_deadlines(tmp_path):
    store = ApplicationStore(tmp_path / 'applications.sqlite3'); store.init()
    instant = datetime(2027, 6, 30, 16, 5, tzinfo=timezone.utc)  # Beijing July 1, 00:05.
    payload = Create(request_id=uuid4(), data=ProjectData(school='合成学校', deadline='2027-07-01T00:30:00+08:00'))
    row = store.write('owner', payload, payload.data, [], None)
    alert = store.reminders('owner', instant=instant).items[0]
    assert alert.level == 'today'
    # Dismiss uses the actual clock; the event remains eligible within the dismissal lookup horizon.
    assert store.dismiss('owner', alert.id)
    assert not store.reminders('owner', instant=instant).items
    changed = payload.data.model_copy(update={'deadline': instant + timedelta(days=1)})
    mutation = Edit(request_id=uuid4(), expected_revision=1, data=changed)
    store.write('owner', mutation, changed, [], None, row.id)
    new = store.reminders('owner', instant=instant).items[0]
    assert new.id != alert.id and new.level == 'upcoming'
    assert not store.dismiss('another', new.id)
    assert store.reminders('owner', instant=instant + timedelta(days=2)).items[0].level == 'overdue'
    import os
    if os.name == 'posix': assert store.path.stat().st_mode & 0o777 == 0o600


def test_stage_changes_suppress_completed_deadlines_and_offer_comparison_is_owned(web):
    client, *_ = web
    due = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    row, _ = create(client, deadline=due)
    assert client.get(BASE + '/reminders', headers=HEADERS).json()['items'][0]['kind'] == 'application'
    row, _ = edit(client, row, stage='submitted', interview_at=due)
    reminders = client.get(BASE + '/reminders', headers=HEADERS).json()['items']
    assert [r['kind'] for r in reminders] == ['interview']
    assert client.post(f"{BASE}/reminders/{reminders[0]['id']}/dismiss", headers=HEADERS).status_code == 204
    assert client.get(BASE + '/reminders', headers=HEADERS).json()['items'] == []
    assert client.post(f"{BASE}/reminders/{reminders[0]['id']}/restore", headers=HEADERS).status_code == 204
    row, _ = edit(client, row, stage='offer', offer={'degree': '学术硕士', 'mentor': '合成导师', 'confirm_by': due})
    other, _ = create(client, school='另一个合成学校', stage='offer', offer={'degree': '专业硕士'})
    response = client.get(f"{BASE}/compare?ids={row['id']}&ids={other['id']}", headers=HEADERS)
    assert response.status_code == 200 and len(response.json()['projects']) == 2
    assert client.get(f"{BASE}/compare?ids={row['id']}&ids={row['id']}", headers=HEADERS).status_code == 422
    row, _ = edit(client, row, offer={**row['data']['offer'], 'decision': 'accepted'})
    assert client.get(BASE + '/reminders', headers=HEADERS).json()['items'] == []


def test_all_resources_are_isolated_and_material_ids_cannot_be_borrowed(web):
    client, _, _, _, directory, owner = web
    doc = client.post('/web-api/materials/documents', json={'kind': 'resume', 'title': '私有合成材料', 'body': '本人资料'}, headers=HEADERS).json()
    due = (datetime.now(timezone.utc) + timedelta(hours=1)).isoformat()
    first, _ = create(client, deadline=due, offer={'degree': '合成硕士'})
    alert = client.get(BASE + '/reminders', headers=HEADERS).json()['items'][0]
    client.post('/web-api/auth/logout', headers=HEADERS); signup(client, directory, 'other-applications@example.com')
    assert client.get(BASE + '/projects', headers=HEADERS).json()['total'] == 0
    assert client.get(BASE + '/reminders', headers=HEADERS).json()['items'] == []
    other, _ = create(client, offer={'degree': '自有合成硕士'})
    for path in [f"/projects/{first['id']}", f"/projects/{first['id']}/versions", f"/projects/{first['id']}/versions/1", f"/compare?ids={first['id']}&ids={other['id']}"]:
        assert client.get(BASE + path, headers={**HEADERS, 'X-User-Id': owner['id']}).status_code == 404
    assert client.patch(BASE + '/projects/' + first['id'], json={'request_id': str(uuid4()), 'expected_revision': 1, 'data': first['data']}, headers=HEADERS).status_code == 404
    assert client.post(BASE + '/reminders/' + alert['id'] + '/dismiss', headers=HEADERS).status_code == 404
    response = client.post(BASE + '/projects', json={'request_id': str(uuid4()), 'data': {'school': '合成学校', 'checklist': [{'id': str(uuid4()), 'title': '不能借用', 'material_id': doc['id']}]}}, headers=HEADERS)
    assert response.status_code == 404
    client.cookies.clear(); assert client.get(BASE + '/projects', headers=HEADERS).status_code == 401


def test_search_pagination_and_private_store_survive_reopen(web):
    client, *_ = web
    create(client, school='北京合成大学'); create(client, school='上海合成大学'); create(client, school='上海合成学院')
    page = client.get(BASE + '/projects?query=上海&limit=1&offset=1', headers=HEADERS).json()
    assert page['total'] == 2 and len(page['items']) == 1 and page['items'][0]['data']['school'] == '上海合成大学'
    store = ApplicationStore(client.app.state.applications.path); store.init()
    owner = client.get('/web-api/auth/me', headers=HEADERS).json()['id']
    assert store.list(owner).total == 3
    assert client.get(BASE + '/projects?query=%25', headers=HEADERS).json()['total'] == 0
    assert client.get('/applications').status_code == 200



def test_browser_query_boundary_uses_only_declared_names_and_scalar_cardinality(web):
    client, *_ = web
    for suffix in ['?owner=another', '?limit=1&limit=2', '?scope=active&scope=all']:
        assert client.get(BASE + '/projects' + suffix, headers=HEADERS).status_code == 422
    assert client.get(BASE + '/projects?scope=all&query=合成&limit=5&offset=0', headers=HEADERS).status_code == 200
    assert client.get('/web-api/auth/me?token=unexpected', headers=HEADERS).status_code == 422
