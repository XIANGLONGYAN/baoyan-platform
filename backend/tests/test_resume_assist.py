"""AI 修改 and AI 审阅 of structured resumes: change splitting, fact checks, idempotency, limits and owner isolation.

Real cookie sessions and SQLite. Every model call is a synthetic function; nothing reaches a paid API.
All resume content is the fictional 【示例】 sample.
"""
import json
import sqlite3
from uuid import uuid4

import pytest

from test_web import HEADERS, signup, web
from test_profile_intake import sample as profile_sample, submission
from baoyan.model_api import ModelError
from baoyan.modules.profile_intake.context import Evidence
from baoyan.modules.materials.resume import assist
from baoyan.modules.materials.resume.assist import Facts, ModelIssue, ModelReview, ModelRevision, compose, diff, merge
from baoyan.modules.materials.resume.model import ResumeContent, sample
from baoyan.modules.materials.store import MaterialStore

BASE = '/web-api/materials'
USAGE = {'model_requests': 1, 'total_tokens': 10}


def content():
    return sample('classic')


def data():
    return content().model_dump(mode='json')


def section(value, sid):
    return next(s for s in value['sections'] if s['id'] == sid)


def entry(value, eid):
    return next(e for s in value['sections'] for e in s['entries'] if e['id'] == eid)


def create(client):
    body = {'request_id': str(uuid4()), 'title': '合成结构化简历', 'template': 'classic', 'content': data()}
    response = client.post(BASE + '/resume', json=body, headers=HEADERS)
    assert response.status_code == 201, response.text
    return response.json()


def configure(monkeypatch):
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-model-key')
    monkeypatch.setenv('MODEL_API_BASE', 'https://api.deepseek.com/v1')


def revision(value, summary='写明本人负责的环节'):
    return ModelRevision.model_validate({'summary': summary, **value})


def proposed():
    """Rewrites one research entry from its own facts, invents a number and an award, moves and removes things."""
    value = data()
    entry(value, 'res-1')['bullets'] = ['负责访谈提纲设计，完成 20 份深度访谈的转录与 NVivo 编码',
                                        '设计并发放问卷，回收有效问卷 412 份，用 Python 完成数据清洗']
    entry(value, 'res-2')['bullets'].append('回收问卷 999 份')
    projects = section(value, 'projects')
    projects['entries'] = [e for e in projects['entries'] if e['id'] != 'pro-2']
    value['sections'] = [projects] + [s for s in value['sections'] if s['id'] != 'projects']
    section(value, 'awards')['entries'].append({'id': 'new-1', 'title': '国家奖学金', 'start': '2025.10'})
    return value


# ---------- pure functions ----------

def test_merge_keeps_unadopted_items_in_place():
    base, proposal = ['a', 'b', 'c'], ['c', 'x', 'a']  # b removed, x added, order changed
    assert merge(base, proposal, lambda i: True, lambda i: True, True) == proposal
    assert merge(base, proposal, lambda i: False, lambda i: False, False) == base
    assert merge(base, proposal, lambda i: True, lambda i: False, False) == ['a', 'b', 'c', 'x']
    assert merge(base, proposal, lambda i: False, lambda i: False, True) == ['c', 'a', 'b']
    assert merge(base, proposal, lambda i: True, lambda i: True, False) == ['a', 'c', 'x']


def test_diff_splits_a_proposal_into_changes_that_compose_back():
    base = content()
    proposal = ResumeContent.model_validate({**proposed(), 'sections': [
        {**s, 'entries': [{**e, 'id': 'added1' if e['id'] == 'new-1' else e['id']} for e in s['entries']]} for s in proposed()['sections']]})
    changes = diff(base, proposal)
    assert [c.id for c in changes] == ['order', 'entry:pro-2', 'entry:res-1', 'entry:res-2', 'entry:added1']
    by_id = {c.id: c for c in changes}
    assert by_id['entry:pro-2'].op == 'remove' and by_id['entry:added1'].op == 'add' and by_id['entry:res-1'].op == 'update'
    assert by_id['entry:res-1'].label == '科研经历 · 短视频平台中的公共议题传播'
    lines = [(line.kind, line.text) for line in by_id['entry:res-1'].lines]
    assert ('removed', '负责访谈提纲设计，完成 20 份深度访谈的转录与 NVivo 编码，提炼出 3 类议题扩散路径') in lines
    assert ('added', '负责访谈提纲设计，完成 20 份深度访谈的转录与 NVivo 编码') in lines
    assert by_id['order'].lines[1].text.startswith('项目与实践、教育背景')
    assert compose(base, proposal, {c.id for c in changes}) == proposal
    assert compose(base, proposal, set()) == base
    only = compose(base, proposal, {'entry:res-1'})
    assert [s.id for s in only.sections] == [s.id for s in base.sections]
    assert entry(only.model_dump(), 'res-1') == entry(proposal.model_dump(), 'res-1')
    assert entry(only.model_dump(), 'pro-2') and diff(base, only)[0].id == 'entry:res-1'


