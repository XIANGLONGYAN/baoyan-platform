"""Private choices and snapshots, with real Cookie boundaries and no external calls."""
import copy
import hashlib
import json
from uuid import uuid4
import pytest
from test_web import web, signup, HEADERS
from test_mentor_outreach import prepared, finish, generate
from baoyan.modules.mentor_matching.intents.store import IntentStore

BASE = '/web-api/mentor-intents'


@pytest.mark.parametrize('homepage', ['', 'https://synthetic.edu.cn/manual'])
def test_homepage_extracts_only_cited_facts_into_draft_without_saving(prepared, monkeypatch, homepage, tmp_path):
    from types import SimpleNamespace
    from baoyan.modules.mentor_matching.intents import homepage as service
    client, _, discovery, *_ = prepared
    item, _ = add(client, discovery)
    calls = []
    async def read(self, url):
        calls.append(url)
        return {'url': url, 'title': '合成大学 张老师', 'text': '合成大学 张老师，教授，邮箱 zhang@synthetic.edu.cn。招生方向：催化。',
                'sha256': 'b' * 64, 'fetched_at': '2026-12-04T00:00:00Z', 'text_truncated': False}
    async def model(*args, **kwargs):
        fields = {'title': {'value': '教授', 'quote': '张老师，教授'},
                  'email': {'value': 'zhang@synthetic.edu.cn', 'quote': '邮箱 zhang@synthetic.edu.cn'},
                  'phone': {'value': '12345', 'quote': '不存在的电话12345'},
                  'research': {'value': '机器学习', 'quote': '招生方向：催化'},
                  '招生方向': {'value': '催化', 'quote': '招生方向：催化'},
                  'contact_status': {'value': '已联系', 'quote': '合成大学 张老师'}}
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps({'fields': fields})))])
    monkeypatch.setattr(service.NativeWeb, 'read', read)
    monkeypatch.setattr(service, 'model_response', model)
    result = client.post(f'{BASE}/{item["id"]}/homepage-draft', json={'expected_revision': item['revision'], 'homepage': homepage, 'custom_fields': ['招生方向']}, headers=HEADERS)
    assert result.status_code == 200, result.text
    draft = result.json()
    assert draft['info']['title'] == '教授' and draft['info']['email'] == 'zhang@synthetic.edu.cn'
    assert draft['info']['phone'] == draft['info']['research'] == draft['info']['contact_status'] == ''
    assert draft['info']['custom_fields'] == {'招生方向': '催化'}
    assert calls == [homepage or item['homepage']]
    assert client.get(f'{BASE}/{item["id"]}', headers=HEADERS).json() == item
    assert client.post(f'{BASE}/{item["id"]}/homepage-draft', json={'expected_revision': 999}, headers=HEADERS).status_code == 409
    assert client.post(f'{BASE}/{item["id"]}/homepage-draft', json={'expected_revision': 1, 'homepage': 'http://127.0.0.1/private'}, headers=HEADERS).status_code == 502
    assert len(calls) == 1
    client.cookies.clear()
    signup(client, tmp_path/'accounts', 'other-homepage@example.com')
    assert client.post(f'{BASE}/{item["id"]}/homepage-draft', json={'expected_revision': 1}, headers=HEADERS).status_code == 404
    assert len(calls) == 1


def test_homepage_rejects_different_teacher_before_model_call(prepared, monkeypatch):
    from baoyan.modules.mentor_matching.intents import homepage as service
    client, _, discovery, *_ = prepared
    item, _ = add(client, discovery)
    async def read(self, url):
        return {'url': url, 'title': '另一位老师', 'text': '其他大学 李老师'}
    async def model(*args, **kwargs):
        pytest.fail('Wrong identity must not invoke model')
    monkeypatch.setattr(service.NativeWeb, 'read', read)
    monkeypatch.setattr(service, 'model_response', model)
    result = client.post(f'{BASE}/{item["id"]}/homepage-draft', json={'expected_revision': 1}, headers=HEADERS)
    assert result.status_code == 502 and result.json()['detail']['code'] == 'INTENT_HOMEPAGE_IDENTITY'


