"""Admissions interview experience must be tied to cited passages, even with mixed sources."""
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search import workflow_model as model
from baoyan.modules.information_search.workflow_diandian import integrate
from baoyan.modules.information_search.workflow_models import AnswerBlock, Assessments

QUESTION = '其中英语考核和科研项目追问一般有哪些形式？'
GOAL = dict(goal_id='g1', stage={'value': '推免'})
NOTICE = '遴选时科研成果仅限本人完成的论文。'
TRUE_REPORT = '我参加推免面试时被老师问到项目分工，后来做了英文自我介绍。'
FALSE_REPORT = '有考生提到，英语考核环节有抽签朗读和现场翻译。'


@pytest.mark.parametrize('article', [
    '我参加了材料学院的推免面试。老师问我电极怎么干燥，还问了如何确认干燥完全。',
    '我在材料学院参加推免面试。老师问完设置空白对照的原因，接着问我温度的影响。',
    '面试老师问我“怎么测量电极比表面积？”，接着问我为什么选择这种催化剂。',
    '材料学院推免面试时，面试官提问：如何去除样品中的水分？接着问如何确认干燥完全？',
])
def test_sequence_of_questions_can_support_a_followup_without_literal_keyword(article):
    assert model._supports_interview('有同学提到，老师继续追问了实验细节。', [article])
    assert model._supports_interview('作者自述在材料学院参加推免面试。', [article])
    assert not model._supports_interview('考生做了英文自我介绍。', [article])


@pytest.mark.parametrize('article,claim', [
    ('我参加推免面试时老师问我项目分工。', '考生回忆老师追问了项目分工。'),
    ('我参加推免面试时没有被追问项目分工。', '考生回忆老师追问了项目分工。'),
    ('我参加推免面试时未要求做自我介绍。', '有考生提到，面试中做了自我介绍。'),
    ('我参加推免面试时做了英文自我介绍。', '有考生提到，面试中没有做自我介绍。'),
    ('我参加复试，没考英语。', '有考生提到，复试考了英语。'),
])
def test_single_question_or_opposite_claim_is_not_an_interview_fact(article, claim):
    assert not model._supports_interview(claim, [article])


def test_reported_interview_question_with_program_between_speaker_and_verb():
    claim = '有考生提到，在合成大学计算机学院推免面试中被问及学术海报。'
    assert model._supports_interview(claim, ['有考生在合成大学计算机学院推免面试中被问及学术海报。'])
    assert not model._supports_interview(claim, ['学校要求考生在面试中准备学术海报。'])


def test_negative_observation_retains_its_meaning():
    assert model._supports_interview('有同学说没有被追问。', ['我参加推免面试时没有被追问。'])


def material(platform, passage, *, identifier='d2'):
    return dict(doc_id=identifier, goal_id='g1', platform=platform, title='推免通知',
                url=f'https://example.org/{identifier}', evidence=[dict(evidence_id='e1', quote=passage)],
                contributions=[dict(text=passage, evidence_ids=['e1'])])


def compose(text, *docs):
    block = AnswerBlock(goal_id='g1', text=text,
                        citations=[dict(doc_id=m['doc_id'], evidence_id='e1') for m in docs])
    return model._admission_answer(block, dict(question=QUESTION, goals=[GOAL], approved_materials=docs))


@pytest.mark.parametrize('platform', ['wechat', 'zhihu', 'xiaohongshu'])
def test_secondary_citation_does_not_authorize_invented_experience(platform):
    doc = material(platform, TRUE_REPORT)
    doc['evidence'].append(dict(evidence_id='e2', quote=FALSE_REPORT))
    official = material('official', NOTICE, identifier='d1')
    assert not compose(FALSE_REPORT, official, doc)
    assert not compose(FALSE_REPORT, doc)
    valid = '有考生提到，面试中做了英文自我介绍。'
    assert compose(valid, official, doc) == valid


@pytest.mark.parametrize('text', [
    '往届生反映，英语环节需要现场口译。',
    '据面试者回忆，面试官问到项目分工。',
    '有同学说，老师问了“你负责哪一部分？”',
    '有位学长分享，先用英语介绍自己。',
    '面试老师会问“为什么选择这种表征手段”。',
    '英文环节包括抽题和口译。',
])
def test_policy_cannot_be_rephrased_as_an_interview(text):
    assert not compose(text, material('official', NOTICE))


