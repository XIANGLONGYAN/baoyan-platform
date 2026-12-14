"""Questionnaire and sentence edits share the owner-bound suggestion and explicit save flows."""
from uuid import uuid4

from test_web import HEADERS, signup, web
from test_profile_intake_original import BASE, confirmation, model


def send(client, answers, **overrides):
    body = dict(request_id=str(uuid4()), consent=True, expected_revision=0,
                mode='questionnaire', student_profile=confirmation()['profile']['student_profile'],
                questions=['要补充吗？'] * len(answers), answers=answers)
    return client.post(BASE + '/review', headers=HEADERS, json={**body, **overrides})


def test_review_turns_are_read_only_and_only_checked_values_persist(web, model):
    client, *_, accounts, _ = web
    calls, results = model
    changes = [dict(field='regions', value='上海、杭州', record=0), dict(field='career', value='方向待定', record=0)]
    results['profile-review'] = dict(summary='你偏好数据分析。', question='要补充吗？', changes=changes)
    answers = ['我负责问卷清洗。', '想去上海、杭州', '']
    assert send(client, [], consent=False).status_code == 422
    assert send(client, answers + ['超出轮次']).status_code == 422
    assert calls == []
    for index in range(3):
        reply = send(client, answers[:index])
        assert reply.status_code == 200 and reply.json()['question'] and not reply.json()['changes']
    request_id = str(uuid4())
    final = send(client, answers, request_id=request_id)
    assert send(client, answers, request_id=request_id).json() == final.json()
    assert len(calls) == 4 and not final.json()['question']
    assert client.get(BASE, headers=HEADERS).json()['latest'] is None
    payload = confirmation()
    payload['review_changes'] = final.json()['changes'][:1]
    before = payload['profile']['student_profile']['career'].get('notes', '')
    confirm = lambda: client.post(BASE + '/original/confirm', json=payload, headers=HEADERS)
    saved = confirm()
    assert saved.status_code == 200, saved.text[:200]
    assert confirm().json()['profile_revision'] == 1
    profile = saved.json()['student_profile']
    assert profile['location']['preferred_regions'] == ['上海', '杭州']
    assert profile['career']['notes'] == before
    assert send(client, answers).status_code == 409
    assert len(calls) == 4
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, accounts, 'review-two@example.com')
    assert client.get(BASE, headers=HEADERS).json()['latest'] is None
    assert send(client, answers, expected_revision=1).status_code == 409


def test_review_edit_protects_ids_contact_and_other_records(web, model):
    client = web[0]
    calls, results = model
    seed = client.post(BASE + '/original/confirm', headers=HEADERS, json=confirmation()).json()
    project = next(r for r in seed['resume_records'] if r['name'] == '合成课程项目')
    results['profile-review'] = dict(summary='修正项目经历', question='', changes=[
        dict(field='experience', record=1, value='负责清洗数据并完成对照实验。')])
    args = dict(mode='edit', expected_revision=1, student_profile=None, questions=[])
    response = send(client, ['修正项目经历。邮箱 test@example.com，手机号 13800000000'], **args)
    assert response.status_code == 200, response.text[:150]
    assert all(s not in calls[-1][1] for s in ('test@example.com', '13800000000', project['id']))
    changes = response.json()['changes']
    assert changes[0]['record_id'] == project['id']
    body = dict(student_profile=seed['student_profile'], request_id=str(uuid4()), expected_revision=1,
                confirmed=True, data_processing_consent=True, allow_incomplete=True, review_changes=changes)
    bad = dict(body, review_changes=[dict(changes[0], record_id=str(uuid4()))])
    assert client.post(BASE + '/confirm', headers=HEADERS, json=bad).status_code == 422
    updated = client.post(BASE + '/confirm', headers=HEADERS, json=body)
    assert updated.status_code == 200
    records = updated.json()['resume_records']
    assert {r['id'] for r in records} == {r['id'] for r in seed['resume_records']}
    assert next(r for r in records if r['id'] == project['id'])['description'] == [changes[0]['value']]
    assert updated.json()['student_profile']['experience']['projects'][0]['contribution'] == changes[0]['value']


def test_confirm_two_new_experiences_once_and_keep_unrelated_projects(web):
    client = web[0]
    payload = confirmation()
    descriptions = ['完成校园出行问卷清洗', '独立设计第二轮访谈']
    payload['review_changes'] = [dict(field='experience', value=text) for text in descriptions]
    confirm = lambda: client.post(BASE + '/original/confirm', headers=HEADERS, json=payload)
    saved = confirm()
    assert saved.status_code == 200
    assert confirm().json() == saved.json()
    records = saved.json()['resume_records']
    assert any(r['name'] == '合成课程项目' for r in records)
    added = [r for r in records if r['name'] == '补充经历']
    assert [r['description'][0] for r in added] == descriptions
    assert len({r['id'] for r in added}) == 2
