from uuid import uuid4

import pytest

from test_web import HEADERS, web

BASE = '/web-api/notices/following'


def target(school, department, source_url=''):
    return {'school': school, 'department': department, 'source_url': source_url}


def test_following_requires_three_targets_saves_progress_and_is_owner_private(web, monkeypatch):
    client, _, _, _, account_dir, user = web
    queued = []
    from baoyan import jobs
    monkeypatch.setattr(jobs, 'build_queue', lambda _: (type('Queue', (), {'notice_enqueue': queued.append})(), None))
    assert client.get(BASE, headers=HEADERS).status_code == 200
    short = {'expected_revision': 0, 'enabled': True, 'entry_year': 2027, 'targets': [target('合成大学', '合成学院'), target('第二大学', '第二学院')]}
    assert client.put(BASE, json=short, headers=HEADERS).status_code == 422
    body = {**short, 'targets': short['targets'] + [target('第三大学', '第三学院', 'https://third.edu.cn/admission')]} 
    saved = client.put(BASE, json=body, headers=HEADERS)
    assert saved.status_code == 200, saved.text
    state = saved.json(); assert state['revision'] == 1 and len(state['targets']) == 3
    checked = client.post(BASE + '/check', headers=HEADERS)
    assert checked.status_code == 409  # no model/search configuration in this offline fixture
    # Save remains available and stale revisions cannot overwrite targets.
    assert client.put(BASE, json={**body, 'expected_revision': 0}, headers=HEADERS).status_code == 409
    client.post('/web-api/auth/logout', headers=HEADERS)
    from test_web import signup
    signup(client, account_dir, 'following-second@example.com')
    assert client.get(BASE, headers=HEADERS).json()['revision'] == 0
    assert client.get(BASE + '/feed', headers=HEADERS).json() == {'items': [], 'unread': 0, 'total': 0}


def test_following_accepts_seven_distinct_targets_and_rejects_duplicate_or_bad_source(web):
    client, _, _, _, _, _ = web
    targets = [target(f'大学{i}', f'学院{i}') for i in range(7)]
    body = {'expected_revision': 0, 'enabled': False, 'entry_year': 2028, 'targets': targets}
    saved = client.put(BASE, json=body, headers=HEADERS)
    assert saved.status_code == 200 and len(saved.json()['targets']) == 7
    assert client.put(BASE, json={**body, 'targets': targets + [target('第八大学', '第八学院')]}, headers=HEADERS).status_code == 422
    duplicate = {**body, 'targets': targets[:6] + [targets[0]]}
    assert client.put(BASE, json=duplicate, headers=HEADERS).status_code == 422
    bad = {**body, 'expected_revision': 1, 'targets': targets[:2] + [target('其他大学', '其他学院', 'https://example.com/private')]}
    assert client.put(BASE, json=bad, headers=HEADERS).status_code == 422


def configured_store(tmp_path):
    from baoyan.modules.official_notices.store import NoticeStore
    from baoyan.modules.official_notices.following import FollowWrite, save
    store=NoticeStore(tmp_path/'official-notices.sqlite3');store.init()
    save(store,'one',FollowWrite(expected_revision=0,enabled=True,entry_year=2027,
         targets=[target('合成大学',f'学院{i}') for i in range(3)]))
    return store


def test_real_worker_chains_baseline_incremental_updates_read_state_and_retry(tmp_path,monkeypatch):
    from datetime import datetime, timezone, timedelta
    from baoyan.jobs import build_queue
    from baoyan.modules.xiaohongshu.settings import Settings
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import source, data, TEXT
    store=configured_store(tmp_path)
    monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    cycle=0
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    state = f.read(store, 'one')
    f.save(store, 'one', f.FollowWrite(expected_revision=state['revision'], periodic=True,
           entry_year=state['entry_year'], targets=[
               {key: target[key] for key in ('school','department','source_url')} for target in state['targets']
           ]))

    def engine(job,db):
        department=job['_follow']['department']
        page=source(TEXT+'\n'+department)
        page['url']=f'https://synthetic.edu.cn/{department}/'+('new' if cycle and department=='学院1' else 'notice')
        if cycle and department=='学院0':page=source(TEXT.replace('25日','26日')+'\n'+department)|{'url':page['url']}
        published=instant.astimezone(f.SHANGHAI).date()
        quote=f'发布时间：{published.year}年{published.month}月{published.day}日'
        if cycle and department=='学院1':
            page=source(page['text'].replace('发布时间：2026年9月1日',quote))|{'url':page['url']}
        class Web:
            async def search(self,query):return [{'url':page['url'],'title':page['title']}]
            async def read(self,url):
                if cycle==1 and department=='学院2':raise service.WebError('OFFICIAL_CONNECTION_FAILED')
                return page
        async def model(*args):
            notice=data(26 if cycle and department=='学院0' else 25);notice.department=department
            if cycle and department=='学院1':notice.published_on=published;notice.published_quote=quote
            return PageExtraction(notice=notice,follow_refs=[]),{'total_tokens':10},'synthetic'
        async def collect():
            await service.run(job,db,web=Web(),model=model)
            if department == '\u5b66\u96621':
                job['warnings'].append('PAGE_BUDGET_LIMITED_COVERAGE')
        return collect()

    original=service.execute
    monkeypatch.setattr(service,'execute',lambda identifier,db:original(identifier,db,engine=engine))
    queue,_=build_queue(Settings(tmp_path,'synthetic-only'))
    instant=datetime.now(timezone.utc)
    schedule = next(task for task in queue.read_periodic(instant.replace(minute=10))
                    if task.name == 'baoyan.notices.colleges')
    dispatch = f.dispatch_due
    clock = instant
    monkeypatch.setattr(f, 'dispatch_due', lambda store, enqueue, **kw: dispatch(store, enqueue, instant=clock, **kw))
    queue.execute(schedule)
    queue.execute(schedule)
    assert queue.pending_count() == 1
    assert f.start(store,'one',instant=instant)[1] is None
    for _ in range(3):
        task=queue.dequeue();assert task is not None;queue.execute(task)
    state=f.read(store,'one')
    assert state['checked']==3 and not state['running'] and queue.dequeue() is None
    assert all(t['last_success_at'] for t in state['targets'])
    baseline=[t['last_success_at'] for t in state['targets']]
    assert f.feed(store,'one').total==0
    assert f.start(store,'one',instant=instant+timedelta(minutes=5))[1] is None
    for record in store.jobs('one'):
        assert record.get('_follow') and record['status']=='succeeded'
        assert f.finish(store,record) is None  # duplicate delivery cannot dispatch twice
    with store.db() as db:
        ids=[row[0] for row in db.execute('SELECT id FROM notices')]
    for notice_id in ids:store.read_notice('one',notice_id)
    cycle=1
    clock = instant + timedelta(hours=24)
    queue.execute(schedule)
    for _ in range(3):queue.execute(queue.dequeue())
    state=f.read(store,'one');news=f.feed(store,'one')
    assert not state['running'] and state['checked']==3 and state['last_error']=='FOLLOW_SOME_FAILED'
    assert state['targets'][0]['last_success_at']!=baseline[0]
    assert state['targets'][2]['last_success_at']==baseline[2]
    assert state['targets'][2]['last_error']=='OFFICIAL_CONNECTION_FAILED'
    assert {item.kind for item in news.items}=={'updated','new'} and news.unread==2
    updated = next(item.notice for item in news.items if item.kind == 'updated')
    assert updated.revision == 2 and updated.data.deadline_date.day == 26
    assert 'deadline_date' in updated.changed_fields
    for item in news.items:store.read_notice('one',str(item.notice.id))
    assert f.feed(store,'one').unread==0 and f.feed(store,'two').total==0
    cycle=2
    clock = instant + timedelta(hours=48)
    queue.execute(schedule)
    for _ in range(3):queue.execute(queue.dequeue())
    assert f.read(store,'one')['last_error'] is None
    assert f.feed(store,'one').total==2 and f.feed(store,'one').unread==0


