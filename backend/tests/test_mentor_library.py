import hashlib
import json
from pathlib import Path

import pytest
from test_web import web

from baoyan.modules.mentor_matching.library.importer import FILES, activate, audit, build, canonical
from baoyan.modules.mentor_matching.library.repository import Library, LibraryError
from baoyan.modules.mentor_matching.library.terms import contains_term


@pytest.fixture
def delivery(tmp_path):
    root = tmp_path / 'delivery'
    root.mkdir()
    mentors = [
        {'id': 'M1', 'name': '张明', 'institution': '甲大学', 'department': '材料系', 'directions': '金属有机框架和催化', 'official_profile': ''},
        {'id': 'M2', 'name': '张明', 'institution': '乙大学', 'department': '化学系', 'directions': 'MOF synthesis'},
        {'id': 'M3', 'name': 'John Doe', 'institution': 'Foreign University', 'directions': 'software'},
    ]
    contents = {key: [] for key in FILES}
    contents['mentors'] = mentors
    contents['classifications'] = [{'mentor_id': m['id'], 'name': m['name'], 'institution': m['institution']} for m in mentors]
    contents['details'] = [m | {'reviews': []} for m in mentors]
    for key, filename in FILES.items():
        (root / filename).write_text('\n'.join(map(canonical, contents[key])), encoding='utf-8')
    checksum(root)
    return root


def checksum(root):
    (root / 'SHA256SUMS.txt').write_text('\n'.join(
        hashlib.sha256((root / name).read_bytes()).hexdigest() + '  ' + name for name in FILES.values()), encoding='utf-8')


def test_review_api_filters_permissions_before_paginated_plain_text_output(installed):
    import sqlite3
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from baoyan.modules.mentor_matching.library.api import create_router
    text = '<script>window.executed=true</script>匿名陈述'
    with sqlite3.connect(installed.root / 'versions/v1/mentors.sqlite3') as db:
        for i in range(21):
            value = {'text': text, 'display_permission': 'authenticated_display' if i else 'withheld',
                     'privacy_notice': '含隐私信息', 'review_date': None, 'same_text_other_identities': True,
                     'source_locations': [{'file': 'synthetic.xlsx', 'sheet': 's', 'row': i+2}],
                     'derived_sentiment_score': 0.9}
            db.execute('insert into records values(?,?,?,?)', (f'R{i:02}', 'reviews', 'M1', canonical(value)))
    app = FastAPI()
    app.include_router(create_router(installed, lambda: 'synthetic-owner', lambda: None))
    with TestClient(app) as client:
        base = '/web-api/mentor-library/mentors/M1/reviews'
        first = client.get(base).json()
        assert first['total'] == 21 and len(first['items']) == 20
        assert 'text' not in first['items'][0]['data']
        assert first['items'][1]['data']['text'] == text
        assert first['items'][1]['data']['same_text_other_identities'] is True
        assert 'derived_sentiment_score' not in first['items'][1]['data']
        second = client.get(base, params={'page': 2, 'dataset_version': 'v1'}).json()
        assert second['items'][0]['id'] == 'R20'


@pytest.fixture
def installed(delivery, tmp_path):
    target = tmp_path / 'library'
    report = build(delivery, target, 'v1',
        registry={'甲大学': {'scope': 'domestic', 'city': '上海', 'evidence': '人工机构登记'},
                  '乙大学': {'scope': 'domestic', 'city': '南京', 'evidence': '人工机构登记'},
                  'Foreign University': {'scope': 'foreign', 'evidence': '人工机构登记'}},
        keywords=[{'keyword_id': 'mof', 'canonical_name': '金属有机框架', 'category': '材料', 'aliases': ['MOF']}],
        aliases=[{'mentor_id':'M1','alias':'Ming Zhang','review_status':'verified','evidence':'合成官网同名核对'}])
    activate(target, 'v1')
    return Library(target)


