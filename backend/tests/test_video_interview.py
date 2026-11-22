from test_web import HEADERS, web
from baoyan.modules.interview import video
from baoyan.model_api import ModelError

URL = '/web-api/interview/video/follow-up'


def test_video_followups_use_answer_sequence_and_auth(web, monkeypatch):
    client = web[0]
    calls = []
    async def completion(config, instructions, payload, schema, **kwargs):
        calls.append(payload)
        return schema(question='你如何验证清洗后的数据？'), {}, 'test'
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-test')
    monkeypatch.setattr(video, 'json_completion', completion)
    first = {'question': '你负责什么？', 'answer': '我负责清洗数据。'}
    body = {'focus':'数据质量','track':'research','turns':[first]}
    result = client.post(URL, json=body, headers=HEADERS)
    assert result.status_code == 200
    body['turns'].append({'question':result.json()['question'],'answer':'我比较了缺失率。'})
    assert client.post(URL, json=body, headers=HEADERS).status_code == 200
    assert calls[0]['turns'] == [first] and calls[1] == body
    assert client.post(URL, json={**body,'turns':body['turns'] + [first]}, headers=HEADERS).status_code == 422
    client.cookies.clear()
    assert client.post(URL,json=body,headers=HEADERS).status_code == 401
    assert len(calls) == 2


def test_failed_model_step_can_be_retried(web, monkeypatch):
    client = web[0]
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-test')
    async def fail(*args, **kwargs): raise ModelError('MODEL_UNAVAILABLE')
    monkeypatch.setattr(video,'json_completion',fail)
    body = {'focus':'','track':'research','turns':[{'question':'做了什么？','answer':'资料检索。'}]}
    for _ in range(2):
        response = client.post(URL,json=body,headers=HEADERS)
        assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_UNAVAILABLE'