def test_failed_dispatch_is_visible_and_never_moves_success_time(tmp_path):
    from baoyan.modules.official_notices import following as f
    store=configured_store(tmp_path)
    _,identifier=f.start(store,'one')
    assert f.finish(store,store.get(identifier)) is None  # active jobs cannot be finalized
    def unavailable(_):raise RuntimeError('offline queue')
    f.enqueue_check(store,identifier,unavailable)
    state=f.read(store,'one')
    assert not state['running'] and state['last_error']=='QUEUE_UNAVAILABLE'
    assert all(t['last_success_at'] is None for t in state['targets'])
    assert store.get(identifier)['status']=='interrupted'


def test_periodic_dispatch_retries_failed_enqueue_and_compares_absolute_times(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from baoyan.modules.official_notices import following as f, store as storage

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path/'notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系'))
    initial = datetime(2026, 12, 11, 4, tzinfo=timezone.utc)
    state = f.read(store, 'one')
    state['last_attempt_at'] = initial.astimezone(f.SHANGHAI).isoformat()
    with store.db() as db:
        f.save_db(db, 'one', state)

    def unavailable(_):
        raise RuntimeError('offline')

    def due(instant, enqueue):
        return f.dispatch_due(store, enqueue, instant=instant, owner_active=lambda _: True)

    instant = initial + timedelta(days=1)
    assert due(instant - timedelta(microseconds=1), unavailable) is None
    failed = due(instant, unavailable)
    assert failed and store.get(failed)['status'] == 'interrupted'
    assert f.finish(store, store.get(failed)) is None
    assert not f.read(store, 'one')['checked']
    queued = []
    next_tick = instant + timedelta(minutes=5)
    retry = due(next_tick, queued.append)
    assert retry and queued == [retry]
    assert due(next_tick, queued.append) is None
    assert queued == [retry]

    def accepted_then_raised(identifier):
        assert store.claim(identifier)
        raise RuntimeError('lost acknowledgement')
    f.enqueue_check(store, retry, accepted_then_raised)
    assert store.get(retry)['status'] == 'running'
    assert f.read(store, 'one')['running']


