"""Bounded real-provider acceptance on isolated local HTTP and Huey staging.

Credentials come from --env-file. No production accounts or databases are used.
The recovery fault is injected once at a saved checkpoint after real source
reads. Cancellation follows a real read. Both are labelled controlled faults.
"""
import argparse
import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import secrets
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Event, Thread
import time

import httpx2 as httpx
import uvicorn
from fastapi_users.password import PasswordHelper

from baoyan.accounts import AccountSettings, User
from baoyan.jobs import build_queue
from baoyan.modules.mentor_matching import discovery_engine as engine
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from baoyan.web_sources import NativeSettings, NativeWeb, WebError, official_url
from check_notice_following_local import load_model_env


ROOT = Path(__file__).resolve().parents[1]
BASE = '/web-api/mentor-discovery'
GOAL = '寻找清华大学研究机器学习的导师，读取具体教师官网并给出有原文依据的候选。'
LIMITS = {'jobs': 2, 'model_requests_per_job': 5, 'searches_per_job': 2,
          'reads_per_job': 3, 'auth_probes': 1, 'max_output_tokens_per_model_request': 5000}


def code_hashes():
    paths = subprocess.check_output(
        ['git', 'ls-files', '-z', 'backend', 'frontend', 'scripts', '.github'], cwd=ROOT
    ).decode().split('\0')
    return {path: hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
            for path in paths if path and (ROOT / path).is_file()}


def checked(response, status=200):
    assert response.status_code == status, f'HTTP {response.status_code} at {response.request.url.path}'
    return response.json() if status != 204 else None


