"""Disposable-account HTTPS verification. --model makes eight real model calls.

Run as the existing deployment operator on the project server. No user session,
password, model key, or generated real-student material is printed or reused.
"""
import argparse
import asyncio
import hashlib
from io import BytesIO
import json
import os
import pwd
from pathlib import Path
import secrets
from uuid import uuid4

import httpx2 as httpx
from fastapi_users.password import PasswordHelper
from sqlalchemy import delete
from docx import Document
from pptx import Presentation
from pypdf import PdfReader

from baoyan.accounts import Accounts, AccountSettings, User, AccessToken
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.profile_intake.store import ProfileStore

ORIGIN = 'https://yanluai.cn'
HEADERS = {'Origin': ORIGIN, 'X-Workspace-Client': 'web'}
BASE = '/web-api/materials'


def profile():
    return {
        'application': {'progress': ['提前了解与准备']}, 'path': {'accepted_paths': ['学术硕士']},
        'goal': {'goals': ['准备申请材料']},
        'background': {'school': '合成部署大学', 'major': '计算机与交叉研究', 'entry_year': 2028, 'qualification': '尚未确认'},
        'english': {'languages': ['暂无可补充信息']},
        'experience': {'status': '有相关经历或成果', 'manual_story': '合成验收经历：本人负责合成数据整理、基线实验和结果核对；未提供获奖、论文或成绩信息。'},
        'interests': {'clarity': '有大致兴趣', 'custom_topic': '机器学习与数据分析'},
        'methods': {'accepted_methods': ['编程与算法']}, 'transition': {'cross_scope': '接受相近或交叉领域'},
        'career': {'routes': ['尚不确定']}, 'priorities': {'selected': ['研究契合']},
        'location': {'mode': '地区不限'}, 'strategy': {'strategy': '尚不确定'}, 'constraints': {'mode': '暂无限制'},
    }