def test_interrupted_periodic_job_resumes_once_and_keeps_college_progress(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from baoyan.modules.official_notices import following as f

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = configured_store(tmp_path)
    state = f.read(store, 'one')
    state['periodic'] = True
    with store.db() as db:
        f.save_db(db, 'one', state)
    instant = datetime.now(timezone.utc)
    _, first = f.start(store, 'one', instant=instant, background=True)
    job = store.claim(first)
    job.update(status='succeeded', _state={'sources':{'test':{}}})
    store.save(job)
    second = f.finish(store, job)
    assert second
    assert f.read(store, 'one')['checked'] == 1
    pending = store.get(second)
    pending['_follow']['retry_details'] = ['https://synthetic.edu.cn/notice/earlier-miss']
    store.save(pending)

    def unavailable(_):
        raise RuntimeError('offline')

    f.enqueue_check(store, second, unavailable)
    queued = []
    retry = f.dispatch_due(store, queued.append, instant=instant+timedelta(minutes=5), owner_active=lambda _: True)
    assert retry and queued == [retry]
    assert store.get(retry)['_follow']['target_id'] == state['targets'][1]['id']
    assert store.get(retry)['_follow']['retry_details'] == pending['_follow']['retry_details']
    job = store.claim(retry)
    job['_state']['processed'] = ['https://synthetic.edu.cn/notice']
    store.save(job)
    assert store.recover() == 1
    assert store.queued_ids() == [retry]
    assert store.recover() == 0
    assert store.claim(retry)['_state']['processed'] == ['https://synthetic.edu.cn/notice']
    assert store.recover() == 1
    assert store.queued_ids() == []  # repeated crashes cannot start a worker restart loop
    assert store.get(retry)['status'] == 'interrupted'
    final = f.read(store, 'one')
    assert final['checked'] == 1 and not final['running']
    assert final['last_error'] == 'NOTICE_INTERRUPTED'
    assert final['targets'][0]['last_success_at'] and not final['targets'][1]['last_success_at']


def test_restart_finishes_saved_periodic_result_once_and_continues_next_school(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from baoyan.modules.official_notices import following as f, service
    from baoyan.modules.official_notices.store import NoticeStore
    from test_official_notices import source, data, TEXT

    store = configured_store(tmp_path)
    state = f.read(store, 'one')
    state['periodic'] = True
    state['targets'][0]['last_success_at'] = (datetime.now(timezone.utc) - timedelta(days=1)).isoformat()
    with store.db() as db:
        f.save_db(db, 'one', state)
    monkeypatch.setattr('baoyan.accounts.can_run_background_job', lambda owner: owner == 'one')
    _, first = f.start(store, 'one', background=True)

    async def engine(job, db):
        notice = data()
        notice.department = '学院0'
        page = source(TEXT + '\n学院0')
        record, changed = db.upsert('one', page, notice, [], None)
        job['_state']['sources'] = {page['url']: page}
        job['notice_ids'].append(record['id'])
        job['trace'].append(dict(step='saved', changed=changed, notice_id=record['id'], revision=record['revision']))

    # The old worker exits after saving the result, before calling finish().
    service.execute(first, store, engine=engine)
    assert store.get(first)['status'] == 'succeeded' and f.feed(store, 'one').total == 0
    store = NoticeStore(store.path)
    store.init()
    store.recover()
    second, = store.queued_ids()
    assert store.get(second)['_follow']['target_id'] == state['targets'][1]['id']
    assert f.read(store, 'one')['checked'] == 1
    assert f.feed(store, 'one').unread == 1 and f.feed(store, 'two').total == 0
    assert f.finish(store, store.get(first)) is None
    store.recover()
    assert store.queued_ids() == [second] and f.feed(store, 'one').total == 1
    # A second crash in the same gap at the last school must close the batch.
    for index in (1, 2):
        current, = store.queued_ids()
        job = store.claim(current)
        assert job['_follow']['target_id'] == state['targets'][index]['id']
        job.update(status='partial', _state={'sources': {'test': {}}})
        store.save(job)
        store.recover()
    assert not store.queued_ids()
    final = f.read(store, 'one')
    assert final['checked'] == 3 and not final['running']


def test_restart_cannot_finish_for_revoked_owner_or_advance_their_next_school(tmp_path, monkeypatch):
    from baoyan.modules.official_notices import following as f

    store = configured_store(tmp_path)
    state = f.read(store, 'one')
    state['periodic'] = True
    with store.db() as db:
        f.save_db(db, 'one', state)
    _, first = f.start(store, 'one', background=True)
    job = store.claim(first)
    job.update(status='succeeded', _state={'sources': {'test': {}}})
    store.save(job)
    monkeypatch.setattr('baoyan.accounts.can_run_background_job', lambda owner: False)
    store.recover()
    final = f.read(store, 'one')
    assert not final['running'] and final['last_error'] == 'FOLLOW_OWNER_INACTIVE'
    assert not final['checked'] and not final['targets'][0]['last_success_at']
    assert f.finish(store, job) is None
    assert not store.queued_ids()


def test_recovered_periodic_check_revalidates_owner_before_reading(tmp_path, monkeypatch):
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage

    store = storage.NoticeStore(tmp_path/'notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系'))
    _, identifier = f.start(store, 'one', background=True)
    assert store.claim(identifier)
    assert store.recover() == 1
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda _: False)
    service.execute(identifier, store, engine=lambda *_: pytest.fail('inactive account accessed website'))
    job = store.get(identifier)
    assert job['error'] == 'FOLLOW_OWNER_INACTIVE'
    assert f.finish(store, job) is None
    assert not f.read(store, 'one')['running']
    assert not f.feed(store, 'one').items


@pytest.mark.parametrize('cached', [True, False])
@pytest.mark.parametrize('reported', ['新材料学院', '材料学院'])
def test_college_name_cannot_match_suffix_of_different_department(tmp_path, monkeypatch, cached, reported):
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import data, source, Web

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path/'notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='材料学院'))
    title = '合成大学新材料学院2027年研究生招生计划'
    notice = data()
    notice.department = reported
    notice.title = title
    notice.identity_evidence = [title]
    if cached:
        store.upsert('one', source(title), notice, [], None)

    async def model(*_):
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    _, identifier = f.start(store, 'one')
    service.execute(identifier, store, engine=lambda j, db: service.run(j, db, web=Web(title), model=model))
    job = store.get(identifier)
    assert not job['notice_ids']
    assert job['usage']['model_requests'] == (0 if cached else 1)
    assert 'TARGET_DEPARTMENT_MISMATCH' in job['warnings']
    f.finish(store, job)
    assert not f.read(store, 'one')['targets'][0]['last_success_at']


def test_college_alias_requires_explicit_equivalence_in_this_notice():
    from baoyan.modules.official_notices import service

    full = '材料科学与工程学院'
    follow = dict(school='合成大学', department=full)
    short = dict(school='合成大学', department='材料学院')
    assert not service.follow_mismatch(follow, follow, '合成大学材料科学与工程学院2027年招生简章')
    assert not service.follow_mismatch(follow, short, '合成大学材料科学与工程学院（以下简称“材料学院”）')
    assert service.follow_mismatch(follow, short, '合成大学材料科学与工程学院和材料学院') == 'TARGET_DEPARTMENT_MISMATCH'
    assert not service.department_mentioned('合成大学', '材料学院', '通知公告|合成大学新材料学院')
    assert service.department_mentioned('合成大学', '材料学院', '通知公告|合成大学材料学院')


@pytest.mark.parametrize('cached', [True, False])
def test_follow_rejects_same_department_at_a_different_school_even_when_cached(tmp_path, monkeypatch, cached):
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source, Web

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path/'notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系'))
    text = TEXT.replace('合成大学', '西部合成大学') + '\n合成院系'
    notice = data()
    notice.school = '西部合成大学'
    notice.identity_evidence = [text.splitlines()[0]]
    if cached:
        store.upsert('one', source(text), notice, [], None)

    async def model(*_):
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    _, identifier = f.start(store, 'one')
    service.execute(identifier, store, engine=lambda j, db: service.run(j, db, web=Web(text), model=model))
    job = store.get(identifier)
    assert not job['notice_ids']
    assert job['usage']['model_requests'] == (0 if cached else 1)
    assert 'TARGET_SCHOOL_MISMATCH' in job['warnings']


