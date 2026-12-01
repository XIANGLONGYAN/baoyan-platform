"""R2 canonical facts, old SQLite migrations, owner isolation and native image processing."""
import copy
import hashlib
from io import BytesIO
import json
import sqlite3
from uuid import uuid4

from PIL import Image
import pytest

from test_web import web, HEADERS, signup
from test_profile_intake import sample, submission, BASE
from baoyan.modules.profile_intake.schemas import ProfileWrite, BasicWrite, RecordWrite, ResumeRecord
from baoyan.modules.profile_intake.store import ProfileStore, canonical
from baoyan.modules.profile_intake.context import profile_facts
from baoyan.modules.materials.store import MaterialStore
from baoyan.modules.materials.file_library import normalize
from baoyan.modules.materials import certificates
from baoyan.model_api import ModelError
from baoyan.modules.mentor_matching.api import Gateway
from mentor_contract import mentor_intake


def put(client, path, data):
    response = client.put(BASE + path, headers=HEADERS, json=data)
    assert response.status_code == 200, response.text
    return response.json()


def version(revision, **kwargs):
    return dict(expected_revision=revision, request_id=str(uuid4()), **kwargs)


def image(size=(2600, 1600), *, orientation=None):
    with Image.new('RGB', size, 'white') as im:
        output = BytesIO()
        if orientation:
            exif = Image.Exif(); exif[274] = orientation
            im.save(output, 'JPEG', exif=exif)
        else:
            im.save(output, 'JPEG')
        return output.getvalue()


def test_basic_versions_contact_compatibility_and_privacy(web):
    client, *_ = web
    result = client.post(BASE + '/confirm', headers=HEADERS, json=submission()).json()
    basic = copy.deepcopy(result['basic'])
    basic.update(name='【示例】林同学', phone='13800000000', email='lin@example.org', birth_date='2004-01-02', id_number='123456200401020019',
                 undergraduate_start='2023-09', undergraduate_end='2027-06', entry_year=2028, gender='女', ethnicity='汉族', political_status='共青团员')
    data = version(1, basic=basic)
    second = put(client, '/basic', data)
    assert put(client, '/basic', data) == second
    assert second['original_profile']['contact'] == {k: basic[k] for k in ('name', 'phone', 'email')}
    assert second['student_profile']['background']['entry_year'] == 2028
    assert client.get(BASE + '/revisions/1', headers=HEADERS).json() == result
    latest = client.app.state.profiles.status(client.get('/web-api/auth/me', headers=HEADERS).json()['id']).latest
    text = json.dumps([x.model_dump() for x in profile_facts(latest)], ensure_ascii=False)
    assert '林同学' in text
    assert all(value not in text for value in (basic['phone'], basic['email'], basic['birth_date'], basic['id_number']))
    # Legacy contact edits synchronize canonical basic without dropping form-filling fields.
    legacy = submission(2, profile=second['student_profile'], contact={'name': '林二', 'phone': '', 'email': ''})
    third = client.post(BASE + '/confirm', headers=HEADERS, json=legacy).json()
    assert third['basic']['name'] == '林二' and third['basic']['undergraduate_start'] == '2023-09'
    assert third['basic']['id_number'] == basic['id_number']
    assert client.put(BASE + '/basic', headers=HEADERS, json=version(3, basic={**basic, 'undergraduate_start': '2029-01'})).status_code == 422


def test_records_owner_idempotence_conflict_and_projection(web):
    client, _, _, _, account_dir, user = web
    record = dict(id=str(uuid4()), category='research', name='【示例】合成实验', role='负责人', organization='实验室',
                  start_month='2025-01', end_month='2025-05', description=['负责全部基线对比'], level='', featured=True, featured_order=1)
    data = version(0, record=record)
    first = put(client, '/records/' + record['id'], data)
    assert put(client, '/records/' + record['id'], data) == first
    assert first['student_profile']['experience']['projects'][0]['name'] == record['name']
    assert first['profile_revision'] == 1
    assert client.put(BASE + '/records/' + record['id'], headers=HEADERS, json={**data, 'record': {**record, 'name': '不同内容'}}).status_code == 409
    changed = put(client, '/records/' + record['id'], version(1, record={**record, 'description': ['负责新的对比']}))
    assert len(changed['resume_records']) == 1
    assert changed['student_profile']['experience']['projects'][0]['contribution'] == '负责新的对比'
    remove = version(2)
    removed = client.request('DELETE', BASE + '/records/' + record['id'], headers=HEADERS, json=remove)
    assert removed.status_code == 200 and removed.json()['resume_records'] == []
    assert client.request('DELETE', BASE + '/records/' + record['id'], headers=HEADERS, json=remove).json() == removed.json()
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'isolated-portfolio@example.org')
    assert client.request('DELETE', BASE + '/records/' + record['id'], headers=HEADERS, json=version(0)).status_code == 404
    assert client.app.state.profiles.status(user['id']).latest.profile_revision == 3


