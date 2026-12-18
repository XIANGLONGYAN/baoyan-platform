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


def test_report_addresses_reader_without_editing_sources_or_manual_notes(prepared):
    from baoyan.modules.mentor_matching.discovery import public_job
    from baoyan.modules.mentor_matching.discovery_report import USER_FACING_STYLE
    client, _, discovery, *_ = prepared
    result = discovery['result']
    candidate = result['candidates'][0]
    candidate.update(fit_reason='对应用户对半导体电子化学品纯化的兴趣。',
                     preparation='结合用户经历，阅读用户行为研究。')
    result.update(summary='用户的目标是研究用户体验。', clarifications=['用户可询问导师。'])
    original = copy.deepcopy(result)
    client.app.state.discoveries.save(discovery)
    shown = public_job(discovery).result
    assert '用“你”或“你的”' in USER_FACING_STYLE
    assert shown.candidates[0].fit_reason == '对应你对半导体电子化学品纯化的兴趣。'
    assert shown.candidates[0].preparation == '结合你的经历，阅读用户行为研究。'
    assert shown.summary == '你的目标是研究用户体验。'
    assert shown.clarifications == ['你可询问导师。']
    assert result == original
    item, _ = add(client, discovery)
    assert item['target']['fit_reason'] == item['matches'][0]['target']['fit_reason'] == shown.candidates[0].fit_reason
    assert item['preferences']['personal_info']['match_explanation'] == shown.candidates[0].fit_reason
    edited, _ = edit(client, item, personal_info={'match_explanation':'我希望做用户访谈。'})
    assert edited.json()['preferences']['personal_info']['match_explanation'] == '我希望做用户访谈。'


OUTREACH = '/web-api/mentor-outreach/jobs'


