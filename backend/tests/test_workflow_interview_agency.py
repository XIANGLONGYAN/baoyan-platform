"""Interview reports preserve who did what and how the panel reviewed the project."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search import workflow_model as model, workflow_reading
from baoyan.modules.information_search.workflow_models import AnswerBlock, Assessment, Assessments

QUESTION = '材料学院推免面试追问了哪些实验问题？'
GOAL = dict(goal_id='g1', stage={'value': '推免'}, content={'value': '面试经历'})
SELF = ('材料学院推免面试的老师一直问我电化学。面试老师问我“如何测量电极比表面积？”，'
        '接着问我为什么选择这种催化剂，我结合做过的实验作答。')
SEEN = '老师看完我的项目介绍，问我如何去除电极样品中的水分、如何确认样品干燥完全，还让我说明红外光谱中的峰位变化。'
REQUEST = ('有学生提到，材料学院推免面试的老师一直追问电化学，先问“如何测量电极比表面积？”，'
           '接着问为什么选择这种催化剂，并要求结合自己做过的实验作答；这表明追问集中在具体实验方法和实验选择理由上。')
HEARD = '有学生提到，老师听完项目介绍后，追问了如何去除电极样品中的水分、如何确认样品干燥完全，以及红外光谱中的峰位变化。'


def assessment(source, text):
    return Assessment(doc_id='selected', goal_id='g1', decision='keep', hard_match={'content': 'match'},
                      time_basis='unknown', source_type='personal_experience', coverage='complete', satisfies_goal=True,
                      evidence=[dict(evidence_id='e1', paragraph_id='p1', quote=source)],
                      contributions=[dict(text=text, evidence_ids=['e1'])])


def compose(source, text, *, platform='wechat', other=None):
    sources = [dict(goal_id='g1', platform=platform, doc_id='d1', title='面试记录')]
    if platform == 'xiaohongshu':
        sources[0].update(answer=source, references=[dict(evidence_id='e1')])
    else:
        sources[0]['evidence'] = [dict(evidence_id='e1', quote=source)]
    if other:
        sources.append(dict(goal_id='g1', platform='zhihu', doc_id='d2',
                            evidence=[dict(evidence_id='e1', quote=other)]))
    block = AnswerBlock(goal_id='g1', text=text, citations=[
        dict(doc_id=m['doc_id'], evidence_id='e1') for m in sources])
    return model._admission_answer(block, dict(question=QUESTION, goals=[GOAL], approved_materials=sources))


@pytest.mark.parametrize('source, bad, forbidden, details', [
    (SELF, REQUEST, '要求', ['电极比表面积', '为什么选择这种催化剂', '实验作答']),
    (SEEN, HEARD, '听完', ['去除电极样品中的水分', '如何确认样品干燥完全', '红外光谱中的峰位变化']),
])
@pytest.mark.parametrize('platform', ['wechat', 'zhihu', 'xiaohongshu', 'personal_library'])
def test_screening_and_synthesis_preserve_supported_questions(source, bad, forbidden, details, platform):
    result = Assessments(items=[assessment(source, bad)])
    model._filter_assessment_claims(result, dict(question=QUESTION, goal=GOAL, documents_with_paragraph_ids=[
        dict(doc_id='selected', title='面试记录', platform=platform)]))
    item = result.items[0]
    assert item.decision == 'keep' and not item.satisfies_goal
    assert not model._supports_interview(bad, [source])
    for answer in (item.contributions[0].text, compose(source, bad, platform=platform)):
        assert forbidden not in answer
        assert all(detail in answer for detail in details)
        assert model._supports_interview(answer, [source])


@pytest.mark.parametrize('actual, output', [
    ('老师让我讲解研究设计', '老师要求考生讲解研究设计'),
    ('老师还要求我补充误差来源', '老师还让我补充误差来源'),
    ('老师没有要求我用英文回答', '老师没有让考生用英文回答'),
    ('老师未要求用英语回答', '老师没有让考生用英文作答'),
    ('我没有被老师要求解释实验原理', '老师未要求我解释实验原理'),
    ('老师没让我介绍本科课题', '老师未要求介绍本科课题'),
    ('老师让我结合自己的实验作答', '老师要求结合本人实验作答'),
    ('老师听完我的研究汇报，问我研究动机', '老师听完研究汇报后，问了研究动机'),
    ('老师看完我的简历，问我研究动机', '老师看完简历后，问了研究动机'),
])
def test_supported_instructions_and_polarities_are_unchanged(actual, output):
    text = '有同学说，' + output + '。'
    assert compose('我参加面试时，' + actual + '。', text) == text


@pytest.mark.parametrize('actual, false', [
    ('我介绍了测试方案', '老师要求我介绍测试方案'),
    ('我结合项目经历回答', '老师让我结合项目经历回答'),
    ('老师没有要求我解释实验设计', '老师要求我解释实验设计'),
    ('老师要求我说明偏差来源', '老师没让我说明偏差来源'),
    ('我没被老师要求解释原理', '老师要求我解释原理'),
    ('老师让我说明假设条件', '老师要求我说明设备参数'),
    ('老师读完我的研究计划，问我选题原因', '老师听完研究计划后，问了选题原因'),
])
def test_unrelated_instruction_is_not_evidence_for_another_action(actual, false):
    source = '我参加面试时，' + actual + '。'
    text = '有同学提到，' + false + '。'
    assert not model._supports_interview(text, [source])
    answer = compose(source, text, other='我参加面试时，老师要求我解释温度变化。')
    assert false not in answer
    assert answer not in ('有同学提到。', '有同学提到，。')


@pytest.mark.asyncio
@pytest.mark.parametrize('failed', [True, False])
async def test_personal_supplement_uses_the_same_rule_without_mutating_public_findings(failed):
    original = dict(answer_blocks=[dict(goal_id='g1', text='公开材料提到了面试安排。')])
    data = deepcopy(original)
    calls = []

    async def runner(stage, payload, *_):
        calls.append(deepcopy(payload))
        if failed:
            raise ValueError('invalid response')
        return dict(answer_blocks=[dict(goal_id='g1', text=REQUEST,
                                        citations=[dict(doc_id='selected', evidence_id='e1')])])

    result = await workflow_reading._compare(SimpleNamespace(runner=runner),
        SimpleNamespace(question=QUESTION, model_choice='deepseek-flash'), GOAL, data,
        assessment(SELF, REQUEST), model.Budget())
    assert data == original and result.quotes == [SELF]
    assert '要求' not in calls[0]['approved_materials'][0]['contributions'][0]['text']
    assert '要求' not in result.text and '电极比表面积' in result.text and '催化剂' in result.text


def test_cited_interview_questions_cannot_supply_uncited_presentation():
    intro = '我参加推免面试，展示了传感器的实验。'
    followup = '老师问我为什么选这种仪器，还追问测量方法。'
    text = '有学生提到，展示传感器实验时，老师追问测量方法。'
    assert not compose(followup, text)
    assert compose(followup, text, other=intro) == text


def test_verbatim_questions_and_evidence_gaps_are_not_rewritten():
    quote = '请结合自己的经历说明你的贡献。'
    source = f'我参加面试时，老师问我“{quote}”'
    claim = f'有考生提到，老师问“{quote}”'
    assert compose(source, claim) == claim
    gap = '原文未提及是否要求结合实验作答。'
    assert compose(source, gap) == gap


@pytest.mark.asyncio
@pytest.mark.parametrize('stage', ['assess', 'compose'])
async def test_model_instructions_distinguish_actions_in_elliptical_followup(stage, monkeypatch):
    from contextlib import asynccontextmanager
    from baoyan.modules.xiaohongshu.connector import model as connector
    from baoyan.modules.information_search.workflow_models import Composition
    seen = []

    @asynccontextmanager
    async def fake(*args, **kwargs):
        yield object()

    async def capture(*args, skill_instructions, **kwargs):
        seen.append(skill_instructions)
        return SimpleNamespace(status='completed', answer='{}')

    monkeypatch.setattr(connector, 'ModelSettings', SimpleNamespace(for_choice=lambda *_: SimpleNamespace(
        model='test', thinking_mode=False, uses_responses=False)))
    monkeypatch.setattr(connector, 'create_model_client', fake)
    monkeypatch.setattr(connector, 'run_model', capture)
    data = dict(question='另一个例子呢？')
    data.update(dict(goal=GOAL) if stage == 'assess' else dict(goals=[GOAL]))
    await model.model_json(stage, data, 'deepseek-flash', Assessments if stage == 'assess' else Composition)
    assert '谁提问、谁作答' in seen[0] and '看、听、读' in seen[0] and '没有要求' in seen[0]


def test_official_sentence_and_individual_experience_keep_separate_agency():
    policy = '学院要求提交报名表。'
    text = model._ground_interview(policy + REQUEST, [SELF, policy])
    assert text.startswith(policy) and text.count('要求') == 1
    assert '电极比表面积' in text and '实验作答' in text


def test_no_medium_in_source_keeps_supported_question_without_guessing():
    claim = '有同学提到，老师听完项目介绍后，追问为什么选择这种催化剂。'
    assert compose(SELF, claim) == '有同学提到，老师追问为什么选择这种催化剂。'


def test_no_empty_attribution_left_by_removed_request():
    claim = '有同学提到，老师要求说明仪器型号。老师追问为什么选择这种催化剂。'
    assert compose(SELF, claim) == '老师追问为什么选择这种催化剂。'


@pytest.mark.parametrize('text', [
    '申请说明中列出了面试流程。',
    '我申请说明实验内容。',
    '申请用英语自我介绍的考生有两位。',
    '设计要求用不同温度做空白对照。',
    '同学提到，实验设计要求用不同浓度做平行测试。',
])
def test_dont_treat_lexical_substrings_as_an_interview_directive(text):
    experience = '我参加面试时，老师问我项目设计，接着追问温度，还做了英语自我介绍。'
    assert model._ground_interview(text, [experience, text]) == text


@pytest.mark.parametrize('separator', ['', '，', ','])
def test_unsupported_review_mode_before_followup_with_or_without_comma(separator):
    source = '我参加面试时，老师问我实验设计，接着追问温度。'
    claim = f'有同学提到，老师听完项目介绍后{separator}追问温度。'
    assert compose(source, claim) == '有同学提到，老师追问温度。'
    supported = '老师听完我的项目介绍，问我实验设计，接着追问温度。'
    assert compose(supported, claim) == claim