def test_old_database_migration_appends_once_without_rewriting_history(tmp_path):
    path = tmp_path / 'old.sqlite3'
    store = ProfileStore(path); store.init()
    p = sample()
    p['background'].update(rank=2, cohort=40, grade_value=3.8, grade_scale='4分制', minor='统计')
    p['english'] = {'languages': ['英语'], 'exams': {'六级': {'status': '已出成绩', 'score': '610'}}}
    p['experience']['projects'] = [{'name': '课程论文', 'types': ['课程论文与专题学习']}, {'name': '旧科研', 'types': ['科研与学术研究'], 'contribution': '负责分析', 'outcomes': [{'name': '论文成果', 'status': '已完成'}]}]
    p['experience']['independent_outcomes'] = [{'name': '旧比赛', 'type': '竞赛获奖', 'award': '国家级二等奖'}]
    record = store.confirm('owner', ProfileWrite.model_validate(submission(profile=p, original_profile={'contact': {'name': '旧姓名', 'phone': '13800000000', 'email': 'old@example.org'}})))
    body = record.model_dump(mode='json'); body.pop('basic'); body.pop('resume_records')
    legacy = json.dumps(body, ensure_ascii=False)
    with store.connection() as db:
        db.execute('UPDATE profiles SET body=?', (legacy,)); db.execute('PRAGMA user_version=3')
    store.init(); store.init()
    latest = store.status('owner').latest
    assert latest.profile_revision == 2 and store.read('owner', 1).student_profile == record.student_profile
    with store.connection() as db:
        assert db.execute('SELECT body FROM profiles WHERE revision=1').fetchone()[0] == legacy
    assert latest.basic.name == '旧姓名'
    assert {r.category for r in latest.resume_records} >= {'education', 'language', 'research', 'competition'}
    assert latest.student_profile.experience.projects[1]['outcomes'][0]['name'] == '论文成果'
    assert latest.student_profile.background.rank == 2
    assert len(latest.student_profile.experience.projects) == 2
    assert len(store.status('owner').revisions) == 2
    assert store.status('other').latest is None


def test_questionnaire_merge_keeps_manual_records_and_stable_ids(web):
    client, *_ = web
    from test_profile_intake_original import confirmation
    first = client.post(BASE + '/original/confirm', headers=HEADERS, json=confirmation()).json()
    assert 'resume_records' in first
    record = dict(id=str(uuid4()), category='honor', name='手工荣誉', description=['用户本人确认'])
    second = put(client, '/records/' + record['id'], version(1, record=record))
    answers = confirmation(revision=2)
    third = client.post(BASE + '/original/confirm', headers=HEADERS, json=answers)
    assert third.status_code == 200, third.text
    third = third.json()
    assert any(r['id'] == record['id'] for r in third['resume_records'])
    assert len(third['resume_records']) == len(second['resume_records'])
    assert {r['id'] for r in third['resume_records']} == {r['id'] for r in second['resume_records']}
    # True Node runtime validates the projected profile consumed by mentor matching.
    owner = client.get('/web-api/auth/me', headers=HEADERS).json()['id']
    assert mentor_intake(Gateway(client.app.state.profiles, lambda: '').profile(owner, 3))['accepted']


