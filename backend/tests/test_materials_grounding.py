"""Synthetic preview profile + the twelve real model rejection samples; no network calls."""
from copy import deepcopy
import json
from pathlib import Path
from uuid import uuid4

import pytest

from test_web import HEADERS, web
from test_profile_intake import submission
from baoyan.modules.materials import smart
from baoyan.modules.materials.grounding import clean_generated_text, clean_material
from baoyan.modules.materials.ppt import service as ppt
from baoyan.modules.materials.ppt.model import GeneratedSlides, SlideText
from baoyan.modules.materials.resume.assist import Facts
from baoyan.modules.materials.resume.model import ResumeContent
from baoyan.modules.materials.schemas import Generated
from baoyan.modules.profile_intake.context import Evidence, profile_facts

BASE = '/web-api/materials'
SAMPLES = json.loads((Path(__file__).parent / 'fixtures/materials_guard_rejections.json').read_text())


@pytest.fixture
def demo(web):
    client, *_, user = web
    response = client.post('/web-api/profile-intake/confirm', headers=HEADERS, json=submission())
    assert response.status_code == 200, response.text
    revision = response.json()['profile_revision']
    records = [
        dict(category='competition', name='【示例】全国大学生广告艺术大赛', organization='【示例】大赛组委会', level='省级二等奖', start_month='2024-06', description=['负责策划与文案']),
        dict(category='honor', name='【示例】校级一等奖学金', organization='【示例】华东某大学', level='校级一等', start_month='2025-10'),
        dict(category='research', name='【示例】短视频平台中的公共议题传播', organization='国家级大学生创新训练项目', role='核心成员', start_month='2025-03', description=['负责访谈提纲设计，完成 20 份深度访谈的转录与编码']),
        dict(category='internship', name='【示例】某市融媒体中心', role='新媒体编辑（实习）', start_month='2024-07', end_month='2024-09', description=['负责微信公众号日常选题与编辑']),
    ]
    for record in records:
        record['id'] = str(uuid4())
        response = client.put('/web-api/profile-intake/records/' + record['id'], headers=HEADERS,
                              json=dict(request_id=str(uuid4()), expected_revision=revision, record=record))
        assert response.status_code == 200, response.text
        revision = response.json()['profile_revision']
    basic = deepcopy(response.json()['basic'])
    basic.update(name='林知远', phone='138-0000-0000', email='lin.zhiyuan@example.com',
                 undergraduate_start='2023-09', undergraduate_end='2027-06')
    response = client.put('/web-api/profile-intake/basic', headers=HEADERS,
                          json=dict(request_id=str(uuid4()), expected_revision=revision, basic=basic))
    assert response.status_code == 200, response.text
    return client, client.app.state.profiles.status(user['id']).latest


@pytest.mark.parametrize('sample', SAMPLES, ids=[f'rejection-{i+1}' for i in range(len(SAMPLES))])
def test_real_rejections_now_pass(demo, sample):
    _, profile = demo
    evidence = profile_facts(profile)
    # Recorded P references came from the legacy flattened preview profile. Only actual
    # evidence IDs may be removed; mirror those historical leaves for this sample.
    evidence += [Evidence(id=f'P{i}', source='示例履历原字段', text='', confirmed=True) for i in range(1, 47)
                 if f'P{i}' not in {e.id for e in evidence}]
    if 'slide' in sample:
        slide = ppt.clean_slide(SlideText(**sample['slide']), evidence)
        ppt.check(slide, Facts(ResumeContent(), evidence, allow_intent=True))
    else:
        for sentence in sample['sentences']:
            text = clean_generated_text(sentence, evidence)
            assert smart.grounded_problem(text, evidence, requirements='选择1至2项具体展开') is None, text
            assert not any(e.id in text for e in evidence)


def fact(text, role='self_report', **kwargs):
    return Evidence(id=kwargs.pop('id', 'P1'), source='合成证据', text=text, role=role, confirmed=True, **kwargs)