@pytest.mark.parametrize('text, reason', [
    ('回收有效问卷 999 份', '数字'),
    ('发表《一篇不存在的论文》', '《一篇不存在的论文》'),
    ('在清华大学访学', '清华大学'),
    ('获北京大学优秀论文奖', '北京大学'),
    ('获省级一等奖', '一等奖'),
    ('熟练使用 Stata 完成回归', 'Stata'),
    ('以第一作者身份完成报告', '第一作者'),
])
def test_facts_reject_what_the_inputs_do_not_contain(text, reason):
    assert reason in Facts(content(), []).problem(text)


@pytest.mark.parametrize('text', [
    '负责访谈提纲设计，完成 20 份深度访谈的转录与 NVivo 编码',  # rephrased from the resume
    '课程论文《地方媒体融合转型中的编辑角色》获学院优秀课程论文',
    '获全国大学生广告艺术大赛省级二等奖',
    '用 python 完成数据清洗',  # case does not matter
    '尚未以第一作者发表论文',  # a negated claim adds nothing
    '课程论文获学院优秀课程论文',  # 获 starts a phrase, not the name 文获学院
    '随课题组赴县级融媒体中心调研，在校报融媒体中心任副主编',
])
def test_facts_accept_rephrasing_of_the_inputs(text):
    assert Facts(content(), []).problem(text) is None


def test_engine_numeric_tokens_work_with_chinese_quantities():
    facts = Facts(ResumeContent(), [])
    assert '数字' in facts.problem('完成20份访谈，整理三篇论文')
    facts = Facts(ResumeContent(), [], '带领12人团队，雅思6.5')
    assert facts.problem('带领十二人团队，雅思6.5') is None
    assert '6.6' in facts.problem('雅思6.6')


def fact(text, role='self_report', path='student_profile.experience.manual_story'):
    return Evidence(id='P1', source='合成', text=text, confirmed=True, field_path=path, role=role)


def test_wishes_and_target_year_are_not_facts():
    target = fact('2028', 'target_time', 'student_profile.background.entry_year')
    wish = fact('希望到北京大学读研', 'preference', 'student_profile.goal.goals[0]')
    facts = Facts(content(), [target, wish])
    assert '2028' in facts.problem('【示例】华东某大学（2024.09 – 2028.06）')
    assert '北京大学' in facts.problem('北京大学新闻与传播学院')


def test_institutions_compare_the_whole_name():
    facts = Facts(content(), [fact('本科就读于华东师范大学传播学院')])
    assert '北京师范大学' in facts.problem('在北京师范大学交换')
    assert '上海交通大学' in Facts(content(), [fact('西安交通大学')]).problem('上海交通大学')
    for same in ('华东师范大学', '在华东师范大学访学', '师范大学'):
        assert facts.problem(same) is None, same


def test_chinese_numerals_and_negated_claims():
    facts = Facts(content(), [])
    assert '15' in facts.problem('带领十五人团队完成调研')
    assert '17' in facts.problem('整理十七篇论文')
    assert '发表' in facts.problem('发表课程论文《地方媒体融合转型中的编辑角色》')
    assert facts.problem('带领十二人编辑团队，推动建立选题会与三审流程') is None  # 12 and 三审 are in the resume
    assert facts.problem('大三期间参与调研') is None
    refused = Facts(content(), [], '别把我写成主导，我只是参与')
    assert '主导' in refused.problem('主导访谈提纲设计')
    assert Facts(content(), [], '其实这个课题是我主导的').problem('主导访谈提纲设计') is None