def test_audit_reports_tampering_orphans_and_duplicate_names(delivery):
    report, _ = audit(delivery)
    assert report['ready'] and report['duplicate_names'] == 1
    with (delivery / FILES['reviews']).open('w', encoding='utf-8') as f:
        f.write(canonical({'mentor_id': 'missing'}))
    report, _ = audit(delivery)
    assert not report['ready']
    assert {'HASH_MISMATCH', 'ORPHAN'} <= {x['code'] for x in report['errors']}


def test_detail_product_is_verified_not_imported_twice(delivery):
    path = delivery / FILES['details']
    rows = [json.loads(x) for x in path.read_text(encoding='utf-8').splitlines()]
    rows[0]['name'] = '错误姓名'
    path.write_text('\n'.join(map(canonical, rows)), encoding='utf-8')
    checksum(delivery)
    report, _ = audit(delivery)
    assert not report['ready']
    assert 'DETAIL_MENTOR_MISMATCH' in {e['code'] for e in report['errors']}


def test_name_disambiguation_scope_and_query_safety(installed):
    result = installed.search(name='张明')
    assert result['total'] == 2
    assert installed.search(name='张明', institution='甲大学')['total'] == 1
    assert installed.search(name='Ming Zhang')['items'][0]['id'] == 'M1'
    assert installed.search()['total'] == 3
    assert installed.search(scope='domestic')['total'] == 2
    assert installed.search(scope='all')['total'] == 3
    assert installed.search(name="' OR 1=1 --")['total'] == 0
    assert installed.detail('M1')['missing_fields']
    with pytest.raises(LibraryError) as error:
        installed.detail('missing')
    assert error.value.status == 404


def test_school_or_department_partial_search(installed):
    assert {m['id'] for m in installed.search(name='张明', institution='大学')['items']} == {'M1', 'M2'}
    assert installed.search(name='张明', institution='  甲大  ')['items'][0]['id'] == 'M1'
    assert installed.search(name='张明', institution='材料')['items'][0]['id'] == 'M1'
    assert installed.search(institution='化学')['items'][0]['id'] == 'M2'
    assert installed.search(institution='foreign uni')['items'][0]['id'] == 'M3'
    assert installed.search(institution='学院不存在')['total'] == 0
    assert installed.search(institution='%')['total'] == 0
    assert installed.search(institution='_')['total'] == 0
    assert installed.search(institution="' OR 1=1 --")['total'] == 0
    assert installed.search(institution='大学', department='化学系')['total'] == 1
    assert installed.search(institution='University', scope='domestic')['total'] == 0
    first = installed.search(institution='大学', page_size=1, page=1)
    second = installed.search(institution='大学', page_size=1, page=2)
    assert first['total'] == second['total'] == 2
    assert {first['items'][0]['id'], second['items'][0]['id']} == {'M1', 'M2'}


def test_versions_immutable_read_only_and_no_fallback(installed, delivery):
    with pytest.raises(ValueError):
        build(delivery, installed.root, 'v1')
    with pytest.raises(LibraryError) as error:
        installed.search(version='v2')
    assert error.value.status == 409
    with pytest.raises(LibraryError):
        installed.query('v1', 'DELETE FROM mentors')
    assert installed.search(scope='all')['total'] == 3
    with pytest.raises(LibraryError):
        installed.search(version='../../outside')


def test_terms_are_evidenced_and_ascii_boundaries(installed):
    assert contains_term('研究 MOF 催化', 'mof')
    assert not contains_term('thermofunctional', 'mof')
    rows = installed.query('v1', 'SELECT * FROM mentor_keywords ORDER BY mentor_id')
    assert {r['mentor_id'] for r in rows} == {'M1', 'M2'}
    assert all(r['evidence'] for r in rows)