def test_photos_orientation_resize_and_heic(tmp_path):
    name, content, w, h = normalize('手机.jpg', image(orientation=6))
    assert name == '手机.jpg' and (w, h) == (1231, 2000)
    with Image.open(BytesIO(content)) as im:
        assert max(im.size) == 2000 and not im.getexif()
    from pillow_heif import from_pillow
    with Image.new('RGB', (2300, 1200), 'blue') as im:
        output = BytesIO(); from_pillow(im).save(output)
    name, content, w, h = normalize('证书.heic', output.getvalue())
    assert name == '证书.jpg' and content[:2] == b'\xff\xd8' and max(w, h) == 2000


def test_file_library_old_schema_categories_and_no_file_limit(tmp_path):
    store = MaterialStore(tmp_path / 'materials'); store.init()
    old = store.add_file('one', '旧简历.txt', 'text/plain', b'old', 'old', None, current_resume=True)
    with store.connection() as db:
        data = old.model_dump(mode='json'); data.pop('category'); data.pop('width'); data.pop('height')
        db.execute('UPDATE files SET body=?', (json.dumps(data),))
    store.init(); store.init()
    assert store.current_resume('one').category == 'resume'
    assert store.file('two', old.id) is None
    for i in range(101):
        store.add_file('one', f'{i}.txt', 'text/plain', str(i).encode(), str(i), None)
    assert len(store.files('one')) == 102


def test_file_links_categories_thumbnail_and_owner(web):
    client, _, _, _, account_dir, user = web
    token = str(uuid4())
    response = client.post('/web-api/materials/files', headers=HEADERS, files={'file': ('合成证书.jpg', image(), 'image/jpeg')}, data={'request_id': token})
    assert response.status_code == 201, response.text
    file = response.json(); assert file['category'] == 'award_certificate' and file['width'] == 2000
    replay = client.post('/web-api/materials/files', headers=HEADERS, files={'file': ('合成证书.jpg', image(), 'image/jpeg')}, data={'request_id': token})
    assert replay.json() == file
    assert client.get(f"/web-api/materials/files/{file['id']}/thumbnail", headers=HEADERS).headers['content-type'] == 'image/jpeg'
    changed = client.patch(f"/web-api/materials/files/{file['id']}", headers=HEADERS, json={'category': 'transcript', 'filename': '成绩单.jpg'}).json()
    assert changed['category'] == 'transcript' and changed['filename'] == '成绩单.jpg'
    record = dict(id=str(uuid4()), category='honor', name='证书记录', file_ids=[file['id']])
    put(client, '/records/' + record['id'], version(0, record=record))
    assert client.delete(f"/web-api/materials/files/{file['id']}", headers=HEADERS).status_code == 409
    client.post('/web-api/auth/logout', headers=HEADERS); signup(client, account_dir, 'other-files@example.org')
    assert client.patch(f"/web-api/materials/files/{file['id']}", headers=HEADERS, json={'category': 'other'}).status_code == 404
    assert client.get(f"/web-api/materials/files/{file['id']}/thumbnail", headers=HEADERS).status_code == 404
    assert client.put(BASE + '/records/' + record['id'], headers=HEADERS, json=version(0, record=record)).status_code == 404
    assert client.app.state.profiles.status(user['id']).latest.profile_revision == 1