def test_verified_partial_first_check_enables_delivery_and_retries_missed_detail(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from baoyan.modules.official_notices import following as f, service
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    store = configured_store(tmp_path)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    section_url = 'https://synthetic.edu.cn/notice'
    baseline_url = 'https://synthetic.edu.cn/notice/old'
    missed_url = 'https://synthetic.edu.cn/notice/missed'
    failing_url = 'https://synthetic.edu.cn/notice/unavailable'
    calls = []
    recovery = False
    section = source() | {
        '_discovery': {'kind': 'section', 'identity_text': '合成大学学院0', 'links': [
            {'role': 'detail', 'url': url, 'label': '推免通知'}
            for url in (baseline_url, missed_url, failing_url)
        ]}
    }

    class Web:
        async def search(self, _):
            return [{'url': section_url, 'title': section['title']}]

        async def read(self, url):
            calls.append(url)
            if url == failing_url or (url == missed_url and not recovery):
                raise service.WebError('OFFICIAL_HTTP_ERROR')
            return section if url == section_url else source(TEXT + '\n学院0') | {'url': url}

    async def model(*_):
        notice = data()
        notice.department = '学院0'
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    instant = datetime.now(timezone.utc)
    _, identifier = f.start(store, 'one', instant=instant)
    execute = lambda identifier: service.execute(
        identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
    execute(identifier)
    baseline_next = f.finish(store, store.get(identifier))
    for _ in range(2):
        execute(baseline_next)
        baseline_next = f.finish(store, store.get(baseline_next))
    first = f.read(store, 'one')['targets'][0]
    assert first['last_success_at'] is None and first['last_error'] == 'OFFICIAL_HTTP_ERROR'
    assert f.feed(store, 'one').total == 0

    recovery = True
    for day in (1, 2):
        calls.clear()
        _, identifier = f.start(store, 'one', instant=instant + timedelta(days=day))
        assert store.get(identifier)['_follow']['since']
        for _ in range(3):
            execute(identifier)
            identifier = f.finish(store, store.get(identifier))
        if day == 1:
            assert calls[:2] == [section_url, missed_url]
        assert f.read(store, 'one')['targets'][0]['last_success_at'] is None
        feed = f.feed(store, 'one')
        assert feed.total == 1 and feed.items[0].notice.source.url == missed_url
        assert feed.items[0].kind == 'discovered'


def test_other_college_is_not_saved_and_partial_coverage_does_not_advance(tmp_path,monkeypatch):
    from baoyan.modules.official_notices import following as f, service
    from test_official_notices import Web, model
    store=configured_store(tmp_path);monkeypatch.setenv('DEEPSEEK_API_KEY','synthetic-only')
    _,identifier=f.start(store,'one')
    service.execute(identifier,store,engine=lambda job,db:service.run(job,db,web=Web(),model=model))
    job=store.get(identifier)
    assert 'TARGET_DEPARTMENT_MISMATCH' in job['warnings'] and job['notice_ids']==[]
    f.finish(store,job)
    assert f.read(store,'one')['targets'][0]['last_success_at'] is None


def test_scheduled_check_delivers_new_manually_saved_notice_once(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage
    from test_official_notices import TEXT, data, source

    baseline = datetime(2026, 9, 5, 17, tzinfo=timezone.utc)
    clock = baseline - timedelta(hours=1)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path/'official-notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系'))

    existing = []
    def manually_save(name, published):
        quote = f'发布时间：2026年9月{published.day}日'
        page = source(TEXT.replace('发布时间：2026年9月1日', quote) + '\n合成院系')
        page['url'] = 'https://synthetic.edu.cn/' + name
        notice = data()
        notice.published_on = published
        notice.published_quote = quote
        record, _ = store.upsert('one', page, notice, [], None)
        existing.append(page)
        return record

    local_day = baseline.astimezone(f.SHANGHAI).date()
    manually_save('before-first-check', local_day)

    class Web:
        async def search(self, _):
            return [{'url': page['url'], 'title': page['title']} for page in existing]

        async def read(self, url):
            return next(page for page in existing if page['url'] == url)

    async def model(*_):
        pytest.fail('An identical manually saved official article should reuse its verified extraction.')

    def run_due(*, during_check=None):
        queued = []
        identifier = f.dispatch_due(store, queued.append, instant=clock)
        assert queued == [identifier]
        if during_check:
            during_check()
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        assert f.finish(store, store.get(identifier)) is None

    def save_during_baseline():
        nonlocal clock
        clock += timedelta(seconds=1)
        manually_save('first-check-same-day', local_day)

    clock = baseline
    run_due(during_check=save_during_baseline)
    assert f.feed(store, 'one').total == 0

    clock += timedelta(hours=1)
    manually_save('old-history-saved-later', local_day - timedelta(days=1))
    new = manually_save('new-notice-saved-later', local_day)
    clock = baseline + timedelta(days=1)
    run_due()
    items = f.feed(store, 'one').items
    assert [(str(item.notice.id), item.kind) for item in items] == [(new['id'], 'new')]

    store.read_notice('one', new['id'])
    clock += timedelta(days=1)
    run_due()
    assert f.feed(store, 'one').total == 1
    assert f.feed(store, 'one').unread == 0

    # A manual re-read cannot replace a previously delivered event until its next check.
    clock += timedelta(hours=1)
    updated_page = source(TEXT.replace('25日', '26日') + '\n合成院系') | {'url': new['source']['url']}
    updated, _ = store.upsert('one', updated_page, data(26), [], None)
    assert updated['revision'] == 2
    assert f.feed(store, 'one').items[0].notice.revision == 1
    assert f.feed(store, 'one').unread == 0
    existing[-1] = updated_page
    clock += timedelta(days=1)
    run_due()
    feed = f.feed(store, 'one')
    assert feed.total == feed.unread == 1
    assert feed.items[0].notice.revision == 2 and feed.items[0].kind == 'updated'
    store.read_notice('one', new['id'])
    clock += timedelta(days=1)
    run_due()
    assert f.feed(store, 'one').total == 1 and f.feed(store, 'one').unread == 0


def test_concurrent_save_during_extraction_delivers_new_original_before_it_leaves_index(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    clock = datetime(2026, 9, 5, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path/'official-notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系'))
    pages = {}

    def add_page(name, day):
        quote = f'发布时间：2026年9月{day}日'
        page = source(TEXT.replace('发布时间：2026年9月1日', quote) + '\n合成院系')
        page['url'] += '/' + name
        notice = data()
        notice.published_on = clock.astimezone(f.SHANGHAI).date().replace(day=day)
        notice.published_quote = quote
        pages[page['url']] = (page, notice)
        return page['url']

    class Web:
        async def search(self, _):
            return [{'url': url, 'title': page['title']} for url, (page, _) in pages.items()]

        async def read(self, url):
            return pages[url][0].copy()

    async def model(config, criteria, snapshot, refs, facts):
        page, notice = pages[snapshot['url']]
        # The other worker commits after the lookup and before this worker's upsert.
        _, changed = store.upsert('one', page, notice, [], None)
        assert changed
        return PageExtraction(notice=notice, follow_refs=[]), {'total_tokens':10}, 'synthetic'

    def check():
        queued = []
        identifier = f.dispatch_due(store, queued.append, instant=clock)
        assert queued == [identifier]
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        assert job['status'] == 'succeeded'
        assert all(not step['changed'] for step in job['trace'] if step['step'] == 'saved')
        f.finish(store, job)
        return f.feed(store, 'one')

    add_page('baseline', 6)
    assert check().total == 0
    clock += timedelta(days=1)
    add_page('archived', 2)
    fresh = add_page('new', 7)
    item, = check().items
    assert item.kind == 'new' and item.notice.source.url == fresh
    assert not f.feed(store, 'two').total
    store.read_notice('one', item.notice.id)
    pages.pop(fresh)
    clock += timedelta(days=1)
    feed = check()
    assert feed.total == 1 and feed.unread == 0 and feed.items[0].id == item.id


@pytest.mark.parametrize('seed_old_record', [False, True])
def test_pdf_reextraction_keeps_history_without_duplicate_news(tmp_path, monkeypatch, seed_old_record):
    from datetime import datetime, timedelta, timezone
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    clock = datetime(2026, 9, 5, 17, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path/'official-notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系'))
    page = source(TEXT+'\n合成院系')
    page['text_truncated'] = True
    if seed_old_record:
        store.upsert('one', page, data(), [], None)
    page['_content_fingerprint'] = 'a'*64

    class Web:
        async def search(self, _):
            return [{'url':page['url'], 'title':page['title']}]
        async def read(self, url):
            return page.copy()

    async def model(config, criteria, snapshot, refs, facts):
        assert '_content_fingerprint' not in snapshot
        return PageExtraction(notice=data(),follow_refs=[]), {'total_tokens':10}, 'synthetic'

    def check():
        nonlocal clock
        queued = []
        identifier = f.dispatch_due(store, queued.append, instant=clock)
        assert queued == [identifier]
        service.execute(identifier,store,engine=lambda job, db: service.run(job,db,web=Web(),model=model))
        job = store.get(identifier)
        assert job['status'] == 'succeeded' and job['notice_ids']
        f.finish(store, job)
        clock += timedelta(days=1)
        return store.notice('one', job['notice_ids'][0])

    first = check()
    assert first['revision'] == 1 and '_content_fingerprint' not in first['source']
    page.update(source(page['text']+'\n附件其余四页'))
    assert check()['revision'] == 2
    assert check()['revision'] == 2
    assert f.feed(store,'one').total == 0
    assert store.notice('one',first['id'],revision=1)['source']['text_truncated']
    page.update(source(page['text']+'\n新增面试考场'))
    page['_content_fingerprint'] = 'b'*64
    assert check()['revision'] == 3
    assert [(item.notice.revision, item.kind) for item in f.feed(store,'one').items] == [(3,'updated')]
    store.read_notice('one',first['id'])
    page.update(source(page['text']+'\n另一处补读'))
    assert check()['revision'] == 4
    assert f.feed(store,'one').unread == 0
    assert not store.notice('one', first['id'])['unread']
    assert f.feed(store,'one').items[0].notice.revision == 4
    assert f.feed(store,'one').total == 1 and f.feed(store,'two').total == 0
    page['_content_fingerprint'] = 'c'*64
    assert check()['revision'] == 5  # change after extraction limit
    assert f.feed(store,'one').unread == 1
    assert check()['revision'] == 5
    store.read_notice('one', first['id'])
    page.pop('_content_fingerprint')
    page.update(source(page['text']+'\n缺少指纹时保留更新'))
    assert check()['revision'] == 6
    assert f.feed(store,'one').unread == 1


