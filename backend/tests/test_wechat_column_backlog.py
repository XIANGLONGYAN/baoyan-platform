"""Local clocks and synthetic university pages, using the real subscription and inbox stores."""
import json
import multiprocessing
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.web_sources import WebError

PUBLISHER = 'fixture01'
PAGE = 'https://example.edu.cn/list.htm'
BASE = 'https://mp.weixin.qq.com/s/'
START = 1788580800


def active(tmp_path, monkeypatch, *, column, public_only, count, long=False, separate=False, create=True):
    now = [START]
    monkeypatch.setattr(time, 'time', lambda: now[0])
    page = dict(url=PAGE, body_selector='.body', public_only=True)
    if column:
        page['detail_selector'] = '.list a'
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({PUBLISHER: [page]}))
    monkeypatch.setenv('BAOYAN_WECHAT_SELECTED_IDS', '[]')
    monkeypatch.setenv('BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS', '{}')
    reads, index, details = [], [], []
    urls = [f'{BASE}{i}' if not long else f'{BASE[:-1]}?__biz={PUBLISHER}&mid={i}&idx=1' for i in range(1, count+1)]

    def download(url, *args, **kwargs):
        if column and url == PAGE:
            body = '<div class="list">' + ''.join(f'<a href="/d{i}.htm">详情</a>' for i in range(1, 8)) + '</div>'
        else:
            details.append(url)
            selected = urls if not column else urls[int(url[-5])-1::4]
            if column and separate:
                selected = urls[int(url[-5])-1:int(url[-5])]
            body = f'<a href="{BASE}unrelated">侧栏</a><div class="body">'
            body += ''.join(f'<a href="{link}">文章</a>' for link in selected) + '</div>'
        return url, 'text/html', body

    def read(url, **options):
        reads.append(url)
        i = urls.index(url) + 1
        return dict(title=f'文章{i}', text='经独立原文核验的正文', publisher='测试号', publisher_id=PUBLISHER,
                    publisher_alias='', article_key=(PUBLISHER, str(i), '1'), published_at=START + i)

    async def interrupted(*a, **kw):
        index.append(now[0])
        raise WebError('WEB_UNAVAILABLE')

    monkeypatch.setattr(ws, 'download', download)
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    monkeypatch.setattr(follow_runner, '_search_unlisted_original', interrupted)
    path = tmp_path / 'test.db'
    store = Store(path)
    criteria = dict(name='测试号', publisher_id=PUBLISHER, unlisted_publisher=True, public_column_only=public_only)
    if create:
        assert store.add('alice', 'wechat', 'biz:' + PUBLISHER, '测试号', criteria, enabled=True, recurring_on_create=True)
    now[0] += 300

    def tick():
        return follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False, clock=lambda: now[0],
                                     owner_active=lambda user: user == 'alice', wechat_only=True)

    def inbox():
        with store.database() as db:
            assert not db.execute("SELECT 1 FROM wechat_inbox WHERE owner!='alice'").fetchall()
            return [row[0] for row in db.execute("SELECT url FROM wechat_inbox WHERE owner='alice'")]

    return store, now, tick, inbox, urls, reads, index, details


def _restart_stage(path, stage):
    with pytest.MonkeyPatch.context() as patch:
        store, now, tick, inbox, urls, reads, index, pages = active(
            path, patch, column=False, public_only=True, count=6, create=stage == 'start')
        if stage == 'start':
            original = ws.wechat.read_article

            def challenge(url, **kwargs):
                if url == urls[2]:
                    raise WebError('VERIFICATION_REQUIRED')
                return original(url, **kwargs)

            patch.setattr(ws.wechat, 'read_article', challenge)
            assert tick()
            assert reads == urls[:2]
            assert sorted(inbox()) == urls[:2]
        elif stage == 'resume':
            now[0] += 600
            assert not tick()
            follow, = store.list('alice')
            marker = follow['verification']
            assert marker['url'] == urls[2]
            assert store.resume_verification('alice', follow['id'], marker['token']) == 'ok'
            assert not reads and not pages
        else:
            now[0] += 610
            patch.setattr(ws, 'download', lambda *a, **kw: pytest.fail('must resume the saved batch'))
            assert tick()
            assert not tick()
            assert reads == urls[2:]
            assert sorted(inbox()) == urls
            follow, = store.list('alice')
            assert not follow['verification'] and not follow['error']
        assert not index