def test_evidence_handoff_uses_saved_version_and_explicit_selection(prepared, monkeypatch, tmp_path):
    from baoyan.modules.materials import service as materials
    from baoyan.modules.materials.schemas import Generated
    from baoyan.modules.mentor_matching.outreach.schemas import ResearchResult, ProjectLead, Quote
    client, user, discovery, initial, *_ = prepared
    finish(client, initial)
    discovery['request']['question'] = '平台治理研究'
    discovery['result']['candidates'][0]['profile_fact_ids'] = ['P1']
    from baoyan.modules.profile_intake.context import profile_facts
    from baoyan.modules.profile_intake.schemas import ProfileRead
    discovery['result']['profile_facts'] = [f.model_dump() for f in profile_facts(ProfileRead.model_validate(discovery['_profile']))]
    assert len(discovery['result']['profile_facts']) > 1
    discovery['result']['sources'][0]['text'] += '张老师主持社会治理项目，2025至2027。'
    client.app.state.discoveries.save(discovery)
    item, _ = add(client, discovery)
    assert item['match_question'] == '平台治理研究'
    assert [f['id'] for f in item['profile_facts']] == ['P1']
    info = dict(research='协同治理与问卷方法', email='saved@example.com', match_explanation='不应带入的个人判断',
                research_notes=[dict(kind='paper', text='待核论文', source='刊物'),
                                dict(kind='training', text='私有培养评价', source='访谈'),
                                dict(kind='project', text='个人记录项目', period='2024', source='项目指南')])
    invalid,_ = edit(client, item, personal_info={'research_notes':[dict(kind='training',text='无来源',source=' ')]})
    assert invalid.status_code == 422
    response,_ = edit(client, item, personal_info=info, note='绝密备注', tags=['私人标签'])
    assert response.status_code == 200
    item = response.json()
    body = dict(intent_id=item['id'],request_id=str(uuid4()),max_searches=0,max_pages=1)
    created = client.post(OUTREACH, json=body, headers=HEADERS)
    assert created.status_code == 202, created.text
    job = created.json()
    assert job['intent_snapshot']['revision'] == item['revision']
    assert job['intent_snapshot']['contact_email'] == info['email']
    assert job['target']['fit_reason'] == '' and not job['target']['profile_fact_ids']
    assert job['intent_snapshot']['my_reason']==info['match_explanation']
    assert not any(text in created.text for text in ['绝密备注','私有培养评价','私人标签'])
    later,_ = edit(client,item,personal_info={'research':'后续编辑'})
    assert later.status_code == 200
    assert client.post(OUTREACH,json=body,headers=HEADERS).json() == job
    second = client.post(OUTREACH,json={**body,'request_id':str(uuid4())},headers=HEADERS)
    assert second.status_code == 202, second.text
    new = second.json()
    assert new['intent_snapshot']['research'] == '后续编辑'

    async def extract(config, task, sources, facts):
        assert not facts
        return ResearchResult(papers=[],gaps=[],projects=[
            ProjectLead(title='社会治理项目',evidence=Quote(source_id='DS1',quote='张老师主持社会治理项目，2025至2027'),period='永久在研'),
            ProjectLead(title='虚构题名',evidence=Quote(source_id='DS1',quote='虚构题名没有原文'))]), {}, 'synthetic-model'
    finished = finish(client,job,model_fn=extract)
    assert finished['projects'] == [{'title':'社会治理项目','period':'','fit_note':'',
                                    'evidence':{'source_id':'DS1','quote':'张老师主持社会治理项目，2025至2027'}}]
    async def draft(config,payload,evidence):
        assert not payload.profile_revision
        assert [e.id for e in evidence if e.role == 'mentor_research'] == ['M0','IR','IN1','IJ0']
        assert not any(e.id.startswith('P') for e in evidence)
        text = '\n'.join(e.text for e in evidence)
        assert all(x in text for x in ['研究方向为平台治理','协同治理与问卷方法','个人记录项目','社会治理项目'])
        assert not any(x in text for x in ['后续编辑','私有培养评价','待核论文','探索参考','绝密备注','私人标签','不应带入的个人判断'])
        return Generated(title='联系草稿', body='张老师您好，我想了解平台治理项目。', evidence_ids=['M0','IN1','IJ0'],missing_information=[]),{},'synthetic-model'
    monkeypatch.setattr(materials,'call_model',draft)
    path = f"{OUTREACH}/{job['id']}/drafts"
    project = finished['projects'][0]
    project_signature = json.dumps([project['title'], project['period'] or '',
                                    project['evidence']['source_id'], project['evidence']['quote']],
                                   ensure_ascii=False, separators=(',', ':'))
    draft_body = dict(use_profile=False,request_id=str(uuid4()),target_confirmed=True,use_research=True,
                      note_ids=[1],project_ids=[0],project_signatures=[project_signature])
    for invalid in [dict(note_ids=[0]),dict(note_ids=[-1]),dict(project_ids=[4],project_signatures=['x']),
                    dict(project_ids=[0],project_signatures=[]),dict(note_ids=[1,1])]:
        assert client.post(path,json={**draft_body,**invalid},headers=HEADERS).status_code == 422
    stale = client.post(path,json={**draft_body,'project_signatures':['stale']},headers=HEADERS)
    assert stale.status_code == 409 and stale.json()['detail']['code'] == 'OUTREACH_PROJECTS_CHANGED'
    result = client.post(path,json=draft_body,headers=HEADERS)
    assert result.status_code == 200, result.text
    assert result.json()['mentor_context']['source_refs'] == ['DS1']
    assert client.post('/web-api/auth/logout', headers=HEADERS).is_success
    signup(client, tmp_path/'accounts', 'other-handoff@example.com')
    assert client.post(OUTREACH,json=body,headers=HEADERS).status_code == 404
    assert client.post(path,json=draft_body,headers=HEADERS).status_code == 404