def test_quota_failure_stops_the_chain_without_moving_baseline(tmp_path):
    from baoyan.modules.official_notices import following as f, service
    store=configured_store(tmp_path);_,identifier=f.start(store,'one')
    async def fail(job,db):raise service.WebError('MODEL_QUOTA_OR_AUTH')
    service.execute(identifier,store,engine=fail)
    assert f.finish(store,store.get(identifier)) is None
    state=f.read(store,'one')
    assert not state['running'] and not state['enabled'] and state['revision']==2 and state['checked']==1 and state['last_error']=='MODEL_QUOTA_OR_AUTH'
    assert all(t['last_success_at'] is None for t in state['targets'])


def test_legacy_login_follow_and_revoked_periodic_follow_do_not_run(tmp_path, monkeypatch):
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service

    store = configured_store(tmp_path)
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    with store.db() as db:
        db.execute("UPDATE notice_follows SET body=json_remove(body, '$.periodic')")
    queued = []
    assert f.dispatch_due(store, queued.append, owner_active=lambda _: True) is None
    assert queued == [] and store.jobs('one') == []

    state = f.read(store, 'one')
    f.save(store, 'one', f.FollowWrite(expected_revision=state['revision'], periodic=True,
           entry_year=state['entry_year'], targets=[
               {key: target[key] for key in ('school','department','source_url')} for target in state['targets']
           ]))
    assert f.dispatch_due(store, queued.append, owner_active=lambda _: False) is None
    identifier = f.dispatch_due(store, queued.append, owner_active=lambda _: True)
    assert queued == [identifier]

    def fail_if_called(*_):
        raise AssertionError('revoked owner must not make requests')

    monkeypatch.setattr(accounts, 'can_run_background_job', lambda _: False)
    service.execute(identifier, store, engine=fail_if_called)
    assert store.get(identifier)['error'] == 'FOLLOW_OWNER_INACTIVE'
    assert f.finish(store, store.get(identifier)) is None
    assert not f.read(store, 'one')['running'] and f.feed(store, 'one').total == 0