def test_all_scope_recommendation_includes_foreign_and_unknown_but_respects_city(installed):
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.recommendations import rank
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': 'software'}}), str(uuid4()), 1)
    payload = RecommendationStart(request_id=uuid4(),profile_revision=1)
    candidates,pending,_,_=rank(installed,'v1',profile,payload)
    assert [c['mentor']['id'] for c in candidates] == ['M3'] and not pending
    payload = payload.model_copy(update={'cities':['上海']})
    candidates,pending,_,_=rank(installed,'v1',profile,payload)
    assert not candidates and pending[0]['mentor']['id'] == 'M3'
    assert pending[0]['condition_status'] == 'unknown'
    # A missing classification is also not a reason to exclude a research match.
    import sqlite3
    with sqlite3.connect(installed.root/'versions/v1/mentors.sqlite3') as c:
        c.execute("UPDATE mentors SET scope='unknown' WHERE id='M3'")
    candidates,_,_,_=rank(installed,'v1',profile,payload.model_copy(update={'cities':[]}))
    assert candidates[0]['mentor']['scope'] == 'unknown'


def test_activation_detects_database_corruption(installed):
    path = installed.root / 'versions/v1/mentors.sqlite3'
    with path.open('ab') as f:
        f.write(b'changed')
    with pytest.raises(ValueError):
        activate(installed.root, 'v1')


def test_recommendation_is_pinned_idempotent_and_owner_isolated(installed, tmp_path):
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'}}), str(uuid4()), 1)
    store = Recommendations(tmp_path / 'jobs.sqlite3')
    request = RecommendationStart(request_id=uuid4(), profile_revision=1)
    job, duplicate = store.create('a', request, installed, profile)
    assert not duplicate and len(job['candidates']) == 2
    assert job['dataset_version'] == 'v1'
    assert store.create('a', request, installed, profile)[1]
    with pytest.raises(LibraryError):
        store.create('a', request.model_copy(update={'top_k': 3}), installed, profile)
    with pytest.raises(LibraryError) as error:
        store.get(job['id'], 'b')
    assert error.value.status == 404
    assert store.history('b') == []


def test_unknown_hard_conditions_not_silently_passed(installed, tmp_path):
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'},
        'constraints': {'description': '只接受有明确招生名额的导师'}}), str(uuid4()), 1)
    request = RecommendationStart(request_id=uuid4(), profile_revision=1, cities=['北京'])
    store = Recommendations(tmp_path / 'jobs.sqlite3')
    job, _ = store.create('a', request, installed, profile)
    assert not job['candidates'] and not job['pending_candidates'], 'known conflicting city is excluded'
    request = RecommendationStart(request_id=uuid4(), profile_revision=1)
    job, _ = store.create('a', request, installed, profile)
    assert not job['candidates'] and len(job['pending_candidates']) == 2


def test_review_body_requires_explicit_display_permission(installed, monkeypatch):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from baoyan.modules.mentor_matching.library.api import create_router

    rows = [
        {'id': 'visible', 'data': {'text': 'approved body', 'display_permission': 'authenticated_display'}},
        {'id': 'withheld', 'data': {'text': 'private body', 'display_permission': 'withheld'}},
        {'id': 'unspecified', 'data': {'text': 'unreviewed body'}},
        {'id': 'empty', 'data': {'text': '  ', 'display_permission': 'authenticated_display'}},
    ]
    rows = [row | {'kind': 'reviews'} for row in rows]
    monkeypatch.setattr(installed, 'records', lambda *args: rows)
    app = FastAPI()
    app.include_router(create_router(installed, lambda: 'owner', lambda: None))
    response = TestClient(app).get('/web-api/mentor-library/mentors/M1/reviews')
    assert response.status_code == 200
    items = response.json()['items']
    assert items[0]['data']['text'] == 'approved body'
    assert all('text' not in item['data'] for item in items[1:])
    assert 'private body' not in response.text and 'unreviewed body' not in response.text