def test_edited_identity_cannot_reuse_old_person_evidence(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    edited,_ = edit(client,item,personal_info={'name':'另一位老师','school':'合成大学',
        'email':'old@example.com','homepage':'https://synthetic.edu.cn/old','research':'旧方向',
        'research_notes':[dict(kind='project',text='旧项目',source='旧来源')]})
    assert edited.status_code == 200
    old_link='https://synthetic.edu.cn/teacher'
    new_link='https://synthetic.edu.cn/new'
    for path,extra,expected in [
        (OUTREACH,{'intent_id':item['id'],'paper_urls':[old_link,new_link]},[new_link]),
        (BASE+'/'+item['id']+'/preparations',{},[]),
    ]:
        body={'request_id':str(uuid4()), **extra}
        response = client.post(path,json=body,headers=HEADERS)
        assert response.status_code == 202, response.text
        job = response.json()
        assert job['request']['paper_urls'] == expected
        replay = client.post(path,json=body,headers=HEADERS)
        assert replay.status_code == 202 and replay.json()['id'] == job['id']
        assert job['target']['name'] == '另一位老师' and job['sources'] == []
        assert not job['target']['identity_evidence'] and not job['target']['research_evidence']
        assert not job['target']['email'] and not job['target']['fit_reason']
        assert job['intent_snapshot']['revision'] == edited.json()['revision']
        assert not job['intent_snapshot']['matches'] and not job['intent_snapshot']['notes']
        assert not job['intent_snapshot']['contact_email'] and not job['target']['official_profile']


def test_identity_switch_blocks_percent_equivalent_note_links(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    info = item['preferences']['personal_info']
    other, _ = edit(client, item, personal_info={**info, 'name': '另一位老师', 'research_notes': [
        dict(kind='project', text='乙的项目', source='https://synthetic.edu.cn/中', period='2024')]})
    assert other.status_code == 200, other.text
    back, _ = edit(client, other.json(), personal_info={**info, 'research_notes': []})
    assert back.status_code == 200, back.text
    pasted = 'https://synthetic.edu.cn/%E4%B8%AD'
    response = client.post(OUTREACH, json={'request_id': str(uuid4()), 'intent_id': item['id'],
                                           'paper_urls': [pasted]}, headers=HEADERS)
    assert response.status_code == 202, response.text
    assert response.json()['request']['paper_urls'] == []
    bad = client.post(OUTREACH, json={'request_id': str(uuid4()), 'intent_id': item['id'],
                                      'paper_urls': ['https://example.org/paper/a']}, headers=HEADERS)
    assert bad.status_code == 422


def test_identity_edit_keeps_links_recorded_for_the_new_teacher(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    old_note='https://synthetic.edu.cn/old-project'
    new_note='https://synthetic.edu.cn/new-project'
    info=item['preferences']['personal_info']
    before,_=edit(client,item,personal_info={**info,'research_notes':[dict(kind='project',text='原老师的项目',source=old_note)]})
    assert before.status_code==200,before.text
    after,_=edit(client,before.json(),personal_info={**info,'name':'另一位老师',
        'research_notes':[dict(kind='project',text='新老师的项目',source=new_note)]})
    assert after.status_code==200,after.text
    body={'request_id':str(uuid4()),'intent_id':item['id'],'paper_urls':[new_note,old_note]}
    response=client.post(OUTREACH,json=body,headers=HEADERS)
    assert response.status_code==202,response.text
    assert response.json()['request']['paper_urls']==[new_note]


def test_note_edit_after_identity_round_trip_keeps_original_owner(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    info = item['preferences']['personal_info']
    original_name = info.get('name') or item['target']['name']
    old_note = 'https://synthetic.edu.cn/old-project'
    new_note = 'https://synthetic.edu.cn/new-project'
    first, _ = edit(client, item, personal_info={**info, 'research_notes': [
        dict(kind='project', text='原老师项目', source=old_note, period='2024')]})
    assert first.status_code == 200, first.text
    other, _ = edit(client, first.json(), personal_info={**info, 'name': '另一位老师', 'research_notes': [
        dict(kind='project', text='原老师项目', source=old_note, period='2024'),
        dict(kind='project', text='新老师项目', source=new_note, period='2024')]})
    assert other.status_code == 200, other.text
    notes = other.json()['preferences']['personal_info']['research_notes']
    assert len({n['id'] for n in notes}) == 2 and all(n['id'] for n in notes)
    back, _ = edit(client, other.json(), personal_info={**info, 'name': original_name, 'research_notes': notes})
    assert back.status_code == 200, back.text
    back_notes = back.json()['preferences']['personal_info']['research_notes']
    edited, _ = edit(client, back.json(), personal_info={**back.json()['preferences']['personal_info'], 'research_notes': [
        {**back_notes[0], 'period': '2025–2026'}, back_notes[1]]})
    assert edited.status_code == 200, edited.text
    assert edited.json()['preferences']['personal_info']['research_notes'][0]['id'] == back_notes[0]['id']
    dated, _ = edit(client, edited.json(), personal_info={**edited.json()['preferences']['personal_info'], 'research_notes': [
        edited.json()['preferences']['personal_info']['research_notes'][0],
        {**back_notes[1], 'period': '2026'}]})
    assert dated.status_code == 200, dated.text
    assert dated.json()['preferences']['personal_info']['research_notes'][1]['id'] == back_notes[1]['id']
    body = {'request_id': str(uuid4()), 'intent_id': item['id'], 'paper_urls': [old_note, new_note]}
    response = client.post(OUTREACH, json=body, headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['request']['paper_urls'] == [old_note]
    assert [n['source'] for n in job['intent_snapshot']['notes']] == [old_note]
    assert job['intent_snapshot']['notes'][0]['period'] == '2025–2026'


def test_merge_report_evidence_and_generate_with_selected_profile(prepared, monkeypatch):
    from baoyan.modules.materials import service as materials
    from baoyan.modules.materials.schemas import Generated
    from baoyan.modules.mentor_matching.discovery import DiscoveryRequest
    client, user, first, *_ = prepared
    store=client.app.state.discoveries
    first['result']['candidates'][0]['official_profile']='https://synthetic.edu.cn/teacher'
    store.save(first)
    item,_=add(client,first)
    edited,_=edit(client,item,note='私人备注不得进入邮件',personal_info={'match_explanation':'我的研究问题'})
    assert edited.status_code==200
    second,_=store.create(user['id'],DiscoveryRequest(profile_revision=1,request_id=uuid4()),first['_profile'])
    second.update(status='succeeded',result=copy.deepcopy(first['result']))
    source=second['result']['sources'][0]
    source.update(text='合成大学 张老师。协作网络的实证研究。',sha256='b'*64)
    second['result']['candidates'][0].update(fit_reason='新报告中的网络建模方向',
        research_evidence=[{'source_id':'S1','quote':'协作网络的实证研究'}])
    store.save(second)
    merged,_=add(client,second)
    assert merged['id']==item['id'] and len(merged['matches'])==2
    assert merged['preferences']['note']=='私人备注不得进入邮件'
    assert merged['matches'][1]['target']['research_evidence'][0]['source_id']=='S2'
    assert add(client,second)[0]['revision']==merged['revision']
    result=client.post(OUTREACH,json=dict(intent_id=item['id'],request_id=str(uuid4())),headers=HEADERS)
    assert result.status_code==202,result.text
    job=result.json()
    raw=client.app.state.outreach.get(job['id'])
    raw.update(status='partial',stage='complete')
    client.app.state.outreach.save(raw)
    captured=[]
    async def draft(config,payload,evidence):
        captured.append(evidence)
        ids=['M0']+([next(e.id for e in evidence if e.id.startswith('P'))] if payload.profile_revision else [])
        return Generated(title='联系草稿', body='请问协作网络方向的研究问题？', evidence_ids=ids,missing_information=[]),{},'synthetic-model'
    monkeypatch.setattr(materials,'call_model',draft)
    for use_profile in (True,False):
        body=dict(request_id=str(uuid4()),target_confirmed=True,match_index=1,use_my_reason=True,
                  use_profile=use_profile,profile_revision=1 if use_profile else None)
        doc=client.post(f"{OUTREACH}/{job['id']}/drafts",json=body,headers=HEADERS)
        assert doc.status_code==200,doc.text
        assert doc.json()['mentor_context']['source_refs']==['DS2']
        text=' '.join(e.text for e in captured[-1])
        assert '协作网络的实证研究' in text and '我的研究问题' in text
        assert ('新报告中的网络建模方向' in text)==use_profile
        assert '私人备注不得进入邮件' not in text and '研究方向为平台治理' not in text
    other,_=store.create(user['id'],DiscoveryRequest(profile_revision=1,request_id=uuid4()),first['_profile'])
    other.update(status='succeeded',result=copy.deepcopy(first['result']))
    other['result']['candidates'][0]['official_profile']='https://synthetic.edu.cn/another'
    store.save(other)
    assert add(client,other)[0]['id']!=item['id']


@pytest.mark.parametrize('homepage', ['', 'https://synthetic.edu.cn/manual'])
@pytest.mark.parametrize('wrapped', [True, False])
def test_homepage_extracts_only_cited_facts_into_draft_without_saving(prepared, monkeypatch, homepage, tmp_path, wrapped):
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
        content = json.dumps({'fields': fields} if wrapped else fields)
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=content))])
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


def test_replaced_note_under_new_identity_gets_new_id_and_stays_isolated(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    info = item['preferences']['personal_info']
    original_name = info.get('name') or item['target']['name']
    old_note = 'https://synthetic.edu.cn/old-project'
    new_note = 'https://synthetic.edu.cn/new-project'
    first, _ = edit(client, item, personal_info={**info, 'research_notes': [
        dict(kind='project', text='原老师项目', source=old_note, period='2024')]})
    assert first.status_code == 200, first.text
    note_id = first.json()['preferences']['personal_info']['research_notes'][0]['id']
    replaced, _ = edit(client, first.json(), personal_info={**info, 'name': '另一位老师', 'research_notes': [
        dict(id=note_id, kind='project', text='新老师项目', source=new_note, period='2024')]})
    assert replaced.status_code == 200, replaced.text
    replacement = replaced.json()['preferences']['personal_info']['research_notes'][0]
    assert replacement['id'] and replacement['id'] != note_id
    back, _ = edit(client, replaced.json(), personal_info={**info, 'name': original_name,
        'research_notes': [replacement]})
    assert back.status_code == 200, back.text
    response = client.post(OUTREACH, json={'request_id': str(uuid4()), 'intent_id': item['id'], 'paper_urls': [new_note]}, headers=HEADERS)
    assert response.status_code == 202, response.text
    job = response.json()
    assert job['request']['paper_urls'] == [] and job['intent_snapshot']['notes'] == []


def test_rename_round_trip_isolates_other_identity_personal_fields(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    info = item['preferences']['personal_info']
    original_name = info.get('name') or item['target']['name']
    mine = {'email': 'first@example.com', 'research': '原老师方向', 'match_explanation': '原老师的判断'}
    theirs = {'email': 'second@example.com', 'research': '新老师方向', 'match_explanation': '新老师的判断'}
    first, _ = edit(client, item, personal_info={**info, **mine})
    assert first.status_code == 200, first.text
    other, _ = edit(client, first.json(), personal_info={**info, 'name': '另一位老师', **theirs})
    assert other.status_code == 200, other.text
    back, _ = edit(client, other.json(), personal_info={**info, 'name': original_name, **theirs})
    assert back.status_code == 200, back.text
    response = client.post(OUTREACH, json={'request_id': str(uuid4()), 'intent_id': item['id']}, headers=HEADERS)
    assert response.status_code == 202, response.text
    snapshot = response.json()['intent_snapshot']
    assert snapshot['contact_email'] == '' and snapshot['research'] == '' and snapshot['my_reason'] == ''
    kept, _ = edit(client, back.json(), personal_info={**back.json()['preferences']['personal_info'], **mine})
    assert kept.status_code == 200, kept.text
    second = client.post(OUTREACH, json={'request_id': str(uuid4()), 'intent_id': item['id']}, headers=HEADERS)
    assert second.status_code == 202, second.text
    restored = second.json()['intent_snapshot']
    assert restored['contact_email'] == mine['email'] and restored['research'] == mine['research']
    assert restored['my_reason'] == mine['match_explanation']


def test_pre_upgrade_intent_receipts_replay_and_changed_requests_conflict(prepared):
    import sqlite3
    from baoyan.modules.mentor_matching.intents.schemas import Create, Edit
    from baoyan.modules.mentor_matching.intents.store import dump
    client, _, discovery, *_ = prepared
    item, body = add(client, discovery)
    store = client.app.state.intents
    created = Create.model_validate(body)
    raw = created.model_dump(mode='json')
    assert raw['preferences']['personal_info']['research_notes'] == []
    raw['preferences']['personal_info'].pop('research_notes')
    legacy = hashlib.sha256(dump(['create', '', raw]).encode()).hexdigest()
    with sqlite3.connect(store.path) as db:
        db.execute('UPDATE mentor_intent_requests SET fingerprint=? WHERE request_id=?', (legacy, str(created.request_id)))
    replayed = client.post(BASE, json=body, headers=HEADERS)
    assert replayed.status_code == 201 and replayed.json() == item, replayed.text
    changed = {**body, 'preferences': {'note': '改动过的备注'}}
    assert client.post(BASE, json=changed, headers=HEADERS).status_code == 409
    response, edit_body = edit(client, item, note='第一版备注')
    assert response.status_code == 200, response.text
    edited = Edit.model_validate(edit_body)
    legacy_raw = edited.model_dump(mode='json')
    legacy_raw['preferences']['personal_info'].pop('research_notes')
    legacy_edit = hashlib.sha256(dump(['edit', str(item['id']), legacy_raw]).encode()).hexdigest()
    with sqlite3.connect(store.path) as db:
        db.execute('UPDATE mentor_intent_requests SET fingerprint=? WHERE request_id=?', (legacy_edit, str(edited.request_id)))
    again = client.patch(BASE + '/' + item['id'], json=edit_body, headers=HEADERS)
    assert again.status_code == 200 and again.json() == response.json(), again.text
    changed_edit = {**edit_body, 'preferences': {**edit_body['preferences'], 'note': '改动过的备注'}}
    assert client.patch(BASE + '/' + item['id'], json=changed_edit, headers=HEADERS).status_code == 409


def test_replaced_note_cannot_steal_another_notes_id(prepared):
    client, _, discovery, initial, *_ = prepared
    finish(client, initial)
    item, _ = add(client, discovery)
    info = item['preferences']['personal_info']
    original_name = info.get('name') or item['target']['name']
    a = dict(kind='project', text='甲的第一个项目', source='https://synthetic.edu.cn/a', period='2024')
    b = dict(kind='project', text='甲的第二个项目', source='https://synthetic.edu.cn/b', period='2024')
    first, _ = edit(client, item, personal_info={**info, 'research_notes': [a, b]})
    assert first.status_code == 200, first.text
    notes = first.json()['preferences']['personal_info']['research_notes']
    a_id, b_id = notes[0]['id'], notes[1]['id']
    # Rename to another teacher, rewrite the first note in place to match the second one,
    # and keep the second note unchanged. The edited note needs a fresh id; b keeps its own.
    replaced, _ = edit(client, first.json(), personal_info={**info, 'name': '另一位老师', 'research_notes': [
        dict(id=a_id, kind='project', text=b['text'], source=b['source'], period='2026'),
        dict(id=b_id, kind='project', text=b['text'], source=b['source'], period='2024'),
    ]})
    assert replaced.status_code == 200, replaced.text
    new_notes = replaced.json()['preferences']['personal_info']['research_notes']
    assert new_notes[0]['id'] != b_id and new_notes[1]['id'] == b_id
    # Switching back to the original teacher must still show the original 2024 record.
    back, _ = edit(client, replaced.json(), personal_info={**info, 'name': original_name, 'research_notes': new_notes})
    assert back.status_code == 200, back.text
    response = client.post(OUTREACH, json={'request_id': str(uuid4()), 'intent_id': item['id'], 'paper_urls': [b['source']]}, headers=HEADERS)
    assert response.status_code == 202, response.text
    snapshot_notes = response.json()['intent_snapshot']['notes']
    assert [(n['text'], n['period']) for n in snapshot_notes] == [(b['text'], '2024')]
