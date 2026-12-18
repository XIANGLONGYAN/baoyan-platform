"""Stage-specific social experiences are scoped before the final model paraphrases them."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search.workflow_diandian import _admission_report, integrate
from baoyan.modules.information_search.workflow_model import _admission_answer


def report(text):
    titles = ['高分子专硕考研复试', '学院推免英语经验', '材料学院夏令营', '科研项目面试']
    return dict(status='ready', goal_id='g1', question='材料学院推免复试', answer=text,
                references=[dict(title=title, url=f'https://example.org/{i}') for i, title in enumerate(titles, 1)])


@pytest.mark.asyncio
@pytest.mark.parametrize('generic', [True, False])
async def test_official_action_survives_a_gap_only_paraphrase(generic):
    fact = '请在推免预报名系统查看复试资格，并及时确认是否参加复试。'
    text = '目前缺少材料学院复试专项方案原文。' if generic else '在预报名系统查资格并确认是否参加复试。'
    ref = dict(doc_id='school', evidence_id='school_notice', url='https://example.edu.cn/notice', label='校级通知')
    base = dict(goal_id='g1', text=fact, citations=[ref])
    material = dict(goal_id='g1', doc_id='school', title='校级通知', url=ref['url'], platform='official',
                    evidence=[dict(evidence_id='school_notice', quote=fact)],
                    contributions=[dict(text=fact, evidence_ids=['school_notice'])])
    data = dict(scope=dict(goals=[dict(goal_id='g1')]), answer_blocks=[base],
                synthesis_materials={'school': material}, diandian_reports=[report('有同学带了简历。')])

    async def runner(stage, payload, *_):
        social = next(m for m in payload['approved_materials'] if m['platform'] == 'xiaohongshu')
        return dict(answer_blocks=[dict(goal_id='g1', text='有同学带了简历。', citations=[social['references'][0]]),
                                   dict(goal_id='g1', text=text, citations=[ref])])

    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='推免复试安排？'), data)
    social, notice = data['answer_blocks']
    assert social['text'] == '有同学带了简历。'
    assert notice['text'] == (fact if generic else text)
    assert notice['citations'] == [ref] and data['pre_diandian_answers'] == [base]


@pytest.mark.asyncio
@pytest.mark.parametrize('title', ['27届保研 我把华工复试PPT全拆解了', '2027 届推免复试', '2027级研究生入学'])
async def test_cited_intake_filters_mixed_report_without_reassigning_unmarked_claims(title):
    from baoyan.modules.information_search.workflow_diandian import _scoped_report, prepare_display, remember_shown
    question = '华南理工大学材料学院2026年推免复试怎么安排？'
    goal = dict(goal_id='g1', stage=dict(value='推免'))
    source = report('面试需要五分钟PPT。\n某考生准备了数学题。[1]\n有同学带了简历。[2]\n有人抽签作答。[4]')
    source['references'][3]['title'] = title
    source['references'].append(dict(title='26届推免经验', url='https://example.org/5'))
    doc = dict(goal_id='g1', platform='official', doc_id='school', url='https://example.edu.cn/notice',
               title='关于公布各院（系）2026年研究生招生预推免接收工作复试方案的通知',
               body='具体安排见各接收院系2026年研究生招生预推免接收工作复试方案。', school_reference='华南理工大学')
    official = dict(goal_id='g1', text='复试安排见院系方案。',
                    citations=[dict(doc_id='school', url=doc['url'], evidence_id='school_notice')])
    data = dict(raw_question=question, scope=dict(goals=[goal]), documents=[doc], answer_blocks=[official],
                diandian_reports=[source])
    original = deepcopy(data)
    answer, refs = _admission_report(source, question, goal, data)
    assert answer == '有同学带了简历。[2]' and [i for i, _ in refs] == [2]
    assert data == original
    view = deepcopy(data)
    prepare_display(view, question)
    expected_links = [source['references'][1], source['references'][4]]
    assert view['diandian_reports'][0]['references'] == expected_links
    fresh = {}
    remember_shown(fresh, data, {'g1': goal})
    assert len(fresh['previous_report_keys']['g1']) == 2
    more = deepcopy(source)
    more['references'].append(dict(title='26届复试', url='https://example.org/6'))
    more['answer'] = '有同学带了简历。[2]\n有人抽签作答。[4]\n有人遇到了英文自我介绍。[6]'
    added, links = _scoped_report(fresh, more, '再找一些', goal)
    assert added == '有人遇到了英文自我介绍。[6]' and [n for n, _ in links] == [6]
    assert _scoped_report(fresh, more, '改看27届推免', goal)[0] == more['answer']
    ambiguous = dict(fresh, previous_report_intakes={'g1': ['2026', '2027']})
    assert [i for i, _ in _scoped_report(ambiguous, more, '再找一些', goal)[1]] == [4, 6]
    for change in [dict(answer_blocks=[]), dict(documents=[dict(doc, text_truncated=True)]),
                   dict(documents=[dict(doc, goal_id='g2')])]:
        assert _admission_report(source, question, goal, dict(data, **change))[0] == source['answer']
    source['answer'] = '综合多位同学分享，要准备五分钟PPT。'

    async def forbidden(*args):
        pytest.fail('Unattributed mixed-intake claims must not reach composition')

    await integrate(SimpleNamespace(runner=forbidden), SimpleNamespace(question=question), data)
    assert data['answer_blocks'] == [official]
    prepare_display(data, question)
    assert data['platform_status']['xiaohongshu'] == 'partial'
    assert data['diandian_reports'][0]['references'] == expected_links
    assert not data['diandian_reports'][0]['answer']


@pytest.mark.parametrize('question', ['比较26届和27届推免经验', '2026年秋季参加推免', '历年推免经验', '推免材料有哪些？'])
def test_event_year_or_multiple_intakes_keep_experiences(question):
    source = report('面试需要五分钟PPT。')
    source['references'][3]['title'] = '27届保研经验'
    answer, refs = _admission_report(source, question, {}, {})
    assert answer == source['answer'] and [i for i, _ in refs] == [2, 4]


@pytest.mark.asyncio
@pytest.mark.parametrize('opening', [
    '2026年（针对2027级入学）推免面试材料如下。',
    '官网上的「2026年接收推荐免试研究生预推免办法」实际针对入读2027级的考生。',
])
async def test_incompatible_intake_cannot_supply_application_evidence(opening):
    from baoyan.modules.information_search.workflow_diandian import prepare_display, remember_shown
    question = '2026年推免面试需要准备哪些材料？'
    goal = dict(goal_id='g1', stage=dict(value='推免'))
    source = report(opening + '有同学提到带了五份简历。')
    official = dict(goal_id='g1', doc_id='doc', platform='official', title='管理学院2026年接收推荐免试研究生预推免办法',
                    url='https://example.edu.cn/a', body='优秀应届本科毕业生（2026年毕业）。报名时间：2025年9月7日。')
    original = dict(goal_id='g1', text='提交申请表。', citations=[dict(doc_id='doc', evidence_id='e1', url=official['url'])])
    data = dict(scope=dict(goals=[goal]), raw_question=question, documents=[official],
                answer_blocks=[original], diandian_reports=[source])

    async def forbidden(*args):
        pytest.fail('Do not synthesize another intake into a cited official answer')

    await integrate(SimpleNamespace(runner=forbidden), SimpleNamespace(question=question), data)
    assert data['answer_blocks'] == [original]
    assert data['diandian_reports'][0]['answer'].startswith(opening)
    fresh = {}
    remember_shown(fresh, data, {'g1': goal})
    assert not fresh.get('previous_report_keys')
    view = deepcopy(data)
    prepare_display(view, question)
    assert not view['diandian_reports'][0]['answer']
    assert view['platform_reasons']['xiaohongshu'] == 'DIANDIAN_NO_MATCH'
    for prior, expected in [('assessment_unavailable', 'DIANDIAN_NO_MATCH'),
                            ('DIANDIAN_LOGIN_REQUIRED', 'DIANDIAN_LOGIN_REQUIRED')]:
        view = deepcopy(data)
        view['platform_reasons'] = {'xiaohongshu': prior}
        prepare_display(view, question)
        assert view['platform_reasons']['xiaohongshu'] == expected

    for change in [dict(goal_id='g2'), dict(text_truncated=True), dict(body='报名时间：2025年9月7日。')]:
        view = deepcopy(data)
        view['documents'][0].update(change)
        prepare_display(view, question)
        assert view['diandian_reports'][0]['answer']
    for text in ['2026年（针对2026级入学）推免面试材料如下。', '2026年我参加了推免面试。',
                 '2026年推免面试材料\n另附针对2027级的变化。', '2026年推免面试并非针对2027级。']:
        view = deepcopy(data)
        view['diandian_reports'][0]['answer'] = text
        prepare_display(view, question)
        assert view['diandian_reports'][0]['answer'] == text


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['citation', 'timeout', 'invalid_response', 'internal'])
async def test_merge_failure_is_bounded_and_cleared_on_success(reason):
    data = dict(scope=dict(goals=[dict(goal_id='g1')]), diandian_reports=[report('有考生提到准备了个人简历。')])
    request = SimpleNamespace(question='推免面试准备什么？')

    async def runner(stage, payload, *_):
        if reason == 'timeout':
            raise TimeoutError('private upstream text')
        if reason == 'internal':
            raise RuntimeError('private upstream text')
        if reason == 'invalid_response':
            return dict(answer_blocks=[])
        refs = [payload['approved_materials'][0]['references'][0].copy()]
        if reason == 'citation':
            refs.append(dict(doc_id='unknown', evidence_id='missing'))
        return dict(answer_blocks=[dict(goal_id='g1', text='有考生提到准备了个人简历。', citations=refs)])

    runtime = SimpleNamespace(runner=runner)
    await integrate(runtime, request, data)
    failure = data['merge_failure']
    assert set(failure) == {'reason', 'calls', 'elapsed_ms'}
    assert failure['reason'] == reason and failure['calls'] in (1, 2) and failure['elapsed_ms'] >= 0
    assert data['answer_blocks'][0]['citations']
    reason = 'ok'
    await integrate(runtime, request, data)
    assert 'merge_failure' not in data
    assert data['answer_blocks'][0]['text'] == '有考生提到准备了个人简历。'


@pytest.mark.parametrize('evidence_id, expected', [('rule', True), ('date', False)])
def test_only_cited_policy_can_supply_the_graduation_year(evidence_id, expected):
    rule = '本次预推免面向2026届毕业生。'
    doc = dict(goal_id='g1', doc_id='official1', platform='official', title='预推免办法',
               evidence=[dict(evidence_id='date', quote='2026年秋季，接受报名。'),
                         dict(evidence_id='rule', quote=rule)])
    block = SimpleNamespace(goal_id='g1', text=rule, citations=[
        SimpleNamespace(doc_id='official1', evidence_id=evidence_id)])
    result = _admission_answer(block, dict(question='推免申请条件是什么？', approved_materials=[doc]))
    assert result == (rule if expected else '')


EXAMPLES = """一、学院规定/文件要求
材料学院考研复试文件中明确规定：
英语口试满分100分。
二、个人经历举例
​​例1：抽签朗读
有不同学院参加预推免的考生提到，抽签朗读，翻译成中文后回答。
例2：英文介绍本科院校
报考高分子专硕的考研考生提到介绍本科。也有同学被问到热力学。
例3：英文自我介绍
有人说回答了对生医工的理解。
例4：夏令营
夏令营现场问了喜欢哪位学者。
例5：英文PPT强制要求
保研学长说必须英文介绍。
🔬 科研项目追问
例1：复盘
有同学参加推免，被问到大创项目的个人分工。
例2：科研细节
还有人被问到如何设计对照实验。"""


@pytest.mark.asyncio
@pytest.mark.parametrize('claim, supported', [
    ('2026年秋季面向2026届毕业生。', False),
    ('2027届学生参加了预推免。', False),
    ('推免面向2026级入学的同学。', False),
    ('2027级入学的同学参加了预推免。', True),
    ('2026年秋季参加了预推免。', True),
])
async def test_event_year_is_not_evidence_of_graduation_cohort(claim, supported):
    source = report('2026年秋季面向2027级入学的预推免。有人提到，准备了个人简历。')
    data = dict(scope=dict(goals=[dict(goal_id='g1', stage=dict(value='推免'))]), diandian_reports=[source])

    async def runner(stage, payload, *_):
        item, = payload['approved_materials']
        return dict(answer_blocks=[dict(goal_id='g1', text=claim + '有人提到，准备了个人简历。',
                                        citations=[item['references'][0]])])

    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='推免材料有哪些？'), data)
    block, = data['answer_blocks']
    assert '个人简历' in block['text']
    assert (claim in block['text']) == supported
    assert block['citations'][0]['url'] == 'https://example.org/2'


@pytest.mark.asyncio
async def test_graduation_policy_requires_official_source_even_if_repeated_in_social_report():
    claim = '选拔面向2026届毕业生。'
    source = report('2027级推免。' + claim + '有人准备了个人简历。')
    data = dict(scope=dict(goals=[dict(goal_id='g1', stage=dict(value='推免'))]), diandian_reports=[source])

    async def runner(stage, payload, *_):
        item, = payload['approved_materials']
        return dict(answer_blocks=[dict(goal_id='g1', text=claim + '有人准备了个人简历。',
                                        citations=[item['references'][0]])])

    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='推免材料有哪些？'), data)
    block, = data['answer_blocks']
    assert block['text'] == '有人准备了个人简历。'


@pytest.mark.asyncio
async def test_stage_filter_runs_before_paraphrase_leaving_receipt_and_citation_indexes_intact():
    source = report(EXAMPLES)
    archived = deepcopy(source)
    data = dict(scope=dict(goals=[dict(goal_id='g1', stage=dict(value='推免'))]), diandian_reports=[source])
    calls = []
    async def runner(stage, payload, *_):
        assert stage == 'compose'
        assert '不要扩大为全校' in payload['coverage_summary']['instructions']
        item, = payload['approved_materials']
        calls.append(item)
        return dict(answer_blocks=[dict(goal_id='g1', text='有同学提到抽签朗读。', citations=[item['references'][0]])])
    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='再说说英语题和项目追问'), data)
    item, = calls
    assert not any(t in item['answer'] for t in ('热力学', '专硕', '介绍本科', '生医工', '夏令营', '必须英文', '100分'))
    assert all(t in item['answer'] for t in ('抽签朗读', '个人分工', '对照实验'))
    assert [r['evidence_id'] for r in item['references']] == ['r2', 'r4']
    cite, = data['answer_blocks'][0]['citations']
    assert (cite['evidence_id'], cite['url']) == ('r2', 'https://example.org/2')
    assert data['diandian_reports'] == [archived]


@pytest.mark.parametrize('question', ['推免和统考复试有什么区别？', '比较2025和2026年考研、保研复试', '保研如何选择导师？'])
def test_comparisons_and_mentor_research_are_not_narrowed(question):
    source = report(EXAMPLES)
    answer, refs = _admission_report(source, question, dict(stage={'value': '推免'}))
    assert answer == EXAMPLES and refs == list(enumerate(source['references'], 1))


def test_explicit_camp_comparison_keeps_camp_details_and_original_index():
    answer, refs = _admission_report(report(EXAMPLES), '推免和夏令营各问了什么？', {})
    assert '喜欢哪位学者' in answer and '个人分工' in answer and '热力学' not in answer
    assert [n for n, _ in refs] == [2, 3, 4]


@pytest.mark.parametrize('text', [
    '统考英语要求自我介绍。也有同学遇到热力学。保研英语是抽签朗读。',
    '保研英语是抽签朗读；统考英语要求自我介绍。也有同学遇到热力学。',
    '统考英语要求自我介绍。\n也有同学遇到热力学。\n保研英语是抽签朗读。',
])
def test_plain_text_preserves_only_the_current_experience(text):
    answer, _ = _admission_report(report(text), '改查推免复试', dict(stage={'value': '统考'}))
    assert '抽签朗读' in answer and '自我介绍' not in answer and '热力学' not in answer


@pytest.mark.asyncio
@pytest.mark.parametrize('text', ['考研考生被问到热力学。', '📋 面试流程\n考研考生被问到热力学。'])
async def test_only_wrong_track_cannot_force_a_citation_or_replace_the_official_answer(text):
    original = [dict(goal_id='g1', text='预推免面试在九月。', citations=[dict(doc_id='d', evidence_id='e')])]
    data = dict(answer_blocks=deepcopy(original), diandian_reports=[report(text)])
    async def runner(*args):
        pytest.fail('No usable social experience for this question')
    await integrate(SimpleNamespace(runner=runner), SimpleNamespace(question='推免面试'), data)
    assert data['answer_blocks'] == original


def test_unlabeled_cases_without_mixed_stage_markers_are_preserved():
    text = '例1：英文问答\n有人被问到研究动机。\n例2：实验方案\n另有人被问到实验误差。'
    assert _admission_report(report(text), '推免面试', {})[0] == text


def test_skipped_first_reference_keeps_its_original_citation_number():
    from baoyan.modules.information_search.workflow_diandian import _admission_report
    source = dict(status='ready', goal_id='g1', question='推免面试', answer='面试先做自我介绍。[1]\n也有同学被问科研。[2]',
                  references=[dict(title='第二条经验', url='https://example.org/second', index=2)])
    answer, refs = _admission_report(source, '推免面试', dict(goal_id='g1', stage=dict(value='推免')))
    assert [i for i, _ in refs] == [2]
    assert '也有同学被问科研。[2]' in answer