def test_homepage_draft_rejects_concurrent_saved_update(prepared, monkeypatch):
    from baoyan.modules.mentor_matching.intents import homepage as service
    from baoyan.modules.mentor_matching.intents.schemas import HomepageDraft
    client, user, discovery, *_ = prepared
    item, _ = add(client, discovery)
    async def read(row, payload):
        from baoyan.modules.mentor_matching.intents.schemas import Edit
        client.app.state.intents.edit(user['id'], item['id'], Edit(request_id=uuid4(), expected_revision=1,
            preferences={**item['preferences'], 'note': '另一页更新'}))
        return HomepageDraft(info={'title': '教授'}, source=discovery['result']['sources'][0])
    monkeypatch.setattr(service, 'read_homepage', read)
    result = client.post(f'{BASE}/{item["id"]}/homepage-draft', json={'expected_revision': 1}, headers=HEADERS)
    assert result.status_code == 409
    assert client.get(f'{BASE}/{item["id"]}', headers=HEADERS).json()['preferences']['note'] == '另一页更新'


def add(client, discovery, **fields):
    body = {'request_id': str(uuid4()), 'discovery_id': discovery['id'], 'candidate_index': 0, **fields}
    result = client.post(BASE, json=body, headers=HEADERS)
    assert result.status_code == 201, result.text
    return result.json(), body


def edit(client, item, **prefs):
    body = {'request_id': str(uuid4()), 'expected_revision': item['revision'], 'preferences': {**item['preferences'], **prefs}}
    return client.patch(BASE+'/'+item['id'], json=body, headers=HEADERS), body


def test_choice_pins_snapshots_preserves_original_and_survives_reopen(prepared):
    client, user, discovery, *_ = prepared
    original = copy.deepcopy(client.app.state.discoveries.get(discovery['id'], user['id']))
    item, body = add(client, discovery)
    assert item['profile_revision'] == 1 and item['profile_hash'] == original['_profile']['profile_hash']
    assert item['preferences']['personal_info']['match_explanation'] == original['result']['candidates'][0]['fit_reason']
    assert '_profile' not in item and 'text' not in item['sources'][0]
    assert client.app.state.discoveries.get(discovery['id'], user['id']) == original
    source = client.get(BASE+'/'+item['id']+'/sources/S1', headers=HEADERS).json()
    assert source['text'] == original['result']['sources'][0]['text']
    original['result']['sources'][0]['text'] = '后来读取内容不得改写已保存快照'
    original['result']['candidates'][0]['name'] = '后来候选变更'
    client.app.state.discoveries.save(original)
    assert client.get(BASE+'/'+item['id']+'/sources/S1', headers=HEADERS).json() == source
    assert client.post(BASE, json=body, headers=HEADERS).json() == item
    reloaded = IntentStore(client.app.state.intents.path)
    reloaded.init()
    assert reloaded.public(reloaded.get(user['id'], item['id'])).model_dump(mode='json') == item
    assert client.get('/mentor-intents').status_code == 200


def test_free_text_favorite_copies_explanation_and_allows_homepage_maintenance(prepared):
    client, user, discovery, *_ = prepared
    job = client.app.state.discoveries.get(discovery['id'], user['id'])
    job['_profile'] = None
    job['request']['profile_revision'] = None
    client.app.state.discoveries.save(job)
    item, _ = add(client, discovery)
    assert item['profile_hash'] is None and item['profile_revision'] is None
    assert item['preferences']['personal_info']['match_explanation'] == job['result']['candidates'][0]['fit_reason']
    info = {**item['preferences']['personal_info'], 'match_explanation': '我的新判断', 'homepage': 'https://example.edu.cn/teacher'}
    saved, _ = edit(client, item, personal_info=info)
    assert saved.status_code == 200
    assert client.get(BASE+'/'+item['id'], headers=HEADERS).json()['preferences']['personal_info'] == info
    bad, _ = edit(client, saved.json(), personal_info={**info, 'homepage': 'javascript:alert(1)'})
    assert bad.status_code == 422