def run(args, report, prompts):
    settings = load_model_env(args.env_file)
    report.update(model=settings.model, limits=LIMITS, code_sha256=code_hashes(),
                  scope='Isolated local HTTP/Huey staging with real DeepSeek and official sources')
    report['source_commit'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT).decode().strip()
    # Real invalid-credential response, separate from the controlled recovery fault.
    try:
        asyncio.run(NativeWeb(NativeSettings('synthetic-invalid-acceptance-token', settings.model)).search('machine learning'))
    except WebError as error:
        assert error.code == 'MODEL_QUOTA_OR_AUTH', error.code
        report['real_invalid_credentials'] = error.code
    else:
        raise AssertionError('Invalid credentials unexpectedly accepted')

    state = {'mode': 'recovery', 'injected': False}
    transport = []
    report['provider_calls'] = transport
    original_execute = engine.execute_discovery

    async def monitored(job, store):
        mode = state['mode']

        class ObservedStore:
            def save(self, current):
                store.save(current)
                if mode == 'recovery' and not state['injected'] and current['result']['sources'] and current['stage'] == 'researching':
                    state['injected'] = True
                    raise WebError('MODEL_QUOTA_OR_AUTH')

            def get(self, identifier):
                return store.get(identifier)

        class ObservedWeb(NativeWeb):
            async def post(self, endpoint, payload):
                limit = 2 if endpoint == 'search' else 3
                count = sum(item['job'] == job['id'] and item['endpoint'] == endpoint for item in transport)
                assert count < limit, 'Provider budget exceeded'
                event = {'job': job['id'], 'endpoint': endpoint, 'payload': payload, 'at': datetime.now(timezone.utc).isoformat()}
                transport.append(event)
                result = await super().post(endpoint, payload)
                event['completed'] = True
                return result

            async def read(self, url):
                source = await super().read(url)
                assert official_url(source['url']) and source['text']
                if mode == 'cancel':
                    store.action(job['_owner'], job['id'])
                return source

        async def model(config, messages, *, tools=None):
            captured = {'job': job['id'], 'messages': json.loads(json.dumps(messages)), 'tools': tools}
            prompts.append(captured)
            assert len([item for item in prompts if item['job'] == job['id']]) <= 5
            response = await engine.model_response(config, messages, tools=tools)
            captured['response'] = response.model_dump(mode='json')
            return response

        await engine.discover(job, ObservedStore(), web=ObservedWeb(settings), model=model)

    def observed_execute(identifier, store):
        return original_execute(identifier, store, engine=monitored)

    engine.execute_discovery = observed_execute
    stop = Event()
    server = None
    server_thread = worker_thread = None
    worker_errors = []
    folder_path = None
    try:
        with TemporaryDirectory(prefix='mentor-discovery-live-', dir=ROOT / 'var') as temporary:
            folder = Path(temporary)
            folder_path = folder
            with socket.socket() as listener:
                listener.bind(('127.0.0.1', 0))
                port = listener.getsockname()[1]
            origin = f'http://127.0.0.1:{port}'
            accounts_dir = folder / 'accounts'
            app_settings = Settings(folder / 'state', secrets.token_urlsafe(32), collection_enabled=False)
            app_settings.data_dir.mkdir()
            queue, enqueue = build_queue(app_settings)
            app = create_web_app(app_settings,
                account_settings=AccountSettings(accounts_dir, public_origin=origin, registration_mode='closed', mail_backend='disabled'),
                frontend_dir=ROOT / 'frontend/dist', enqueue=enqueue, discovery_enqueue=queue.discovery_enqueue,
                interview_enqueue=lambda _: None, notice_enqueue=lambda _: None, reading_enqueue=lambda _: None,
                outreach_enqueue=lambda _: None, revision_enqueue=lambda _: None)
            identities = [(f'live-{secrets.token_hex(8)}@example.com', secrets.token_urlsafe(24)) for _ in range(2)]
            original_lifespan = app.router.lifespan_context

            @asynccontextmanager
            async def lifespan(application):
                async with original_lifespan(application):
                    async with application.state.accounts.sessions() as session:
                        for email, password in identities:
                            session.add(User(email=email, display_name='Synthetic acceptance account',
                                hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True))
                        await session.commit()
                    yield

            app.router.lifespan_context = lifespan
            server = uvicorn.Server(uvicorn.Config(app, host='127.0.0.1', port=port, log_level='warning', access_log=False))
            server_thread = Thread(target=server.run, daemon=True)

            def consume():
                try:
                    while not stop.is_set():
                        task = queue.dequeue()
                        if task is None:
                            stop.wait(.1)
                        else:
                            queue.execute(task)
                except Exception as error:
                    worker_errors.append(type(error).__name__)
                finally:
                    queue.storage.close()

            worker_thread = Thread(target=consume, daemon=True)
            store = app.state.discoveries
            try:
                server_thread.start()
                deadline = time.monotonic() + 30
                while not server.started:
                    assert server_thread.is_alive() and time.monotonic() < deadline, 'Staging startup failed'
                    time.sleep(.1)
                worker_thread.start()
                with httpx.Client(base_url=origin, headers={'Origin': origin, 'X-Workspace-Client': 'web'}, timeout=30, trust_env=False) as client:
                    def login(index):
                        email, password = identities[index]
                        checked(client.post('/web-api/auth/login', data={'username': email, 'password': password}), 204)

                    def get(identifier):
                        return checked(client.get(f'{BASE}/jobs/{identifier}'))

                    def wait(identifier):
                        deadline = time.monotonic() + 460
                        while time.monotonic() < deadline:
                            result = get(identifier)
                            if result['status'] not in ('queued', 'running'):
                                return result
                            assert not worker_errors, 'Staging worker failed'
                            time.sleep(1)
                        raise AssertionError('Discovery timeout')

                    login(0)
                    assert client.get('/mentor-discovery').status_code == 200
                    assert checked(client.get(BASE + '/capabilities'))['ready']
                    body = {'profile_revision': None, 'request_id': secrets.token_hex(16), 'question': GOAL,
                            'max_searches': 2, 'max_pages': 3}
                    started = checked(client.post(BASE + '/jobs', json=body), 202)
                    identifier = started['id']
                    replay = checked(client.post(BASE + '/jobs', json=body), 202)
                    assert replay['id'] == identifier
                    failed = wait(identifier)
                    report['failure_checkpoint'] = failed
                    assert failed['status'] == 'failed' and failed['error'] == 'MODEL_QUOTA_OR_AUTH', failed.get('error')
                    assert state['injected'] and failed['can_resume']
                    before = store.get(identifier)['result']['sources']
                    assert before, 'No real sources before controlled failure'
                    calls_before = len(transport)
                    completed_before = {(item['endpoint'], json.dumps(item['payload'], sort_keys=True))
                                        for item in transport if item.get('completed')}
                    checked(client.post(f'{BASE}/jobs/{identifier}/resume'))
                    completed = wait(identifier)
                    report['recovered_job'] = completed
                    assert completed['status'] == 'succeeded' and completed['result']['candidates'], completed.get('error') or completed['status']
                    after = {source['id']: source for source in store.get(identifier)['result']['sources']}
                    assert all(after[source['id']] == source for source in before), 'Resume changed saved source snapshots'
                    repeated = [item for item in transport[calls_before:]
                                if (item['endpoint'], json.dumps(item['payload'], sort_keys=True)) in completed_before]
                    assert not repeated, 'Resume repeated successful paid web calls'
                    usage = completed['result']['usage']
                    assert usage['search_requests'] > 0 and usage['fetch_requests'] > 0
                    snapshots = []
                    for source in completed['result']['sources']:
                        snapshot = checked(client.get(f"{BASE}/jobs/{identifier}/sources/{source['id']}"))
                        assert official_url(snapshot['url']) and snapshot['text']
                        snapshots.append(snapshot)
                    by_id = {source['id']: source for source in snapshots}
                    for candidate in completed['result']['candidates']:
                        quotes = candidate['identity_evidence']
                        assert quotes and all(engine.compact(q['quote']) in engine.compact(by_id[q['source_id']]['text']) for q in quotes)
                        identity = engine.compact(''.join(q['quote'] for q in quotes))
                        assert engine.compact(candidate['name']) in identity and engine.compact(candidate['school']) in identity
                    report['source_snapshots'] = snapshots
                    report['controlled_auth_failure_and_resume'] = {'injected': True, 'source_snapshots_preserved': True, 'repeated_successful_web_calls': 0}

                    state['mode'] = 'cancel'
                    body['request_id'] = secrets.token_hex(16)
                    cancel_id = checked(client.post(BASE + '/jobs', json=body), 202)['id']
                    cancelled = wait(cancel_id)
                    assert cancelled['status'] == 'cancelled' and cancelled['result']['sources'], cancelled.get('error') or cancelled['status']
                    report['cancelled_after_real_read'] = cancelled
                    login(1)
                    assert checked(client.get(BASE + '/jobs')) == []
                    checked(client.get(f'{BASE}/jobs/{identifier}'), 404)
                    checked(client.get(f'{BASE}/jobs/{identifier}/sources/S1'), 404)
                    checked(client.post(f'{BASE}/jobs/{identifier}/cancel'), 404)
                    client.cookies.clear()
                    checked(client.get(BASE + '/jobs'), 401)
                    report['owner_isolation'] = True
                    owner = store.get(identifier)['_owner']
                    assert all(job['status'] not in ('queued', 'running') for job in store.list(owner))
            finally:
                # Only this temporary staging instance and its worker are stopped.
                with store.db() as connection:
                    jobs = [json.loads(row[0]) for row in connection.execute('SELECT body FROM discovery_jobs')]
                for job in jobs:
                    if job['status'] in ('queued', 'running'):
                        store.action(job['_owner'], job['id'])
                stop.set()
                if worker_thread.is_alive():
                    worker_thread.join(timeout=90)
                server.should_exit = True
                server_thread.join(timeout=30)
                queue.storage.close()
                assert not worker_thread.is_alive() and not server_thread.is_alive(), 'Staging processes did not stop'
                assert not worker_errors, 'Staging worker failed'
    finally:
        engine.execute_discovery = original_execute
        report['cleanup'] = {'temporary_directory_removed': folder_path is not None and not folder_path.exists(),
                             'worker_stopped': worker_thread is None or not worker_thread.is_alive(),
                             'http_stopped': server_thread is None or not server_thread.is_alive()}
    assert all(report['cleanup'].values()), 'Incomplete staging cleanup'


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--env-file', type=Path, required=True)
    parser.add_argument('--report', type=Path, default=ROOT / 'var/mentor-discovery-live/report.json')
    parser.add_argument('--verify-evidence', type=Path)
    args = parser.parse_args()
    if args.verify_evidence:
        evidence = json.loads(args.verify_evidence.read_text('utf-8'))
        assert evidence['status'] == 'passed' and evidence['code_sha256'] == code_hashes(), 'Evidence source differs from this checkout'
        print('Evidence matches every tracked backend/frontend/scripts/workflow file in this checkout.')
    else:
        report = {'started_at': datetime.now(timezone.utc).isoformat(), 'status': 'failed'}
        prompts = []
        args.report.parent.mkdir(parents=True, exist_ok=True)
        try:
            run(args, report, prompts)
            report['status'] = 'passed'
        except Exception as error:
            report['error'] = type(error).__name__
            # Assertion messages contain only predefined checks or public service codes.
            if isinstance(error, AssertionError):
                report['detail'] = str(error)
            raise
        finally:
            report['finished_at'] = datetime.now(timezone.utc).isoformat()
            prompt_file = args.report.with_name('prompts.json')
            prompt_file.write_text(json.dumps(prompts, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            report['prompts_sha256'] = hashlib.sha256(prompt_file.read_bytes()).hexdigest()
            args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
            print(json.dumps({'status': report['status'], 'report': str(args.report), 'error': report.get('error')}, ensure_ascii=True))
