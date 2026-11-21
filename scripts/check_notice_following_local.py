"""Real local HTTP/Huey/official-source/model acceptance with disposable accounts.

Run from repository root using backend/.venv/Scripts/python.exe.
Credentials are read from .env and never included in the report.
"""
import argparse
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import secrets
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time
from uuid import uuid4

import httpx2 as httpx
import uvicorn
from fastapi_users.password import PasswordHelper

from baoyan.accounts import AccountSettings, User
from baoyan.jobs import build_queue
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import dump
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from baoyan.web_sources import NativeSettings, WebError

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_TARGETS = [
    {'school': '华东理工大学', 'department': '化工学院',
     'source_url': 'https://hgxy.ecust.edu.cn/2026/0907/c14589a193138/page.htm'},
    {'school': '华东理工大学', 'department': '材料科学与工程学院'},
    {'school': '复旦大学', 'department': '化学系'},
]


def load_model_env(path):
    """Read only model settings, without executing or expanding file contents."""
    allowed = {'MODEL_PROVIDER', 'MODEL_API_BASE', 'MODEL_API_KEY', 'MODEL_NAME',
               'MODEL_THINKING', 'DEEPSEEK_API_KEY', 'DEEPSEEK_MODEL'}
    if path.exists():
        for line in path.read_text(encoding='utf-8-sig').splitlines():
            key, sep, value = line.partition('=')
            if sep and key.strip() in allowed:
                value = value.strip()
                if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
                    value = value[1:-1]
                if value: os.environ[key.strip()] = value
    return NativeSettings.from_env()


def check(response, expected=200):
    if response.status_code != expected:
        raise AssertionError(f'HTTP {response.status_code}: {response.request.url.path}')
    return response.json() if expected != 204 else None


