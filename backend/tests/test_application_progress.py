"""Additive extension compatibility, real authenticated HTTP and immutable receipts."""
from uuid import uuid4
from test_web import HEADERS, signup, web
from test_applications import BASE, create, edit
from baoyan.modules.applications.store import ApplicationStore


def post(client, path, data):
    payload = {'request_id': str(uuid4()), 'data': data}
    result = client.post(BASE + path, json=payload, headers=HEADERS)
    assert result.status_code == 201, result.text
    return result.json(), payload


def patch(client, path, row, **changes):
    payload = {'request_id': str(uuid4()), 'expected_revision': row['revision'], 'data': {**row['data'], **changes}}
    result = client.patch(BASE + path, json=payload, headers=HEADERS)
    assert result.status_code == 200, result.text
    return result.json(), payload


def test_preferences_sort_filter_and_old_project_writes_are_independent(web):
    client, *_ = web
    first, _ = create(client, school='第一所')
    second, _ = create(client, school='第二所')
    url = BASE + '/projects/' + first['id'] + '/preferences'
    assert client.get(url, headers=HEADERS).json()['revision'] == 0
    payload = {'request_id': str(uuid4()), 'expected_revision': 0, 'data': {'priority': 'high', 'position': 1, 'reason': '匹配研究方向'}}
    pref = client.put(url, json=payload, headers=HEADERS).json()
    assert pref['revision'] == 1
    assert client.put(url, json=payload, headers=HEADERS).json() == pref
    stale = {**payload, 'request_id': str(uuid4())}
    assert client.put(url, json=stale, headers=HEADERS).status_code == 409
    assert client.get(BASE + '/projects', headers=HEADERS).json()['items'][0]['id'] == second['id']
    assert client.get(BASE + '/projects?order=priority&limit=1', headers=HEADERS).json()['items'][0]['id'] == first['id']
    assert client.get(BASE + '/projects?order=manual&limit=1&offset=1', headers=HEADERS).json()['items'][0]['id'] == second['id']
    assert client.get(BASE + '/projects?order=priority&query=第二所', headers=HEADERS).json()['total'] == 1
    updated, _ = edit(client, first, notes='来自旧客户端的整份保存', archived=True)
    assert client.get(url, headers=HEADERS).json() == pref
    assert client.get(BASE + '/projects?order=priority', headers=HEADERS).json()['total'] == 1
    assert client.get(BASE + '/projects?order=priority&scope=archived', headers=HEADERS).json()['items'][0] == updated
    assert client.get(BASE + '/projects/' + first['id'] + '/versions/1', headers=HEADERS).json() == first