def test_versions_conflicts_idempotency_and_archive_do_not_reset_choices(prepared):
    client, _, discovery, *_ = prepared
    item, body = add(client, discovery)
    r, change = edit(client, item, note='私人计划', tags=['方向A'], priority=5, position=7, archived=True)
    assert r.status_code == 200, r.text
    updated = r.json()
    r, _ = edit(client, item, note='旧窗口不能覆盖')
    assert r.status_code == 409 and r.json()['detail']['code'] == 'INTENT_REVISION_CONFLICT'
    assert client.patch(BASE+'/'+item['id'], json=change, headers=HEADERS).json() == updated
    # A new join request returns the existing choice, including its archived state.
    repeated, _ = add(client, discovery)
    assert repeated == updated
    assert client.post(BASE, json=body, headers=HEADERS).json() == item
    conflict = {**body, 'preferences': {'note': '不同内容'}}
    assert client.post(BASE, json=conflict, headers=HEADERS).status_code == 409
    restored, _ = edit(client, updated, archived=False)
    assert restored.status_code == 200
    history = client.get(BASE+'/'+item['id']+'/versions', headers=HEADERS).json()
    assert [r['revision'] for r in history] == [3, 2, 1] and history[1]['preferences']['archived']
    assert client.app.state.discoveries.get(discovery['id']) is not None


def test_filter_sort_compare_export_and_same_name_different_schools(prepared):
    client, _, discovery, *_ = prepared
    one, _ = add(client, discovery)
    r, _ = edit(client, one, priority=5, tags=['重点'], note='=HYPERLINK("bad")', position=4)
    one = r.json()
    r = client.post(BASE, json={'request_id': str(uuid4()), 'manual': {'name': one['target']['name'], 'school': '另一所合成大学', 'department': '计算机系', 'research': '交叉方向'}}, headers=HEADERS)
    assert r.status_code == 201, r.text
    two = r.json()
    assert two['id'] != one['id'] and two['origin'] == 'manual'
    coverage = client.get(BASE+'/coverage', headers=HEADERS).json()
    assert coverage['scope'] == 'private_saved_evidence' and coverage['saved_targets'] == 2
    assert coverage['source_pages'] == 1 and len(coverage['schools']) == 2
    assert sum(s['manual_targets'] for s in coverage['schools']) == 1
    rows = client.get(BASE+'?sort=priority', headers=HEADERS).json()
    assert rows['items'][0]['id'] == one['id'] and rows['total'] == 2
    assert client.get(BASE+'?tag=重点&school=合成大学', headers=HEADERS).json()['total'] == 1
    assert client.get(BASE+'?query=不存在', headers=HEADERS).json()['total'] == 0
    assert client.get(BASE+'?limit=1&offset=1', headers=HEADERS).json()['items'][0]['id'] == two['id']
    ids = [one['id'], two['id']]
    assert len(client.get(BASE+'/compare', params=[('ids', i) for i in ids], headers=HEADERS).json()) == 2
    assert client.get(BASE+'/compare', params=[('ids', one['id'])]*2, headers=HEADERS).status_code == 422
    export = client.post(BASE+'/export', json={'ids': ids, 'format': 'json'}, headers=HEADERS)
    assert export.status_code == 200 and export.json()['items'][0]['preferences']['note'].startswith('=')
    assert '"_profile"' not in export.text and '"text":' not in export.text and export.headers['cache-control'] == 'no-store'
    csv = client.post(BASE+'/export', json={'ids': ids, 'format': 'csv'}, headers=HEADERS)
    assert csv.status_code == 200 and "'=HYPERLINK" in csv.text
    assert client.post(BASE+'/'+two['id']+'/preparations', json={'request_id': str(uuid4())}, headers=HEADERS).status_code == 409


def test_owner_isolation_sources_versions_compare_export_prepare_and_links(prepared, tmp_path):
    client, _, discovery, *_ = prepared
    item, _ = add(client, discovery)
    signup(client, tmp_path/'accounts', 'other-intent@example.com')
    assert client.get(BASE, headers=HEADERS).json()['total'] == 0
    assert client.get(BASE+'/coverage', headers=HEADERS).json()['schools'] == []
    for suffix in ['', '/versions', '/sources/S1', '/related']:
        assert client.get(BASE+'/'+item['id']+suffix, headers=HEADERS).status_code == 404
    assert client.get(BASE+'/compare', params=[('ids', item['id']), ('ids', str(uuid4()))], headers=HEADERS).status_code == 404
    assert client.post(BASE+'/export', json={'ids': [item['id']]}, headers=HEADERS).status_code == 404
    assert client.post(BASE, json={'request_id': str(uuid4()), 'discovery_id': discovery['id'], 'candidate_index': 0}, headers=HEADERS).status_code == 404
    assert client.post(BASE+'/'+item['id']+'/preparations', json={'request_id': str(uuid4())}, headers=HEADERS).status_code == 404
    client.post('/web-api/auth/logout', headers=HEADERS)
    assert client.get(BASE, headers=HEADERS).status_code == 401