def test_authenticated_api_no_internal_profile_leak_and_compare(installed, tmp_path):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.api import create_router
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'}}), str(uuid4()), 1)
    class Profiles:
        def read(self, owner, revision): return profile if owner == 'a' else None
    app = FastAPI()
    current = {'owner': 'a'}
    app.include_router(create_router(installed, lambda: current['owner'], lambda: None,
        Profiles(), Recommendations(tmp_path / 'api-jobs.sqlite3'), lambda _: None))
    client = TestClient(app)
    base = '/web-api/mentor-library'
    assert client.get(base + '/status').status_code == 200
    assert client.get(base + '/mentors', params={'name': '张明'}).json()['total'] == 2
    result = client.post(base + '/recommendations', json={'request_id': str(uuid4()), 'profile_revision': 1})
    assert result.status_code == 202, result.text
    assert '_profile' not in result.text and '_owner' not in result.text
    identifier = result.json()['id']
    with Recommendations(tmp_path / 'api-jobs.sqlite3').db() as c:
        row = c.execute('SELECT body FROM jobs WHERE id=?', (identifier,)).fetchone()
        legacy = json.loads(row['body'])
        legacy.pop('retrieval_version')
        legacy.pop('normalization_version')
        c.execute('UPDATE jobs SET body=? WHERE id=?', (canonical(legacy), identifier))
    history = client.get(base + '/recommendations')
    assert history.status_code == 200 and history.json()[0]['retrieval_version'] == 'unrecorded'
    result = client.post(base + '/recommendations/' + identifier + '/compare', json={'mentor_ids': ['M1','M2']})
    assert result.status_code == 200
    assert client.post(base + '/recommendations/' + identifier + '/compare', json={'mentor_ids': ['M1','M1']}).status_code == 422
    current['owner'] = 'b'
    assert client.get(base + '/recommendations/' + identifier).status_code == 404
    assert client.get(base + '/recommendations').json() == []
    assert client.get(base + '/attachments/any').status_code == 403


def test_model_cannot_select_another_mentors_evidence():
    from baoyan.modules.mentor_matching.library.explanation import Explanation, apply_explanation
    from baoyan.model_api import ModelError
    job = {'candidates': [{'mentor': {'id': 'M1'}, 'evidence': [{'id':'E1','mentor_id':'M1','text':'方向原文'}]}],
           'pending_candidates': [], '_profile_facts': [{'id':'P1','text':'本人兴趣'}]}
    result = Explanation.model_validate({'items':[{'mentor_id':'M1','evidence_ids':['other'], 'profile_fact_ids':['P1'],'relation':'direction_related'}]})
    with pytest.raises(ModelError):
        apply_explanation(job, result)


def test_new_pages_have_server_spa_routes(web):
    client, *_ = web
    for path in ['/mentor-library', '/mentor-library/matching', '/mentor-library/mentors/M1']:
        assert client.get(path).status_code == 200
    assert client.get('/web-api/mentor-library/missing', headers={'X-Workspace-Client':'web'}).status_code == 404


def test_coverage_separates_insufficient_data_from_retrieval_failure():
    from baoyan.modules.mentor_matching.library.evaluation import evaluate
    result = evaluate([
        {'dataset_version':'v1','relevant': {'A': 2, 'B': 1, 'C': 1}, 'returned': ['A','B','C']},
        {'dataset_version':'v1','relevant': {str(i): 1 for i in range(8)}, 'returned': ['0','1']},
        {'dataset_version':'v1','relevant': {}, 'returned': []},
        {'dataset_version':'v1','relevant': None, 'returned': []},
    ], 5)
    assert result['audited_requests'] == 3 and result['unjudged_requests'] == 1
    assert result['supply_sufficient_rate'] == pytest.approx(1/3)
    assert result['sufficient_supply_coverage'] == 0
    assert result['available_candidate_fulfillment'] == pytest.approx(.7)
    assert result['correct_empty'] == 1
    assert evaluate([], 5)['sufficient_supply_coverage'] is None