def run(args, report):
    origin = f'http://127.0.0.1:{args.port}'
    headers = {'Origin': origin, 'X-Workspace-Client': 'web'}
    targets = json.loads(args.targets.read_text(encoding='utf-8-sig')) if args.targets else DEFAULT_TARGETS
    payload = following.FollowWrite(expected_revision=0, enabled=True, entry_year=args.entry_year, targets=targets)
    identities = [(uuid4(), f'following-live-{uuid4().hex}@example.com', secrets.token_urlsafe(24)) for _ in range(2)]
    with TemporaryDirectory(prefix='following-live-', dir=ROOT/'var') as temporary:
        folder = Path(temporary)
        state_settings = Settings(folder/'state', secrets.token_urlsafe(32), collection_enabled=False)
        state_settings.data_dir.mkdir()
        queue, enqueue = build_queue(state_settings)
        noop = lambda _: None
        app = create_web_app(state_settings,
            account_settings=AccountSettings(folder/'accounts', public_origin=origin, registration_mode='closed', mail_backend='disabled'),
            frontend_dir=ROOT/'frontend/dist', enqueue=enqueue, notice_enqueue=queue.notice_enqueue,
            discovery_enqueue=noop, interview_enqueue=noop, reading_enqueue=noop,
            outreach_enqueue=noop, revision_enqueue=noop)
        original = app.router.lifespan_context

        @asynccontextmanager
        async def lifespan(application):
            async with original(application):
                async with application.state.accounts.sessions() as session:
                    for identifier, email, password in identities:
                        session.add(User(id=identifier, email=email, display_name='真实官网验收临时账号',
                            hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True))
                    await session.commit()
                yield

        app.router.lifespan_context = lifespan
        stop = Event()
        worker_errors = []

        def consume():
            try:
                while not stop.is_set():
                    task = queue.dequeue()
                    if task is None:
                        stop.wait(.1)
                    else:
                        try: queue.execute(task)
                        except Exception: worker_errors.append('WORKER_EXECUTION_FAILED')
            finally:
                queue.storage.close()

        server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=args.port, log_level='warning', access_log=False))
        server_thread = Thread(target=server.run, daemon=True)
        worker_thread = Thread(target=consume, daemon=True)
        store = app.state.notices
        owner = str(identities[0][0])
        started = time.monotonic()
        try:
            server_thread.start()
            while not server.started:
                if not server_thread.is_alive() or time.monotonic()-started > 30:
                    raise RuntimeError('LOCAL_SERVER_START_FAILED')
                time.sleep(.1)
            worker_thread.start()
            with httpx.Client(base_url=origin, headers=headers, timeout=30) as client:
                def login(index):
                    check(client.post('/web-api/auth/login', data={'username': identities[index][1], 'password': identities[index][2]}), 204)

                def get(path): return check(client.get('/web-api/notices'+path))

                def wait_round():
                    deadline = time.monotonic()+args.timeout
                    while time.monotonic() < deadline:
                        state = get('/following')
                        if not state['running']: return state
                        stop.wait(2)
                    raise AssertionError('FOLLOWING_ROUND_TIMEOUT')

                login(0)
                assert client.get('/notices').status_code == 200, 'FRONTEND_NOT_SERVED'
                assert get('/capabilities')['ready'], 'MODEL_NOT_CONFIGURED'
                check(client.put('/web-api/notices/following', json=payload.model_dump(mode='json')))
                check(client.post('/web-api/notices/following/check'))
                baseline = wait_round()
                report['baseline'] = baseline
                report['baseline_jobs'] = get('/jobs')
                report['baseline_feed'] = get('/following/feed')
                assert report['baseline_feed']['total'] == 0, 'BASELINE_FLOODED_FEED'
                jobs = store.jobs(owner)
                assert baseline['checked'] == len(targets), 'COLLEGE_CHAIN_INCOMPLETE'
                assert any(j['usage']['search_requests'] for j in jobs), 'REAL_SEARCH_NOT_CALLED'
                assert any(j['usage']['model_requests'] for j in jobs), 'REAL_MODEL_NOT_CALLED'
                successful_targets = [t for t in baseline['targets'] if t['last_success_at']]
                report['baseline_successful_targets'] = len(successful_targets)
                report['baseline_failed_targets'] = len(baseline['targets']) - len(successful_targets)
                if not successful_targets:
                    raise AssertionError('NO_COLLEGE_COMPLETED')
                record_id = next((j['notice_ids'][0] for j in jobs if j['notice_ids']), None)
                assert record_id, 'NO_REAL_NOTICE_EXTRACTED'
                record = store.notice(owner, record_id)

                # An official site cannot be made to publish during this test.
                # Replay ONE genuinely read notice as absent from this temporary
                # account's previous cache. No webpage or model output is faked.
                report['incremental_fixture'] = {'mode': 'controlled_previous_cache_gap',
                    'notice_id': record_id, 'url': record['source']['url'],
                    'explanation': '仅删除临时账号的一条已读官网缓存，复用首次真实任务中的检查条件和上次成功时间，验证补充发现通知。不是学校现场发布新公告。'}
                with store.db() as db:
                    db.execute('BEGIN IMMEDIATE')
                    db.execute('DELETE FROM notice_versions WHERE owner=? AND id=?', (owner, record_id))
                    db.execute('DELETE FROM notices WHERE owner=? AND id=?', (owner, record_id))
                    private = json.loads(db.execute('SELECT body FROM notice_follows WHERE owner=?', (owner,)).fetchone()[0])
                    # Skip the 10 minute interval only for this disposable account.
                    private['last_attempt_at'] = (datetime.now(timezone.utc)-timedelta(minutes=11)).isoformat()
                    following.save_db(db, owner, private)
                check(client.post('/web-api/notices/following/check'))
                report['incremental'] = wait_round()
                report['incremental_jobs'] = get('/jobs')
                feed = get('/following/feed')
                report['incremental_feed'] = feed
                assert feed['total'] and feed['unread'], 'INCREMENTAL_FEED_EMPTY'
                chosen = next((item for item in feed['items'] if item['notice']['source']['url'] == record['source']['url']), None)
                assert chosen, 'REPLAYED_NOTICE_NOT_REDISCOVERED'
                identifier = chosen['notice']['id']
                check(client.get(f'/web-api/notices/records/{identifier}'))
                check(client.post(f'/web-api/notices/records/{identifier}/read'), 204)
                assert not get(f'/records/{identifier}')['unread'], 'READ_NOT_PERSISTED'
                before = len(get('/jobs'))
                check(client.post('/web-api/notices/following/check'))
                assert len(get('/jobs')) == before, 'REPEAT_CHECK_CREATED_JOB'
                check(client.post('/web-api/auth/logout'), 204)
                login(0)
                assert not get(f'/records/{identifier}')['unread'], 'READ_LOST_ON_LOGIN'
                check(client.post('/web-api/auth/logout'), 204)
                login(1)
                assert get('/following')['revision'] == 0 and get('/following/feed')['total'] == 0, 'ACCOUNT_ISOLATION_FAILED'
                assert client.get(f'/web-api/notices/records/{identifier}').status_code == 404
                report['checks'] = {'real_http_cookie_login': True, 'real_huey_queue': True,
                    'real_official_search_read_model': True, 'baseline': True, 'incremental_controlled_replay': True,
                    'read_persistence': True, 'duplicate_check': True, 'account_isolation': True,
                    'browser_ticker': 'not exercised by this HTTP script; see prior synthetic browser verification'}
                assert not worker_errors, 'WORKER_FAILED'
                report['status'] = 'passed' if not report['baseline_failed_targets'] else 'passed_with_source_failures'
        finally:
            report['jobs'] = [j for j in store.jobs(owner)] if server.started else []
            # Report public summaries only; raw internal state is not exported.
            from baoyan.modules.official_notices.store import public_job
            report['jobs'] = [public_job(j).model_dump(mode='json') for j in report['jobs']]
            report['usage'] = {k: sum(j['usage'].get(k, 0) for j in report['jobs'])
                for k in ('search_requests', 'fetch_requests', 'model_requests', 'total_tokens')}
            report['elapsed_seconds'] = round(time.monotonic()-started, 1)
            stop.set()
            cleanup_deadline = time.monotonic()+430
            while worker_thread.is_alive() and time.monotonic() < cleanup_deadline:
                worker_thread.join(timeout=1)
            server.should_exit = True
            server_thread.join(timeout=15)
            queue.storage.close()
            assert not worker_thread.is_alive() and not server_thread.is_alive(), 'CLEANUP_THREADS_ACTIVE'
    report['temporary_accounts_database_cleaned'] = True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, default=ROOT/'.env')
    parser.add_argument('--targets', type=Path, help='JSON array of 3-7 official follow targets')
    parser.add_argument('--entry-year', type=int, default=2027)
    parser.add_argument('--port', type=int, default=18135)
    parser.add_argument('--timeout', type=int, default=1500, help='Maximum seconds per college round')
    parser.add_argument('--preflight', action='store_true', help='Validate settings without any API calls')
    parser.add_argument('--report', type=Path, default=ROOT/'var/following-live/report.json')
    args = parser.parse_args()
    report = {'status': 'not_started', 'real_model': True, 'started_at': datetime.now(timezone.utc).isoformat()}
    try:
        settings = load_model_env(args.env_file)
        report['model'] = settings.model
        if args.preflight:
            print(json.dumps({'configured': True, 'model': settings.model, 'api_calls': 0})); return 0
        report['status'] = 'running'
        run(args, report)
    except WebError as error:
        report.update(status='blocked', error=error.code)
    except Exception as error:
        # Avoid exception reprs from transports which may contain auth headers.
        report.update(status='failed', error=str(error) if isinstance(error, AssertionError) else type(error).__name__)
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: report[k] for k in ('status', 'error', 'usage') if k in report}, ensure_ascii=False))
    return 0 if report['status'] in ('passed', 'passed_with_source_failures') else 2


if __name__ == '__main__': raise SystemExit(main())
