"""Exercise the workbench's synthesis instructions without any external requests."""
from contextlib import asynccontextmanager
from types import SimpleNamespace

import pytest

from baoyan.modules.information_search import workflow_model
from baoyan.modules.information_search.workflow_models import Composition
from baoyan.modules.information_search.workflow_prompts import ADMISSION_GUIDANCE, PROMPTS
from baoyan.modules.xiaohongshu.connector import model as connector


@pytest.mark.asyncio
@pytest.mark.parametrize(('stage', 'question', 'admissions'), [
    ('compose', '这所学院的推免复试如何追问科研项目？', True),
    ('compose', '能再举几个英语口试的实例吗？', True),
    ('compose', '材料化学有哪些研究方向？', False),
    ('compose', '这些老师中有做机器学习辅助材料设计的吗？', False),
    ('assess', '厦门大学能源学院 AI for Science 相关导师', False),
    ('queries', '请查该学院的推免面试经验。', True),
])
async def test_standalone_style_applies_at_workbench_composition_only(monkeypatch, stage, question, admissions):
    seen = []

    @asynccontextmanager
    async def fake_client(*args, **kwargs):
        yield object()

    async def capture(*args, skill_instructions, **kwargs):
        seen.append(skill_instructions)
        return SimpleNamespace(status='completed', answer='{}')

    settings = SimpleNamespace(model='test', thinking_mode=None, uses_responses=False)
    monkeypatch.setattr(connector.ModelSettings, 'for_choice', lambda choice: settings)
    monkeypatch.setattr(connector, 'create_model_client', fake_client)
    monkeypatch.setattr(connector, 'run_model', capture)
    goal = {'goal_id': 'g1', 'stage': {'value': '推免' if admissions else ''}}
    materials = [{'platform': 'official'}, {'platform': 'wechat' if admissions else 'official'}]
    await workflow_model.model_json(stage, dict(question=question, goals=[goal], approved_materials=materials),
                                    'deepseek-flash', Composition)
    instructions, = seen
    assert PROMPTS[stage] in instructions
    assert (workflow_model.MULTI_SOURCE_STYLE in instructions) == (stage == 'compose' and admissions)
    assert (ADMISSION_GUIDANCE['compose'] in instructions) == (stage == 'compose' and admissions)
    if stage == 'assess' and admissions:
        assert 'time_value只填该四位年份' in instructions
        assert '按正文保留实际事件日期' in instructions
        assert '日期和对应动作分行时须引用两段' in instructions
    if stage == 'compose':
        assert instructions.count('每个 answer_blocks[].text 都要能单独阅读') == 1
        assert '不能把同一人的多个研究方向写成多位教师' in instructions
        assert '省去已介绍的履历' in instructions
        assert '不沿用材料中的编号' in instructions
        assert '正文不出现上游产品名' in instructions
    if stage == 'compose' and admissions:
        assert 'platform=official' in instructions
        assert '学校规定与个人经历分段' in instructions
        assert '不得推广到全校' in instructions
        assert '材料提交阶段和方式' in instructions
        assert '不能把不同届拼成一套流程' in instructions
        assert '不写检索缺口前言' in instructions
    if stage != 'compose':
        assert '每个 answer_blocks[].text 都要能单独阅读' not in instructions