def test_verified_column_resumes_in_fresh_worker_without_relisting(tmp_path):
    context = multiprocessing.get_context('spawn')
    for stage in ('start', 'resume', 'finish'):
        process = context.Process(target=_restart_stage, args=(tmp_path, stage))
        process.start()
        process.join(timeout=45)
        if process.is_alive():
            process.terminate()
            process.join()
            pytest.fail(f'Worker timed out during {stage}')
        assert process.exitcode == 0, stage


@pytest.mark.parametrize('long', [False, True])
def test_reviewed_batch_survives_two_verifications_and_restart(tmp_path, monkeypatch, long):
    store, now, tick, inbox, urls, reads, index, _ = active(
        tmp_path, monkeypatch, column=False, public_only=True, count=13, long=long)
    original = ws.wechat.read_article
    pending = [urls[1], urls[4]]

    def challenged(url, **kwargs):
        if url in pending:
            raise WebError('VERIFICATION_REQUIRED')
        return original(url, **kwargs)

    monkeypatch.setattr(ws.wechat, 'read_article', challenged)
    for expected in (1, 4):
        assert tick()
        follow, = store.list('alice')
        marker = follow['verification']
        assert marker and marker['url'] == pending[0]
        assert len(inbox()) == expected
        assert not tick()
        now[0] += 600
        pending.pop(0)
        restarted = Store(tmp_path / 'test.db')
        assert restarted.resume_verification('alice', follow['id'], marker['token']) == 'ok'
    for _ in range(4):
        assert tick()
        follow, = store.list('alice')
        assert not follow['verification'] and not follow['error']
        now[0] = follow['due']
    assert sorted(inbox()) == sorted(urls)
    assert sorted(reads) == sorted(urls)
    assert not index


@pytest.mark.parametrize('column,limit', [(False, 6), (True, 4)])
@pytest.mark.parametrize('long', [False, True])
def test_backlog_does_not_stall_behind_prior_batch(tmp_path, monkeypatch, column, limit, long):
    store, now, tick, inbox, urls, reads, index, details = active(
        tmp_path, monkeypatch, column=column, public_only=True, count=2*limit+1, long=long)
    for expected in [limit, limit, 1, 0]:
        reads.clear()
        details.clear()
        assert tick()
        status, = store.list('alice')
        assert not status['error'] and not index
        assert len(details) == (4 if column else 1)
        assert len(reads) == expected
        entries = inbox()
        assert len(entries) == len(set(entries))
        assert not tick()
        now[0] = status['due']
    assert set(inbox()) == set(urls)


