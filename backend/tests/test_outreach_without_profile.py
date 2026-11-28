from types import SimpleNamespace
from uuid import uuid4
from test_web import web, HEADERS
from test_mentor_outreach import prepared, finish, generate, model
from test_profile_intake import submission


def test_search_without_profile_then_write_with_confirmed_profile(web, monkeypatch):
    client, _, _, _, _, user = web
    from baoyan import jobs
    monkeypatch.setattr(jobs, 'build_queue', lambda _: (SimpleNamespace(outreach_enqueue=lambda _: None), None))
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    item = client.post('/web-api/mentor-intents', json={'request_id':str(uuid4()), 'manual':{'name':'张老师','school':'合成大学'}}, headers=HEADERS).json()
    body = dict(request_id=str(uuid4()), intent_id=item['id'])
    response = client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['request']['profile_revision'] is None and job['profile_facts'] == [] and job['profile_hash'] == ''
    assert client.app.state.outreach.get(job['id'], user['id'])['_profile'] is None
    assert client.post('/web-api/mentor-outreach/jobs', json=body, headers=HEADERS).json()['id'] == job['id']
    async def paper_model(config, job, sources, facts):
        assert facts == []
        result, usage, name = await model(config, job, sources, [SimpleNamespace(id='nonexistent')])
        return result, usage, name
    done = finish(client, job, model_fn=paper_model)
    assert done['status'] == 'succeeded', done
    assert done['papers'] and done['papers'][0]['profile_fact_ids'] == []
    response, _ = generate(client, done, monkeypatch)
    assert response.status_code == 409 and response.json()['detail']['code'] == 'OUTREACH_PROFILE_REQUIRED'
    response, _ = generate(client, done, monkeypatch, use_profile=False)
    assert response.status_code == 200, response.text
    draft = response.json()
    assert draft['profile_revision'] is None and draft['profile_hash'] is None
    assert not any(e['role'] in ('self_report', 'preference', 'target_time') for e in draft['evidence'])
    assert client.post('/web-api/profile-intake/confirm', json=submission(), headers=HEADERS).status_code == 200
    response, _ = generate(client, done, monkeypatch, profile_revision=1)
    assert response.status_code == 200, response.text
    assert response.json()['profile_revision'] == 1
    assert client.get('/web-api/mentor-outreach/jobs/'+job['id'], headers=HEADERS).json()['request']['profile_revision'] is None
    assert client.get('/web-api/mentor-outreach/jobs', headers=HEADERS).json()[0]['profile_revision'] is None


def test_opt_out_ignores_existing_profile_even_when_revision_is_sent(prepared, monkeypatch):
    client, _, _, job, *_ = prepared
    done = finish(client, job)
    from baoyan.modules.materials import service
    original = service.facts_for
    captured = []
    def facts(profile, attachments):
        captured.append(profile)
        return original(profile, attachments)
    monkeypatch.setattr(service, 'facts_for', facts)
    response, body = generate(client, done, monkeypatch, use_profile=False, profile_revision=1)
    assert response.status_code == 200, response.text
    assert captured == [None]
    assert response.json()['profile_revision'] is None
    assert not any(e['role'] in ('self_report', 'preference', 'target_time') for e in response.json()['evidence'])
    assert client.post('/web-api/mentor-outreach/jobs/'+job['id']+'/drafts',json=body,headers=HEADERS).json()['id'] == response.json()['id']
    body['use_profile'] = True
    assert client.post('/web-api/mentor-outreach/jobs/'+job['id']+'/drafts',json=body,headers=HEADERS).status_code == 409


def test_search_reports_deepseek_insufficient_balance(monkeypatch):
    import asyncio
    from baoyan.web_sources import NativeWeb, NativeSettings, WebError
    import httpx2
    class Client:
        def __init__(self, **kwargs):pass
        async def __aenter__(self):return self
        async def __aexit__(self, *args):pass
        async def post(self, *args, **kwargs):return SimpleNamespace(status_code=402)
    monkeypatch.setattr(httpx2, 'AsyncClient', Client)
    try:
        asyncio.run(NativeWeb(NativeSettings('synthetic-key','synthetic-model')).search('论文'))
        assert False, 'Expected balance error'
    except WebError as error:
        assert error.code == 'MODEL_INSUFFICIENT_BALANCE'