def test_worker_charges_once_and_cannot_publish_unbound_evidence(installed, tmp_path, monkeypatch):
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library import explanation
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'}}), str(uuid4()), 1)
    store = Recommendations(tmp_path/'worker.sqlite3')
    payload = RecommendationStart(request_id=uuid4(), profile_revision=1, explain=True)
    job, _ = store.create('a', payload, installed, profile)
    monkeypatch.setenv('MODEL_API_KEY','synthetic-only')
    calls = []
    async def completion(*args, **kwargs):
        calls.append(1)
        candidates = job['candidates'] + job['pending_candidates']
        result = explanation.Explanation(items=[explanation.ExplanationItem(mentor_id=c['mentor']['id'],
            evidence_ids=[c['evidence'][0]['id']], profile_fact_ids=[job['_profile_facts'][0]['id']], relation='direction_related') for c in candidates])
        return result, {'model_requests':1,'total_tokens':20}, 'synthetic'
    monkeypatch.setattr(explanation, 'json_completion', completion)
    explanation.execute(job['id'], store)
    explanation.execute(job['id'], store)
    saved = store.get(job['id'], 'a')
    assert saved['status'] == 'succeeded' and saved['usage']['model_requests'] == 1
    assert len(calls) == 1 and saved['candidates'][0]['explanation']


def test_restart_and_cancel_preserve_baseline(installed, tmp_path):
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'}}), str(uuid4()), 1)
    store = Recommendations(tmp_path/'recovery.sqlite3')
    job, _ = store.create('a', RecommendationStart(request_id=uuid4(),profile_revision=1,explain=True), installed, profile)
    store.update(job['id'], lambda j: j.update(status='running'), expected={'queued'})
    store.recover()
    saved = store.get(job['id'],'a')
    assert saved['status'] == 'interrupted' and saved['can_resume'] and len(saved['candidates']) == 2
    store.update(job['id'],lambda j:j.update(status='cancelled',_cancel=True,can_resume=False),owner='a',expected={'interrupted'})
    from baoyan.modules.mentor_matching.library.explanation import execute
    execute(job['id'],store)
    assert store.get(job['id'],'a')['status'] == 'cancelled'


