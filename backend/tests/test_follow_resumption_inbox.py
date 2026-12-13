"""Isolated periodic checks with a synthetic clock, SQLite and public-source stubs."""
from datetime import timedelta
import sqlite3
import time

import pytest

from baoyan.modules.information_search import follow_runner
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.modules.official_notices import following as f, service, store as storage
from baoyan.web_sources import WebError
from test_notice_calendar import NOON, configure, finish_check, tick
from test_official_notices import source, data


@pytest.mark.parametrize('failure', ['precheck', 'saved', 'saved_last', 'disabled', 'cancelled', 'changed', 'reordered', 'revoked', 'prior_failed'])
def test_periodic_owner_check_failure_preserves_only_unfinished_targets(tmp_path, monkeypatch, failure):
    import baoyan.accounts as accounts

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    monkeypatch.setattr(f, 'now', lambda: (NOON - timedelta(hours=2)).isoformat())
    db = storage.NoticeStore(tmp_path / 'notices.db')
    db.init()
    configure(db, 'one')
    finish_check(db, tick(db, NOON - timedelta(hours=1)))
    blocked = False

    def permitted(owner):
        assert owner == 'one'
        if blocked:
            raise sqlite3.OperationalError('synthetic account lock')
        return True

    monkeypatch.setattr(accounts, 'can_run_background_job', permitted)
    trial = tick(db, NOON)
    reads = []

    async def extract(job, store):
        target = job['_follow']['department']
        reads.append(target)
        if failure != 'prior_failed' or target != '学院0':
            job['_state']['sources'] = {'source': {}}
        if target == ('学院2' if failure == 'saved_last' else '学院1'):
            record, changed = store.upsert('one', source(), data(), [], None)
            job['notice_ids'].append(record['id'])
            job['trace'].append(dict(step='saved', notice_id=record['id'], revision=record['revision'], changed=changed))

    def execute(identifier):
        service.execute(identifier, db, engine=extract)
        return db.get(identifier)

    trial = f.finish(db, execute(trial))
    if failure == 'saved_last':
        trial = f.finish(db, execute(trial))
    if failure == 'precheck':
        blocked = True
        failed = execute(trial)
        assert failed['error'] == 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
        assert f.finish(db, failed) is None
    else:
        saved = execute(trial)
        assert saved['status'] == 'succeeded'
        blocked = True
        assert not f.start(db, 'one', instant=NOON + timedelta(seconds=5))[1]
        assert f.finish(db, saved) is None
    view = f.read(db, 'one')
    assert not view['running'] and view['last_error'] == 'FOLLOW_ACCOUNT_STATUS_UNAVAILABLE'
    assert not f.feed(db, 'one').total and not f.feed(db, 'other').total
    assert view['checked'] == (2 if failure == 'saved_last' else 1)
    db = storage.NoticeStore(db.path)
    if failure == 'disabled':
        assert not f.dispatch_due(db, pytest.fail, instant=NOON + timedelta(minutes=1), owner_active=lambda _: False)
        assert not f.feed(db, 'one').total
        return
    if failure == 'cancelled':
        configure(db, 'one', periodic=False)
        assert not tick(db, NOON + timedelta(minutes=1), pytest.fail)
        assert not f.feed(db, 'one').total
        return
    if failure == 'changed':
        configure(db, 'one', schedule={'time_of_day': '13:00'})
    if failure == 'reordered':
        configure(db, 'one', targets=[f.FollowTarget(school='合成大学', department=f'学院{i}') for i in (2, 1, 0)])
    if failure == 'revoked':
        monkeypatch.setattr(accounts, 'can_run_background_job', lambda _: False)
        assert not tick(db, NOON + timedelta(minutes=1), pytest.fail)
        assert not f.feed(db, 'one').total and not db.queued_ids()
        assert f.read(db, 'one')['last_error'] == 'FOLLOW_OWNER_INACTIVE'
        return
    if failure != 'precheck':
        assert not tick(db, NOON + timedelta(minutes=1), pytest.fail)
        assert not f.feed(db, 'one').total
    blocked = False
    queued = []
    identifier = tick(db, NOON + timedelta(minutes=2), queued.append)
    assert queued == ([identifier] if identifier else [])
    if failure != 'precheck':
        assert f.feed(db, 'one').total == 1
        assert f.finish(db, saved) is None
    while identifier:
        identifier = f.finish(db, execute(identifier))
    assert reads == ['学院0', '学院1', '学院2']
    assert f.feed(db, 'one').total == 1 and not f.feed(db, 'other').total
    state = f.read(db, 'one')
    assert state['checked'] == 3 and not state['running']
    assert state['last_error'] == ('FOLLOW_SOME_FAILED' if failure == 'prior_failed' else None)
    expected = NOON + (timedelta(hours=1) if failure == 'changed' else timedelta(days=1))
    assert state['next_check_at'] == expected.isoformat()
    assert not tick(db, NOON + timedelta(minutes=3))