def test_tasks_postpone_complete_history_calendar_and_marks_remain_independent(web):
    client, *_ = web
    project, _ = create(client)
    mark_payload = {'request_id': str(uuid4()), 'day': '2027-06-01', 'title': '原私人标记'}
    mark = client.post(BASE + '/calendar/marks', json=mark_payload, headers=HEADERS).json()
    task, create_body = post(client, '/tasks', {'title': '核对成绩单', 'project_id': project['id'], 'due_day': '2027-06-01', 'priority': 'high'})
    assert client.post(BASE + '/tasks', json=create_body, headers=HEADERS).json() == task
    moved, moved_body = patch(client, '/tasks/' + task['id'], task, due_day='2027-07-02', note='延期等待盖章')
    assert client.patch(BASE + '/tasks/' + task['id'], json=moved_body, headers=HEADERS).json() == moved
    assert client.patch(BASE + '/tasks/' + task['id'], json={**moved_body, 'request_id': str(uuid4())}, headers=HEADERS).status_code == 409
    done, _ = patch(client, '/tasks/' + task['id'], moved, state='done')
    assert client.post(BASE + '/tasks', json=create_body, headers=HEADERS).json() == task
    versions = client.get(BASE + '/tasks/' + task['id'] + '/versions', headers=HEADERS).json()
    assert versions == [done, moved, task]
    assert client.get(BASE + '/tasks/' + task['id'] + '/versions?before=3', headers=HEADERS).json() == [moved, task]
    june = client.get(BASE + '/calendar?year=2027&month=6', headers=HEADERS).json()
    assert june['marks'] == [mark] and june['tasks'] == []
    july = client.get(BASE + '/calendar?year=2027&month=7', headers=HEADERS).json()
    assert july['tasks'] == [done]
    assert client.get(BASE + '/tasks?state=open', headers=HEADERS).json()['total'] == 0
    cancelled, _ = patch(client, '/tasks/' + task['id'], done, state='cancelled')
    assert client.get(BASE + '/calendar?year=2027&month=7', headers=HEADERS).json()['tasks'] == []
    done = cancelled
    archived, _ = patch(client, '/tasks/' + task['id'], done, archived=True)
    assert client.get(BASE + '/calendar?year=2027&month=7', headers=HEADERS).json()['tasks'] == []
    assert client.get(BASE + '/tasks?include_archived=true', headers=HEADERS).json()['items'] == [archived]
    assert client.get(BASE + '/projects/' + project['id'], headers=HEADERS).json() == project
    no_date, _ = post(client, '/tasks', {'title': '无日期的独立任务'})
    assert no_date['data']['due_day'] is None
    assert client.get(BASE + '/tasks/' + no_date['id'], headers=HEADERS).json() == no_date


def test_evidence_correction_withdrawal_replay_and_legacy_contact_removal(web):
    client, *_ = web
    contact = {'id': str(uuid4()), 'kind': 'draft', 'person': '合成导师', 'note': '草稿，尚未发送'}
    project, _ = create(client, contacts=[contact])
    event, payload = post(client, '/projects/' + project['id'] + '/events', {
        'kind': 'contact', 'category': 'sent', 'contact_id': contact['id'], 'person': '合成导师',
        'basis': 'user_confirmation', 'evidence': '本人确认邮箱发送记录', 'confirmed': True})
    assert event['data']['happened_at'] is None  # Recording time never invents send time.
    old_update, _ = edit(client, project, contacts=[])
    assert client.post(BASE + '/projects/' + project['id'] + '/events', json=payload, headers=HEADERS).json() == event
    corrected, _ = patch(client, '/events/' + event['id'], event, note='补充核对：地址有误', voided=True)
    versions = client.get(BASE + '/events/' + event['id'] + '/versions', headers=HEADERS).json()
    assert versions == [corrected, event]
    outcome, _ = post(client, '/projects/' + project['id'] + '/events', {
        'kind': 'result', 'category': 'camp_excellent', 'basis': 'external_record',
        'evidence': '本人指定的优营通知', 'source_url': 'https://school.edu.cn/notice', 'confirmed': True})
    current = client.get(BASE + '/projects/' + project['id'], headers=HEADERS).json()
    assert current == old_update and current['data']['stage'] == 'planning' and current['data']['offer'] is None
    assert client.get(BASE + '/projects/' + project['id'] + '/events?limit=1', headers=HEADERS).json()['items'] == [outcome]
    invalid = {**payload, 'request_id': str(uuid4()), 'data': {**payload['data'], 'contact_id': str(uuid4())}}
    assert client.post(BASE + '/projects/' + project['id'] + '/events', json=invalid, headers=HEADERS).status_code == 422


