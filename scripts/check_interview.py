"""Disposable-account HTTPS checks; --model makes one real three-step practice."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import pwd
import re
import secrets
from time import monotonic
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.interview.store import InterviewStore, Conflict
from baoyan.modules.interview.schemas import Start
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore
from check_materials import profile

ORIGIN = 'https://yanluai.cn'
HEADERS = {'Origin': ORIGIN, 'X-Workspace-Client': 'web'}
BASE = '/web-api/interview'


async def run(with_model, track):
    if os.geteuid() != 0: raise RuntimeError('Run as the project deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1); os.environ[key.strip()] = value
    user = pwd.getpwnam('yanluai')
    os.initgroups(user.pw_name, user.pw_gid); os.setgid(user.pw_gid); os.setuid(user.pw_uid)
    accounts = Accounts(AccountSettings.from_env())
    root = Path(os.environ['XHS_APP_DATA_DIR'])
    store = InterviewStore(root / 'interview.sqlite3')
    profiles = ProfileStore(root / 'profile-intake.sqlite3')
    materials = MaterialStore(root / 'materials')
    identities = [(uuid4(), f'interview-smoke-{uuid4().hex}@example.com', secrets.token_urlsafe(32)) for _ in range(2)]
    owners = [str(row[0]) for row in identities]
    result = None
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier, email, password in identities:
                    session.add(User(id=identifier, email=email, display_name='合成面试部署验收', hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN, headers=HEADERS, timeout=30) as client:
                async def login(index):
                    response = await client.post('/web-api/auth/login', data={'username': identities[index][1], 'password': identities[index][2]})
                    assert response.status_code == 204, 'Synthetic login failed'
                async def write_action(identifier, row, action):
                    response = await client.post(f'{BASE}/sessions/{identifier}/{action}', json={'request_id': str(uuid4()), 'expected_revision': row['revision']})
                    assert response.status_code in (200, 202), f'Action {action} HTTP{response.status_code}'
                    return response.json()
                async def wait(identifier):
                    deadline = monotonic() + 200
                    while monotonic() < deadline:
                        response = await client.get(f'{BASE}/sessions/{identifier}')
                        assert response.status_code == 200
                        row = response.json()
                        if row['status'] not in ('queued', 'generating'):
                            if row['status'] == 'error': print(json.dumps({'failed_session': row}, ensure_ascii=False), flush=True)
                            return row
                        await asyncio.sleep(2)
                    raise AssertionError('Interview did not leave active state in time')
                await login(0)
                assert (await client.get('/interview')).status_code == 200
                caps = await client.get(BASE + '/capabilities')
                assert caps.status_code == 200 and caps.headers['cache-control'] == 'no-store'
                confirmed = await client.post('/web-api/profile-intake/confirm', json={'student_profile': profile(), 'expected_revision': 0, 'request_id': str(uuid4()), 'confirmed': True, 'data_processing_consent': True})
                assert confirmed.status_code == 200
                doc = await client.post('/web-api/materials/documents', json={'kind': 'resume', 'title': '合成面试简历', 'body': '合成验收：本人负责基线实验和结果核对，尚未验证跨场景泛化；没有提供获奖或论文。'})
                assert doc.status_code == 201
                source = doc.json()
                body = {'profile_revision': 1, 'request_id': str(uuid4()), 'max_questions': 2, 'track': track, 'target': '合成验收：练习说明本人研究贡献、方法选择和局限，不补造结果。', 'material_id': source['id']}
                if with_model:
                    assert caps.json()['ready'], 'Model configuration unavailable'
                    started = await client.post(BASE + '/sessions', json=body)
                    assert started.status_code == 202
                    identifier = started.json()['id']
                    assert (await client.post(BASE + '/sessions', json=body)).json()['id'] == identifier
                    await client.patch('/web-api/materials/documents/' + source['id'], json={'expected_revision': 1, 'title': source['title'], 'body': '这段新增内容不应进入已固定的面试快照。'})
                    row = await wait(identifier)
                    assert row['status'] == 'ready' and row['material']['revision'] == 1
                    assert any(f['id'] == 'M1' and f['text'] == source['body'] for f in row['evidence'])
                    assert not any('这段新增内容' in f['text'] for f in row['evidence'])
                    row = await write_action(identifier, row, 'pause'); assert row['status'] == 'paused'
                    row = await write_action(identifier, row, 'resume'); assert row['status'] == 'ready'
                    prompts = []
                    for number in (1, 2):
                        prompt = row['rounds'][-1]['question']['prompt']; prompts.append(prompt)
                        if track == 'english': assert len(re.findall(r'[A-Za-z]', prompt)) >= 20, 'English track prompt is not English'
                        answer = ('My own contribution was organizing synthetic data, running the baseline, and checking the results. I have not verified generalization across settings, and I have not provided a publication or an award. I would next document the sampling process and compare an alternative baseline.' if track == 'english' else '本人负责合成数据整理、基线实验和结果核对。我还没有验证跨场景泛化，也没有提供论文或获奖情况。当前结论限于已比较的设置，下一步会记录取样过程，并比较另一种基线。')
                        payload = {'request_id': str(uuid4()), 'expected_revision': row['revision'], 'question_number': number, 'text': answer}
                        accepted = await client.post(f'{BASE}/sessions/{identifier}/answers', json=payload)
                        assert accepted.status_code == 202
                        assert accepted.json()['rounds'][-1]['answer'] == answer
                        replay = await client.post(f'{BASE}/sessions/{identifier}/answers', json=payload)
                        assert replay.status_code == 202 and replay.json()['id'] == identifier
                        row = await wait(identifier)
                        assert row['status'] == ('completed' if number == 2 else 'ready'), 'Model interview step did not complete'
                        for criterion in row['rounds'][number-1]['feedback']['criteria']:
                            assert re.sub(r'\s+', '', criterion['quote']) in re.sub(r'\s+', '', answer), 'Feedback quote not in actual answer'
                    assert prompts[0] != prompts[1] and row['report']['answer_refs']
                    assert row['model_requests'] == 3, 'Replay caused repeated model attempts'
                    result = row
                else:
                    saved, _ = store.create(owners[0], Start.model_validate(body), confirmed.json(), source)
                    identifier = saved['id']
                    row = await write_action(identifier, saved, 'cancel')
                    assert row['status'] == 'cancelled' and row['model_requests'] == 0
                history = (await client.get(BASE + '/sessions')).json()
                assert history[0]['id'] == identifier and 'rounds' not in history[0]
                await login(1)
                assert (await client.get(BASE + '/sessions')).json() == []
                assert (await client.get(f'{BASE}/sessions/{identifier}')).status_code == 404
                for action in ('answers', 'finish', 'pause', 'resume', 'retry', 'cancel'):
                    payload = {'request_id': str(uuid4()), 'expected_revision': row['revision']}
                    if action == 'answers': payload.update(question_number=1, text='不应写入其他账号的回答。')
                    assert (await client.post(f'{BASE}/sessions/{identifier}/{action}', json=payload)).status_code == 404
                client.cookies.clear(); assert (await client.get(BASE + '/sessions')).status_code == 401
                print(json.dumps({'interview_cloud_smoke': 'passed', 'synthetic_only': True, 'account_isolation': True, 'track': track, 'real_model': with_model, 'session': result}, ensure_ascii=False), flush=True)
        finally:
            # Never delete an active command out from under the worker.
            for owner in owners:
                for row in store.list(owner):
                    if row['status'] in ('queued', 'generating') and not row['cancel_requested']:
                        from baoyan.modules.interview.schemas import Action
                        try: store.state(owner, row['id'], Action(request_id=uuid4(), expected_revision=row['revision']), 'cancel')
                        except Conflict: pass  # A completing worker can advance this synthetic session.
            deadline = monotonic() + 95
            while any(r['status'] in ('queued', 'generating') for o in owners for r in store.list(o)) and monotonic() < deadline:
                await asyncio.sleep(2)
            retained = []
            for owner in owners:
                if any(r['status'] in ('queued', 'generating') for r in store.list(owner)):
                    retained.append(owner); continue
                with store.db() as db:
                    db.execute('DELETE FROM interview_commands WHERE owner=?', (owner,))
                    db.execute('DELETE FROM interview_sessions WHERE owner=?', (owner,))
                for document in materials.list(owner): materials.delete(owner, document.id)
                with profiles.connection() as db:
                    for table in ('profiles', 'drafts', 'questionnaire_drafts', 'assist_calls'):
                        db.execute('DELETE FROM ' + table + ' WHERE owner=?', (owner,))
            async with accounts.sessions() as session:
                for identifier, _, _ in identities:
                    if str(identifier) not in retained:
                        await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                        await session.execute(delete(User).where(User.id == identifier))
                await session.commit()
            if retained: print(json.dumps({'cleanup_pending_for_synthetic': retained}), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', action='store_true')
    parser.add_argument('--track', choices=['research', 'english', 'foundations', 'comprehensive'], default='research')
    args = parser.parse_args()
    asyncio.run(run(args.model, args.track))