def test_an_update_draws_numbers_and_levels_from_its_own_entry():
    base = content()
    value = data()
    entry(value, 'res-2')['bullets'][0] += '，回收问卷 412 份'  # 412 belongs to res-1
    entry(value, 'awd-1')['subtitle'] = '校级二等奖'  # 校级 appears only in other awards
    entry(value, 'res-1')['bullets'][0] = '负责访谈提纲设计，完成 20 份深度访谈的转录与编码'
    proposal, changes, dropped = assist.checked(base, ResumeContent.model_validate(value), Facts(base, []))
    assert [c.id for c in changes] == ['entry:res-1']
    assert {d.label: d.reason for d in dropped} == {'科研经历 · 县级融媒体中心的用户参与机制': '资料中没有的数字：412',
                                                    '获奖 · 全国大学生广告艺术大赛': '资料中没有的名称：校级'}
    # A new entry may still draw on the whole resume.
    value = data()
    section(value, 'research')['entries'].append({'id': 'merged', 'title': '短视频平台中的公共议题传播（续）', 'bullets': ['回收有效问卷 412 份']})
    proposal, changes, dropped = assist.checked(base, ResumeContent.model_validate(value), Facts(base, []))
    assert [c.id for c in changes] == ['entry:merged'] and not dropped


def test_instruction_and_profile_are_sources_too():
    assert Facts(content(), [], '我还获得过国家奖学金（2025年）').problem('国家奖学金 2025') is None
    assert Facts(content(), []).problem('国家奖学金 2025') is not None


# ---------- endpoints ----------

