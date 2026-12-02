from uuid import uuid4

import pytest

from test_web import HEADERS, web

BASE = '/web-api/notices/following'


def target(school, department, source_url=''):
    return {'school': school, 'department': department, 'source_url': source_url}


def test_following_accepts_one_target_saves_progress_and_is_owner_private(web, monkeypatch):
    client, _, _, _, account_dir, user = web
    queued = []
    from baoyan import jobs
    monkeypatch.setattr(jobs, 'build_queue', lambda _: (type('Queue', (), {'notice_enqueue': queued.append})(), None))
    assert client.get(BASE, headers=HEADERS).status_code == 200
    short = {'expected_revision': 0, 'enabled': True, 'entry_year': 2027, 'targets': [{'school':'合成大学'}]}
    assert client.put(BASE, json=short, headers=HEADERS).status_code == 200
    body = {**short, 'expected_revision':1, 'targets': short['targets'] + [target('第二大学','第二学院'), target('第三大学', '第三学院', 'https://third.edu.cn/admission')]}
    saved = client.put(BASE, json=body, headers=HEADERS)
    assert saved.status_code == 200, saved.text
    state = saved.json(); assert state['revision'] == 2 and len(state['targets']) == 3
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
        published=instant.date()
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
                    if task.name == 'baoyan.notices.dispatch')
    dispatch = f.dispatch_due
    clock = instant
    monkeypatch.setattr(f, 'dispatch_due', lambda store, enqueue: dispatch(store, enqueue, instant=clock))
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
