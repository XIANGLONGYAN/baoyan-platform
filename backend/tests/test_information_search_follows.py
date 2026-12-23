"""Exercise opt-in, provider bounds, and recovery without making paid requests."""

from contextlib import closing
from datetime import datetime
import sqlite3

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
import pytest

from baoyan.accounts import AccountSettings, can_run_background_job
from baoyan.jobs import build_queue
from baoyan.modules.information_search.follow_api import create_router
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.information_search.follows import BUSY_RETRY_SECONDS, INTERVAL_SECONDS, LEASE_SECONDS, Store
from baoyan.modules.information_search.xhs import XhsSearchUnavailable
from baoyan.modules.message_sources.wechat_search import UNIVERSITY_WECHAT_IDS, WeChatHit, WeChatResults
from baoyan.modules.xiaohongshu.schemas import ResearchRequest
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.xiaohongshu.store import TaskStore
from test_web import web


@pytest.fixture
def task_store(tmp_path):
    return TaskStore(tmp_path / 'tasks.sqlite3')


def test_busy_follow_defers_without_claiming_a_completed_check(tmp_path, monkeypatch):
    store = Store(tmp_path / 'follows.db')
    identifier = store.add('alice', 'xiaohongshu', 'mentor', '导师', {})
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)
    original = store.claim(now=100)
    store.defer_busy(original, now=100)
    row, = store.list('alice')
    assert row['enabled'] == 1 and row['error'] == 'FOLLOW_SOURCE_BUSY'
    assert row['last_checked'] is None and row['evidence'] == []
    retry_at = 100 + BUSY_RETRY_SECONDS
    assert store.claim(now=retry_at - 1) is None
    retry = store.claim(now=retry_at)
    store.defer_busy(original, now=retry_at + 1)
    assert store.list('alice')[0]['due'] == retry_at
    store.toggle('alice', identifier, False)
    store.defer_busy(retry, now=retry_at + 2)
    row, = store.list('alice')
    assert row['enabled'] == 0 and row['due'] is None


def test_xhs_requires_all_mentor_identity_fields_and_honors_quota(tmp_path, monkeypatch, task_store):
    store = Store(tmp_path / 'follows.db')
    criteria = {'name': '张三', 'school': '示例大学', 'department': '示例学院'}
    identifier = store.add('alice', 'xiaohongshu', 'mentor', '导师', criteria)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)

    async def search_xhs(owner, query):
        assert owner == 'alice' and '最新' in query
        return [
            {'url': 'https://www.xiaohongshu.com/explore/same', 'title': '同名', 'match_text': '张三 某大学。'},
            {'url': 'https://www.xiaohongshu.com/explore/match', 'title': '有效',
             'match_text': '示例大学示例学院张三老师招生。'},
        ]

    async def quota(owner, query):
        raise XhsSearchUnavailable('UPSTREAM_RATE_LIMITED', [])

    monkeypatch.setattr('baoyan.modules.information_search.xhs_queue.search_xhs', search_xhs)
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100, owner_active=lambda _: True)
    evidence, = store.list('alice')[0]['evidence']
    assert evidence['title'] == '有效'
    assert task_store.list('alice') == []
    with closing(sqlite3.connect(task_store.path)) as db:
        assert db.execute('SELECT count(*) FROM research_tasks').fetchone() == (0,)
    monkeypatch.setattr('baoyan.modules.information_search.xhs_queue.search_xhs', quota)
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100 + INTERVAL_SECONDS,
            owner_active=lambda _: True)
    assert store.list('alice')[0]['error'] == 'UPSTREAM_RATE_LIMITED'
    assert store.list('alice')[0]['enabled'] == 0


def test_scheduler_registers_real_huey_periodic_task(tmp_path):
    huey, _ = build_queue(Settings(data_dir=tmp_path, api_key='x' * 32))
    names = [task.name for task in huey.read_periodic(datetime(2026, 11, 22, 10, 7))]
    assert 'baoyan.information_search.follows' in names


def test_follow_shares_capacity_with_already_queued_user_searches(tmp_path, monkeypatch, task_store):
    store = Store(tmp_path / 'follows.db')
    criteria = {'name': '张三', 'school': '示例大学', 'department': '示例学院'}
    identifier = store.add('alice', 'xiaohongshu', 'mentor', '导师', criteria)
    monkeypatch.setattr('baoyan.modules.information_search.follows.time.time', lambda: 100)
    store.toggle('alice', identifier, True)
    task_store.create(ResearchRequest(mode='collect', keywords=['先前检索一']), 'alice', 'prior-1')
    task_store.create(ResearchRequest(mode='collect', keywords=['先前检索二']), 'alice', 'prior-2')
    run_due(store, task_store=task_store, xhs_enabled=True, clock=lambda: 100, owner_active=lambda _: True)
    remaining = task_store.list('alice')
    assert len(remaining) == 2 and all(task.status == 'queued' for task in remaining)
    follow, = store.list('alice')
    assert follow['enabled'] == 1 and follow['error'] == 'FOLLOW_SOURCE_BUSY'
    assert follow['due'] == 100 + BUSY_RETRY_SECONDS
    assert follow['last_checked'] is None and follow['evidence'] == []