def test_cross_account_references_receipts_history_export_and_auth(web):
    client, _, _, _, accounts, _ = web
    project, _ = create(client, notes='第一账号私有项目')
    task, body = post(client, '/tasks', {'title': '第一账号私有任务', 'project_id': project['id']})
    event, event_body = post(client, '/projects/' + project['id'] + '/events', {'kind': 'result', 'category': 'offer', 'basis': 'user_confirmation', 'evidence': '本人确认', 'confirmed': True})
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'progress-other@example.com')
    assert client.get(BASE + '/tasks', headers=HEADERS).json()['items'] == []
    for path in ['/tasks/' + task['id'], '/tasks/' + task['id'] + '/versions', '/events/' + event['id'] + '/versions', '/projects/' + project['id'] + '/preferences', '/projects/' + project['id'] + '/events']:
        assert client.get(BASE + path, headers=HEADERS).status_code == 404
    assert client.post(BASE + '/tasks', json=body, headers=HEADERS).status_code == 404
    assert client.post(BASE + '/projects/' + project['id'] + '/events', json=event_body, headers=HEADERS).status_code == 404
    assert client.patch(BASE + '/tasks/' + task['id'], headers=HEADERS, json={**body, 'expected_revision': 1}).status_code == 404
    assert client.patch(BASE + '/events/' + event['id'], headers=HEADERS, json={**event_body, 'expected_revision': 1}).status_code == 404
    own, _ = post(client, '/tasks', {'title': '第二账号任务'})
    result = client.get(BASE + '/export', headers=HEADERS)
    assert result.status_code == 200 and result.json()['format_version'] == 1
    assert result.json()['progress'][0]['record'] == own
    assert '第一账号' not in result.text and project['id'] not in result.text
    assert 'request_id' not in result.text and 'fingerprint' not in result.text
    assert result.json()['projects'] == [] and result.json()['calendar_marks'] == []
    client.cookies.clear()
    assert client.get(BASE + '/export', headers=HEADERS).status_code == 401
    assert client.get(BASE + '/tasks', headers=HEADERS).status_code == 401


def test_progress_payload_validation_and_request_reuse(web):
    client, *_ = web
    project, _ = create(client)
    task, payload = post(client, '/tasks', {'title': '原请求'})
    changed = {**payload, 'data': {'title': '不同内容'}}
    assert client.post(BASE + '/tasks', json=changed, headers=HEADERS).status_code == 409
    for data in [{'title': ''}, {'title': '任务', 'due_day': '2027-02-30'}, {'title': '任务', 'due_day': '1900-01-01'}, {'title': '任务', 'owner': 'forged'}, {'title': '任务', 'priority': 'invalid'}]:
        assert client.post(BASE + '/tasks', headers=HEADERS, json={'request_id': str(uuid4()), 'data': data}).status_code == 422
    base = {'kind': 'result', 'category': 'camp_admitted', 'basis': 'user_confirmation', 'evidence': '本人确认', 'confirmed': True}
    for patch_data in [{'confirmed': False}, {'source_url': 'https://user:secret@school.edu.cn/'}, {'category': 'sent'}, {'happened_at': '2027-07-01T00:00:00'}, {'source_url': 'javascript:alert(1)'}, {'evidence': ''}]:
        assert client.post(BASE + '/projects/' + project['id'] + '/events', headers=HEADERS, json={'request_id': str(uuid4()), 'data': {**base, **patch_data}}).status_code == 422
    assert client.post(BASE + '/tasks', json=payload, headers={'Origin': HEADERS['Origin']}).status_code == 403


def test_incremental_init_preserves_legacy_project_versions_and_defaults(web):
    client, *_ = web
    project, _ = create(client, notes='迁移前旧记录')
    store = client.app.state.applications
    with store.db() as db:
        for table in ['application_progress', 'application_progress_versions', 'application_progress_requests']:
            db.execute('DROP TABLE ' + table)
        raw = db.execute('SELECT body FROM application_versions WHERE id=?', (project['id'],)).fetchone()[0]
    reopened = ApplicationStore(store.path)
    reopened.init()
    with reopened.db() as db:
        assert db.execute('SELECT body FROM application_versions WHERE id=?', (project['id'],)).fetchone()[0] == raw
    assert client.get(BASE + '/projects/' + project['id'], headers=HEADERS).json() == project
    assert client.get(BASE + '/projects/' + project['id'] + '/preferences', headers=HEADERS).json()['revision'] == 0
    assert client.get(BASE + '/tasks', headers=HEADERS).json()['items'] == []
