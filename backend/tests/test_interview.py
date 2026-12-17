"""Interview behavior uses real SQLite/Cookie sessions and explicit model adapters."""
from types import SimpleNamespace
from uuid import uuid4

import pytest
from test_web import HEADERS, signup, web
from test_profile_intake import submission, sample
from baoyan.modules.profile_intake.schemas import StudentProfile
from baoyan.modules.profile_intake.store import record_profile
from baoyan.modules.interview.schemas import Start, Action, Answer, Generated, Question, Feedback, Criterion, Report
from baoyan.modules.interview.store import InterviewStore, Conflict, public
from baoyan.modules.interview import service

BASE = '/web-api/interview'


def question(prompt='请说明一个研究问题，以及你负责的具体工作？'):
    return Question(prompt=prompt, topic='research', purpose='练习把本人贡献和研究问题分开说明。', evidence_ids=['P1'])


def feedback(answer):
    return Feedback(criteria=[Criterion(name='表达结构', score=3, quote=answer[:100], comment='已交代任务，还需要补充研究依据。')], strengths=['明确了本人分工。'], improvements=['补充结论依据和适用边界。'], answer_outline='研究问题—本人任务—方法—可核对的结果；未提供处待补。')


def report():
    return Report(summary='合成面试练习复盘', strengths=['能够说明分工。'], next_steps=['针对方法选择，准备一个带边界的回答。'], practice_topics=['方法选择与局限'], answer_refs=[1], score=4.5)


async def model(session, kind):
    if kind == 'start': result = Generated(question=question(), feedback=None, report=None)
    elif kind == 'finish': result = Generated(question=None, feedback=None, report=report())
    else:
        answer = session['rounds'][-1]['answer']
        final = sum(r['answer'] is not None for r in session['rounds']) >= session['request']['max_questions']
        result = Generated(question=None if final else question('你刚才提到基线实验，为什么选择这种方法？'), feedback=feedback(answer), report=report() if final else None)
    return result, {'total_tokens': 40}, 'synthetic-model'


def create(tmp_path, **kwargs):
    store = InterviewStore(tmp_path / 'interview.sqlite3'); store.init()
    profile = record_profile(StudentProfile.model_validate(sample()), str(uuid4()), 1).model_dump(mode='json')
    request = Start(profile_revision=1, request_id=uuid4(), max_questions=2, **kwargs)
    row, command = store.create('one', request, profile)
    return store, row, command


def test_multiturn_answer_saved_before_model_feedback_report_and_replay(tmp_path):
    store, row, command = create(tmp_path)
    service.execute(command, store, model=model)
    row = store.read('one', row['id']); assert row['status'] == 'ready' and len(row['rounds']) == 1
    answer = Answer(request_id=uuid4(), expected_revision=row['revision'], question_number=1, text='本人负责基线实验；尚未验证泛化结论。')
    accepted, command = store.submit('one', row['id'], answer, 'answer')
    assert accepted['rounds'][0]['answer'] == answer.text and accepted['status'] == 'queued'
    same, duplicate = store.submit('one', row['id'], answer, 'answer')
    assert same['id'] == row['id'] and duplicate is None
    service.execute(command, store, model=model)
    row = store.read('one', row['id'])
    assert len(row['rounds']) == 2 and row['rounds'][0]['feedback']['criteria'][0]['quote'] == answer.text
    assert '为什么选择' in row['rounds'][1]['question']['prompt']
    accepted, command = store.submit('one', row['id'], Answer(request_id=uuid4(), expected_revision=row['revision'], question_number=2, text='因为基线易于复现，但还需要比较其他方法。'), 'answer')
    service.execute(command, store, model=model)
    saved = store.read('one', row['id'])
    assert saved['status'] == 'completed' and saved['report']['answer_refs'] == [1]
    assert saved['model_requests'] == 3 and saved['total_tokens'] == 120
    service.execute(command, store, model=lambda *_: pytest.fail('terminal step cannot bill again'))
    assert public(saved).evidence and '_profile' not in public(saved).model_dump()
    assert store.path.stat().st_mode & 0o777 == 0o600


