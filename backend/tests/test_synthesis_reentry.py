"""A late WeChat verification must not undo another channel's completed summary."""
import httpx
import pytest

from baoyan.modules.information_search import diandian_turn, workflow_diandian
from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
from baoyan.modules.information_search.workflow_models import TurnRequest
from test_four_source_synthesis import FACTS
from test_search_workflow import body, setup
from test_workflow_source_recovery import provider_error
from test_workflow_wechat_retry import ChallengeFixture, ARTICLE


class Sources(ChallengeFixture):
    outcome = 'ok'
    merges = 0
    requests = 0

    async def execute(self, payload, owner, **kwargs):
        self.requests += 1
        platform = payload.sources[0]
        if platform == 'wechat':
            return await super().execute(payload, owner, **kwargs)
        url, text = FACTS[platform]
        src = Source(platform=platform, title=platform, url=url, read_status='readable', read_text=text)
        return SearchResponse(blocks=[SearchBlock(status='evidence', sources=[src], blocked_sources=[], points=[])])

    async def model(self, stage, data, choice, schema):
        if stage == 'compose' and 'existing_cited_answers' in data:
            self.merges += 1
            if self.outcome == 'quota':
                raise provider_error()
            if self.outcome == 'invalid':
                return {'answer_blocks': []}
            text, refs = [], []
            for m in data['approved_materials']:
                if 'answer' in m:
                    text.append(m['answer'])
                    refs.extend(m['references'])
                else:
                    text.append(m['contributions'][0]['text'])
                    refs.append(dict(doc_id=m['doc_id'], evidence_id=m['evidence'][0]['evidence_id']))
            return dict(answer_blocks=[dict(goal_id='g1', text=' '.join(text), citations=refs)])
        if stage == 'assess':
            result = await super().model(stage, data, choice, schema)
            for item in result['items']:
                item.update(time_basis='unknown', hard_match={'content':'match'}, coverage='complete')
                item.pop('time_value')
                item['contributions'][0]['text'] = item['evidence'][0]['quote']
            return result
        return await super().model(stage, data, choice, schema)


def links(view):
    return {c['url'] for b in view['answer_blocks'] for c in b['citations']}


@pytest.mark.asyncio
@pytest.mark.parametrize('initial,next_outcome', [('ok','quota'), ('ok','invalid'), ('invalid','ok'), ('ok','ok')])
async def test_verification_after_merge(tmp_path, monkeypatch, initial, next_outcome):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    fixture = Sources()
    fixture.outcome = initial
    owner, app, _ = setup(tmp_path, fixture)

    async def report(*args, **kwargs):
        url, text = FACTS['xiaohongshu']
        return dict(status='ready', answer=text, references=[dict(url=url,title='原文')])

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', report)
    req = body(question='请综合官网、公众号、知乎、小红书，整理学院申请信息并附原文。')
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        before = (await client.post('/w/workflow/turns', json=req)).json()
        assert before['state'] == 'completed'
        assert {FACTS[k][0] for k in ['official','zhihu','xiaohongshu']} == links(before)
        retry = path + '/wechat/retry'
        t = {'token':before['wechat_verification']['token']}
        fixture.mode, fixture.outcome = 'ready', next_outcome
        current = (await client.post(retry, json=t)).json()
        assert links(current) == links(before) | {ARTICLE}
        assert current['platform_status']['xiaohongshu'] == 'completed'
        assert 'xiaohongshu' not in current['platform_reasons']
        assert FACTS['xiaohongshu'][1] in ''.join(b['text'] for b in current['answer_blocks'])
        if next_outcome != 'ok':
            assert current['answer_blocks'][:len(before['answer_blocks'])] == before['answer_blocks']
        counts = fixture.requests, fixture.merges
        assert (await client.post(retry, json=t)).json() == current
        assert (fixture.requests, fixture.merges) == counts
        assert (await client.get(path)).json() == current
        owner[0] = 'bob'
        assert (await client.post(retry, json=t)).status_code == 404


@pytest.mark.asyncio
@pytest.mark.parametrize('first', ['wechat', 'xiaohongshu'])
async def test_two_challenges_with_late_quota_preserve_the_verified_merge(tmp_path, monkeypatch, first):
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', 'diandian')
    fixture = Sources()
    _, app, _ = setup(tmp_path, fixture)
    queries = []

    async def report(*args, retry=False, **kwargs):
        queries.append(retry)
        if not retry:
            return dict(status='unavailable', reason='DIANDIAN_LOGIN_REQUIRED')
        url, text = FACTS['xiaohongshu']
        return dict(status='ready', answer=text, references=[dict(url=url, title='原文')])

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', report)
    req = body(question='请综合官网、公众号、知乎、小红书，整理学院申请信息并附原文。')
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test') as client:
        initial = (await client.post('/w/workflow/turns', json=req)).json()
        assert initial['platform_reasons']['xiaohongshu'] == 'DIANDIAN_LOGIN_REQUIRED'
        assert links(initial) == {FACTS[k][0] for k in ('official', 'zhihu')}
        fixture.mode = 'ready'

        async def retry(platform):
            if platform == 'wechat':
                token = initial['wechat_verification']['token']
                return (await client.post(path + '/wechat/retry', json={'token':token})).json()
            return (await client.post(path + '/diandian/retry')).json()

        prior = await retry(first)
        assert len(links(prior)) == 3
        fixture.outcome = 'quota'
        other = 'wechat' if first == 'xiaohongshu' else 'xiaohongshu'
        current = await retry(other)
        assert len(links(current)) == 4
        assert current['answer_blocks'][:len(prior['answer_blocks'])] == prior['answer_blocks']
        assert current['platform_reasons']['model'] == 'quota_unavailable'
        assert current['platform_status']['xiaohongshu'] == ('completed' if first == 'xiaohongshu' else 'partial')
        text = ''.join(b['text'] for b in current['answer_blocks'])
        assert '点点' not in text and (FACTS['xiaohongshu'][1] in text) == (first == 'xiaohongshu')
        counts = fixture.requests, fixture.merges
        assert await retry(other) == await retry(first) == current
        assert queries == [False, True] and (fixture.requests, fixture.merges) == counts


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['next_turn', 'evidence', 'summary'])
async def test_saved_merge_cannot_override_a_changed_turn_or_report(change):
    from types import SimpleNamespace
    fixture = Sources()
    runtime = SimpleNamespace(runner=fixture.model)
    request = TurnRequest(**body())
    report = dict(goal_id='g1', question='同一个问题', status='ready', answer='已合并的经验',
                  references=[dict(title='同一标题', url=FACTS['xiaohongshu'][0])])
    data = dict(scope=dict(goals=[dict(goal_id='g1')]), diandian_reports=[report])
    await workflow_diandian.integrate(runtime, request, data)
    assert data['answer_blocks'][0]['text'] == '已合并的经验'
    fixture.outcome = 'quota'
    if change == 'next_turn':
        request = TurnRequest(**body(str(request.task_id),1))
    if change == 'evidence':
        report['answer'] = '已经更换了正文'
    if change == 'summary':
        data['answer_blocks'][0]['text'] = '旧答案未验证'
    await workflow_diandian.integrate(runtime, request, data)
    assert data['platform_status']['xiaohongshu'] == 'partial'
    assert data['answer_blocks'][0]['text'] == '小红书原文链接，暂未纳入总结。'
