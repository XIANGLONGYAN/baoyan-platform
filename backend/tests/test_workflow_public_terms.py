from types import SimpleNamespace

import httpx
import pytest

from baoyan.modules.information_search import diandian_turn, workflow_diandian
from baoyan.modules.information_search.public_terms import public_terms
from test_search_workflow import Fixture, body, setup


@pytest.mark.parametrize('term', [
    '13800001234', '+86 138-0000-1234', 'candidate+test@example.edu.cn',
    '学号：EX20261234', '微信号abc_12345', '11000020000101000X', '我叫张三',
])
def test_filter_contact_details_preserves_public_intent(term):
    text = f'{term}，请查示例大学材料学院2027年 AI for Science，李老师？'
    assert term not in public_terms(text)
    assert public_terms(text).endswith('请查示例大学材料学院2027年 AI for Science，李老师？')


def test_followup_does_not_export_contact_details_from_earlier_messages():
    state = {'steering_context': {'original_question': '我叫张三，关注示例大学',
                                  'recent_supplements': ['学号 EX20261234', '材料学院']}}
    prompt = workflow_diandian.question_for(
        SimpleNamespace(question='找导师，微信号：student123'),
        {'focus': {'status': 'explicit', 'value': '13800001234 电化学'}},
        '人工智能 candidate@example.com', state)
    assert all(s in prompt for s in ['示例大学', '材料学院', '人工智能', '电化学', '找导师'])
    assert not any(s in prompt for s in ['张三', 'EX20261234', 'student123', '13800001234', '@'])
    assert 'student123' not in diandian_turn.question_for({'raw_question': '微信号：student123 查导师'})


@pytest.mark.asyncio
async def test_model_generated_public_queries_are_filtered_before_dispatch(tmp_path, monkeypatch):
    fixture = Fixture()
    original = fixture.model
    async def model(stage, *args):
        result = await original(stage, *args)
        if stage == 'queries':
            for q in result['queries']:
                q['query'] = '示例大学推免 13800001234'
        return result
    fixture.model = model
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'notes')
    _, app, _ = setup(tmp_path, fixture)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        resp = await client.post('/w/workflow/turns', json=body(question='示例大学推免 13800001234'))
        assert resp.json()['state'] == 'completed'
    assert fixture.searches and '13800001234' not in str(fixture.searches)
    assert '示例大学推免' in str(fixture.searches)
