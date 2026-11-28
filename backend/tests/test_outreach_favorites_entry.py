from uuid import uuid4
from test_web import HEADERS, signup, web
from test_mentor_outreach import prepared, finish, generate
from test_mentor_intents import add, edit, BASE

def test_outreach_from_favorite_pins_selected_profile_and_rejects_archived(prepared, monkeypatch, tmp_path):
    client, user, discovery, initial, *_ = prepared
    # Free the initial fixture task so the two permitted active slots remain available.
    finish(client, initial)
    item, _ = add(client, discovery)
    from test_profile_intake import submission
    confirmed = client.post('/web-api/profile-intake/confirm', json=submission(revision=1), headers=HEADERS)
    assert confirmed.status_code == 200, confirmed.text
    revision = confirmed.json()['profile_revision']
    body = dict(request_id=str(uuid4()), intent_id=item['id'], profile_revision=revision)
    response = client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['request']['intent_id'] == item['id']
    assert job['request']['discovery_id'] is None
    assert job['request']['profile_revision'] == revision
    assert client.app.state.outreach.get(job['id'], user['id'])['_profile']['profile_revision'] == revision
    assert client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS).json()['id'] == job['id']
    done = finish(client, job)
    from baoyan.modules.materials import service as material_service
    original_facts = material_service.facts_for
    seen = []
    def selected_facts(profile, attachments):
        seen.append(profile.profile_revision)
        return original_facts(profile, attachments)
    monkeypatch.setattr(material_service, 'facts_for', selected_facts)
    result, _ = generate(client, done, monkeypatch)
    assert seen == [revision]
    assert result.status_code == 200, result.text
    assert result.json()['profile_revision'] == revision
    assert result.json()['mentor_context']['intent_id'] == item['id']
    assert client.get(BASE+'/'+item['id']+'/related', headers=HEADERS).json()['preparations']
    edit(client, item, archived=True)
    body['request_id'] = str(uuid4())
    assert client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS).status_code == 409
    body['intent_id'] = str(uuid4())
    assert client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS).status_code == 404
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, tmp_path/'accounts', 'outreach-other@example.com')
    body['intent_id'] = item['id']
    body['profile_revision'] = 1
    assert client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS).status_code == 200
    assert client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS).status_code == 404


def test_manual_favorite_can_prepare_without_fabricated_discovery(prepared):
    client, user, _, initial, *_ = prepared
    finish(client, initial)
    item = client.post(BASE, json={'request_id':str(uuid4()), 'manual':{'name':'张老师', 'school':'合成大学'}}, headers=HEADERS).json()
    response = client.post('/web-api/mentor-outreach/jobs', json=dict(request_id=str(uuid4()), intent_id=item['id'], profile_revision=1), headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['sources'] == [] and job['request']['discovery_id'] is None
    assert job['target']['identity_evidence'] == []
    assert finish(client, job)['papers']


def test_library_favorite_preparation_keeps_identity_without_discovery(prepared):
    client, user, _, initial, *_ = prepared
    finish(client, initial)
    from baoyan.modules.mentor_matching.intents.schemas import Create
    from baoyan.modules.mentor_matching.discovery import CandidateRead
    payload = Create(request_id=uuid4(), library_id='mentor-stable-id', dataset_version='synthetic-v1')
    snapshot = dict(origin='library', library_id=payload.library_id, dataset_version=payload.dataset_version,
        target=CandidateRead(name='张老师', school='合成大学', department='化工系', identity_evidence=[], research_evidence=[], fit_reason='合成研究方向', preparation='待核对', profile_fact_ids=[], unknowns=[]).model_dump(mode='json'), homepage='', sources=[], profile_facts=[])
    item = client.app.state.intents.create(user['id'], payload, snapshot)
    response = client.post('/web-api/mentor-outreach/jobs', json=dict(request_id=str(uuid4()), intent_id=item['id'], profile_revision=1), headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['request']['discovery_id'] is None and job['target']['department'] == '化工系'
    assert client.app.state.outreach.get(job['id'], user['id'])['_intent_id'] == item['id']
    assert client.app.state.intents.get(user['id'], item['id'])['dataset_version'] == 'synthetic-v1'
