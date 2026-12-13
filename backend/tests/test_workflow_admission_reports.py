"""Stage-specific social experiences are scoped before the final model paraphrases them."""
from copy import deepcopy
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search.workflow_diandian import _admission_report, integrate


def report(text):
    titles = ['高分子专硕考研复试', '学院推免英语经验', '材料学院夏令营', '科研项目面试']
    return dict(status='ready', goal_id='g1', question='材料学院推免复试', answer=text,
                references=[dict(title=title, url=f'https://example.org/{i}') for i, title in enumerate(titles, 1)])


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