@pytest.mark.parametrize('text', [
    '本科均分99.8分。', '排名1/10。', '雅思8.5分。', '在清华大学学习。',
    '在虚构科技公司实习。', '获得《虚构奖项》。', '发表论文《虚构论文》。',
    '已获得推免资格。', '推免资格已确认。', '已完成问卷调查。', '已经掌握编程与算法。',
])
def test_real_fabrications_remain_blocked(demo, text):
    _, profile = demo
    evidence = profile_facts(profile) + [fact('计划开展问卷调查', id='plan')]
    assert smart.grounded_problem(text, evidence), text
    assert Facts(ResumeContent(), evidence).problem(text), text
    with pytest.raises(ppt.ModelError, match='PPT_UNSUPPORTED_FACT'):
        ppt.check(SlideText(title='本人情况', notes=text), Facts(ResumeContent(), evidence, allow_intent=True))


def test_editorial_notes_move_out_but_factual_qualifiers_stay():
    result = clean_material(Generated(title='研究兴趣', body=(
        '推免资格尚未确认（不代表学历或学位情况）。\n'
        '兴趣是机器学习（自述为有大致兴趣，非已掌握领域）。\n'
        '讲述提示：请补充本人贡献。\n'
        '计划开展问卷调查（尚未完成）。'), evidence_ids=[], missing_information=['核对日期']), [])
    assert result.body == '推免资格尚未确认。\n兴趣是机器学习。\n计划开展问卷调查（尚未完成）。'
    assert result.missing_information == ['不代表学历或学位情况', '自述为有大致兴趣，非已掌握领域',
                                          '讲述提示：请补充本人贡献。', '核对日期']


@pytest.mark.parametrize('annotation', ['讲述提示：请核对贡献。', '**讲述提示：**请核对贡献。',
                                       '**讲述提示**：请核对贡献。', '（非已掌握领域）'])
def test_inline_editorial_annotations_are_also_separated(annotation):
    notes = []
    assert clean_generated_text('研究兴趣为机器学习。' + annotation, [], notes=notes) == '研究兴趣为机器学习。'
    assert len(notes) == 1


@pytest.mark.parametrize('text', ['已获得推免资格。', '已完成问卷调查。', '已经掌握编程与算法。',
                                  '获得《虚构奖项》。', '在清华大学学习。', '发表论文《虚构论文》。'])
def test_note_removal_never_authorizes_fabrication(demo, text):
    _, profile = demo
    evidence = profile_facts(profile) + [fact('计划开展问卷调查', id='plan')]
    cleaned = clean_generated_text(text + '（自述为有大致兴趣，非已掌握领域）', evidence)
    assert smart.grounded_problem(cleaned, evidence)
    with pytest.raises(ppt.ModelError):
        ppt.check(ppt.clean_slide(SlideText(notes=text + '（不代表学历或学位情况）'), evidence),
                  Facts(ResumeContent(), evidence, allow_intent=True))


@pytest.mark.parametrize('kind', ['smart', 'ppt', 'generic'])
def test_saved_generation_contains_only_formal_content(demo, monkeypatch, kind):
    from baoyan.modules.materials import service
    client, profile = demo
    async def completion(config, instruction, context, schema, **kwargs):
        assert '讲述提示' in instruction and '待核对' in instruction
        body = '本人负责合成数据整理与基线实验。（不代表学历或学位情况）\n讲述提示：请核对本人贡献。'
        if schema is Generated:
            return Generated(title='个人陈述', body=body, evidence_ids=['P4'], missing_information=[]), {}, 'stub'
        return GeneratedSlides(slides=[SlideText(title='研究经历', notes=body)]), {}, 'stub'
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-no-network')
    monkeypatch.setattr({'smart': smart, 'ppt': ppt, 'generic': service}[kind], 'json_completion', completion)
    payload = {'request_id': str(uuid4())}
    if kind == 'smart':
        path = '/smart'
        payload['prompt'] = '写一段自我介绍'
    elif kind == 'ppt':
        path = '/ppt/from-profile'
        payload['duration'] = 3
    else:
        path = '/generate'
        payload.update(kind='introduction', profile_revision=profile.profile_revision)
    response = client.post(BASE + path, headers=HEADERS, json=payload)
    assert response.status_code in (200, 201), response.text
    record = response.json()
    assert '讲述提示' not in record['body'] and '不代表学历' not in record['body']
    assert any('讲述提示' in note for note in record['missing_information'])
    assert any('不代表学历' in note for note in record['missing_information'])
    assert client.get(BASE + '/documents/' + record['id'], headers=HEADERS).json()['body'] == record['body']


