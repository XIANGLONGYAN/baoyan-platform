"""Synthetic public search index and real per-owner, scheduled delivery."""
import json
import time
from datetime import datetime, timedelta, timezone

import pytest

from baoyan.modules.information_search import follow_runner as runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError


BIZ = 'synthetic01'
OLD = 'https://mp.weixin.qq.com/s?__biz=synthetic01&mid=1&idx=1'
NEW = 'https://mp.weixin.qq.com/s?__biz=synthetic01&mid=2&idx=1'
SHORT = 'https://mp.weixin.qq.com/s/archived'
START = int(datetime(2026, 12, 1, 1, tzinfo=timezone(timedelta(hours=8))).timestamp())


@pytest.mark.parametrize('scenario', ['old', 'stored_long', 'stored_short', 'fresh', 'blocked',
                                      'secondary_blocked', 'other_owner', 'quota', 'stored_outage',
                                      'stored_foreign', 'split_topic'])
def test_unlisted_scheduled_check_looks_beyond_old_index_result(tmp_path, monkeypatch, scenario):
    now = [START]
    monkeypatch.setattr(time, 'time', lambda: now[0])
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', '{}')
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    store = Store(tmp_path / 'follow.db')
    criteria = {'name': '合成号', 'publisher_id': BIZ, 'unlisted_publisher': True,
                'publisher_topics': ['材料']}
    seed = (json.dumps([BIZ, '1', '1']), '旧文', SHORT if scenario == 'stored_short' else OLD, '历史文章')
    if scenario == 'other_owner':
        store.add('bob', 'wechat', 'biz:' + BIZ, '合成号', criteria, enabled=False, seed=seed)
    store.add('alice', 'wechat', 'biz:' + BIZ, '合成号', criteria,
              enabled=True, recurring_on_create=True, seed=seed if scenario.startswith('stored') else None)
    queries, reads = [], []

    async def search(_self, query):
        queries.append(query)
        if '最新文章' in query:
            return [{'title': '文章', 'url': NEW if scenario == 'fresh' else OLD}]
        assert '2026年12月' in query and '合成号' in query and '材料' in query
        if scenario == 'quota':
            raise WebError('MODEL_QUOTA_OR_AUTH')
        if scenario == 'stored_outage':
            raise TimeoutError
        if scenario == 'stored_foreign':
            return [{'title': '同名异号', 'url': NEW.replace(BIZ, 'synthetic02')}]
        return [{'title': '重复', 'url': OLD + '&sn=abc'}, {'title': '新文', 'url': NEW}]

    def read(url, **_options):
        reads.append(url)
        if scenario == 'blocked' or scenario == 'secondary_blocked' and url == NEW:
            raise WebError('VERIFICATION_REQUIRED')
        mid = '2' if url == NEW else '1'
        title, text = ('人才选材', '料想会有变化') if scenario == 'split_topic' else ('材料研究', '正文')
        return dict(title=title, text=text, publisher='合成号', publisher_id=BIZ,
                    publisher_alias='', article_key=(BIZ, mid, '1'),
                    published_at=START + 1 if mid == '2' else 1636539851)

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    now[0] += 60

    def tick():
        assert runner.run_due(store, task_store=None, xhs_enabled=False, wechat_only=True,
                              owner_active=lambda owner: owner == 'alice', clock=lambda: now[0])
        with store.database() as db:
            return [tuple(row) for row in db.execute('SELECT owner,url FROM wechat_inbox')]

    inbox = tick()
    follow, = store.list('alice')
    if scenario == 'split_topic':
        assert reads == [OLD, NEW] and not inbox and follow['recurring_enabled']
    elif scenario in {'stored_outage', 'stored_foreign'}:
        assert not reads and not inbox
        assert follow['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE' and follow['recurring_enabled']
    elif scenario == 'quota':
        assert follow['error'] == 'MODEL_QUOTA_OR_AUTH' and not inbox and reads == [OLD]
    elif 'blocked' in scenario:
        assert follow['verification']['url'] == (OLD if scenario == 'blocked' else NEW)
        assert len(queries) == (1 if scenario == 'blocked' else 2) and not inbox
    else:
        assert inbox == [('alice', NEW)]
        assert len(queries) == (1 if scenario == 'fresh' else 2)
        assert reads == ([OLD, NEW] if scenario in {'old', 'other_owner'} else [NEW])
        now[0] = follow['due']
        reads.clear()
        assert tick() == inbox
        if scenario == 'fresh':
            # The second tick is the first time the dated index was needed.
            assert reads == [OLD + '&sn=abc']
            reads.clear()
            now[0] = store.list('alice')[0]['due']
            assert tick() == inbox
        assert not reads and not store.list('alice')[0]['error']


@pytest.mark.asyncio
@pytest.mark.parametrize('challenge_on', ['reviewed_page', 'index'])
async def test_scheduled_check_keeps_challenge_even_with_verified_history(monkeypatch, challenge_on):
    monkeypatch.setattr(runner, 'publisher_public_pages', lambda: {BIZ: [{}]})
    monkeypatch.setattr(runner, 'public_source_article_links', lambda pages, *, skip_keys=(): {OLD: None})
    hit = ws.WeChatHit(title='旧文', url=OLD, publisher='合成号', read_status='readable')
    hit._published_at, hit._publisher_id, hit._article_key = START - 10, BIZ, (BIZ, '1', '1')
    challenge = ws.WeChatHit(title='验证', url=NEW, read_status='verification_required')
    calls = []

    async def search(_query, **kwargs):
        origin = 'reviewed_page' if kwargs.get('direct_urls') else 'index'
        calls.append(origin)
        assert calls.count(origin) == 1
        return ws.WeChatResults(items=[hit, challenge] if origin == challenge_on else [hit])

    monkeypatch.setattr(runner, 'search_wechat', search)
    result = await runner.search_unlisted_publisher(
        {'name': '合成号', 'publisher_id': BIZ, 'follow_started_at': START},
        {'publisher_id': BIZ}, checked_at=START + 60,
    )
    assert calls == (['reviewed_page'] if challenge_on == 'reviewed_page' else ['reviewed_page', 'index'])
    assert runner.wechat_check_error(result.items) == 'VERIFICATION_REQUIRED'
