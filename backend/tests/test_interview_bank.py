from uuid import uuid4
from types import SimpleNamespace

import pytest

from test_web import web, HEADERS, signup
from test_profile_intake import submission
from test_interview import model
from baoyan.modules.interview import service
from baoyan.modules.interview.question_bank import QuestionBank, QuestionCreate, QuestionEdit
from baoyan.modules.interview.store import InterviewStore, Conflict

BASE = '/web-api/interview'


def create_body(**kwargs):
    return {'request_id': str(uuid4()), 'prompt': '如何说明自己在项目中的贡献？', 'answer_notes': '问题、本人任务、方法、依据、局限。',
            'source_kind': 'recollection', 'year': 2025, 'school': '合成大学', 'tags': ['科研', '科研'], **kwargs}


def test_bank_versions_replay_archive_search_and_conflicts(tmp_path):
    store = InterviewStore(tmp_path / 'interview.sqlite3'); store.init()
    bank = QuestionBank(store)
    payload = QuestionCreate.model_validate(create_body())
    first = bank.save('one', payload)
    edited = QuestionEdit(**{**first.model_dump(exclude={'id', 'revision', 'created_at', 'updated_at', 'origin'}),
                             'request_id': uuid4(), 'expected_revision': 1, 'answer_notes': '新版要点', 'archived': True})
    second = bank.save('one', edited, first.id)
    assert second.revision == 2 and bank.save('one', payload) == first
    assert bank.save('one', edited, first.id) == second
    assert bank.read('one', first.id, 1).answer_notes == payload.answer_notes
    assert bank.list('one').total == 0 and bank.list('one', scope='archived').total == 1
    assert bank.list('one', query='新版', scope='all').total == 1
    assert bank.list('one', query='%', scope='all').total == 0
    assert len(bank.versions('one', first.id)) == 2 and first.tags == ['科研']
    with pytest.raises(Conflict): bank.save('one', edited.model_copy(update={'request_id': uuid4()}), first.id)
    with pytest.raises(Conflict): bank.save('one', payload.model_copy(update={'prompt': '换内容'}))
    store.init()  # additive migration and repeated startup preserve versions/receipts
    assert bank.read('one', first.id).revision == 2
    assert bank.read('two', first.id) is None and bank.versions('two', first.id) == []


def test_bank_cookie_crud_validation_and_ownership(web):
    client, _, _, _, accounts, user = web
    body = create_body(source_url='https://example.edu.cn/interview')
    first = client.post(BASE + '/questions', json=body, headers=HEADERS)
    assert first.status_code == 201, first.text
    first = first.json(); identifier = first['id']
    edit = {**body, 'request_id': str(uuid4()), 'expected_revision': 1, 'answer_notes': '另一个版本'}
    assert client.patch(BASE + '/questions/' + identifier, json=edit, headers=HEADERS).json()['revision'] == 2
    assert len(client.get(BASE + f'/questions/{identifier}/versions', headers=HEADERS).json()) == 2
    assert client.get(BASE + f'/questions/{identifier}/versions/1', headers=HEADERS).json()['answer_notes'] == body['answer_notes']
    assert client.post(BASE + '/questions', json=create_body(source_url='javascript:alert(1)'), headers=HEADERS).status_code == 422
    assert client.post(BASE + '/questions', json=create_body(source_url='https://user:pass@example.com'), headers=HEADERS).status_code == 422
    assert client.post(BASE + '/questions', json=create_body(year=1900), headers=HEADERS).status_code == 422
    client.post('/web-api/auth/logout', headers=HEADERS); signup(client, accounts, 'other-bank@example.com')
    assert client.get(BASE + '/questions', headers=HEADERS).json()['total'] == 0
    for path in ['', '/versions', '/versions/1']:
        assert client.get(BASE + f'/questions/{identifier}' + path, headers=HEADERS).status_code == 404
    assert client.patch(BASE + f'/questions/{identifier}', json=edit, headers=HEADERS).status_code == 404
    client.cookies.clear()
    assert client.get(BASE + '/questions', headers=HEADERS).status_code == 401


def test_import_freezes_original_and_replay_never_reimports_updated_session(web, monkeypatch):
    client, _, _, _, accounts, user = web
    from baoyan import jobs
    queued = []; monkeypatch.setattr(jobs, 'build_queue', lambda _: (SimpleNamespace(interview_enqueue=queued.append), None))
    client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS)
    session = client.post(BASE + '/sessions', json={'request_id': str(uuid4()), 'profile_revision': 1, 'max_questions': 2}, headers=HEADERS).json()
    service.execute(queued.pop(), client.app.state.interviews, model=model)
    original = client.app.state.interviews.read(user['id'], session['id'])
    payload = {'request_id': str(uuid4()), 'session_id': session['id'], 'question_number': 1}
    imported = client.post(BASE + '/questions/from-session', json=payload, headers=HEADERS)
    assert imported.status_code == 201, imported.text
    imported = imported.json()
    assert imported['source_kind'] == 'ai' and imported['origin']['round']['answer'] is None
    assert client.app.state.interviews.read(user['id'], session['id']) == original
    live = client.get(BASE + '/sessions/' + session['id'], headers=HEADERS).json()
    client.post(BASE + f"/sessions/{session['id']}/answers", json={'request_id': str(uuid4()), 'expected_revision': live['revision'], 'question_number': 1, 'text': '本人负责实验。'}, headers=HEADERS)
    assert client.post(BASE + '/questions/from-session', json=payload, headers=HEADERS).json() == imported
    edit = {k: v for k, v in imported.items() if k not in ['id', 'revision', 'created_at', 'updated_at', 'origin']}
    edit.update(request_id=str(uuid4()), expected_revision=1, source_kind='official', prompt='本人改写后的问题')
    updated = client.patch(BASE + '/questions/' + imported['id'], json=edit, headers=HEADERS).json()
    assert updated['source_kind'] == 'ai' and updated['origin'] == imported['origin']
    assert updated['origin']['round']['question']['prompt'] != updated['prompt']
    client.post('/web-api/auth/logout', headers=HEADERS); signup(client, accounts, 'import-other@example.com')
    assert client.post(BASE + '/questions/from-session', json={**payload, 'request_id': str(uuid4())}, headers=HEADERS).status_code == 404
