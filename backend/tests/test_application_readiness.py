"""Version selection, deleted references and read-only readiness through real HTTP."""
from uuid import uuid4
from test_web import HEADERS, signup, web
from test_applications import BASE, create, edit


def test_selected_project_and_material_versions_survive_updates_and_deletion(web):
    client, _, _, _, accounts, user = web
    doc = client.post('/web-api/materials/documents', headers=HEADERS,
                      json={'kind': 'resume', 'title': '固定标题v1', 'body': '本人负责实验'}).json()
    row, _ = create(client, deadline='2027-07-01T23:59:00+08:00', checklist=[
        {'id': str(uuid4()), 'title': '简历', 'material_id': doc['id']},
        {'id': str(uuid4()), 'title': '纸质成绩单', 'done': True}])
    path = BASE + '/projects/' + row['id']
    client.patch('/web-api/materials/documents/' + doc['id'], headers=HEADERS,
                 json={'expected_revision': 1, 'title': '新标题v2', 'body': '新的内容'})
    latest, _ = edit(client, row, deadline='2028-08-01T18:00:00+08:00', checklist=[])
    result = client.get(path + '/readiness?revision=1', headers=HEADERS)
    assert result.status_code == 200
    report = result.json()
    assert report['project'] == row
    assert report['items'][0]['material_revision'] == 1
    assert report['items'][0]['material_title'] == '固定标题v1'
    assert report['items'][0]['availability'] == 'available'
    assert report['items'][0]['notes'] == ['本人尚未标记准备完成']
    assert report['items'][1]['availability'] == 'unlinked'
    assert report['times'][0]['at'].startswith('2027-07-01')
    assert '新标题v2' not in report['markdown'] and '固定标题v1' in report['markdown']
    assert client.get(path, headers=HEADERS).json() == latest
    client.delete('/web-api/materials/documents/' + doc['id'], headers=HEADERS)
    deleted = client.get(path + '/readiness?revision=1', headers=HEADERS).json()
    assert deleted['items'][0]['availability'] == 'unavailable'
    assert deleted['items'][0]['material_title'] == '固定标题v1'
    assert deleted['project'] == row
    assert client.get(path + '/readiness?revision=0', headers=HEADERS).status_code == 422
    assert client.get(path + '/readiness?revision=999', headers=HEADERS).status_code == 404
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'readiness-other@example.com')
    assert client.get(path + '/readiness?revision=1', headers=HEADERS).status_code == 404


def test_empty_checklist_unknown_and_elapsed_times_do_not_imply_submission(web):
    client, *_ = web
    row, _ = create(client, deadline='2020-01-01T00:00:00+08:00')
    result = client.get(BASE + '/projects/' + row['id'] + '/readiness', headers=HEADERS).json()
    assert result['project']['data']['stage'] == 'planning'
    assert result['items'] == [] and any('没有材料项' in n for n in result['notes'])
    assert result['times'][0]['state'] == 'past'
    assert result['times'][1]['state'] == 'unknown'
    assert '不证明资格' in result['markdown']
