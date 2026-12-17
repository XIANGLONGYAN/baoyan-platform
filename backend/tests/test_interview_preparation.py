from types import SimpleNamespace
from uuid import uuid4
import json

import pytest

from test_web import web, HEADERS, signup
from test_profile_intake import submission
from test_interview import model
from baoyan.modules.interview import service
from baoyan.modules.interview.stages import STAGES, stage_for
from baoyan.modules.interview.schemas import Start

BASE = '/web-api/interview'


def setup(client, monkeypatch):
    from baoyan import jobs
    queued = []
    monkeypatch.setattr(jobs, 'build_queue', lambda _: (SimpleNamespace(interview_enqueue=queued.append), None))
    client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS)
    return queued


def begin(client, **kwargs):
    return client.post(BASE + '/prepared-sessions', json={'request_id': str(uuid4()), 'profile_revision': 1, 'max_questions': 2, **kwargs}, headers=HEADERS)


def test_seeded_bank_version_material_version_and_idempotent_receipt(web, monkeypatch):
    client, _, _, _, _, user = web
    queued = setup(client, monkeypatch)
    q = client.post(BASE + '/questions', json={'request_id': str(uuid4()), 'prompt': '请说明仿真与实测的区别？', 'answer_notes': '不能向模型泄露的笔记'}, headers=HEADERS).json()
    material = client.post('/web-api/materials/documents', json={'kind': 'resume', 'title': '合成简历', 'body': '旧版原文。'}, headers=HEADERS).json()
    client.patch('/web-api/materials/documents/' + material['id'], json={'expected_revision': 1, 'title': material['title'], 'body': '新版不应进入本次练习。'}, headers=HEADERS)
    payload = {'request_id': str(uuid4()), 'profile_revision': 1, 'question_id': q['id'], 'question_revision': 1, 'material_id': material['id'], 'material_revision': 1, 'max_questions': 2}
    response = client.post(BASE + '/prepared-sessions', json=payload, headers=HEADERS)
    assert response.status_code == 202, response.text
    session = response.json()
    assert not queued and session['status'] == 'ready' and session['model_requests'] == 0
    assert session['material']['revision'] == 1 and session['rounds'][0]['question']['prompt'] == q['prompt']
    assert '不能向模型泄露' not in json.dumps(session, ensure_ascii=False)
    imported = client.post(BASE + '/questions/from-session', json={'request_id': str(uuid4()), 'session_id': session['id'], 'question_number': 1}, headers=HEADERS).json()
    assert imported['source_kind'] == 'personal' and imported['origin']['question_source']['id'] == q['id']
    stored = client.app.state.interviews.read(user['id'], session['id'])
    assert stored['_material']['body'] == '旧版原文。'
    client.patch(BASE + '/questions/' + q['id'], json={'request_id': str(uuid4()), 'expected_revision': 1, 'prompt': '新问题', 'archived': True}, headers=HEADERS)
    assert client.post(BASE + '/prepared-sessions', json=payload, headers=HEADERS).json() == session
    assert begin(client, question_id=q['id'], question_revision=1).status_code == 409
    for number in [1, 2]:
        current = client.get(BASE + '/sessions/' + session['id'], headers=HEADERS).json()
        answer = {'request_id': str(uuid4()), 'expected_revision': current['revision'], 'question_number': number, 'text': '本人负责实验，但尚未实测。'}
        assert client.post(BASE + f"/sessions/{session['id']}/answers", json=answer, headers=HEADERS).status_code == 202
        service.execute(queued.pop(), client.app.state.interviews, model=model)
    done = client.get(BASE + '/sessions/' + session['id'], headers=HEADERS).json()
    assert done['status'] == 'completed' and done['rounds'][-1]['feedback'] and done['report'] and done['model_requests'] == 2
    assert client.post(BASE + '/prepared-sessions', json={**payload, 'target': '内容不同'}, headers=HEADERS).status_code == 409


def test_repractice_and_review_focus_keep_stable_parent_and_isolation(web, monkeypatch):
    client, _, _, _, accounts, user = web
    queued = setup(client, monkeypatch)
    parent = begin(client).json()
    service.execute(queued.pop(), client.app.state.interviews, model=model)
    parent = client.get(BASE + '/sessions/' + parent['id'], headers=HEADERS).json()
    child = begin(client, previous_session_id=parent['id'], previous_question_number=1).json()
    assert child['rounds'][0]['question']['prompt'] == parent['rounds'][0]['question']['prompt']
    assert child['preparation']['parent']['round'] == parent['rounds'][0]
    linked = client.get(BASE + f"/sessions/{parent['id']}/practice-links", headers=HEADERS)
    assert linked.status_code == 200, linked.text
    assert linked.json()[0]['id'] == child['id']
    assert client.get(BASE + '/sessions/' + parent['id'], headers=HEADERS).json() == parent
    assert begin(client, previous_session_id=parent['id'], review_step_index=0).status_code == 422
    client.post('/web-api/auth/logout', headers=HEADERS); signup(client, accounts, 'prepared-other@example.com')
    client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS)
    assert begin(client, previous_session_id=parent['id']).status_code == 404
    assert client.get(BASE + f"/sessions/{parent['id']}/practice-links", headers=HEADERS).status_code == 404