def test_unrelated_personal_experience_and_policy_do_not_combine_into_firsthand_report():
    official = material('official', '推免复试安排了英语考核和翻译。', identifier='d1')
    personal = material('wechat', '有同学提到，报名填表花了一个下午。')
    assert not compose('有同学说，现场考查翻译。', official, personal)
    assert not compose('有同学说，面试时被问“请用英文解释表征手段”。', official, personal)


@pytest.mark.parametrize('platform', ['wechat', 'zhihu', 'official'])
def test_unsubstantiated_interview_claim_is_removed_before_card_and_synthesis(platform):
    result = Assessments(items=[dict(doc_id='d1', goal_id='g1', decision='keep', hard_match={},
        time_basis='unknown', coverage='complete', source_type='repost', satisfies_goal=True,
        evidence=[dict(evidence_id='e1', paragraph_id='p1', quote=NOTICE),
                  dict(evidence_id='e2', paragraph_id='p2', quote=TRUE_REPORT)],
        contributions=[dict(text=FALSE_REPORT, evidence_ids=['e1']),
                       dict(text=TRUE_REPORT, evidence_ids=['e2'])])])
    model._filter_assessment_claims(result, dict(question=QUESTION, goal=GOAL,
        documents_with_paragraph_ids=[material(platform, NOTICE, identifier='d1')]))
    item, = result.items
    assert [c.text for c in item.contributions] == [TRUE_REPORT]
    assert [e.evidence_id for e in item.evidence] == ['e2']
    assert not item.satisfies_goal


@pytest.mark.asyncio
@pytest.mark.parametrize('supported', [False, True])
async def test_mixed_report_keeps_supported_materials_when_model_invents_an_interview(supported):
    official = material('official', NOTICE, identifier='d1')
    report = dict(goal_id='g1', question=QUESTION, status='ready', answer=TRUE_REPORT,
                  references=[dict(title='推免面试', url='https://example.org/experience')])
    data = dict(scope=dict(goals=[GOAL]), synthesis_materials={'d1': official}, diandian_reports=[report])
    answer = '有同学提到，面试中做了英文自我介绍。' if supported else FALSE_REPORT

    async def runner(stage, payload, *_):
        dd = next(doc for doc in payload['approved_materials'] if doc['platform'] == 'xiaohongshu')
        return dict(answer_blocks=[dict(goal_id='g1', text=answer, citations=[
            dict(doc_id='d1', evidence_id='e1'), dd['references'][0]])])

    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question=QUESTION), data)
    assert data['answer_blocks']
    assert not any(FALSE_REPORT in b['text'] for b in data['answer_blocks'])
    if supported:
        assert data['answer_blocks'][0]['text'] == answer
    else:
        assert any(NOTICE in b['text'] for b in data['answer_blocks'])



def test_short_followup_uses_confirmed_stage():
    block = AnswerBlock(goal_id='g1', text=FALSE_REPORT, citations=[dict(doc_id='d2', evidence_id='e1')])
    data = dict(question='那英语呢？', goals=[GOAL], approved_materials=[material('wechat', NOTICE)])
    assert not model._admission_answer(block, data)


def test_interview_can_have_more_than_one_question_after_project_introduction():
    text = '老师看完我的项目介绍，问我如何去除样品中的水分，还让我说明红外光谱中的峰位变化。'
    claim = '老师追问了如何去除样品中的水分和红外光谱中的峰位变化。'
    assert model._supports_interview(claim, [text])
    assert not model._supports_interview(claim, ['老师看完我的项目介绍，问我如何去除水分。'])
    assert not model._supports_interview(claim, ['考生还需说明红外光谱中的峰位变化。'])
    assert not model._supports_interview('老师还让我用英语介绍自己。', [text])


def test_mentor_comment_is_not_forced_into_interview_format():
    comment = '有同学提到，平时组会有很多英文文献。'
    block = AnswerBlock(goal_id='g1', text=comment, citations=[dict(doc_id='d2', evidence_id='e1')])
    data = dict(question='保研如何选择导师？', goals=[GOAL],
                approved_materials=[material('zhihu', '组会讨论的主要是国际期刊论文。')])
    assert model._admission_answer(block, data) == comment


def test_interview_quote_must_appear_in_cited_material():
    report = material('wechat', TRUE_REPORT)
    assert not compose('有同学提到老师问“你在项目里负责哪一部分？”', report)
    assert not compose('有同学提到老师问「你在项目里负责哪一部分？」', report)
    assert not compose('有同学提到老师问"你在项目里负责哪一部分？"', report)

    exact = '有同学提到老师问「你在项目里负责哪一部分？」'
    assert compose(exact, material('zhihu', '面试老师问我：你在项目里负责哪一部分？')) == exact
