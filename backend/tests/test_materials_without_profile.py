"""Optional profile first drafts: real storage/owners, stubbed private model only."""
import hashlib
import json
from uuid import uuid4

import pytest

from test_web import HEADERS, signup, web
from test_profile_intake import submission
from baoyan.modules.materials import smart
from baoyan.modules.materials.schemas import Generated
from baoyan.modules.materials.resume.service import fingerprint
from baoyan.modules.profile_intake.store import canonical

BASE = '/web-api/materials'


def model(monkeypatch, body='姓名：【待补充】\n研究方向：【待补充】'):
    calls = []
    async def completion(config, instructions, context, schema, **kwargs):
        calls.append(context)
        assert '【待补充】' in instructions and context['evidence'] == []
        return Generated(title='个人陈述', body=body, evidence_ids=[], missing_information=['姓名']), {}, 'stub'
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-no-network')
    monkeypatch.setattr(smart, 'json_completion', completion)
    return calls


@pytest.mark.parametrize('has_profile', [False, True])
def test_unchecked_does_not_read_profile_or_files_and_redacts(web, monkeypatch, has_profile):
    client, _, _, _, account_dir, _ = web
    if has_profile:
        assert client.post('/web-api/profile-intake/confirm', headers=HEADERS, json=submission()).status_code == 200
    def forbidden(*args, **kwargs):
        raise AssertionError('Unchecked first draft must not read profile or attachment facts')
    monkeypatch.setattr(client.app.state.profiles, 'status', forbidden)
    monkeypatch.setattr(client.app.state.profiles, 'read', forbidden)
    monkeypatch.setattr(client.app.state.materials, 'files', forbidden)
    calls = model(monkeypatch)
    for kind in ('statement', 'research_plan', 'outreach', 'introduction', 'recommender_brief', 'custom'):
        payload = dict(request_id=str(uuid4()), kind=kind, prompt='写材料，联系13800000000 a@example.org 身份证110101200401010011', use_profile=False, profile_revision=999)
        response = client.post(BASE+'/smart', headers=HEADERS, json=payload)
        assert response.status_code == 200, response.text
        assert response.json()['body'].count('【待补充】') == 2 and response.json()['profile_revision'] is None
        assert client.post(BASE+'/smart', headers=HEADERS, json=payload).json() == response.json()
    assert len(calls) == 6
    assert all(secret not in str(calls) for secret in ('13800000000', 'a@example.org', '110101200401010011'))
    identifier = response.json()['id']
    signup(client, account_dir, 'other-without-profile@example.org')
    assert client.get(BASE+'/documents/'+identifier, headers=HEADERS).status_code == 404
    other = client.post(BASE+'/smart', headers=HEADERS, json=payload)
    assert other.status_code == 200 and other.json()['id'] != identifier
    assert len(calls) == 7


@pytest.mark.parametrize('body', ['就读北京大学。', '均分99。', '获得国家级一等奖。', '发表论文《虚构论文》。', 'I studied at Harvard University.'])
def test_unchecked_still_rejects_fabrication_even_in_requirements(web, monkeypatch, body):
    client, *_ = web
    model(monkeypatch, body)
    response = client.post(BASE+'/smart', headers=HEADERS, json=dict(request_id=str(uuid4()), kind='statement', prompt=body, use_profile=False))
    assert response.status_code == 422 and response.json()['detail']['code'] == 'SMART_UNSUPPORTED_FACT', response.text
    assert client.get(BASE+'/documents', headers=HEADERS).json() == []


def test_old_fingerprints_and_old_receipt_database_replay(web, monkeypatch):
    client, *_ = web
    payload = smart.SmartCreateWrite(request_id=uuid4(), kind='statement', prompt='旧空白材料', blank=True)
    old = payload.model_dump(mode='json', exclude={'use_profile'})
    expected = hashlib.sha256(canonical(['smart-create', old]).encode()).hexdigest()
    assert fingerprint('smart-create', payload) == expected
    assert fingerprint('smart-create', payload.model_copy(update={'use_profile': False})) != expected
    response = client.post(BASE+'/smart', headers=HEADERS, json=old)
    assert response.status_code == 200, response.text
    store = client.app.state.materials
    owner = client.get('/web-api/auth/me', headers=HEADERS).json()['id']
    # Reconstruct the pre-field, pre-is_ai receipt table exactly as a historical database.
    with store.connection() as db:
        db.execute('DROP TABLE submission_requests')
        db.execute('CREATE TABLE submission_requests(owner TEXT,request_id TEXT,operation TEXT,fingerprint TEXT,state TEXT,created_at TEXT,result TEXT,error TEXT,PRIMARY KEY(owner,request_id))')
        digest = hashlib.sha256(canonical(['smart-create', ['', old]]).encode()).hexdigest()
        db.execute('INSERT INTO submission_requests VALUES(?,?,?,?,?,?,?,?)', (owner, str(payload.request_id), 'smart-create', digest, 'completed', '2026-01-01', json.dumps(response.json()), None))
    store.init(); store.init()
    def forbidden(*args, **kwargs): raise AssertionError('Old receipt must replay without rebuilding')
    monkeypatch.setattr(client.app.state.profiles, 'status', forbidden)
    monkeypatch.setattr(smart, 'json_completion', forbidden)
    for request in (old, {**old, 'use_profile': True}):
        assert client.post(BASE+'/smart', headers=HEADERS, json=request).json() == response.json()
    assert client.post(BASE+'/smart', headers=HEADERS, json={**old, 'use_profile': False}).status_code == 409
    assert len(store.list(owner)) == 1 and store.read(owner, response.json()['id']).body == ''