@pytest.mark.parametrize('text', ['2024年7月至9月', '2024.7–9', '2024/07-09', '2024-07至09', '2024年7月到9月'])
def test_abbreviated_month_ranges_preserve_date_identity(text):
    guard = Facts(ResumeContent(), [fact('2024-07 至 2024-09')])
    assert guard.problem(text) is None
    assert guard.problem(text.replace('9', '8'))


def test_iso_day_is_not_an_abbreviated_month_range():
    guard = Facts(ResumeContent(), [fact('2024-07-09')])
    assert guard.problem('2024年7月9日') is None
    assert guard.problem('2024年9月')
    assert guard.problem('2024年7月10日')


@pytest.mark.parametrize('prefix', ['1. ', '2.1 ', '(1) ', '（1）', '一、', '二、', '#### 1. ', '## 2.1 ', '> 1. '])
def test_only_line_start_numbering_is_ignored(prefix):
    guard = Facts(ResumeContent(), [])
    assert guard.problem(prefix + '科研经历') is None
    assert guard.problem(prefix + '均分99.8分')
    assert guard.problem('正文中间 2.1 分')
    assert guard.problem('89.6分')


def test_citations_only_remove_ids_from_current_evidence():
    evidence = [fact('', id=i) for i in ('P4', 'P5', 'F3a1b2c3_0')]
    assert clean_generated_text('就读（P4、P5），贡献(P4–P5)。F3a1b2c3_0', evidence) == '就读，贡献。'
    assert clean_generated_text('Python P40 P999 Fother_0', evidence) == 'Python P40 P999 Fother_0'
    assert smart.grounded_problem('P999', evidence)


def test_requirements_only_authorize_writing_quantities():
    evidence = []
    requirements = '800字以内，约150字，选择1至2项'
    for text in ('请写800字以内。', '约150字。', '选择1–2项具体展开。'):
        assert smart.grounded_problem(text, evidence, requirements=requirements) is None
        assert smart.grounded_problem(text, evidence)
    for text in ('均分800。', '排名150。', '99字以内。', '完成800份访谈。', '已完成1至2项研究。', '本人参与1至2项研究。'):
        assert smart.grounded_problem(text, evidence, requirements=requirements)
    assert smart.grounded_problem('均分99。', evidence, requirements='均分99。')


@pytest.mark.parametrize('status', ['尚未确认，较有把握', '较有把握', '待定', '未确定'])
def test_eligibility_status_preserves_negation_and_separate_achievements(status):
    unknown = [fact(status, 'eligibility_status'), fact('获得校级奖学金', id='award')]
    guard = Facts(ResumeContent(), unknown)
    for text in ('推免资格尚未确认，但较有把握。', '尚未获得推免资格。', '有望获得推免资格。', '推免资格尚未确认，但已获得校级奖学金。'):
        assert guard.problem(text) is None, text
    assert guard.problem('推免资格尚未确认，但已获得推免资格。')
    assert guard.problem('已获推免资格。')
    assert Facts(ResumeContent(), [fact('已获得', 'eligibility_status')]).problem('已获得推免资格。') is None
    assert Facts(ResumeContent(), [fact('已获得', 'eligibility_status')]).problem('推免资格尚未确认。')


@pytest.mark.parametrize('source', ['拟开展问卷调查', '计划进行问卷调查', '{"description":["拟开展问卷调查"]}'])
def test_planned_activity_cannot_borrow_other_completed_activity(source):
    evidence = [fact(source), fact('已完成文献整理', id='done')]
    guard = Facts(ResumeContent(), evidence)
    assert guard.problem('已完成问卷调查。')
    assert guard.problem('完成问卷调查。')
    assert guard.problem('计划开展问卷调查。') is None


def test_target_year_only_authorizes_graduate_application_intent():
    evidence = [fact('2028', 'target_time')]
    guard = Facts(ResumeContent(), evidence, allow_intent=True)
    assert guard.problem('拟于2028年入读研究生。') is None
    assert guard.problem('本科于2028年入学。')
    assert guard.problem('拟于2028年9月入读研究生。')
    assert guard.problem('拟于2029年入读研究生。')


@pytest.mark.parametrize('heading', ['推免资格', '## 推免资格', '#### 1. 推免资格', '推免资格：'])
def test_eligibility_heading_does_not_authorize_acquired_status(heading):
    guard = Facts(ResumeContent(), [fact('尚未确认，较有把握', 'eligibility_status')])
    assert guard.problem(heading + '\n- 已获得')
    assert guard.problem(heading + '\n尚未确认，较有把握') is None