def test_certificate_suggestions_explicit_confirmation_replay_and_errors(web, monkeypatch):
    client, *_ = web
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-key')
    calls = []
    async def model(config, instructions, payload, schema, **kwargs):
        calls.append((payload, kwargs))
        assert payload == {'task': 'extract_certificate'} and len(kwargs['images']) == 1
        return certificates.Extraction(items=[certificates.CertificateItem(name='数学建模竞赛', level='二等奖', organization='组委会', time='2025-06', recipient='另一位同学')]), {}, 'stub'
    monkeypatch.setattr(certificates, 'json_completion', model)
    put(client, '/basic', version(0, basic={'name': '林同学', 'phone': '13800000000', 'email': 'lin@example.org', 'birth_date': '2004-01-02'}))
    f = client.post('/web-api/materials/files', headers=HEADERS, files={'file': ('证书.jpg', image(), 'image/jpeg')}).json()
    path = f"/web-api/materials/files/{f['id']}"
    data = {'request_id': str(uuid4())}
    for denied in (data, {**data, 'image_consent': False}):
        response = client.post(path + '/recognize', headers=HEADERS, json=denied)
        assert response.status_code == 422 and response.json()['detail']['code'] == 'IMAGE_CONSENT_REQUIRED'
        assert calls == []
    data['image_consent'] = True
    result = client.post(path + '/recognize', headers=HEADERS, json=data)
    assert result.status_code == 200, result.text
    result = result.json()
    assert result['consented_at'] and result['consented_at'].endswith('Z')
    assert result['items'][0]['recipient_mismatch'] and result['items'][0]['suggested_filename'] == '2025-06_数学建模竞赛_二等奖.jpg'
    assert client.post(path + '/recognize', headers=HEADERS, json=data).json() == result and len(calls) == 1
    assert client.post(path + '/recognize', headers=HEADERS, json={'request_id': data['request_id']}).status_code == 422
    assert len(calls) == 1
    assert client.get(BASE, headers=HEADERS).json()['latest']['resume_records'] == []
    confirm = version(1, recognition_id=data['request_id'], item_index=0, confirmed=False)
    assert client.post(path + '/confirm-recognition', headers=HEADERS, json=confirm).status_code == 422
    confirm['confirmed'] = True
    saved = client.post(path + '/confirm-recognition', headers=HEADERS, json=confirm)
    assert saved.status_code == 200, saved.text
    assert saved.json()['resume_records'][0]['file_ids'] == [f['id']]
    assert client.post(path + '/confirm-recognition', headers=HEADERS, json=confirm).json() == saved.json()
    listed = client.get(path + '/recognitions', headers=HEADERS).json()
    assert listed[0]['items'][0]['confirmed'] and not listed[0]['requires_confirmation']
    assert listed[0]['items'][0]['record_id'] == saved.json()['resume_records'][0]['id']
    assert len(client.post(path + '/confirm-recognition', headers=HEADERS, json={**confirm, **version(2)}).json()['resume_records']) == 1
    async def failure(*args, **kwargs):
        raise ModelError('MODEL_QUOTA', 429)
    monkeypatch.setattr(certificates, 'json_completion', failure)
    failed = {'request_id': str(uuid4()), 'image_consent': True}
    for _ in range(2):
        response = client.post(path + '/recognize', headers=HEADERS, json=failed)
        assert response.status_code == 429 and response.json()['detail']['code'] == 'MODEL_QUOTA'


def test_old_certificate_receipt_is_readable_and_replay_still_requires_image_consent(web, monkeypatch):
    client, *_, user = web
    monkeypatch.setattr(certificates, 'json_completion', lambda *a, **kw: pytest.fail('old receipt must replay without a model call'))
    file = client.post('/web-api/materials/files', headers=HEADERS, files={'file': ('旧证书.jpg', image(), 'image/jpeg')}).json()
    request_id = str(uuid4())
    receipt = dict(request_id=request_id, file_id=file['id'], sha256=file['sha256'], items=[])
    fingerprint = hashlib.sha256(canonical(['certificate.v1', file['id'], file['sha256']]).encode()).hexdigest()
    profiles = client.app.state.profiles
    profiles.reserve_assist(user['id'], request_id, fingerprint, '2026-11-27', 200)
    profiles.finish_assist(user['id'], request_id, succeeded=True, result=receipt)
    path = f"/web-api/materials/files/{file['id']}"
    response = client.get(path+'/recognitions/'+request_id, headers=HEADERS)
    assert response.status_code == 200 and response.json()['consented_at'] is None
    response = client.post(path+'/recognize', headers=HEADERS, json={'request_id': request_id})
    assert response.status_code == 422 and response.json()['detail']['code'] == 'IMAGE_CONSENT_REQUIRED'
    response = client.post(path+'/recognize', headers=HEADERS, json={'request_id': request_id, 'image_consent': True})
    assert response.status_code == 200 and response.json()['consented_at'] is None
    with profiles.connection() as db:
        assert json.loads(db.execute('SELECT result FROM assist_calls WHERE owner=? AND request_id=?',
                                    (user['id'], request_id)).fetchone()[0]) == receipt