def test_structured_stage_coverage_final_contract_and_legacy_fingerprint(web, monkeypatch):
    client, _, _, _, _, user = web
    queued = setup(client, monkeypatch)
    legacy = Start(profile_revision=1, request_id=uuid4())
    expected = client.app.state.interviews._fingerprint('start', legacy)
    import hashlib
    from baoyan.modules.interview.store import canonical
    assert expected == hashlib.sha256(canonical({'kind': 'start', 'session_id': '', 'input': legacy.model_dump(mode='json')}).encode()).hexdigest()
    assert begin(client, mode='structured', max_questions=2).status_code == 422
    row = begin(client, mode='structured', max_questions=6).json()
    async def staged(session, kind):
        result, usage, name = await model(session, kind)
        if result.question:
            result.question.topic = stage_for(session, len(session['rounds']) + 1)[1]
        return result, usage, name
    service.execute(queued.pop(), client.app.state.interviews, model=staged)
    for number in range(1, 7):
        row = client.get(BASE + '/sessions/' + row['id'], headers=HEADERS).json()
        assert row['rounds'][-1]['stage'] == STAGES[number-1][0]
        client.post(BASE + f"/sessions/{row['id']}/answers", json={'request_id': str(uuid4()), 'expected_revision': row['revision'], 'question_number': number, 'text': '本人参与实验，尚有局限。'}, headers=HEADERS)
        service.execute(queued.pop(), client.app.state.interviews, model=staged)
    row = client.get(BASE + '/sessions/' + row['id'], headers=HEADERS).json()
    assert row['status'] == 'completed' and row['rounds'][-1]['feedback'] and row['report'] and len(row['rounds']) == 6
    old_snapshot = client.app.state.interviews.read(user['id'], row['id'])
    child = begin(client, previous_session_id=row['id'], review_step_index=0).json()
    assert child['preparation']['review_step'] == row['report']['next_steps'][0]
    assert client.app.state.interviews.read(user['id'], row['id']) == old_snapshot
    assert client.get(BASE + '/sessions?offset=1&limit=1', headers=HEADERS).json()[0]['id'] == row['id']


def test_invalid_stage_is_rejected_and_legacy_route_accepts_original_request(web, monkeypatch):
    client, *_ = web
    queued = setup(client, monkeypatch)
    response = client.post(BASE + '/sessions', json={'request_id': str(uuid4()), 'profile_revision': 1, 'max_questions': 2}, headers=HEADERS)
    assert response.status_code == 202
    service.execute(queued.pop(), client.app.state.interviews, model=model)
    structured = begin(client, mode='structured', max_questions=6).json()
    service.execute(queued.pop(), client.app.state.interviews, model=model)  # research topic contradicts first motivation stage
    failed = client.get(BASE + '/sessions/' + structured['id'], headers=HEADERS).json()
    assert failed['status'] == 'error' and not failed['rounds']


def test_legacy_database_migration_and_request_replay_preserve_original_body(tmp_path):
    from test_interview import create
    store, original, command = create(tmp_path)
    # These are precisely the legacy shapes: no preparation, no round.stage.
    snapshot = json.loads(json.dumps(original))
    with store.db() as db:
        db.execute('DROP TABLE interview_practice_links')
        db.execute('DROP TABLE interview_questions')
        db.execute('DROP TABLE interview_question_versions')
        db.execute('DROP TABLE interview_bank_receipts')
    store.init()
    assert store.read('one', original['id']) == snapshot
    assert store.replay('one', Start.model_validate(original['request'])) == snapshot
    with store.db() as db:
        assert db.execute('SELECT fingerprint FROM interview_commands WHERE id=?', (command,)).fetchone()[0] == store._fingerprint('start', Start.model_validate(original['request']))