@pytest.mark.parametrize('kind', ['smart', 'ppt'])
@pytest.mark.parametrize('second_valid', [True, False])
def test_first_draft_rewrites_once_and_replays_without_model(demo, monkeypatch, kind, second_valid):
    client, _ = demo
    calls = []
    async def completion(config, instruction, context, schema, **kwargs):
        calls.append(deepcopy(context))
        body = ('本人负责合成数据整理与基线实验。（P4）' if len(calls) == 2 and second_valid else
                '已获得推免资格，均分99.8。\n联系 leak@example.com')
        if schema is Generated:
            result = Generated(title='个人陈述 P4', body=body, evidence_ids=['P4'], missing_information=[])
        else:
            result = GeneratedSlides(slides=[SlideText(title='本科背景 P4', notes=body)])
        return result, {'model_requests': 1, 'total_tokens': 10}, 'stub'
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-no-network')
    monkeypatch.setattr(smart if kind == 'smart' else ppt, 'json_completion', completion)
    payload = dict(request_id=str(uuid4()))
    path = '/smart' if kind == 'smart' else '/ppt/from-profile'
    payload.update(dict(kind='statement', prompt='800字以内') if kind == 'smart' else dict(duration=3, requirements='800字以内'))
    response = client.post(BASE + path, headers=HEADERS, json=payload)
    assert response.status_code == ((200 if kind == 'smart' else 201) if second_valid else 422), response.text
    assert len(calls) == 2
    assert calls[1]['rejected'][0]['reason']
    assert '99.8' in calls[1]['rejected'][0]['sentence']
    assert 'leak@example.com' not in json.dumps(calls)
    if second_valid:
        record = response.json()
        assert record['usage'] == {'model_requests': 2, 'total_tokens': 20}
        assert 'P4' not in record['body'] and 'P4' not in record['title']
        if kind == 'ppt':
            assert 'P4' not in json.dumps(record['ppt_content'])
    else:
        assert response.json()['detail']['code'] == ('SMART_UNSUPPORTED_FACT' if kind == 'smart' else 'PPT_UNSUPPORTED_FACT')
        assert client.get(BASE + '/documents', headers=HEADERS).json() == []
    def forbidden(*args, **kwargs):
        raise AssertionError('Receipt replay must never call a model')
    monkeypatch.setattr(smart if kind == 'smart' else ppt, 'json_completion', forbidden)
    replay = client.post(BASE + path, headers=HEADERS, json=payload)
    assert replay.json() == response.json() if second_valid else replay.status_code == 409
    assert len(calls) == 2


@pytest.mark.parametrize('text', ['leak@example.com', '13800000000', '110101200401010011'])
def test_contacts_still_fail_first_draft(demo, monkeypatch, text):
    client, _ = demo
    calls = []
    async def completion(*args, **kwargs):
        calls.append(True)
        return Generated(title='个人陈述', body=text, evidence_ids=['P4'], missing_information=[]), {}, 'stub'
    monkeypatch.setenv('MODEL_API_KEY', 'synthetic-no-network')
    monkeypatch.setattr(smart, 'json_completion', completion)
    response = client.post(BASE + '/smart', headers=HEADERS, json=dict(request_id=str(uuid4()), prompt='写个人陈述'))
    assert response.status_code == 422 and len(calls) == 2


# --- Round-3d follow-up: false positives seen with the real model after the first fix ---

def test_lone_one_before_a_measure_word_is_an_article_not_a_count():
    guard = Facts(ResumeContent(), [])
    for text in ('我参与了一个项目。', '担任一名核心成员。', '负责一项子课题。', '作为一位本科生。'):
        assert guard.problem(text) is None, text
    # Real counts, and the same word in front of other measure words, are still facts.
    for text in ('参与了三个项目。', '发表了一篇论文。', '获得了十二项奖励。', '实习一年。', '共有两名导师。'):
        assert guard.problem(text), text
    assert Facts(ResumeContent(), [fact('发表一篇论文')]).problem('发表了一篇论文。') is None


