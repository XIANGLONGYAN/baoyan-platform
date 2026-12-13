"""Round-local cited body, bookmark and follow-up must agree, even if synthesis stops."""
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from baoyan.modules.information_search import diandian_turn
from baoyan.modules.information_search.workflow_models import TurnRequest
from test_four_source_synthesis import FACTS
from test_search_workflow import body, setup
from test_synthesis_reentry import Sources
from test_workflow_source_recovery import provider_error


class Updated(Sources):
    revision = '首版'
    outage = ''
    more = False
    rejected = False

    async def execute(self, payload, owner, **kwargs):
        result = await super().execute(payload, owner, **kwargs)
        for block in result.blocks:
            for source in block.sources:
                if self.more and source.platform == 'official':
                    source.url = 'https://faculty.example.edu.cn/another'
                source.title = self.revision + source.title
                source.read_text = self.revision + source.read_text
        return result

    async def model(self, stage, data, choice, schema):
        if stage == 'compose' and self.outage:
            if self.outage == 'quota':
                raise provider_error()
            if self.outage == 'timeout':
                raise TimeoutError
        result = await super().model(stage, data, choice, schema)
        if stage == 'queries' and self.more:
            for q in result['queries']:
                q['query'] += ' additional'
        if stage == 'assess' and self.rejected:
            for item in result['items']:
                if item['evidence'][0]['quote'].startswith('更新版'):
                    item.update(decision='discard',contributions=[])
        return result


def follow(view, question):
    return TurnRequest(**body(view.task_id,view.scope_version,question),displayed_turn_id=view.turn_id,
                       displayed_doc_ids=[c.doc_id for c in view.cards])


@pytest.mark.asyncio
@pytest.mark.parametrize('scenario', ['ok', 'quota', 'timeout', 'reject', 'more', 'more_quota'])
async def test_same_url_revised_mid_followup(tmp_path, monkeypatch, scenario):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    fixture = Updated()
    fixture.mode = 'ready'
    _, _, runtime = setup(tmp_path, fixture)
    runtime.library = SimpleNamespace(capture=lambda owner, snapshot: snapshot)

    async def report(*args, **kwargs):
        if fixture.outage or fixture.more:
            return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')
        url, text = FACTS['xiaohongshu']
        return dict(status='ready', answer=text, references=[dict(url=url,title='原文')])

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', report)
    first = await runtime.start('alice', TurnRequest(**body(question='请综合官网、公众号、知乎、小红书，整理学院申请信息并附原文。')))
    assert first.state == 'completed' and len(first.cards) == 3
    assert all(c.read_text.startswith('首版') for c in first.cards)
    fixture.revision = '更新版'
    fixture.outage = scenario if scenario in ('quota', 'timeout') else ''
    fixture.rejected = scenario == 'reject'
    item = follow(first, '这些申请材料有什么具体的要求？')
    second = await runtime.start('alice', item)
    assert second.state == 'completed' and len(second.cards) == 3
    assert fixture.requests >= 6
    prefix = '首版' if fixture.rejected else '更新版'
    assert all(c.read_text.startswith(prefix) for c in second.cards)
    if fixture.outage:
        assert second.platform_reasons['xiaohongshu'] == 'DIANDIAN_LOGIN_REQUIRED'
    calls = fixture.requests
    assert await runtime.start('alice', item) == second and fixture.requests == calls
    for c in second.cards:
        saved = runtime.save_card('alice',second.task_id,second.turn_id,c.doc_id)
        assert saved.text == c.read_text and saved.title == c.title
    with pytest.raises(HTTPException) as other:
        runtime.save_card('bob', second.task_id, second.turn_id, second.cards[0].doc_id)
    assert other.value.status_code == 404
    assert runtime.save_card('alice',first.task_id,first.turn_id,first.cards[0].doc_id).text == first.cards[0].read_text
    if scenario.startswith('more'):
        fixture.more = True
        fixture.outage = 'quota' if scenario == 'more_quota' else ''
        third = await runtime.start('alice',follow(second,'再找一些'))
        assert third.state == 'completed' and [c.url for c in third.cards] == ['https://faculty.example.edu.cn/another']
        return
    fixture.outage = ''
    referenced = await runtime.start('alice',follow(second,'第一篇提到什么？'))
    assert referenced.cards[0].read_text == second.cards[0].read_text