def test_voice_medium_uses_video_preparation_and_context_fields_reach_model(web, monkeypatch):
    client, _, _, _, _, user = web
    queued = setup(client, monkeypatch)
    response = begin(client, medium='voice', mentor_context='林老师 · 出行行为与低碳交通', context_note='回答尽量简洁，突出本人贡献。')
    assert response.status_code == 202, response.text
    session = response.json()
    assert session['request']['medium'] == 'voice'
    assert session['preparation']['medium'] == 'video'
    assert session['request']['mentor_context'] == '林老师 · 出行行为与低碳交通'
    assert session['request']['context_note'] == '回答尽量简洁，突出本人贡献。'
    stored = client.app.state.interviews.read(user['id'], session['id'])
    facts = {fact.id: fact for fact in service.context(stored)}
    assert facts['T1'].text == '林老师 · 出行行为与低碳交通' and facts['T1'].role == 'task_requirements'
    assert facts['N1'].text == '回答尽量简洁，突出本人贡献。'
    service.execute(queued.pop(), client.app.state.interviews, model=model)
    text_session = begin(client).json()
    assert text_session['preparation']['medium'] == 'text' and text_session['request']['medium'] == 'text'
    service.execute(queued.pop(), client.app.state.interviews, model=model)
    row = client.get(BASE + '/sessions/' + text_session['id'], headers=HEADERS).json()
    assert row['status'] == 'ready' and row['request']['mentor_context'] == '' and row['request']['context_note'] == ''


def _legacy_fingerprint(payload_model):
    import hashlib
    from baoyan.modules.interview.store import canonical
    legacy = payload_model.model_dump(mode='json')
    for key in ('medium', 'mentor_context', 'context_note'):
        legacy.pop(key)
    return hashlib.sha256(canonical({'kind': 'start', 'session_id': '', 'input': legacy}).encode()).hexdigest()


def test_legacy_receipts_replay_when_new_fields_are_defaults(web, monkeypatch):
    from baoyan.modules.interview.preparation import PreparedStart
    from baoyan.modules.interview.schemas import Start
    client, *_ = web
    queued = setup(client, monkeypatch)
    for path, model, payload in [
        ('/prepared-sessions', PreparedStart, {'request_id': str(uuid4()), 'profile_revision': 1, 'max_questions': 2}),
        ('/sessions', Start, {'request_id': str(uuid4()), 'profile_revision': 1, 'max_questions': 2}),
    ]:
        first = client.post(BASE + path, json=payload, headers=HEADERS)
        assert first.status_code in (202, 201), first.text
        with client.app.state.interviews.db() as db:
            db.execute('UPDATE interview_commands SET fingerprint=? WHERE request_id=?', (_legacy_fingerprint(model.model_validate(payload)), payload['request_id']))
        replay = client.post(BASE + path, json=payload, headers=HEADERS)
        assert replay.status_code in (202, 201), replay.text
        assert replay.json()['id'] == first.json()['id']
        for change in ({'medium': 'voice'}, {'mentor_context': '林老师 · 出行行为'}, {'context_note': '回答简洁'}):
            assert client.post(BASE + path, json={**payload, **change}, headers=HEADERS).status_code == 409


def test_generated_model_request_includes_context_fields_and_video_medium(web, monkeypatch):
    import asyncio
    from baoyan.modules.interview.schemas import Question, Starting
    client, _, _, _, _, user = web
    queued = setup(client, monkeypatch)
    session = begin(client, medium='voice', mentor_context='林老师 · 出行行为与低碳交通', context_note='回答尽量简洁，突出本人贡献。').json()
    stored = client.app.state.interviews.read(user['id'], session['id'])
    captured = {}
    async def fake_completion(config, instructions, payload, schema, **kwargs):
        captured.update(payload)
        return Starting(question=Question(prompt='请说明研究问题。', topic='research', purpose='练习', evidence_ids=[]), feedback=None, report=None), {'total_tokens': 10}, 'stub'
    monkeypatch.setattr(service, 'json_completion', fake_completion)
    monkeypatch.setattr(service.ModelConfig, 'from_env', classmethod(lambda cls: SimpleNamespace()))
    asyncio.run(service.generate(stored, 'start'))
    assert captured['medium'] == 'voice'
    assert captured['mentor_context'] == '林老师 · 出行行为与低碳交通'
    assert captured['context_note'] == '回答尽量简洁，突出本人贡献。'
    legacy = {**stored, 'request': {key: value for key, value in stored['request'].items() if key != 'medium'}}
    captured.clear()
    asyncio.run(service.generate(legacy, 'start'))
    assert captured['medium'] == 'voice'


def test_report_score_accepts_half_points_and_null():
    from pydantic import ValidationError
    from baoyan.modules.interview.schemas import Report
    fields = dict(summary='合成复盘', strengths=['说明了分工。'], next_steps=['准备带边界的回答。'], practice_topics=['方法选择'], answer_refs=[1])
    for score in (1, 1.5, 4.5, 5, None):
        assert Report(**fields, score=score).score == score
    for score in (0.5, 4.3, 4.25, 5.5):
        with pytest.raises(ValidationError):
            Report(**fields, score=score)