@pytest.mark.parametrize("page_kind", ["section", "cached_notice"])
def test_revocation_during_page_read_prevents_all_source_writes(tmp_path, monkeypatch, page_kind):
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service
    from test_official_notices import TEXT, data, source

    store = configured_store(tmp_path)
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-only")
    active = True
    monkeypatch.setattr(accounts, "can_run_background_job", lambda owner: active and owner == "one")
    state = f.read(store, "one")
    f.save(store, "one", f.FollowWrite(expected_revision=state["revision"], periodic=True,
           entry_year=state["entry_year"], targets=[
               {key: target[key] for key in ("school", "department", "source_url")} for target in state["targets"]
           ]))
    school, department = state["targets"][0]["school"], state["targets"][0]["department"]
    page = source(TEXT + "\n" + school + department)
    cached = None
    if page_kind == "section":
        page["_discovery"] = {"kind": "section", "identity_text": school + department, "links": []}
    else:
        notice = data()
        notice.department = department
        cached, _ = store.upsert("one", page, notice, [], None)

    class Web:
        async def search(self, query):
            return [{"url": page["url"], "title": page["title"]}]

        async def read(self, url):
            nonlocal active
            assert active and url == page["url"]
            active = False
            return page

    async def model(*_):
        pytest.fail("Revoked account must not initiate model extraction.")

    queued = []
    identifier = f.dispatch_due(store, queued.append)
    assert queued == [identifier]
    service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
    job = store.get(identifier)
    assert job["error"] == "FOLLOW_OWNER_INACTIVE"
    assert job["_state"]["sources"] == {}
    assert store.sections("one", job["request"]["criteria"]) == []
    assert not any(step["step"] in {"read", "unchanged", "saved"} for step in job["trace"])
    if cached:
        assert store.notice("one", cached["id"])["last_seen_at"] == cached["last_seen_at"]
    assert f.finish(store, job) is None
    assert f.feed(store, "one").total == 0


@pytest.mark.parametrize('mode', ['burst', 'delayed', 'archived', 'reordered', 'cached', 'stable', 'partial_baseline', 'placeholder', 'denied'])
def test_scheduled_index_prioritizes_new_announcements_without_raising_page_limit(tmp_path, monkeypatch, mode):
    from datetime import datetime, timedelta, timezone
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    clock = datetime(2026, 9, 5, 16, 59, tzinfo=timezone.utc)  # September 6 in Shanghai
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path / 'official-notices.sqlite3')
    store.init()
    section = source()['url']
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系', source_url=section))
    original = [f'{section}/base{i}' for i in range(15)]
    incoming = [f'{section}/new{i}' for i in range(12)]
    archived = section + '/archived'
    listing = original
    unavailable = set()
    calls = []
    placeholder = set()
    identity = '合成大学合成院系'

    def article(url):
        day = 5 if url == archived else 7 if url in incoming else 6
        quote = f'发布时间：2026年9月{day}日'
        notice = data()
        notice.published_quote = quote
        notice.published_on = clock.date().replace(day=day)
        return source(TEXT.replace('发布时间：2026年9月1日', quote) + '\n合成院系') | {'url': url}, notice

    class Web:
        async def read(self, url):
            calls.append(url)
            if url in unavailable:
                raise service.WebError('OFFICIAL_HTTP_ERROR')
            if url == section:
                links = [{'role': 'detail', 'url': u, 'label': '报名通知'} for u in listing]
                return source() | {'_discovery': {'kind': 'section', 'identity_text': identity, 'links': links}}
            return article(url)[0]

    async def model(config, criteria, page, refs, facts):
        notice = None if page['url'] in placeholder else article(page['url'])[1]
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    def tick():
        calls.clear()
        queued = []
        identifier = f.dispatch_due(store, queued.append, instant=clock)
        assert identifier and queued == [identifier]
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        if identity == '合成大学合成院系':
            assert job['status'] == 'succeeded'
        assert len(calls) == job['usage']['fetch_requests'] <= 8
        assert f.finish(store, job) is None and not f.feed(store, 'other').total
        return f.feed(store, 'one')

    if mode == 'partial_baseline':
        unavailable.add(original[2])
    assert tick().total == 0
    clock += timedelta(days=1)
    if mode == 'partial_baseline':
        unavailable.clear()
        listing = original[3:]
        feed = tick()
        assert feed.total == 1 and feed.items[0].notice.source.url == original[2]
    elif mode == 'archived':
        listing = [archived] + original
        assert tick().total == 0
    elif mode == 'stable':
        assert tick().total == 0
        assert calls == [section] + original[:7]
    elif mode == 'reordered':
        listing = original[:9] + incoming[:1] + original[9:]
        feed = tick()
        assert feed.total == 1 and feed.items[0].notice.source.url == incoming[0]
        clock += timedelta(days=1)
        listing = original[::-1]
        assert tick().total == 1
    else:
        listing = incoming + original[:3]
        if mode == 'delayed':
            unavailable.add(incoming[1])
        if mode == 'placeholder':
            placeholder.add(incoming[1])
        first = tick()
        assert first.total == first.unread == (6 if unavailable or placeholder else 7)
        if unavailable:
            assert f.read(store, 'one')['targets'][0]['last_error'] == 'OFFICIAL_HTTP_ERROR'
        for item in first.items:
            store.read_notice('one', str(item.notice.id))
        if mode == 'cached':
            store.upsert('one', *article(incoming[-1]), [], None)
        unavailable.clear()
        clock += timedelta(days=1)
        placeholder.clear()
        if mode == 'denied':
            identity = '其他大学其他院系'
            assert tick().total == 7 and calls == [section]
            assert f.read(store, 'one')['targets'][0]['last_error'] == 'SECTION_IDENTITY_UNVERIFIED'
            identity = '合成大学合成院系'
            clock += timedelta(days=1)
        if mode in ('delayed', 'cached', 'placeholder', 'denied'):
            listing = original
        second = tick()
        assert second.total == 12 and second.unread == 12 - first.total
        assert {item.notice.source.url for item in second.items} == set(incoming)
        assert {item.kind for item in second.items} == {'new'}
        for item in second.items:
            store.read_notice('one', str(item.notice.id))
        clock += timedelta(days=1)
        again = tick()
        assert again.total == 12 and not again.unread


def test_follow_entry_year_turns_over_at_shanghai_midnight(monkeypatch):
    from datetime import datetime, timezone
    from baoyan.modules.official_notices import following as f

    class NewYear(datetime):
        @classmethod
        def now(cls, tz=None):
            return cls(2026, 12, 31, 16, 1, tzinfo=timezone.utc).astimezone(tz)

    monkeypatch.setattr(f, 'datetime', NewYear)
    assert f.empty()['entry_year'] == 2028