def test_competing_request_ids_do_not_duplicate_tasks(installed,tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'}}), str(uuid4()), 1)
    store = Recommendations(tmp_path/'concurrent.sqlite3')
    payload=RecommendationStart(request_id=uuid4(),profile_revision=1)
    with ThreadPoolExecutor(max_workers=4) as pool:
        results=list(pool.map(lambda _:store.create('a',payload,installed,profile),range(4)))
    assert len({j['id'] for j,_ in results}) == 1
    assert sum(not duplicate for _,duplicate in results) == 1


def test_complete_backup_restores_pointer_manifest_and_private_tasks(installed,tmp_path):
    from baoyan.modules.mentor_matching.library.backup import snapshot,restore
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    store=Recommendations(tmp_path/'private-jobs.sqlite3')
    with store.db(): pass
    saved=tmp_path/'snapshot'
    files=snapshot(installed.root,store.path,saved)
    assert not any(name.endswith(('-wal','-shm')) for name in files), 'snapshot cannot depend on transient SQLite sidecars'
    assert 'library/current.json' in files and 'library/versions/v1/manifest.json' in files
    recovered=restore(saved,tmp_path/'recovered')
    assert Library(recovered/'library').search(scope='all')['total'] == 3
    assert Recommendations(recovered/'recommendations.sqlite3').history('any') == []
    with (saved/'library/current.json').open('a') as f:f.write('changed')
    with pytest.raises(ValueError):restore(saved,tmp_path/'corrupt-restore')


def test_review_batch_never_fabricates_human_labels_or_overwrites_reviews(installed,tmp_path):
    import importlib.util
    path=Path(__file__).resolve().parents[2]/'scripts/build_mentor_review_batch.py'
    spec=importlib.util.spec_from_file_location('mentor_review_batch',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    output=tmp_path/'review'
    module.build(installed.root,output)
    labels=json.loads((output/'human-labels.json').read_text(encoding='utf-8'))
    metrics=json.loads((output/'指标.json').read_text(encoding='utf-8'))
    assert len(labels)==30 and all(x['relevant'] is None and x['reviewer'] is None for x in labels)
    assert metrics['precision_at_k'] is None and metrics['unjudged_requests']==30
    assert (output/'候选名单.csv').is_file() and (output/'错误案例.md').is_file()
    with pytest.raises(ValueError):module.build(installed.root,output)


def test_only_confirmed_direction_fields_retrieve(installed, tmp_path):
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    data = {'interests': {'custom_topic': '社会学', 'direction_conversation': {
        'messages': [{'role': 'assistant', 'text': '你是否考虑金属有机框架？'},
                     {'role': 'user', 'text': '不考虑，我只想研究社会学。'}],
        'pending_ai_summary': '金属有机框架', 'draft': '金属有机框架'}}}
    store = Recommendations(tmp_path/'facts.sqlite3')
    def create():
        profile = record_profile(StudentProfile.model_validate(data), str(uuid4()), 1)
        return store.create('a', RecommendationStart(request_id=uuid4(), profile_revision=1), installed, profile)[0]
    job = create()
    assert not job['candidates'] and not job['pending_candidates']
    assert all('direction_conversation' not in f['field_path'] for f in job['_profile_facts'])
    data['interests']['accepted_topics'] = ['金属有机框架']
    data['constraints'] = {'mode': '暂无硬性条件'}
    data['location'] = {'mode': '全国均可'}
    job = create()
    assert len(job['candidates']) == 2 and not job['pending_candidates']


def test_initialization_and_recovery_preserve_queued_and_cancelled(tmp_path):
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    store = Recommendations(tmp_path/'restart.sqlite3')
    jobs = [{'id': state, 'status': state, '_cancel': False} for state in ('queued', 'running', 'cancelled')]
    jobs.append({'id': 'cancelling', 'status': 'running', '_cancel': True})
    with store.db() as c:
        for j in jobs:
            c.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (j['id'], 'a', j['id'], '', canonical(j)))
    Recommendations(store.path).init()  # web-only startup cannot interrupt a live execution
    assert store.get('running')['status'] == 'running'
    store.recover()  # worker owns exclusive lock before invoking this
    assert store.queued_ids() == ['queued']
    assert store.get('running')['status'] == 'interrupted'
    assert store.get('cancelled')['status'] == 'cancelled'
    assert store.get('cancelling')['status'] == 'cancelled'


def _cold_initialize(path):
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    with Recommendations(path).db() as c:
        return c.execute('SELECT count(*) FROM jobs').fetchone()[0]


def test_cross_process_cold_initialization(tmp_path):
    from concurrent.futures import ProcessPoolExecutor
    with ProcessPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(_cold_initialize, [tmp_path/'cold.sqlite3'] * 8)) == [0] * 8


def test_real_profile_confirmation_unrestricted_options(web, installed, tmp_path):
    from uuid import uuid4
    from baoyan.modules.profile_intake.schemas import ProfileWrite
    from baoyan.modules.profile_intake.store import ProfileStore
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from test_profile_intake import sample
    client, _, _, _, _, user = web
    data = sample()
    data['interests']['custom_topic'] = '金属有机框架'
    data['constraints'] = {'mode': '暂无硬性条件'}
    data['location'] = {'mode': '全国均可'}
    response = client.post('/web-api/profile-intake/confirm', headers={'X-Workspace-Client':'web', 'Origin':'http://127.0.0.1:18080'},
        json={'student_profile':data, 'expected_revision':0, 'request_id':str(uuid4()), 'confirmed':True, 'data_processing_consent':True})
    assert response.status_code == 200, response.text
    profile = ProfileStore(tmp_path/'data/profile-intake.sqlite3').read(str(user['id']), 1)
    job, _ = Recommendations(tmp_path/'confirmed.sqlite3').create(str(user['id']), RecommendationStart(request_id=uuid4(), profile_revision=1), installed, profile)
    assert len(job['candidates']) == 2 and not job['pending_candidates']


