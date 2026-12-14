"""Questionnaire and sentence edits share the owner-bound suggestion and explicit save flows."""
import json
from uuid import uuid4

from baoyan.modules.profile_intake import assist
from baoyan.modules.profile_intake.context import profile_facts
from baoyan.modules.profile_intake.schemas import ProfileRead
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
    original = confirmation()
    original['profile']['student_profile']['experience']['projects'][0]['tasks'] = ['设计问卷', '复核样本']
    seed = client.post(BASE + '/original/confirm', headers=HEADERS, json=original).json()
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
    saved = client.get(BASE, headers=HEADERS).json()['latest']
    records = saved['resume_records']
    assert {r['id'] for r in records} == {r['id'] for r in seed['resume_records']}
    changed = next(r for r in records if r['id'] == project['id'])
    assert changed['description'] == ['原始研究内容', changes[0]['value'], '设计问卷', '复核样本']
    assert changed['details'] == {**project['details'], 'contribution':changes[0]['value']}
    assert saved['student_profile']['experience']['projects'][0] == changed['details']


def test_questionnaire_review_corrects_the_selected_project_and_keeps_the_original(web, model):
    client = web[0]
    calls, results = model
    payload = confirmation()
    raw = payload['profile']['student_profile']
    raw['experience']['projects'].append(dict(name='校园出行', topic='通勤排放', tasks=['分组'], contribution='设计问卷'))
    results['profile-review'] = dict(summary='确认贡献', question='', changes=[
        dict(field='experience', record=2, value='清洗问卷')])
    response = send(client, ['第二个项目改成清洗问卷', '', ''], student_profile=raw)
    assert response.status_code == 200, response.text[:200]
    reply = response.json()
    target = reply['changes'][0]['record_id']
    assert target and target not in calls[-1][1]
    assert json.loads(calls[-1][1])['records'][1]['record'] == 2
    assert reply['record_previews'][target] == dict(name='校园出行', contribution='设计问卷')
    payload['review_changes'] = reply['changes']
    saved = client.post(BASE + '/original/confirm', headers=HEADERS, json=payload).json()
    projects = saved['student_profile']['experience']['projects']
    assert len(projects) == 2 and projects[0] == raw['experience']['projects'][0]
    assert projects[1] == {**raw['experience']['projects'][1], 'contribution':'清洗问卷'}
    assert saved['original_profile']['student_profile']['experience']['projects'][1]['contribution'] == '设计问卷'
    assert next(r for r in saved['resume_records'] if r['id'] == target)['details'] == projects[1]
    results['profile-review']['changes'][0]['record'] = 3
    invalid = send(client, ['修改', '', ''], student_profile=raw, expected_revision=1)
    assert invalid.status_code == 503 and invalid.json()['detail']['code'] == 'MODEL_INVALID_OUTPUT'


def test_review_regions_and_supplement_have_one_confirmed_meaning(web):
    client = web[0]
    original = confirmation()
    raw = original['profile']['student_profile']
    raw['location'] = dict(mode='有地区偏好或限制', preferred=['南京'], excluded=['上海','广州'],
                           excluded_regions=['上海','北京'], notes='保留备注')
    raw['supplement'] = dict(text='需要住宿', notes='住宿待确认', selected=['保留此项'])
    original['review_changes'] = [dict(field='regions',value='上海，杭州、上海'),
                                  dict(field='supplement',value='不需要住宿')]
    assert client.post(BASE + '/original/confirm', headers=HEADERS, json=original).status_code == 200
    saved = ProfileRead.model_validate(client.get(BASE, headers=HEADERS).json()['latest'])
    loc = saved.student_profile.location
    assert loc.preferred_regions == loc.preferred == ['上海','杭州']
    assert loc.excluded == ['广州'] and loc.excluded_regions == ['北京'] and loc.notes == '保留备注'
    facts = [f.text for f in profile_facts(saved) if f.field_path.startswith('student_profile.supplement.')]
    assert sorted(facts) == sorted(['不需要住宿','保留此项'])
    assert saved.original_profile['student_profile']['supplement'] == raw['supplement']


def test_review_reopened_questionnaire_uses_current_contribution_and_preserves_attachment(web, model):
    from test_profile_portfolio import image

    client = web[0]
    _, results = model
    payload = confirmation()
    original = client.post(BASE + '/original/confirm', headers=HEADERS, json=payload).json()
    project = next(r for r in original['resume_records'] if r['name'] == '合成课程项目')
    upload = client.post('/web-api/materials/files', headers=HEADERS,
                         files={'file': ('示例.jpg', image((80, 60)), 'image/jpeg')},
                         data={'request_id': str(uuid4())})
    assert upload.status_code == 201
    project['file_ids'] = [upload.json()['id']]
    linked = client.put(BASE + '/records/' + project['id'], headers=HEADERS,
                        json=dict(request_id=str(uuid4()), expected_revision=1, record=project))
    assert linked.status_code == 200
    correction = dict(field='experience', record_id=project['id'], value='补充实验结果')
    updated = client.post(BASE + '/confirm', headers=HEADERS, json=dict(
        request_id=str(uuid4()), expected_revision=2, review_changes=[correction],
        student_profile=linked.json()['student_profile'], confirmed=True, data_processing_consent=True))
    assert updated.status_code == 200
    results['profile-review'] = dict(summary='再次核对', question='', changes=[
        dict(field='experience', record=1, value='补充实验并复核结果')])
    reply = send(client, ['再核对一次', '', ''], expected_revision=3).json()
    assert reply['record_previews'][project['id']]['contribution'] == '补充实验结果'
    payload.update(request_id=str(uuid4()), expected_revision=3, review_changes=reply['changes'])
    assert client.post(BASE + '/original/confirm', headers=HEADERS, json=payload).status_code == 200
    current = client.get(BASE, headers=HEADERS).json()['latest']
    saved = next(r for r in current['resume_records'] if r['id'] == project['id'])
    assert saved['file_ids'] == project['file_ids']
    assert saved['details']['topic'] == '原始研究内容'
    assert saved['details']['contribution'] == '补充实验并复核结果'
    earlier = client.get(BASE + '/revisions/3', headers=HEADERS).json()
    assert earlier['student_profile']['experience']['projects'][0]['contribution'] == '补充实验结果'


def test_provider_quota_retry_requires_a_new_request(web, model):
    client = web[0]
    calls, results = model
    key = str(uuid4())
    results['profile-review'] = assist.AssistanceError('MODEL_QUOTA','模拟限流',429)
    assert send(client, ['我做数据清洗'], request_id=key).status_code == 429
    results['profile-review'] = dict(summary='已恢复', question='还有要补充的吗？', changes=[])
    assert send(client, ['我做数据清洗'], request_id=key).status_code == 429
    assert len(calls) == 1
    assert send(client, ['我做数据清洗']).status_code == 200
    assert len(calls) == 2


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