async def run(with_model):
    if os.geteuid() != 0:
        raise RuntimeError('Run as the project deployment operator')
    for line in Path('/etc/yanluai/workbench.env').read_text().splitlines():
        if '=' in line and not line.lstrip().startswith('#'):
            name, value = line.split('=', 1)
            os.environ[name.strip()] = value
    service_user = pwd.getpwnam('yanluai')
    os.initgroups(service_user.pw_name, service_user.pw_gid)
    os.setgid(service_user.pw_gid)
    os.setuid(service_user.pw_uid)
    accounts = Accounts(AccountSettings.from_env())
    root = Path(os.environ['XHS_APP_DATA_DIR'])
    materials, profiles = MaterialStore(root / 'materials'), ProfileStore(root / 'profile-intake.sqlite3')
    identities = [(uuid4(), f'materials-smoke-{uuid4().hex}@example.com', secrets.token_urlsafe(32)) for _ in range(2)]
    owners = [str(row[0]) for row in identities]
    model_runs = []
    async with accounts.lifespan(None):
        try:
            async with accounts.sessions() as session:
                for identifier, email, password in identities:
                    session.add(User(id=identifier, email=email, display_name='合成材料部署验收',
                                     hashed_password=PasswordHelper().hash(password), is_active=True,
                                     is_verified=True, is_superuser=False))
                await session.commit()
            async with httpx.AsyncClient(base_url=ORIGIN, headers=HEADERS, timeout=110) as client:
                async def login(index):
                    _, email, password = identities[index]
                    response = await client.post('/web-api/auth/login', data={'username': email, 'password': password})
                    assert response.status_code == 204, 'Disposable login failed'
                await login(0)
                assert (await client.get('/materials')).status_code == 200, 'Material SPA unavailable'
                caps = await client.get(BASE + '/capabilities')
                assert caps.status_code == 200 and caps.json()['upload_limit_bytes'] == 5 * 1024 * 1024
                raw = ('合成资料：本人负责基线实验。\n').encode()
                response = await client.post(BASE + '/files', files={'file': ('合成简历.txt', raw, 'text/plain')})
                assert response.status_code == 201, 'Small original upload failed'
                source = response.json()
                fetched = await client.get(f"{BASE}/files/{source['id']}/download")
                assert fetched.content == raw and fetched.headers['cache-control'] == 'no-store'
                large = (b'synthetic deployment boundary file\n' * 160000)[:5 * 1024 * 1024]
                response = await client.post(BASE + '/files', files={'file': ('synthetic-boundary.txt', large, 'text/plain')})
                assert response.status_code == 201 and response.json()['bytes'] == len(large), '5MiB upload boundary failed'
                assert response.json()['parse_warning'], 'Large text truncation must be visible'
                large_record = response.json()
                fetched = await client.get(f"{BASE}/files/{large_record['id']}/download")
                assert hashlib.sha256(fetched.content).digest() == hashlib.sha256(large).digest(), 'Original bytes changed'
                response = await client.post(BASE + '/documents', json={'kind': 'statement', 'title': '合成部署验收', 'body': '## 背景\n合成部署大学。\n\n## 经历\n本人负责基线实验。'})
                assert response.status_code == 201
                record = response.json()
                response = await client.patch(f"{BASE}/documents/{record['id']}", json={'expected_revision': 1, 'title': record['title'], 'body': record['body'] + '\n合成新增核对说明。', 'reviewed': True})
                assert response.status_code == 200 and response.json()['revision'] == 2
                assert (await client.get(f"{BASE}/documents/{record['id']}/versions/1")).json()['body'] == record['body']
                for extension in ('md', 'txt', 'docx', 'pdf', 'pptx'):
                    exported = await client.get(f"{BASE}/documents/{record['id']}/export/{extension}")
                    assert exported.status_code == 200 and exported.headers['cache-control'] == 'no-store'
                    if extension == 'docx':
                        assert '合成新增' in '\n'.join(p.text for p in Document(BytesIO(exported.content)).paragraphs)
                    elif extension == 'pdf':
                        assert '合成新增' in '\n'.join(p.extract_text() for p in PdfReader(BytesIO(exported.content)).pages)
                    elif extension == 'pptx':
                        deck = Presentation(BytesIO(exported.content))
                        assert '合成新增' in '\n'.join(s.text for slide in deck.slides for s in slide.shapes if s.has_text_frame)
                    else:
                        assert '合成新增' in exported.content.decode()
                confirmed = await client.post('/web-api/profile-intake/confirm', json={
                    'student_profile': profile(), 'expected_revision': 0, 'request_id': str(uuid4()),
                    'confirmed': True, 'data_processing_consent': True})
                assert confirmed.status_code == 200, 'Synthetic confirmed profile failed'
                if with_model:
                    assert caps.json()['generation_ready'], 'Model configuration unavailable'
                    cases = [(kind, 'zh') for kind in ('resume', 'statement', 'introduction', 'research_plan', 'outreach', 'recommender_brief', 'presentation')] + [('introduction', 'en')]
                    for kind, language in cases:
                        requirements = ('合成部署验收，中文正文不超过600字。姓名、成绩、奖项、论文未提供，请保留待补充。'
                                        '若为导师联系邮件，目标是合成导师，研究主题为基线实验稳定性，仅为测试，不声称读过实际论文。')
                        if language == 'en':
                            requirements = 'Synthetic deployment check. English introduction under 250 words. Leave unprovided name, scores, awards and publications unknown.'
                        body = {'kind': kind, 'language': language, 'requirements': requirements,
                                'profile_revision': 1, 'request_id': str(uuid4()),
                                'attachment_ids': [source['id']] if kind == 'resume' else []}
                        generated = await client.post(BASE + '/generate', json=body)
                        assert generated.status_code == 200, f'Generation failed for {kind}/{language}: HTTP{generated.status_code}'
                        result = generated.json()
                        assert result['profile_revision'] == 1 and result['body'] and result['evidence_ids'] and not result['reviewed']
                        model_runs.append({'kind': kind, 'language': language, 'model': result['model'],
                                           'usage': result['usage'], 'body': result['body'],
                                           'missing_information': result['missing_information']})
                        replay = await client.post(BASE + '/generate', json=body)
                        assert replay.status_code == 200 and replay.json()['id'] == result['id'], 'Replay did not reuse saved generation'
                await login(1)
                assert (await client.get(BASE + '/files')).json() == []
                assert (await client.get(BASE + '/documents')).json() == []
                for path in (f"/files/{source['id']}/download", f"/documents/{record['id']}", f"/documents/{record['id']}/export/pdf", f"/documents/{record['id']}/versions/1"):
                    assert (await client.get(BASE + path)).status_code == 404, 'Cross-user resource became readable'
                await login(0)
                assert (await client.delete(f"{BASE}/files/{source['id']}")).status_code == 204
                assert (await client.get(f"{BASE}/files/{source['id']}/download")).status_code == 404
                assert (await client.delete(f"{BASE}/documents/{record['id']}")).status_code == 204
                assert (await client.get(f"{BASE}/documents/{record['id']}/versions/1")).status_code == 404
                print(json.dumps({'materials_cloud_smoke': 'passed', 'original_bytes_verified': True,
                                  'max_upload_bytes_verified': len(large), 'native_exports': ['md', 'txt', 'docx', 'pdf', 'pptx'],
                                  'account_isolation': True, 'model_runs': model_runs,
                                  'model_requests': len(model_runs), 'synthetic_data_only': True}, ensure_ascii=False))
        finally:
            for owner in owners:
                if materials.path.exists():
                    for file in materials.files(owner):
                        materials.delete_file(owner, file.id)
                    for document in materials.list(owner):
                        materials.delete(owner, document.id)
                    with materials.connection() as db:
                        db.execute('DELETE FROM generations WHERE owner=?', (owner,))
                with profiles.connection() as db:
                    for table in ('profiles', 'drafts', 'questionnaire_drafts', 'assist_calls'):
                        db.execute('DELETE FROM ' + table + ' WHERE owner=?', (owner,))
            async with accounts.sessions() as session:
                for identifier, _, _ in identities:
                    await session.execute(delete(AccessToken).where(AccessToken.user_id == identifier))
                    await session.execute(delete(User).where(User.id == identifier))
                await session.commit()


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--model', action='store_true', help='Run eight real paid-provider requests with synthetic facts')
    asyncio.run(run(parser.parse_args().model))