def test_invalid_feedback_keeps_original_answer_and_explicit_retry_is_bounded(tmp_path):
    store, row, command = create(tmp_path); service.execute(command, store, model=model)
    row = store.read('one', row['id'])
    _, command = store.submit('one', row['id'], Answer(request_id=uuid4(), expected_revision=row['revision'], question_number=1, text='我尚未做过这个研究。'), 'answer')
    async def invalid(session, kind):
        result, usage, name = await model(session, kind)
        result.feedback.criteria[0].quote = '本人已经发表三篇论文'
        return result, usage, name
    service.execute(command, store, model=invalid)
    row = store.read('one', row['id'])
    assert row['status'] == 'error' and row['error'] == 'FEEDBACK_QUOTE_INVALID' and row['rounds'][0]['answer'] == '我尚未做过这个研究。'
    assert row['rounds'][0]['feedback'] is None and len(row['rounds']) == 1
    for _ in range(2):
        _, retried = store.state('one', row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'retry')
        assert retried == command
        service.execute(command, store, model=invalid); row = store.read('one', row['id'])
    assert not row['can_retry'] and row['model_requests'] == 4
    with pytest.raises(Conflict): store.state('one', row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'retry')


def test_pause_resume_finish_recovery_and_cancel_preserve_history(tmp_path):
    store, row, command = create(tmp_path); service.execute(command, store, model=model)
    row = store.read('one', row['id'])
    row, _ = store.state('one', row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'pause')
    assert row['status'] == 'paused'
    row, _ = store.state('one', row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'resume')
    assert row['status'] == 'ready'
    row, command = store.submit('one', row['id'], Answer(request_id=uuid4(), expected_revision=row['revision'], question_number=1, text='本人负责实验与结果核对。'), 'answer')
    assert store.claim(command)
    assert store.recover() == 1
    row = store.read('one', row['id']); assert row['status'] == 'error' and row['rounds'][0]['answer']
    row, retry = store.state('one', row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'retry')
    service.execute(retry, store, model=model); row = store.read('one', row['id'])
    row, command = store.submit('one', row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'finish')
    service.execute(command, store, model=model); row = store.read('one', row['id'])
    assert row['status'] == 'completed' and row['rounds'][1]['answer'] is None
    other, command = store.create('one', Start(profile_revision=1, request_id=uuid4()), row['_profile'])
    assert store.claim(command)
    other = store.read('one', other['id'])
    store.state('one', other['id'], Action(request_id=uuid4(), expected_revision=other['revision']), 'cancel')
    store.finish(command, error='MODEL_UNAVAILABLE')
    assert store.read('one', other['id'])['status'] == 'cancelled'


def test_stale_answer_wrong_question_and_request_conflict_never_queue(tmp_path):
    store, row, command = create(tmp_path); service.execute(command, store, model=model); row = store.read('one', row['id'])
    for changes in [{'expected_revision': 1}, {'question_number': 2}]:
        payload = dict(request_id=uuid4(), expected_revision=row['revision'], question_number=1, text='合成回答。'); payload.update(changes)
        with pytest.raises(Conflict): store.submit('one', row['id'], Answer(**payload), 'answer')
    assert not store.queued_ids() and not store.read('one', row['id'])['rounds'][0]['answer']
    with pytest.raises(Conflict): store.create('one', Start.model_validate({**row['request'], 'track': 'english'}), row['_profile'])


