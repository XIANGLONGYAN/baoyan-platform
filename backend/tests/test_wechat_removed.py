"""WeChat account follows and automatic inbox delivery are retired (#240)."""
from datetime import datetime

from fastapi import FastAPI
from fastapi.testclient import TestClient

from baoyan.jobs import build_queue
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.information_search.follows import Store
from baoyan.modules.xiaohongshu.settings import Settings


def test_wechat_follow_endpoints_are_removed(tmp_path):
    store = Store(tmp_path / 'follows.db')
    store.add('alice', 'wechat', 'biz:fixture', '旧公众号', {'publisher_id': 'fixture'}, enabled=True)
    app = FastAPI()
    app.include_router(create_router(store, None, lambda: 'alice'))
    with TestClient(app) as client:
        assert client.post('/follows', json={'platform': 'wechat', 'account': 'tju_yz'}).status_code == 422
        data = client.get('/follows').json()
        assert data['follows'] == []
        assert data['accounts'] == []
        assert client.post('/wechat-article-follows', json={
            'url': 'https://mp.weixin.qq.com/s/example',
        }).status_code == 404
        assert client.post('/wechat-discoveries', json={'topic': '示例'}).status_code == 404
        assert client.post('/wechat-account-lookup', json={'query': '示例公众号'}).status_code == 404
        assert client.post('/wechat-account-search', json={'query': '示例公众号'}).status_code == 404


def test_wechat_follows_are_not_scheduled_or_claimed(tmp_path):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('alice', 'wechat', 'biz:fixture', '旧公众号', {'publisher_id': 'fixture'}, enabled=True)
    due = store.list('alice')[0]['due']
    assert due is not None
    assert store.claim(now=due, wechat_only=False) is None
    assert run_due(store, task_store=None, xhs_enabled=False, clock=lambda: due,
                   owner_active=lambda _: True, wechat_only=False) is False
    row, = store.list('alice')
    assert row['id'] == identifier and row['enabled'] == 1 and row['last_checked'] is None

    huey, _ = build_queue(Settings(data_dir=tmp_path, api_key='x' * 32))
    names = [task.name for task in huey.read_periodic(datetime(2026, 12, 23, 10, 7))]
    assert 'baoyan.information_search.follows' in names
    assert not any('wechat' in name for name in names)