def test_canonical_facts_keep_multiple_education_and_redact_private_text(tmp_path):
    store = ProfileStore(tmp_path / 'p.sqlite3'); store.init()
    first = store.edit_portfolio('owner', BasicWrite(expected_revision=0, request_id=uuid4(), basic={'name': '林', 'phone': '13800000000', 'email': 'lin@example.org', 'birth_date': '2004-01-02'}), 'basic')
    for school in ('第一大学', '第二大学'):
        entry = ResumeRecord(id=uuid4(), category='education', name=school, organization=school, description=['专业'], details={'grade_value': 90, 'grade_scale': '100分制'})
        first = store.edit_portfolio('owner', RecordWrite(expected_revision=first.profile_revision, request_id=uuid4(), record=entry), 'record', entry.id)
    entry = ResumeRecord(id=uuid4(), category='honor', name='荣誉', description=['本人电话13800000000，邮箱lin@example.org，生日2004-01-02'])
    first = store.edit_portfolio('owner', RecordWrite(expected_revision=first.profile_revision, request_id=uuid4(), record=entry), 'record', entry.id)
    facts = json.dumps([x.model_dump() for x in profile_facts(first)], ensure_ascii=False)
    assert '第一大学' in facts and '第二大学' in facts
    assert all(x not in facts for x in ('13800000000', 'lin@example.org', '2004-01-02'))
    payload = Gateway(store, lambda: '').profile('owner', first.profile_revision)
    assert all(x not in json.dumps(payload) for x in ('13800000000', 'lin@example.org', '2004-01-02'))


@pytest.mark.asyncio
async def test_from_canonical_resume_uses_undergraduate_dates_and_awards(tmp_path, monkeypatch):
    from baoyan.modules.materials.resume.service import from_profile
    monkeypatch.delenv('MODEL_API_KEY', raising=False); monkeypatch.delenv('DEEPSEEK_API_KEY', raising=False)
    store = ProfileStore(tmp_path / 'p.sqlite3'); store.init()
    record = store.confirm('owner', ProfileWrite.model_validate(submission()))
    basic = record.basic.model_copy(update={'undergraduate_start': '2023-09', 'undergraduate_end': '2027-06'})
    record = store.edit_portfolio('owner', BasicWrite(expected_revision=1, request_id=uuid4(), basic=basic), 'basic')
    award = ResumeRecord(id=uuid4(), category='competition', name='合成竞赛', level='国家级二等奖')
    record = store.edit_portfolio('owner', RecordWrite(expected_revision=2, request_id=uuid4(), record=award), 'record', award.id)
    content, _, _, _ = await from_profile(record, 'classic')
    education = next(s for s in content.sections if s.kind == 'education').entries[0]
    assert (education.start, education.end) == ('2023-09', '2027-06')
    assert next(s for s in content.sections if s.kind == 'awards').entries[0].title == '合成竞赛'


def test_large_phone_photo_is_resized_before_five_mb_limit(web):
    import random
    client, *_ = web
    with Image.frombytes('RGB', (2200, 2200), random.Random(23).randbytes(2200 * 2200 * 3)) as im:
        output = BytesIO(); im.save(output, 'PNG'); raw = output.getvalue()
    assert len(raw) > 5 * 1024 * 1024
    response = client.post('/web-api/materials/files', headers=HEADERS, files={'file': ('手机照片.png', raw, 'image/png')})
    assert response.status_code == 201, response.text
    file = response.json()
    assert file['bytes'] < 5 * 1024 * 1024 and file['width'] == 2000 and file['height'] == 2000
    assert file['media_type'] == 'image/jpeg'


def test_initial_featured_records_choose_highest_award_and_leading_research(tmp_path):
    store = ProfileStore(tmp_path / 'p.sqlite3'); store.init()
    p = sample()
    p['experience']['projects'] = [{'name': '主要科研', 'types': ['科研与学术研究'], 'role': '负责人'}]
    p['experience']['independent_outcomes'] = [{'name': str(i), 'type': '竞赛获奖', 'award': level} for i, level in enumerate(('校级三等奖', '省级一等奖', '全国一等奖', '国际二等奖', '校级二等奖'))]
    result = store.confirm('owner', ProfileWrite.model_validate(submission(profile=p)))
    featured = [r for r in result.resume_records if r.featured]
    assert len(featured) == 4 and '主要科研' in {r.name for r in featured}
    assert {r.level for r in featured} >= {'全国一等奖', '国际二等奖', '省级一等奖'}