@pytest.mark.parametrize('public_only', [True, False])
def test_history_does_not_hide_an_interrupted_secondary_search_or_retry_forever(tmp_path, monkeypatch, public_only):
    store, now, tick, inbox, urls, reads, index, _ = active(
        tmp_path, monkeypatch, column=False, public_only=public_only, count=1)
    assert tick() and inbox() == urls and not index
    now[0] = store.list('alice')[0]['due']
    regular = now[0]
    assert tick() and inbox() == urls and reads == urls
    status, = store.list('alice')
    if public_only:
        assert not index and not status['error']
    else:
        assert status['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE' and status['due'] == regular + 300
        now[0] += 299
        assert not tick()
        now[0] += 1
        assert tick()
        status, = store.list('alice')
        assert index == [regular, regular+300] and status['error'] == 'FOLLOW_TEMPORARILY_UNAVAILABLE'
    assert status['due'] == regular + 86400 and reads == urls and inbox() == urls
    now[0] += 300
    assert not tick()


def test_mixed_pages_do_not_expand_column_cap_or_share_owner_history(monkeypatch):
    old = [BASE + 'old' + str(n) for n in range(6)]
    new = [BASE + 'new' + str(n) for n in range(6)]
    detail = 'https://example.edu.cn/detail.htm'
    fixed = dict(url=PAGE, body_selector='.body')
    column = dict(url='https://example.edu.cn/index.htm', detail_selector='.list a', body_selector='.body')

    def download(url, *args, **kwargs):
        if url == column['url']:
            return url, 'text/html', f'<div class="list"><a href="{detail}">详情</a></div>'
        assert url in (PAGE, detail)
        rows = old if url == PAGE else new
        return url, 'text/html', '<div class="body">' + ''.join(f'<a href="{v}">链接</a>' for v in rows) + '</div>'

    monkeypatch.setattr(ws, 'download', download)
    skip = {json.dumps(ws.article_key(url)) for url in old}
    choices = ws.public_source_article_links([fixed, column], skip_keys=skip)
    assert [url for url in choices if url in new] == new[:4]
    assert list(ws.public_source_article_links([fixed, column])) == old


def test_selected_column_only_advances_after_verified_details(tmp_path, monkeypatch):
    store, now, tick, inbox, urls, reads, index, details = active(
        tmp_path, monkeypatch, column=True, public_only=True, count=7, separate=True)
    for expected_details, new_count in [([1, 2, 3, 4], 4), ([1, 5, 6, 7], 3), ([1, 2, 3, 4], 0)]:
        details.clear()
        reads.clear()
        assert tick() and not index
        assert [int(url[-5]) for url in details] == expected_details
        assert len(reads) == new_count and len(set(inbox())) == len(inbox())
        now[0] = store.list('alice')[0]['due']
    assert set(inbox()) == set(urls)


def test_unverified_page_prevents_advancing_selected_column(tmp_path, monkeypatch):
    store, now, tick, inbox, urls, reads, index, details = active(
        tmp_path, monkeypatch, column=True, public_only=True, count=7, separate=True)
    read = ws.wechat.read_article

    def partial(url, **kwargs):
        item = read(url, **kwargs)
        if url == urls[2]:
            item['published_at'] = now[0] + 100
        return item

    monkeypatch.setattr(ws.wechat, 'read_article', partial)
    assert tick() and not index and len(inbox()) == 3
    first = list(details)
    now[0] = store.list('alice')[0]['due']
    monkeypatch.setattr(ws.wechat, 'read_article', read)
    details.clear()
    assert tick() and not index and first == details and len(inbox()) == 4
    now[0] = store.list('alice')[0]['due']
    assert tick() and not index and len(inbox()) == 7


def test_new_listing_restarts_at_newest_detail(monkeypatch):
    page = dict(url=PAGE, body_selector='.body', public_only=True, detail_selector='.list a')
    body = ''.join(f'<a href="/d{i}.htm">条目</a>' for i in range(1, 8))
    monkeypatch.setattr(ws, 'download', lambda *a, **kw: (PAGE, 'text/html', '<div class="list">'+body+'</div>'))
    progress = {}
    assert [u[-5] for u in ws.public_column_details(page, progress=progress)] == list('1234')
    next_group = {'previous': progress['next']}
    assert [u[-5] for u in ws.public_column_details(page, progress=next_group)] == list('1567')
    body = '<a href="/d0.htm">新</a>' + body
    assert [u[-5] for u in ws.public_column_details(page, progress=next_group)] == list('0123')


@pytest.mark.parametrize('action', ['pause', 'delete', 'restart', 'other_owner'])
def test_public_batch_stops_on_revocation(tmp_path, monkeypatch, action):
    store, _, tick, inbox, _, reads, index, _ = active(
        tmp_path, monkeypatch, column=True, public_only=True, count=7, separate=True)
    row, = store.list('alice')
    read = ws.wechat.read_article

    def during(url, **kwargs):
        result = read(url, **kwargs)
        if len(reads) == 1:
            if action == 'delete':
                assert store.remove('alice', row['id'])
            elif action == 'other_owner':
                assert not store.remove('bob', row['id'])
            else:
                assert store.toggle('alice', row['id'], False)
                if action == 'restart':
                    assert store.toggle('alice', row['id'], True, recurring=True)
        return result

    monkeypatch.setattr(ws.wechat, 'read_article', during)
    assert tick()
    with store.database() as db:
        position = db.execute("SELECT json_extract(criteria, '$.reviewed_detail_position') "
                              "FROM follows WHERE owner='alice'").fetchone()
    assert not index
    assert len(inbox()) == (4 if action == 'other_owner' else 0)
    assert bool(position and position[0]) == (action == 'other_owner')
    assert len(reads) == (4 if action == 'other_owner' else 1)
    if action == 'restart':
        assert tick()
        assert len(inbox()) == 4