def test_worker_startup_recovers_under_exclusive_lock(tmp_path, monkeypatch):
    from contextlib import contextmanager
    from baoyan.modules.xiaohongshu import worker
    from baoyan.modules.xiaohongshu.settings import Settings
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from huey.consumer import Consumer
    settings = Settings(tmp_path, 'synthetic-review-key')
    monkeypatch.setattr(Settings, 'from_env', classmethod(lambda cls: settings))
    held = []
    @contextmanager
    def lock(directory):
        held.append(True)
        try: yield
        finally: held.clear()
    monkeypatch.setattr(worker, 'worker_lock', lock)
    original = Recommendations.recover
    def recover(self):
        assert held
        original(self)
    monkeypatch.setattr(Recommendations, 'recover', recover)
    store = Recommendations(tmp_path/'mentor-recommendations.sqlite3')
    with store.db() as c:
        for state in ('queued', 'running', 'cancelled'):
            c.execute('INSERT INTO jobs VALUES(?,?,?,?,?)', (state,'a',state,'',canonical({'id':state,'status':state,'_cancel':False})))
    def consume(self):
        assert held
        assert store.get('running')['status'] == 'interrupted'
        assert store.get('queued')['status'] == 'queued'
        assert store.get('cancelled')['status'] == 'cancelled'
    monkeypatch.setattr(Consumer, 'run', consume)
    worker.main()


def test_web_restart_during_model_response_preserves_result(web, installed, monkeypatch):
    import asyncio
    from threading import Event, Thread
    from uuid import uuid4
    from baoyan.modules.mentor_matching.library import explanation
    from baoyan.modules.mentor_matching.library.recommendations import Recommendations
    from baoyan.modules.mentor_matching.library.schemas import RecommendationStart
    from baoyan.modules.profile_intake.schemas import StudentProfile
    from baoyan.modules.profile_intake.store import record_profile
    from baoyan.modules.xiaohongshu.settings import Settings
    from baoyan.web import create_web_app
    client, _, _, _, account_dir, _ = web
    data_dir = account_dir.parent/'data'
    store = Recommendations(data_dir/'mentor-recommendations.sqlite3')
    profile = record_profile(StudentProfile.model_validate({'interests': {'custom_topic': '金属有机框架'}}), str(uuid4()), 1)
    job, _ = store.create('a', RecommendationStart(request_id=uuid4(), profile_revision=1, explain=True), installed, profile)
    entered, release = Event(), Event()
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-only')
    async def complete(*args, **kwargs):
        entered.set()
        assert release.wait(15)
        return explanation.Explanation(items=[explanation.ExplanationItem(mentor_id=c['mentor']['id'], evidence_ids=[c['evidence'][0]['id']], profile_fact_ids=[job['_profile_facts'][0]['id']], relation='direction_related') for c in job['candidates']]), {}, 'synthetic'
    monkeypatch.setattr(explanation, 'json_completion', complete)
    thread = Thread(target=explanation.execute, args=(job['id'], store))
    thread.start()
    try:
        assert entered.wait(15)
        from baoyan.accounts import AccountSettings
        app = create_web_app(Settings(data_dir, 'synthetic-review-key'),
                             account_settings=AccountSettings(account_dir.parent/'restart-accounts'))
        async def restart():
            async with app.router.lifespan_context(app):
                assert store.get(job['id'])['status'] == 'running'
        asyncio.run(restart())
    finally:
        release.set()
        thread.join(15)
    assert not thread.is_alive()
    assert store.get(job['id'])['status'] == 'succeeded'