def test_legacy_record_edits_can_clear_contribution_level_and_update_authorship(tmp_path):
    store = ProfileStore(tmp_path / 'p.sqlite3'); store.init()
    p = sample()
    p['experience']['projects'] = [{'name': '项目', 'contribution': '旧贡献', 'topic': '旧主题', 'tasks': ['旧工作']}]
    p['experience']['independent_outcomes'] = [{'name': '论文', 'type': '论文', 'authorship': '第一作者', 'venue': '旧期刊', 'level': '原等级'}]
    result = store.confirm('owner', ProfileWrite.model_validate(submission(profile=p)))
    record = next(r for r in result.resume_records if r.source_key == 'project:0').model_copy(update={'description': []})
    result = store.edit_portfolio('owner', RecordWrite(expected_revision=1, request_id=uuid4(), record=record), 'record', record.id)
    assert not result.student_profile.experience.projects[0].get('contribution')
    assert '旧贡献' not in json.dumps([f.model_dump() for f in profile_facts(result)], ensure_ascii=False)
    assert '旧主题' not in json.dumps([f.model_dump() for f in profile_facts(result)], ensure_ascii=False)
    assert 'topic' not in result.student_profile.experience.projects[0] and 'tasks' not in result.student_profile.experience.projects[0]
    record = next(r for r in result.resume_records if r.source_key == 'outcome:0').model_copy(update={'level': '', 'role': '第二作者', 'organization': '新期刊'})
    result = store.edit_portfolio('owner', RecordWrite(expected_revision=2, request_id=uuid4(), record=record), 'record', record.id)
    outcome = result.student_profile.experience.independent_outcomes[0]
    assert outcome['authorship'] == '第二作者' and outcome['venue'] == '新期刊' and outcome['level'] == ''


def test_migration_preserves_old_unvalidated_contact_values(tmp_path):
    store = ProfileStore(tmp_path / 'old.sqlite3'); store.init()
    record = store.confirm('owner', ProfileWrite.model_validate(submission()))
    data = record.model_dump(mode='json'); data.pop('basic'); data.pop('resume_records')
    data['original_profile'] = {'contact': {'name': '旧姓名' * 30, 'phone': '电话待补', 'email': '以前未填完整的邮箱'}}
    with store.connection() as db:
        db.execute('UPDATE profiles SET body=?', (json.dumps(data),)); db.execute('PRAGMA user_version=3')
    store.init(); store.init()
    latest = store.status('owner').latest
    assert latest.profile_revision == 2
    assert latest.basic.phone == '电话待补' and latest.basic.email == '以前未填完整的邮箱'
    assert latest.basic.name == data['original_profile']['contact']['name']
    assert latest.original_profile == data['original_profile']


def test_scores_only_education_never_invents_school_or_major(tmp_path):
    store = ProfileStore(tmp_path / 'p.sqlite3'); store.init()
    result = store.confirm('owner', ProfileWrite.model_validate(submission(profile={'background': {'grade_value': 90, 'grade_scale': '100分制'}}, allow_incomplete=True)))
    assert result.student_profile.background.school == '' and result.student_profile.background.major == ''
    assert result.resume_records[0].name == '本科教育'  # A UI record title, never a school fact.


def test_secondary_education_does_not_replace_undergraduate_profile(tmp_path):
    store = ProfileStore(tmp_path / 'p.sqlite3'); store.init()
    first = store.confirm('owner', ProfileWrite.model_validate(submission()))
    extra = ResumeRecord(id=uuid4(), category='education', name='交流学习', organization='交流学校', description=['交流专业'])
    second = store.edit_portfolio('owner', RecordWrite(expected_revision=1, request_id=uuid4(), record=extra), 'record', extra.id)
    assert second.student_profile.background.school == first.student_profile.background.school
    assert '交流学校' in json.dumps([f.model_dump() for f in profile_facts(second)], ensure_ascii=False)
    primary = next(r for r in second.resume_records if r.source_section == 'background')
    primary.organization = '更新的本科学校'
    third = store.edit_portfolio('owner', RecordWrite(expected_revision=2, request_id=uuid4(), record=primary), 'record', primary.id)
    assert third.student_profile.background.school == '更新的本科学校'
    assert [r.id for r in third.resume_records] == [r.id for r in second.resume_records]