@pytest.mark.parametrize('mode', ['sustained', 'bad_link', 'restricted', 'retired', 'pause', 'revoked', 'wrong_college',
                                  'empty_shell', 'blocked_shell', 'unavailable_queue', 'other_target'])
def test_scheduled_overflow_runs_once_per_slot_for_approved_section_only(tmp_path, monkeypatch, mode):
    from datetime import datetime, timedelta, timezone
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    clock = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)
    allowed = True
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(f, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: allowed and owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path / 'official-notices.sqlite3')
    store.init()
    section = source()['url']
    target = f.FollowTarget(school='合成大学', department='合成院系', source_url=section)
    f.add_verified(store, 'one', target)
    original = [section + '/base']
    listing = original
    calls = []
    retired = False
    same_college = True
    shell = False
    broken = section + '/bad'
    expected = set()

    class Web:
        async def read(self, url):
            calls.append(url)
            if url == section:
                real_url = 'https://other.edu.cn/list' if retired else url
                links = [{'role': 'detail', 'url': u, 'label': '报名通知'} for u in listing]
                identity = '合成大学合成院系' if same_college else '别的大学合成院系'
                kind = 'unknown' if shell and mode == 'empty_shell' else 'section'
                warnings = ['OFFICIAL_ACCESS_RESTRICTED'] if shell and mode == 'blocked_shell' else []
                return source() | {'url': real_url, '_discovery': {
                    'kind': kind, 'identity_text': identity, 'links': links, 'warnings': warnings}}
            if url == broken:
                raise service.WebError('OFFICIAL_ACCESS_RESTRICTED' if mode == 'restricted' else 'OFFICIAL_HTTP_ERROR')
            return source(TEXT + '\n合成院系') | {'url': url}

    async def model(config, criteria, page, refs, facts):
        notice = data()
        notice.published_on = None
        notice.published_quote = None
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    def tick(*, dispatch=True, revoke=False):
        nonlocal allowed
        calls.clear()
        queued = []
        identifier = f.dispatch_due(store, queued.append, instant=clock)
        if not dispatch:
            assert identifier is None and not queued
            return
        assert identifier and queued == [identifier]
        if revoke:
            allowed = False
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        assert len(calls) == job['usage']['fetch_requests'] <= 8
        assert f.finish(store, job) is None
        assert not f.feed(store, 'other').total
        return f.read(store, 'one')

    tick()
    for day in range(1, 5 if mode in ('sustained', 'bad_link') else 2):
        clock = datetime(2026, 9, 1 + day, 4, tzinfo=timezone.utc)
        listing = [f'{section}/d{day}-{i}' for i in range(10)]
        expected.update(listing)
        if mode in ('bad_link', 'restricted'):
            listing.insert(0, broken)
        first = tick()
        slot = first['next_check_at']
        tick(dispatch=False)
        clock += timedelta(minutes=1)
        listing = original
        if mode == 'restricted':
            tick(dispatch=False)
            assert f.read(store, 'one')['targets'][0]['last_error'] == 'OFFICIAL_ACCESS_RESTRICTED'
            return
        if mode == 'pause':
            def pause(enabled):
                state = f.read(store, 'one')
                f.save(store, 'one', f.FollowWrite(expected_revision=state['revision'], targets=[target],
                       entry_year=state['entry_year'], enabled=enabled, periodic=True))
            pause(False)
            tick(dispatch=False)
            pause(True)
            clock += timedelta(days=1)
        if mode == 'retired':
            retired = True
        if mode == 'wrong_college':
            same_college = False
        if mode == 'other_target':
            new_target = f.FollowTarget(school='合成大学', department='合成院系', source_url=section + '/other')
            f.save(store, 'one', f.FollowWrite(expected_revision=first['revision'], targets=[new_target],
                   entry_year=first['entry_year'], enabled=True, periodic=True))
            tick()
            assert calls == [new_target.source_url]
            assert f.feed(store, 'one').total == 7
            return
        if mode == 'unavailable_queue':
            def reject(_):
                raise RuntimeError('queue unavailable')
            f.dispatch_due(store, reject, instant=clock)
            assert f.read(store, 'one')['last_error'] == 'QUEUE_UNAVAILABLE'
            clock += timedelta(minutes=1)
        shell = mode in ('empty_shell', 'blocked_shell')
        state = tick(revoke=mode == 'revoked')
        if mode == 'revoked':
            assert not calls and state['last_error'] == 'FOLLOW_OWNER_INACTIVE'
            tick(dispatch=False)
            allowed = True
        if mode in ('retired', 'wrong_college', 'revoked') or shell:
            if shell:
                assert state['targets'][0]['last_error'] in ('SECTION_IDENTITY_UNVERIFIED', 'OFFICIAL_ACCESS_RESTRICTED')
                shell = False
            if mode != 'revoked':
                assert calls == [section]
            same_college, retired = True, False
            clock += timedelta(days=1)
            state = tick()
        if mode in ('sustained', 'bad_link'):
            assert state['next_check_at'] == slot and len(calls) <= 5
            assert state['last_attempt_at'] == first['last_attempt_at']
            assert state['targets'][0]['last_success_at'] == first['targets'][0]['last_success_at']
        if mode == 'bad_link':
            assert broken not in calls and state['targets'][0]['last_error'] == 'OFFICIAL_HTTP_ERROR'
        feed = f.feed(store, 'one')
        assert {row.notice.source.url for row in feed.items} == expected and feed.unread == 10
        for row in feed.items:
            if row.notice.unread:
                store.read_notice('one', row.notice.id)
        clock += timedelta(minutes=1)
        tick(dispatch=False)