def test_revise_returns_checked_changes_and_saves_nothing(web, monkeypatch):
    client, *_ = web
    record = create(client)
    configure(monkeypatch)
    calls = []

    async def revise(config, payload):
        calls.append(payload)
        return revision(proposed()), USAGE, 'synthetic-model'

    monkeypatch.setattr(assist, 'model_revise', revise)
    body = {'request_id': str(uuid4()), 'document_id': record['id'], 'content': data(), 'instruction': '科研经历写得太空，突出我负责的部分'}
    response = client.post(BASE + '/resume/revise', json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert calls[0]['instruction'] == body['instruction'] and calls[0]['resume'] == data() and calls[0]['section_id'] is None
    assert [c['id'] for c in result['changes']] == ['order', 'entry:pro-2', 'entry:res-1']
    assert result['summary'] == '写明本人负责的环节'
    assert {d['label']: d['reason'] for d in result['dropped']} == {
        '科研经历 · 县级融媒体中心的用户参与机制': '资料中没有的数字：999', '获奖 · 国家奖学金': '资料中没有的数字：2025-10'}
    proposal = result['content']
    assert entry(proposal, 'res-1')['bullets'][1] == '设计并发放问卷，回收有效问卷 412 份，用 Python 完成数据清洗'
    assert entry(proposal, 'res-2') == entry(data(), 'res-2') and len(section(proposal, 'awards')['entries']) == 3
    assert 'model' not in result and 'usage' not in result
    # Nothing is saved; the same request replays without a second model call.
    assert client.get(f"{BASE}/documents/{record['id']}", headers=HEADERS).json()['revision'] == 1
    assert client.post(BASE + '/resume/revise', json=body, headers=HEADERS).json() == result and len(calls) == 1
    conflict = client.post(BASE + '/resume/revise', json={**body, 'instruction': '换一个要求'}, headers=HEADERS)
    assert conflict.status_code == 409 and conflict.json()['detail']['code'] == 'MATERIAL_REQUEST_CONFLICT'
    # Adopting everything and saving goes through the engine's save.
    save = {'expected_revision': 1, 'title': record['title'], 'template': 'classic', 'content': proposal}
    assert client.put(f"{BASE}/resume/{record['id']}", json=save, headers=HEADERS).json()['revision'] == 2


def test_revise_scoped_to_a_section_reverts_everything_else(web, monkeypatch):
    client, *_ = web
    record = create(client)
    configure(monkeypatch)

    async def revise(config, payload):
        value = proposed()
        value['basics']['intent'] = '传播学 学术型硕士'
        return revision(value), USAGE, 'synthetic-model'

    monkeypatch.setattr(assist, 'model_revise', revise)
    body = {'request_id': str(uuid4()), 'document_id': record['id'], 'content': data(), 'instruction': '精简这一节', 'section_id': 'research'}
    result = client.post(BASE + '/resume/revise', json=body, headers=HEADERS).json()
    assert [c['id'] for c in result['changes']] == ['entry:res-1']
    assert result['content']['basics'] == data()['basics'] and [s['id'] for s in result['content']['sections']] == [s['id'] for s in data()['sections']]
    missing = client.post(BASE + '/resume/revise', json={**body, 'request_id': str(uuid4()), 'section_id': 'nope'}, headers=HEADERS)
    assert missing.status_code == 422 and missing.json()['detail']['code'] == 'ASSIST_SECTION_NOT_FOUND'


def test_revise_accepts_numbers_from_the_profile(web, monkeypatch):
    client, *_ = web
    profile = profile_sample()
    profile['experience'] = {'status': '有相关经历或成果', 'manual_story': '县级融媒体中心调研中整理访谈记录 37 份。'}
    assert client.post('/web-api/profile-intake/confirm', json=submission(profile=profile), headers=HEADERS).status_code == 200
    record = create(client)
    configure(monkeypatch)

    async def revise(config, payload):
        assert any('37 份' in fact['text'] for fact in payload['profile_facts'])
        value = data()
        entry(value, 'res-2')['bullets'][1] = '随课题组赴 2 家县级融媒体中心实地调研，整理访谈记录 37 份'
        return revision(value), USAGE, 'synthetic-model'

    monkeypatch.setattr(assist, 'model_revise', revise)
    body = {'request_id': str(uuid4()), 'document_id': record['id'], 'content': data(), 'instruction': '补上访谈份数'}
    result = client.post(BASE + '/resume/revise', json=body, headers=HEADERS).json()
    assert [c['id'] for c in result['changes']] == ['entry:res-2'] and not result['dropped']


def application(client, school='【示例】复旦大学'):
    item = str(uuid4())
    response = client.post('/web-api/applications/projects', headers=HEADERS, json={'request_id': str(uuid4()), 'data': {
        'school': school, 'department': '新闻学院', 'program': '夏令营', 'notes': '重视量化研究方法',
        'checklist': [{'id': item, 'title': '个人简历'}]}})
    assert response.status_code == 201, response.text
    return response.json()


def test_review_lists_located_issues_and_checks_each_fix(web, monkeypatch):
    client, *_ = web
    record = create(client)
    project = application(client)
    configure(monkeypatch)
    calls = []

    async def review(config, payload):
        calls.append(payload)
        return ModelReview(issues=[
            ModelIssue(section_id='research', entry_id='res-1', field='bullet', bullet=2, problem='成果写得不具体',
                       replacement='执笔研究报告“议题框架”一章，项目中期检查获评“优秀”'),
            ModelIssue(entry_id='res-2', field='bullet', bullet=0, problem='缺少数量', replacement='梳理文献 85 篇'),
            ModelIssue(section_id='projects', entry_id='pro-1', field='bullet', bullet=1, problem='与目标无关', replacement=''),
            ModelIssue(section_id='education', entry_id='edu-1', field='title', problem='学校名称', replacement='【示例】复旦大学'),
            ModelIssue(section_id='skills', problem='技能未分主次'),
            ModelIssue(section_id='nowhere', entry_id='nobody', problem='整体偏长'),
        ]), USAGE, 'synthetic-model'

    monkeypatch.setattr(assist, 'model_review', review)
    body = {'request_id': str(uuid4()), 'document_id': record['id'], 'content': data(), 'application_id': project['id']}
    response = client.post(BASE + '/resume/review', json=body, headers=HEADERS)
    assert response.status_code == 200, response.text
    result = response.json()
    assert calls[0]['target'] == {'school': '【示例】复旦大学', 'department': '新闻学院', 'program': '夏令营', 'cycle': '预推免', 'notes': '重视量化研究方法'}
    issues = {i['problem']: i for i in result['issues']}
    assert issues['成果写得不具体']['change_id'] == 'entry:res-1' and issues['成果写得不具体']['bullet'] == 2
    assert issues['缺少数量']['change_id'] is None and issues['缺少数量']['entry_id'] == 'res-2'
    assert issues['与目标无关']['change_id'] == 'entry:pro-1'
    # The target school is context, not a fact about the student.
    assert issues['学校名称']['change_id'] is None
    assert issues['技能未分主次'] == {'id': issues['技能未分主次']['id'], 'section_id': 'skills', 'entry_id': None, 'bullet': None,
                                  'label': '技能', 'problem': '技能未分主次', 'change_id': None}
    assert issues['整体偏长']['label'] == '整体'
    assert [c['id'] for c in result['changes']] == ['entry:res-1', 'entry:pro-1']  # in resume order
    assert entry(result['content'], 'pro-1')['bullets'] == entry(data(), 'pro-1')['bullets'][:1]
    assert {d['reason'] for d in result['dropped']} == {'资料中没有的数字：85', '资料中没有的名称：复旦大学'}
    # Without an application the target is empty; an unknown one is refused.
    plain = client.post(BASE + '/resume/review', json={**body, 'request_id': str(uuid4()), 'application_id': None}, headers=HEADERS)
    assert plain.status_code == 200 and calls[-1]['target'] is None
    unknown = client.post(BASE + '/resume/review', json={**body, 'request_id': str(uuid4()), 'application_id': str(uuid4())}, headers=HEADERS)
    assert unknown.status_code == 404 and unknown.json()['detail']['code'] == 'APPLICATION_NOT_FOUND'


def test_assist_is_owner_isolated(web, monkeypatch):
    client, _, _, _, account_dir, first_user = web
    record = create(client)
    project = application(client)
    text = client.post(BASE + '/documents', json={'kind': 'statement', 'title': '合成陈述', 'body': '正文'}, headers=HEADERS).json()
    configure(monkeypatch)
    calls = []

    async def never(config, payload):
        calls.append(payload)
        raise AssertionError('the model must not be called')

    monkeypatch.setattr(assist, 'model_revise', never)
    monkeypatch.setattr(assist, 'model_review', never)
    revise = {'request_id': str(uuid4()), 'document_id': text['id'], 'content': data(), 'instruction': '改短'}
    response = client.post(BASE + '/resume/revise', json=revise, headers=HEADERS)
    assert response.status_code == 422 and response.json()['detail']['code'] == 'RESUME_KIND_REQUIRED'
    client.post('/web-api/auth/logout', headers=HEADERS)
    signup(client, account_dir, 'assist-second@example.com')
    headers = {**HEADERS, 'X-User-Id': first_user['id']}
    response = client.post(BASE + '/resume/revise', json={**revise, 'document_id': record['id']}, headers=headers)
    assert response.status_code == 404 and response.json()['detail']['code'] == 'DOCUMENT_NOT_FOUND'
    own = create(client)
    review = {'request_id': str(uuid4()), 'document_id': own['id'], 'content': data(), 'application_id': project['id']}
    response = client.post(BASE + '/resume/review', json=review, headers=headers)
    assert response.status_code == 404 and response.json()['detail']['code'] == 'APPLICATION_NOT_FOUND'
    assert not calls


def test_assist_validation_and_size_limits(web, monkeypatch):
    client, *_ = web
    record = create(client)
    body = {'request_id': str(uuid4()), 'document_id': record['id'], 'content': data(), 'instruction': '改短'}
    for change in ({'instruction': '   '}, {'instruction': '改' * 1001}, {'section_id': '../x'}, {'extra': 1}, {'content': {'basics': {'name': '甲' * 41}}}):
        assert client.post(BASE + '/resume/revise', json={**body, **change}, headers=HEADERS).status_code == 422, change
    big = data()
    section(big, 'research')['entries'] = [dict(entry(big, 'res-1'), id=f'big-{n}', bullets=['长' * 500] * 10) for n in range(5)]
    assert client.post(BASE + '/resume/revise', json={**body, 'content': big}, headers=HEADERS).status_code == 422
    oversize = client.post(BASE + '/resume/revise', content=json.dumps({**body, 'instruction': 'x' * 300_000}),
                           headers={**HEADERS, 'Content-Type': 'application/json'})
    assert oversize.status_code == 413
    # No model configured.
    response = client.post(BASE + '/resume/revise', json=body, headers=HEADERS)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_NOT_CONFIGURED'
    configure(monkeypatch)
    monkeypatch.setattr(assist, 'MAX_CONTEXT', 500)
    response = client.post(BASE + '/resume/revise', json={**body, 'request_id': str(uuid4())}, headers=HEADERS)
    assert response.status_code == 422 and response.json()['detail']['code'] == 'MATERIAL_CONTEXT_TOO_LARGE'


def test_model_failures_keep_their_codes_and_are_not_retried(web, monkeypatch):
    client, *_ = web
    record = create(client)
    configure(monkeypatch)
    calls = []

    async def failing(config, payload):
        calls.append(payload)
        raise ModelError('MODEL_UNAVAILABLE')

    async def broken(config, payload):
        # Eighteen sections: more than a resume may hold once the server assigns ids.
        return ModelRevision.model_construct(summary='', basics=content().basics,
                                             sections=[assist.ModelSection.model_validate(s) for s in data()['sections']] * 3), USAGE, 'm'

    monkeypatch.setattr(assist, 'model_revise', failing)
    body = {'request_id': str(uuid4()), 'document_id': record['id'], 'content': data(), 'instruction': '改短'}
    response = client.post(BASE + '/resume/revise', json=body, headers=HEADERS)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_UNAVAILABLE'
    replay = client.post(BASE + '/resume/revise', json=body, headers=HEADERS)
    assert replay.status_code == 409 and replay.json()['detail']['code'] == 'MODEL_UNAVAILABLE' and len(calls) == 1
    monkeypatch.setattr(assist, 'model_revise', broken)
    response = client.post(BASE + '/resume/revise', json={**body, 'request_id': str(uuid4())}, headers=HEADERS)
    assert response.status_code == 503 and response.json()['detail']['code'] == 'MODEL_INVALID_RESULT'


def test_one_request_at_a_time_and_a_daily_limit(tmp_path, monkeypatch):
    store = MaterialStore(tmp_path / 'materials')
    store.init()
    assert assist.reserve(store, 'owner', uuid4(), 'resume-revise', 'a') is None
    with pytest.raises(assist.GenerationState) as error:
        assist.reserve(store, 'owner', uuid4(), 'resume-revise', 'b')
    assert error.value.code == 'ASSIST_IN_PROGRESS'
    assert assist.reserve(store, 'other', uuid4(), 'resume-review', 'c') is None  # owners do not block each other
    with store.connection() as db:
        db.execute("UPDATE resume_assists SET state='completed', result=?", (assist.AssistRead(content=content(), changes=[]).model_dump_json(),))
    monkeypatch.setattr(assist, 'OWNER_DAILY', 1)
    with pytest.raises(assist.GenerationState) as error:
        assist.reserve(store, 'owner', uuid4(), 'resume-revise', 'd')
    assert error.value.code == 'ASSIST_LIMIT_REACHED' and assist.state_error(error.value).status_code == 429
    monkeypatch.setattr(assist, 'OWNER_DAILY', 100)
    monkeypatch.setattr(assist, 'GLOBAL_PENDING', 0)
    with pytest.raises(assist.GenerationState) as error:
        assist.reserve(store, 'third', uuid4(), 'resume-revise', 'e')
    assert error.value.code == 'ASSIST_BUSY' and assist.state_error(error.value).status_code == 503


def test_existing_database_gains_the_assist_table_on_startup(tmp_path):
    root = tmp_path / 'materials'
    MaterialStore(root).init()
    with sqlite3.connect(root / 'materials.sqlite3') as db:  # a database from before AI 修改 existed
        db.execute('DROP TABLE resume_assists')
    store = MaterialStore(root)
    store.init()
    store.init()  # idempotent
    with sqlite3.connect(root / 'materials.sqlite3') as db:
        assert db.execute("SELECT 1 FROM sqlite_master WHERE name='resume_assists'").fetchone()
    request = uuid4()
    assert assist.reserve(store, 'owner', request, 'resume-review', 'x') is None
    assist.finish(store, 'owner', request, assist.AssistRead(content=content(), changes=[]))
    assert assist.reserve(store, 'owner', request, 'resume-review', 'x').content == content()
    with pytest.raises(assist.Conflict):
        assist.reserve(store, 'owner', request, 'resume-revise', 'x')