def test_requested_duration_is_allowed_only_for_the_stated_value():
    requirements = '自我介绍，2分钟'
    assert smart.grounded_problem('保研自我介绍（约2分钟）', [], requirements=requirements) is None
    assert smart.grounded_problem('保研自我介绍（约2分钟）', [])
    assert smart.grounded_problem('保研自我介绍（约3分钟）', [], requirements=requirements)
    assert smart.grounded_problem('均分2分。', [], requirements=requirements)
    assert smart.grounded_problem('获得2项国家级奖励。', [], requirements=requirements)


def test_conditional_wording_is_not_a_claim_of_having_the_qualification():
    guard = Facts(ResumeContent(), [fact('尚未确认，较有把握', 'eligibility_status')])
    for text in ('若能有幸获得推免资格（目前尚未确认，较有把握），我将继续巩固基础。',
                 '如果获得推免资格，我将尽快联系导师。', '争取获得推免资格。'):
        assert guard.problem(text) is None, text
    for text in ('已获得推免资格。', '我已经获得推免资格，较有把握。', '推免资格尚未确认，但已获得推免资格。'):
        assert guard.problem(text), text


def test_internal_field_names_are_removed_from_placeholders_only():
    assert clean_generated_text('拟入学年份为【待补充：target_time，拟申请研究生入学年份】。', []) == \
        '拟入学年份为【待补充：拟申请研究生入学年份】。'
    assert clean_generated_text('【待补充：推免资格状态（eligibility_status），如尚未确认请如实说明】', []) == \
        '【待补充：推免资格状态，如尚未确认请如实说明】'
    assert clean_generated_text('可接受的研究方法（accepted_methods）。', []) == '可接受的研究方法。'
    assert clean_generated_text('熟悉 Python 与 C++，使用 PyTorch。', []) == '熟悉 Python 与 C++，使用 PyTorch。'
    # A name that is still left in the text is still checked against the evidence.
    assert smart.grounded_problem('使用 target 工具。', [])


def test_placeholder_examples_are_not_claims_but_text_outside_still_is():
    guard = Facts(ResumeContent(), [])
    assert guard.problem('- 认识方式：【待补充】（如课程任课教师、实习单位负责人等）')
    assert guard.problem('【待补充：推荐人如何认识（如课程任课教师、实习单位负责人等）】') is None
    assert guard.problem('【待补充：拟申请研究生入学年份；当前推免资格状态】') is None
    assert guard.problem('我已获得推免资格。【待补充：入学年份】')
    # Numbers and names in a placeholder are still checked.
    assert guard.problem('【待补充：均分99.8分】')


def test_target_year_also_covers_master_and_doctoral_wording():
    guard = Facts(ResumeContent(), [fact('2027', 'target_time')], allow_intent=True)
    for text in ('拟申请 2027 年学术硕士。', '计划在2027年申请直博。'):
        assert guard.problem(text) is None, text
    assert guard.problem('2027年获得硕士学位。')
    assert guard.problem('拟申请2028年学术硕士。')


@pytest.mark.parametrize('text', ['2024 年 7 月至 9 月', '2024 年7月 至 9月', '2024 . 7 – 9'])
def test_month_ranges_with_spaces(text):
    guard = Facts(ResumeContent(), [fact('2024-07 至 2024-09')])
    assert guard.problem(text) is None
    assert guard.problem(text.replace('9', '8'))


def test_talk_structure_counts_are_not_facts():
    guard = Facts(ResumeContent(), [])
    for text in ('我分科研训练和研究兴趣两部分汇报。', '下面从三个方面介绍。'):
        assert guard.problem(text) is None, text
    for text in ('完成了三个项目。', '发表了两部专著。'):
        assert guard.problem(text), text


def test_shortened_award_name_is_still_checked():
    # 校级一等奖学金 shortened to 校级奖学金 is not accepted; similar names can be different awards.
    guard = Facts(ResumeContent(), [fact('【示例】校级一等奖学金')])
    assert guard.problem('获得国家奖学金。')


def test_eligibility_label_with_only_a_placeholder_is_not_a_claim():
    guard = Facts(ResumeContent(), [])
    for text in ('- 推免资格状态：【待补充：如尚未确认，保留原状态】', '## 推免资格状态\n推免资格状态：【待补充】',
                 '推免资格：【待补充】', '## 推免资格状态\n【待补充】'):
        assert guard.problem(text) is None, text
    for text in ('## 推免资格状态\n已获得推免资格。', '推免资格状态：已获得', '## 推免资格\n- 已获得',
                 '已获得推免资格【待补充：时间】'):
        assert guard.problem(text), text
