"""Disposable-account HTTPS application workflow; no model or external messages."""
import asyncio
from datetime import datetime, timezone, timedelta
import json
import os
from pathlib import Path
import pwd
import secrets
from uuid import uuid4
from zoneinfo import ZoneInfo

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.applications.store import ApplicationStore
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore
from check_materials import profile

ORIGIN = 'https://yanluai.cn'
HEADERS = {'Origin': ORIGIN, 'X-Workspace-Client': 'web'}
BASE = '/web-api/applications'


async def run():
    if os.geteuid() != 0: raise RuntimeError('Run as the project deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            key, value = line.split('=', 1); os.environ[key.strip()] = value
    user = pwd.getpwnam('yanluai')
    os.initgroups(user.pw_name, user.pw_gid); os.setgid(user.pw_gid); os.setuid(user.pw_uid)
    accounts = Accounts(AccountSettings.from_env())
    root = Path(os.environ['XHS_APP_DATA_DIR'])
    store = ApplicationStore(root / 'applications.sqlite3')
    materials = MaterialStore(root / 'materials'); profiles = ProfileStore(root / 'profile-intake.sqlite3')
    identities = [(uuid4(), f'applications-smoke-{uuid4().hex}@example.com', secrets.token_urlsafe(32)) for _ in range(2)]
    owners = [str(row[0]) for row in identities]
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier, email, password in identities:
                    session.add(User(id=identifier, email=email, display_name='合成申请部署验收', hashed_password=PasswordHelper().hash(password), is_active=True, is_verified=True, is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN, headers=HEADERS, timeout=30) as client:
                async def login(index):
                    response = await client.post('/web-api/auth/login', data={'username': identities[index][1], 'password': identities[index][2]})
                    assert response.status_code == 204, 'Synthetic login failed'
                async def create(data):
                    body = {'request_id': str(uuid4()), 'data': data}
                    response = await client.post(BASE + '/projects', json=body)
                    assert response.status_code == 201, f'Create HTTP{response.status_code}'
                    return response.json(), body
                async def edit(row, **changes):
                    body = {'request_id': str(uuid4()), 'expected_revision': row['revision'], 'data': {**row['data'], **changes}}
                    response = await client.patch(f"{BASE}/projects/{row['id']}", json=body)
                    assert response.status_code == 200, f'Edit HTTP{response.status_code}'
                    return response.json(), body
                await login(0)
                assert (await client.get('/applications')).status_code == 200
                confirmed = await client.post('/web-api/profile-intake/confirm', json={'student_profile': profile(), 'expected_revision': 0, 'request_id': str(uuid4()), 'confirmed': True, 'data_processing_consent': True})
                assert confirmed.status_code == 200
                doc_response = await client.post('/web-api/materials/documents', json={'kind': 'resume', 'title': '合成申请简历', 'body': '合成原始版本：本人负责资料核对。'})
                assert doc_response.status_code == 201
                doc = doc_response.json()
                due = (datetime.now(timezone.utc) + timedelta(hours=1)).astimezone(ZoneInfo('Asia/Shanghai')).isoformat()
                row, initial = await create({'school': '合成东湖大学', 'department': '合成院系', 'program': '合成申请测试', 'profile_revision': 1, 'deadline': due, 'source_url': 'https://example.com/synthetic-notice',
                    'checklist': [{'id': str(uuid4()), 'title': '个人简历', 'done': True, 'material_id': doc['id']}],
                    'contacts': [{'id': str(uuid4()), 'kind': 'draft', 'person': '合成联系人', 'note': '仅记录准备状态，未实际发送邮件。'}]})
                identifier = row['id']
                assert row['profile_hash'] == confirmed.json()['profile_hash']
                assert row['material_refs'][0]['revision'] == 1 and datetime.fromisoformat(row['data']['deadline']).utcoffset() == timedelta(hours=8)
                assert (await client.post(BASE + '/projects', json=initial)).json() == row
                await client.patch('/web-api/materials/documents/' + doc['id'], json={'expected_revision': 1, 'title': doc['title'], 'body': '合成后续材料版本，不应进入旧关联。'})
                assert (await client.get(f'{BASE}/projects/{identifier}')).json()['material_refs'][0]['revision'] == 1
                original_export = await client.get(f"/web-api/materials/documents/{doc['id']}/export/txt?revision=1")
                assert original_export.status_code == 200 and '合成原始版本' in original_export.text
                reminder_response = await client.get(BASE + '/reminders?horizon_days=7&include_dismissed=false')
                assert reminder_response.status_code == 200 and reminder_response.headers['cache-control'] == 'no-store'
                alert = reminder_response.json()['items'][0]
                assert alert['kind'] == 'application'
                assert (await client.post(BASE + '/reminders/' + alert['id'] + '/dismiss')).status_code == 204
                assert (await client.get(BASE + '/reminders')).json()['items'] == []
                assert (await client.post(BASE + '/reminders/' + alert['id'] + '/restore')).status_code == 204
                original = row
                changed_due = (datetime.fromisoformat(due) + timedelta(hours=1)).isoformat()
                row, changed = await edit(row, deadline=changed_due, notes='合成更新：已核对下一步材料。')
                assert (await client.patch(f'{BASE}/projects/{identifier}', json=changed)).json() == row
                stale = {**changed, 'request_id': str(uuid4())}
                assert (await client.patch(f'{BASE}/projects/{identifier}', json=stale)).status_code == 409
                assert (await client.get(f'{BASE}/projects/{identifier}/versions/1')).json() == original
                next_alert = (await client.get(BASE + '/reminders')).json()['items'][0]
                assert next_alert['id'] != alert['id']
                row, _ = await edit(row, stage='offer', offer={'degree': '学术硕士', 'mentor': '合成导师', 'location': '上海', 'confirm_by': changed_due, 'conditions': '以真实学校通知为准，本条为合成测试。'})
                other, _ = await create({'school': '合成清源大学', 'stage': 'offer', 'offer': {'degree': '专业硕士', 'location': '北京'}})
                compared = await client.get(f"{BASE}/compare?ids={identifier}&ids={other['id']}")
                assert compared.status_code == 200 and len(compared.json()['projects']) == 2
                row, _ = await edit(row, archived=True)
                assert (await client.get(BASE + '/projects?scope=active')).json()['total'] == 1
                assert (await client.get(BASE + '/projects?scope=archived')).json()['total'] == 1
                assert (await client.get(BASE + '/reminders')).json()['items'] == []
                row, _ = await edit(row, archived=False)
                assert (await client.get(BASE + '/projects?scope=all&query=合成&limit=1&offset=1')).json()['total'] == 2
                row, _ = await edit(row, **original['data'])
                assert row['revision'] == 6 and row['data'] == original['data']
                assert [v['revision'] for v in (await client.get(f'{BASE}/projects/{identifier}/versions?before=5')).json()] == [4, 3, 2, 1]
                await login(1)
                assert (await client.get(BASE + '/projects')).json()['total'] == 0
                assert (await client.get(BASE + '/reminders')).json()['items'] == []
                for path in (f'/projects/{identifier}', f'/projects/{identifier}/versions', f'/projects/{identifier}/versions/1'):
                    assert (await client.get(BASE + path, headers={'X-User-Id': owners[0]})).status_code == 404
                assert (await client.post(BASE + '/reminders/' + alert['id'] + '/dismiss')).status_code == 404
                owned, _ = await create({'school': '第二账号自有合成项目', 'offer': {'degree': '合成'}})
                assert (await client.get(f"{BASE}/compare?ids={identifier}&ids={owned['id']}")).status_code == 404
                assert (await client.post(BASE + '/projects', json={'request_id': str(uuid4()), 'data': {'school': '不能借用', 'checklist': [{'id': str(uuid4()), 'title': '外部材料', 'material_id': doc['id']}]}})).status_code == 404
                assert (await client.patch(f'{BASE}/projects/{identifier}', json={'request_id': str(uuid4()), 'expected_revision': row['revision'], 'data': row['data']})).status_code == 404
                client.cookies.clear(); assert (await client.get(BASE + '/projects')).status_code == 401
                print(json.dumps({'applications_cloud_smoke': 'passed', 'synthetic_only': True, 'account_isolation': True, 'versions_verified': 6, 'material_pin': True, 'reminders': True, 'timezone': 'Asia/Shanghai', 'offer_comparison': True, 'model_requests': 0}, ensure_ascii=False), flush=True)
        finally:
            for owner in owners:
                with store.db() as db:
                    for table in ('application_projects', 'application_versions', 'application_requests', 'application_dismissals'):
                        db.execute('DELETE FROM ' + table + ' WHERE owner=?', (owner,))
                for document in materials.list(owner): materials.delete(owner, document.id)
                with profiles.connection() as db:
                    for table in ('profiles', 'drafts', 'questionnaire_drafts', 'assist_calls'):
                        db.execute('DELETE FROM ' + table + ' WHERE owner=?', (owner,))
            async with accounts.sessions() as session:
                for identifier, _, _ in identities:
                    await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                    await session.execute(delete(User).where(User.id == identifier))
                await session.commit()


if __name__ == '__main__': asyncio.run(run())