def test_gateway_pins_material_versions_and_isolates_every_action(web, monkeypatch):
    client, _, _, _, accounts, user = web
    from baoyan import jobs
    queued = []; monkeypatch.setattr(jobs, 'build_queue', lambda _: (SimpleNamespace(interview_enqueue=queued.append), None))
    profile = client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS).json()
    doc = client.post('/web-api/materials/documents', json={'kind': 'resume', 'title': '合成简历', 'body': '本人负责基线实验。'}, headers=HEADERS).json()
    body = {'request_id': str(uuid4()), 'profile_revision': 1, 'material_id': doc['id'], 'track': 'research', 'max_questions': 2}
    response = client.post(BASE + '/sessions', json=body, headers=HEADERS)
    assert response.status_code == 202, response.text
    row = response.json(); identifier = row['id']
    assert row['material']['revision'] == 1 and '_profile' not in row and response.headers['cache-control'] == 'no-store'
    assert client.post(BASE + '/sessions', json=body, headers=HEADERS).json()['id'] == identifier and len(queued) == 1
    client.patch('/web-api/materials/documents/' + doc['id'], json={'expected_revision': 1, 'title': doc['title'], 'body': '新增内容不应进入已开始的面试。'}, headers=HEADERS)
    saved = client.app.state.interviews.read(user['id'], identifier)
    assert saved['_profile'] == profile and saved['_material']['body'] == doc['body']
    service.execute(queued[0], client.app.state.interviews, model=model)
    row = client.get(BASE + '/sessions/' + identifier, headers=HEADERS).json()
    assert client.get('/interview').status_code == 200
    stale = {'request_id': str(uuid4()), 'expected_revision': 1, 'question_number': 1, 'text': '合成回答'}
    assert client.post(BASE + f'/sessions/{identifier}/answers', json=stale, headers=HEADERS).status_code == 409
    summary = client.get(BASE + '/sessions', headers=HEADERS).json()[0]
    assert 'rounds' not in summary and 'evidence' not in summary
    client.post('/web-api/auth/logout', headers=HEADERS); signup(client, accounts, 'other-interview@example.com')
    assert client.get(BASE + '/sessions', headers=HEADERS).json() == []
    assert client.get(BASE + '/sessions/' + identifier, headers=HEADERS).status_code == 404
    for name in ['answers', 'finish', 'pause', 'resume', 'retry', 'cancel']:
        assert client.post(BASE + f'/sessions/{identifier}/{name}', json={**stale} if name == 'answers' else {'request_id': str(uuid4()), 'expected_revision': row['revision']}, headers={**HEADERS, 'X-User-Id': user['id']}).status_code == 404
    client.cookies.clear(); assert client.get(BASE + '/sessions', headers=HEADERS).status_code == 401


def test_common_queue_executes_interview_with_stable_existing_wire_ids(tmp_path, monkeypatch):
    from baoyan.jobs import build_queue
    from baoyan.modules.xiaohongshu.settings import Settings
    settings = Settings(tmp_path, 'synthetic-only')
    store = InterviewStore(tmp_path / 'interview.sqlite3'); store.init()
    profile = record_profile(StudentProfile.model_validate(sample()), str(uuid4()), 1).model_dump(mode='json')
    row, command = store.create('one', Start(request_id=uuid4(), profile_revision=1), profile)
    original = service.execute
    monkeypatch.setattr(service, 'execute', lambda identifier, store: original(identifier, store, model=model))
    queue, _ = build_queue(settings); queue.interview_enqueue(command)
    task = queue.dequeue(); queue.execute(task)
    assert store.read('one', row['id'])['status'] == 'ready'


@pytest.mark.parametrize('kind,answered,expected', [('start', 0, 'Starting'), ('answer', 1, 'Following'), ('answer', 2, 'FinalAnswer'), ('finish', 1, 'Ending')])
def test_model_contract_requires_the_correct_turn_fields(tmp_path, monkeypatch, kind, answered, expected):
    import asyncio
    from pydantic import ValidationError
    store, row, command = create(tmp_path)
    row['rounds'] = [{'number': i + 1, 'question': question().model_dump(), 'answer': '本人负责结果核对。', 'feedback': None, 'answered_at': None} for i in range(answered)]
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    async def complete(config, instructions, payload, schema, **kwargs):
        assert schema.__name__ == expected
        assert payload['operation'] == {'Starting': 'first_question', 'Following': 'review_answer_and_follow_up', 'FinalAnswer': 'review_last_answer_and_report', 'Ending': 'report_only'}[expected]
        assert 'final_turn' not in payload
        shape = schema.model_json_schema()
        assert shape['properties']['report'].get('type') == ('null' if expected in ('Starting', 'Following') else None)
        with pytest.raises(ValidationError): schema.model_validate({'question': None, 'feedback': None, 'report': None})
        result, usage, name = await model(row, kind)
        return schema.model_validate(result.model_dump()), usage, name
    monkeypatch.setattr(service, 'json_completion', complete)
    asyncio.run(service.generate(row, kind))


def test_report_only_output_cannot_skip_the_last_answer_feedback():
    from pydantic import ValidationError
    from baoyan.modules.interview.schemas import FinalAnswer, Ending
    incomplete = {'question': None, 'feedback': None, 'report': report().model_dump()}
    with pytest.raises(ValidationError): FinalAnswer.model_validate(incomplete)
    assert Ending.model_validate(incomplete).report.summary == '合成面试练习复盘'