@pytest.mark.parametrize('kind', ['undated', 'future', 'mixed_after_verification', 'campus_empty', 'campus_foreign'])
def test_periodic_wechat_does_not_claim_success_when_check_incomplete(tmp_path, monkeypatch, kind):
    now = 1_800_000_000
    monkeypatch.setattr(time, 'time', lambda: now)
    for key, value in [('SELECTED_IDS', '[]'), ('UNIVERSITY_ACCOUNTS', '{}'), ('PUBLIC_SOURCE_PAGES', '{}')]:
        monkeypatch.setenv('BAOYAN_WECHAT_' + key, value)
    monkeypatch.setattr(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test'))
    publisher = 'publisher01'
    path = tmp_path / 'isolated.db'
    store = Store(path)
    campus = kind.startswith('campus_')
    target = 'tju_yz' if campus else 'biz:' + publisher
    criteria = {'account': target} if campus else dict(name='研究速报', publisher_id=publisher, unlisted_publisher=True)
    identifier = store.add('one', 'wechat', target, '研究速报', criteria, enabled=True, recurring_on_create=True)
    urls = [f'https://mp.weixin.qq.com/s/x_{n}' for n in (1, 2)]
    verified = False
    recovered = False
    stamp = now + 5
    reads = []

    async def search(self, query):
        return [] if kind == 'campus_empty' and not recovered else [{'url': url, 'title': '研究'} for url in urls]

    def read(url, **kwargs):
        reads.append(url)
        if kind == 'mixed_after_verification' and not verified:
            raise WebError('VERIFICATION_REQUIRED')
        date = stamp if recovered or url == urls[0] or campus else (now + 1 if kind == 'future' else None)
        return dict(title='推免通知', text='合成正文', publisher='研究速报', publisher_id=publisher,
                    publisher_alias=target if campus and recovered else '',
                    article_key=(publisher, url[-1], '1'), published_at=date)

    monkeypatch.setattr(ws.NativeWeb, 'search', search)
    monkeypatch.setattr(ws.wechat, 'read_article', read)

    def run():
        assert follow_runner.run_due(Store(path), task_store=None, xhs_enabled=False, owner_active=lambda user: user == 'one',
                                     clock=lambda: now, wechat_only=True)
        return Store(path).list('one')[0]

    def inbox():
        with store.database() as db:
            return [(row['owner'], row['url']) for row in db.execute('SELECT owner,url FROM wechat_inbox ORDER BY url')]

    now += 60
    view = run()
    if kind == 'mixed_after_verification':
        token = view['verification']['token']
        assert not inbox() and store.resume_verification('other', identifier, token) == 'missing'
        assert store.resume_verification('one', identifier, token) == 'ok'
        verified = True
        view = run()
    assert not view['verification']
    assert inbox() == ([] if campus else [('one', urls[0])])
    assert view['error'] == ('FOLLOW_NO_VERIFIED_ARTICLES' if campus else 'FOLLOW_PUBLICATION_TIME_UNAVAILABLE')
    assert view['recurring_enabled'] and view['due'] > now
    reads.clear()
    now = view['due']
    recovered = True
    assert not run()['error']
    assert inbox() == [('one', url) for url in urls]
    if not campus:
        assert reads == [urls[1]]
