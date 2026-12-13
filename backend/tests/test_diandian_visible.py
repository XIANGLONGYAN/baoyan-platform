"""Archived receipts and the visible turn must agree on usable, current references."""
import json
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

from baoyan.modules.information_search import diandian, workflow_diandian
from baoyan.modules.information_search.workflow_runtime import Workflow


def visible(*reports):
    data = dict(xhs_search_mode='diandian', diandian_reports=list(reports),
                platform_status={'xiaohongshu': 'completed'},
                scope=dict(goals=[dict(goal_id='g1', stage=dict(value='推免'))]))
    req = dict(question='只查推免面试', expected_scope_version=1)
    row = dict(data=json.dumps(data), request=json.dumps(req), owner='test',
               task='task', id='turn', state='completed')
    runtime = SimpleNamespace(store=SimpleNamespace(initial_question=lambda *_:'推免面试'))
    return Workflow.view(runtime, row)


def sample(answer):
    return dict(goal_id='g1', question='推免面试', status='ready', answer=answer, references=[
        dict(url='https://example.org/first', title='推免经验'),
        dict(url='https://example.org/second', title='统考面试'),
        dict(url='https://example.org/third', title='夏令营'),
    ])


def test_visible_references_follow_same_stage_filter_as_composition():
    report = sample('推免面试要求英语。统考面试涉及热力学。')
    result = visible(report)
    item, = result.diandian_reports
    assert [ref.title for ref in item.references] == ['推免经验']
    assert '统考' not in item.answer and '英语' in item.answer
    assert result.platform_status['xiaohongshu'] == 'completed'
    assert len(report['references']) == 3


def test_all_rejected_sources_are_not_presented_as_completed():
    result = visible(sample('统考面试涉及热力学。'))
    assert result.platform_status['xiaohongshu'] == 'unavailable'
    item, = result.diandian_reports
    assert item.status == 'unavailable' and not item.references and not item.answer
    assert item.reason == result.platform_reasons['xiaohongshu'] == 'DIANDIAN_NO_MATCH'


@pytest.mark.parametrize('url', ['', 'http://example.org/login', 'https://example.org/captcha', 'https://['])
def test_bad_source_never_counts_as_ready(url):
    data = {}
    receipt = dict(status='ready', answer='有经验', references=[dict(title='原文',url=url)])
    item = workflow_diandian.record_report(data, 'g1', '本轮', receipt)
    workflow_diandian.set_status(data)
    assert data['platform_status']['xiaohongshu'] == 'unavailable'
    assert item['reason'] == 'DIANDIAN_REFERENCES_MISSING'
    assert not item['references'] and not item['answer']


@pytest.mark.asyncio
@pytest.mark.parametrize('case', ['edited', 'multiple', 'stale', 'append'])
async def test_chat_only_reads_references_of_one_fresh_answer(case, monkeypatch):
    # A restored chat may keep changing after send. Never read a prior bubble.
    page = MagicMock()
    page.url = 'https://www.xiaohongshu.com/ai_chat'
    page.goto = page.wait_for_timeout = AsyncMock()
    monkeypatch.setattr(diandian, 'check_page', AsyncMock())
    sent = False
    async def submit(*_):
        nonlocal sent
        sent = True
    composer, messages, action, old, fresh, refs, drawer, cards = (MagicMock() for _ in range(8))
    composer.wait_for = composer.fill = AsyncMock()
    composer.is_visible = AsyncMock(return_value=True)
    composer.input_value = AsyncMock(return_value='本轮问题')
    action.count = AsyncMock(return_value=1)
    action.first.is_visible = AsyncMock(return_value=True)
    action.first.click = submit
    page.get_by_role.return_value.count = AsyncMock(return_value=0)
    page.get_by_text.return_value.first.is_visible = AsyncMock(return_value=False)
    page.locator.side_effect = lambda s: (composer if s == diandian.COMPOSER else
        messages if s == '.ai-message' else drawer if s == '.xhs-drawer-reference' else action)
    composer.first = composer
    async def count():
        return 1 if not sent else dict(edited=1, multiple=3, stale=2, append=2)[case]
    messages.count = count
    messages.nth.side_effect = lambda index: old if index == 0 else fresh
    messages.last = fresh
    old.locator.return_value = fresh.locator.return_value = refs
    refs.count = AsyncMock(return_value=1)
    refs.click = drawer.wait_for = cards.first.wait_for = AsyncMock()
    drawer.locator.return_value = cards
    cards.count = AsyncMock(return_value=0)
    async def answer(msg):
        previous = '这是历史回答，属于前一个问题。' * 4
        if not sent or msg is old and case != 'stale':
            return previous
        return '这是另一次生成的新内容，需要确认确实对应本次用户提问。' * 3
    monkeypatch.setattr(diandian, 'answer_text', answer)
    if case == 'append':
        result = await diandian.ask(None, page, '本轮问题')
        assert '新内容' in result['answer']
    else:
        with pytest.raises(diandian.DiandianError, match='DIANDIAN_(ANSWER_TIMEOUT|TURN_CHANGED)'):
            await diandian.ask(None, page, '本轮问题')
        refs.click.assert_not_awaited()
