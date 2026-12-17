import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources.wechat_search import WeChatHit, WeChatResults


@pytest.mark.parametrize('case', ['rank', 'empty', 'challenge', 'model_error', 'url'])
def test_topic_requires_verified_public_evidence_and_explicit_follow(tmp_path, monkeypatch, case):
    store = Store(tmp_path / 'topic.sqlite')
    app = FastAPI()
    app.include_router(follow_api.create_router(store, None, lambda: 'alice'))
    client = TestClient(app)
    url = 'https://mp.weixin.qq.com/s/topic'
    calls = []

    async def search(query, **options):
        assert query == '计算机保研'
        hit = WeChatHit(title='推免简章', url=url, read_status='readable', publisher='学院资讯')
        if case == 'challenge':
            hit.read_status = 'verification_required'
        else:
            hit._publisher_id = 'testbiz01'
            hit._article_key = ('testbiz01', '1', '1')
        other = WeChatHit(title='其他文章', url=url + '2', read_status='readable', publisher='未知')
        return WeChatResults(items=[other, hit])

    async def model(config, prompt, data, schema, **kwargs):
        calls.append(data['topic'])
        assert [article['publisher'] for article in data['articles']] == ['学院资讯']
        if case == 'model_error':
            raise follow_api.ModelError('MODEL_UNAVAILABLE')
        return schema(indices=[] if case == 'empty' else [-1, 0, 99, 0]), {}, None

    async def references(name, *, publisher_lookup):
        assert case == 'empty' and publisher_lookup
        return {}

    monkeypatch.setattr(follow_api.ModelConfig, 'from_env', lambda: object())
    monkeypatch.setattr(follow_api, 'json_completion', model)
    monkeypatch.setattr(follow_api, 'university_article_links', references)
    monkeypatch.setattr(follow_api, 'search_wechat', search)
    result = client.post('/wechat-account-lookup', json={'mode': 'topic', 'query': url if case == 'url' else '计算机保研'})
    assert store.list('alice') == []
    assert calls == ([] if case in {'url', 'challenge'} else ['计算机保研'])
    if case == 'rank':
        assert [m['label'] for m in result.json()] == ['学院资讯']
        assert result.json()[0]['url'] == url
    elif case == 'empty':
        assert result.status_code == 200 and not result.json()
    else:
        assert result.status_code == (503 if case == 'model_error' else 422)