@pytest.mark.parametrize('mode', ['manual', 'resave', 'same_school', 'cross_school', 'restricted'])
def test_scheduled_overflow_survives_intervening_follow_operations(tmp_path, monkeypatch, mode):
    from datetime import datetime, timedelta, timezone
    import baoyan.accounts as accounts
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    clock = datetime(2026, 9, 1, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(f, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path / 'official-notices.sqlite3')
    store.init()
    section = source()['url']
    target = f.FollowTarget(school='合成大学', department='合成院系', source_url=section)
    f.add_verified(store, 'one', target)
    original = [f'{section}/base{i}' for i in range(12)]
    incoming = [f'{section}/new{i}' for i in range(10)]
    listing = original
    analyzed = []

    class Web:
        async def read(self, url):
            if url == section:
                links = [{'role': 'detail', 'url': u, 'label': '报名通知'} for u in listing]
                return source() | {'_discovery': {
                    'kind': 'section', 'identity_text': '合成大学合成院系', 'links': links}}
            if url in incoming:
                if mode == 'restricted':
                    raise service.WebError('OFFICIAL_ACCESS_RESTRICTED')
                host = 'other.edu.cn' if mode == 'cross_school' else 'graduate.synthetic.edu.cn'
                url = url.replace('synthetic.edu.cn', host)
            return source(TEXT + '\n合成院系') | {'url': url}

    async def model(config, criteria, page, refs, facts):
        analyzed.append(page['url'])
        return PageExtraction(notice=data(), follow_refs=[]), {}, 'synthetic'

    def tick(manual=False):
        identifier = (f.start(store, 'one', instant=clock)[1] if manual else
                      f.dispatch_due(store, lambda _: None, instant=clock))
        assert identifier
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        assert f.finish(store, job) is None
        return job

    tick()
    clock += timedelta(days=1)
    listing = incoming
    analyzed.clear()
    job = tick()
    if mode in ('cross_school', 'restricted'):
        reason = 'OFFICIAL_REDIRECT_BLOCKED' if mode == 'cross_school' else 'OFFICIAL_ACCESS_RESTRICTED'
        assert not analyzed and reason in job['warnings'] and not f.feed(store, 'one').total
        return
    assert f.feed(store, 'one').total == 7
    state = f.read(store, 'one')
    assert state['_overflow']
    listing = original[::-1]
    if mode == 'manual':
        clock += timedelta(minutes=11)
        tick(manual=True)
        assert f.feed(store, 'one').total == 7
    elif mode == 'resave':
        f.save(store, 'one', f.FollowWrite(expected_revision=state['revision'], targets=[target],
               entry_year=state['entry_year'], enabled=True, periodic=True))
    clock += timedelta(minutes=1)
    job = tick()
    assert job['_follow']['overflow'] and job['usage']['fetch_requests'] == 4
    feed = f.feed(store, 'one')
    assert feed.total == feed.unread == 10
    assert {i.notice.source.url for i in feed.items} == {
        u.replace('synthetic.edu.cn', 'graduate.synthetic.edu.cn') for u in incoming}
    assert f.read(store, 'one')['next_check_at'] == state['next_check_at']
    clock += timedelta(minutes=1)
    assert f.dispatch_due(store, lambda _: None, instant=clock) is None
    assert f.feed(store, 'other').total == 0
    if mode == 'same_school':
        analyzed.clear()
        listing = incoming
        clock += timedelta(days=1)
        tick()
        assert not analyzed and f.feed(store, 'one').total == 10


@pytest.mark.parametrize('host,expected', [
    ('grad.zju.edu.cn', 'zju.edu.cn'), ('zju.edu.cn', 'zju.edu.cn'),
    ('mse.sysu.edu.cn', 'sysu.edu.cn'), ('edu.cn', None),
    ('zju.edu.cn.fake.edu.cn', 'fake.edu.cn'), ('zju.edu.cn.invalid', None),
    ('zju.edu.cn:2123', None), ('login@zju.edu.cn', None),
    ('ict.ac.cn', 'ict.ac.cn'), ('cas.cn', None),
])
def test_follow_redirect_scope_is_per_school(host, expected):
    from baoyan.modules.official_notices.follow_index import school_scope
    from baoyan.modules.official_notices.service import DOMAINS
    assert school_scope(f'https://{host}/notice', DOMAINS) == expected


def test_follow_reader_pins_both_static_and_rendered_downloads_to_school(monkeypatch):
    import asyncio
    from baoyan.modules.official_notices import reader
    from baoyan.modules.information_search import browser
    from baoyan.web_sources import WebError, NativeSettings, NativeWeb, official_url
    url = 'https://mse.sysu.edu.cn/notice'
    scopes = []

    def static(target, domains):
        scopes.append(domains)
        assert official_url('https://graduate.sysu.edu.cn/index', domains)
        assert not official_url('https://graduate.xmu.edu.cn/index', domains)
        raise WebError('OFFICIAL_CONTENT_UNAVAILABLE')

    async def render(target, domains):
        scopes.append(domains)
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')

    async def native(*_):
        pytest.fail('A scoped fetch cannot silently delegate redirect checks.')

    monkeypatch.setattr(reader, 'direct_read', static)
    monkeypatch.setattr(browser, '_render', render)
    monkeypatch.setattr(NativeWeb, 'read', native)
    web = reader.NoticeWeb(NativeSettings('synthetic', 'synthetic'), school_scoped=True)
    with pytest.raises(WebError) as error:
        asyncio.run(web.read(url))
    assert error.value.code == 'OFFICIAL_REDIRECT_BLOCKED'
    assert scopes == [('sysu.edu.cn',), ('sysu.edu.cn',)]


def test_manual_college_check_only_requests_details_at_same_institution(tmp_path, monkeypatch):
    from baoyan.modules.official_notices import following as f, service, store as storage
    from baoyan.modules.official_notices.schemas import PageExtraction
    from test_official_notices import TEXT, data, source

    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path / 'official-notices.sqlite3')
    store.init()
    section = source()['url']
    target = f.FollowTarget(school='合成大学', department='合成院系', source_url=section)
    f.add_verified(store, 'one', target)
    alias = 'https://graduate.synthetic.edu.cn/detail'
    calls = []

    class Web:
        async def read(self, url):
            calls.append(url)
            if url == section:
                links = [{'role': 'detail', 'url': child, 'label': '报名通知'}
                         for child in (alias, 'https://other.edu.cn/detail')]
                return source() | {'_discovery': {
                    'kind': 'section', 'identity_text': '合成大学合成院系', 'links': links}}
            return source(TEXT + '\n合成院系') | {'url': url}

    async def model(*_):
        return PageExtraction(notice=data(), follow_refs=[]), {}, 'synthetic'

    _, identifier = f.start(store, 'one')
    service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
    assert calls == [section, alias]
    assert 'OFFICIAL_REDIRECT_BLOCKED' in store.get(identifier)['warnings']