def test_preparation_uses_frozen_profile_target_and_sources_then_existing_material_handoff(prepared, monkeypatch):
    client, user, discovery, old_job, old_body, queued = prepared
    item, _ = add(client, discovery)
    original = client.app.state.discoveries.get(discovery['id'], user['id'])
    original['result']['candidates'][0]['name'] = '不得使用的新名字'
    original['_profile']['profile_hash'] = 'b'*64
    client.app.state.discoveries.save(original)
    request = {'request_id': str(uuid4()), 'max_searches': 1, 'max_pages': 1}
    before = len(queued)
    response = client.post(BASE+'/'+item['id']+'/preparations', json=request, headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['target']['name'] == item['target']['name'] and job['profile_hash'] == item['profile_hash']
    assert job['request']['discovery_id'] == discovery['id'] and job['request']['candidate_index'] == 0
    assert job['sources'][0]['id'] == 'DS1' and len(queued) == before+1
    assert client.post(BASE+'/'+item['id']+'/preparations', json=request, headers=HEADERS).json() == job
    assert len(queued) == before+1
    row = finish(client, job)
    assert row['status'] == 'succeeded'
    result, _ = generate(client, row, monkeypatch)
    assert result.status_code == 200, result.text
    doc = result.json()
    adopt = {'request_id': str(uuid4()), 'material_id': doc['id'], 'material_revision': 1, 'confirmed': True}
    project = client.post('/web-api/mentor-outreach/jobs/'+job['id']+'/application', json=adopt, headers=HEADERS)
    assert project.status_code == 201, project.text
    related = client.get(BASE+'/'+item['id']+'/related', headers=HEADERS)
    assert related.status_code == 200, related.text
    assert job['id'] in [r['id'] for r in related.json()['preparations']]
    assert related.json()['materials'][0]['id'] == doc['id']
    assert related.json()['applications'][0]['id'] == project.json()['id']
    archived, _ = edit(client, item, archived=True)
    assert archived.status_code == 200
    # Existing request replay is readable after archive; a fresh task is refused.
    assert client.post(BASE+'/'+item['id']+'/preparations', json=request, headers=HEADERS).status_code == 202
    assert client.post(BASE+'/'+item['id']+'/preparations', json={'request_id': str(uuid4())}, headers=HEADERS).status_code == 409
    assert client.get('/web-api/materials/documents/'+doc['id'], headers=HEADERS).status_code == 200
    assert client.get('/web-api/applications/projects/'+project.json()['id'], headers=HEADERS).status_code == 200
    assert client.post('/web-api/mentor-outreach/jobs', json=old_body, headers=HEADERS).json()['id'] == old_job['id']
    assert client.delete('/web-api/mentor-outreach/jobs/'+job['id'], headers=HEADERS).status_code == 204
    surviving = client.get(BASE+'/'+item['id']+'/related', headers=HEADERS).json()
    assert doc['id'] in [r['id'] for r in surviving['materials']]
    assert project.json()['id'] in [r['id'] for r in surviving['applications']]


def test_invalid_manual_urls_tags_and_active_candidate_are_rejected(prepared):
    client, _, discovery, *_ = prepared
    for url in ['javascript:alert(1)', 'https://pku.edu.cn.evil.test/a', 'https://127.0.0.1/a']:
        assert client.post(BASE, json={'request_id': str(uuid4()), 'manual': {'name': '合成', 'school': '合成大学', 'homepage': url}}, headers=HEADERS).status_code == 422
    for preferences in [{'tags': ['a', 'a']}, {'tags': ['']}, {'priority': True}, {'position': -1}]:
        assert client.post(BASE, json={'request_id': str(uuid4()), 'manual': {'name': '合成', 'school': '合成大学'}, 'preferences': preferences}, headers=HEADERS).status_code == 422
    row = client.app.state.discoveries.get(discovery['id'])
    row['status'] = 'running'
    client.app.state.discoveries.save(row)
    assert client.post(BASE, json={'request_id': str(uuid4()), 'discovery_id': discovery['id'], 'candidate_index': 0}, headers=HEADERS).status_code == 409