@pytest.mark.asyncio
async def test_model_transport_strips_private_fields_and_values(monkeypatch):
    from types import SimpleNamespace
    import openai
    from baoyan.model_api import json_completion, private_completion, ModelConfig
    messages = []

    class Client:
        def __init__(self, **kwargs):
            self.chat = SimpleNamespace(completions=self)

        async def __aenter__(self): return self
        async def __aexit__(self, *args): return False

        async def create(self, **kwargs):
            messages.extend(kwargs['messages'])
            return SimpleNamespace(choices=[SimpleNamespace(finish_reason='stop', message=SimpleNamespace(content='{"items":[]}'))], usage=None)

    monkeypatch.setattr(openai, 'AsyncOpenAI', Client)
    payload = {'phone': '13800000000', 'email': 'private@example.org', 'id_number': '123456200401020019', 'birth_date': '2004-01-02',
               'description': '联系13800000000和private@example.org，身份证123456200401020019，出生日期：2004-01-02'}
    config = ModelConfig('stub', 'https://synthetic.example/v1', 'stub')
    await private_completion(config, '测试提取', payload, certificates.Extraction)
    sent = json.dumps(messages, ensure_ascii=False)
    assert all(value not in sent for value in ('13800000000', 'private@example.org', '123456200401020019', '2004-01-02'))
    # Other modules must still read public contact details, e.g. an admissions office in an official notice.
    messages.clear()
    await json_completion(config, '测试提取', {'source': '招生办电话010-62750000，邮箱yz@example.edu.cn'}, certificates.Extraction)
    sent = json.dumps(messages, ensure_ascii=False)
    assert '010-62750000' in sent and 'yz@example.edu.cn' in sent


def test_migration_does_not_masquerade_as_questionnaire_save_or_hide_newer_draft(tmp_path):
    store = ProfileStore(tmp_path / 'old.sqlite3'); store.init()
    original = store.confirm('owner', ProfileWrite.model_validate(submission(questionnaire_state={'data': {'saved': True}})))
    data = original.model_dump(mode='json'); data.pop('basic'); data.pop('resume_records')
    draft = {'data': {'newer_unsaved_answer': '旧库里尚未确认的进度'}}
    store.original_draft('owner', draft, 0)
    expected = store.original_state('owner')[0]
    with store.connection() as db:
        db.execute('UPDATE profiles SET body=?', (json.dumps(data),)); db.execute('PRAGMA user_version=3')
    store.init(); store.init()
    state, revision, _, latest = store.original_state('owner')
    assert revision == 2 and latest.questionnaire_state is None
    assert state == expected and store.read('owner', 1).questionnaire_state == original.questionnaire_state


def test_migration_survives_unusual_questionnaire_answers(tmp_path):
    """Old questionnaire answers were free text: a reversed period or an overlong role must not stop startup."""
    profile = sample()
    profile['experience']['projects'] = [{'name': '【示例】倒序时间的课题', 'types': ['科研与学术研究'], 'period': '2025.03-2024.09',
                                          'role': '负' * 400, 'organization': '院' * 400, 'topic': '【示例】访谈编码'}]
    store = ProfileStore(tmp_path / 'old.sqlite3'); store.init()
    first = store.confirm('owner', ProfileWrite.model_validate(submission(profile=profile)))
    record = next(r for r in first.resume_records if r.name == '【示例】倒序时间的课题')
    assert (record.start_month, record.end_month) == ('2025-03', '') and len(record.role) == len(record.organization) == 300
    data = first.model_dump(mode='json'); data.pop('basic'); data.pop('resume_records')
    with store.connection() as db:
        db.execute('UPDATE profiles SET body=?', (json.dumps(data),)); db.execute('PRAGMA user_version=3')
    store.init(); store.init()
    latest = store.status('owner').latest
    assert latest.profile_revision == 2 and any(r.name == '【示例】倒序时间的课题' for r in latest.resume_records)
