"""Offline four-platform receipts. No provider, browser, credential or external source."""
import pytest

from baoyan.modules.information_search import diandian_turn
from baoyan.modules.information_search.workflow_models import TurnRequest
from test_search_workflow import Fixture, body, setup
from test_workflow_source_recovery import provider_error
from test_workflow_progressive_reading import ReadingFixture, FACT


URLS = {
    'official': 'https://cs.tju.edu.cn/info/1001/10001.htm',
    'wechat': 'https://mp.weixin.qq.com/s/54321',
    'zhihu': 'https://www.zhihu.com/question/102938/answer/981723',
    'xiaohongshu': 'https://www.xiaohongshu.com/explore/1234567890abcdef12345678',
}


def scenario(tmp_path, monkeypatch, stop='', *, leads=False, mode='diandian'):
    fixture = Fixture()
    fixture.bodies = 1
    fixture.cache_sufficient = True
    _, _, runtime = setup(tmp_path, fixture)
    monkeypatch.setenv('EXPERIENCE_XHS_SEARCH_MODE', mode)
    calls, accepted = [], []

    async def read(req, owner, **kw):
        response = await fixture.execute(req, owner, **kw)
        src = response.blocks[0].sources[0]
        src.title = '测试面试分享 ' + src.platform
        src.url = URLS[src.platform]
        src.read_text = '合成原文。面试时曾提交个人陈述。'
        is_lead = {'upgrade': calls.count('queries') == 1, 'downgrade': calls.count('queries') > 1}.get(leads, leads)
        if is_lead and src.platform in ('zhihu', 'xiaohongshu'):
            if calls.count('queries') > 1:
                src.url = src.url.replace('/explore/', '/discovery/item/') + '?utm_source=second'
            src.read_status = 'excerpt_only'
            src.read_text = ''
        return response

    async def query(*args, **kwargs):
        return dict(status='ready', answer='来自点点的未整理摘要。', references=[
            dict(url=URLS['xiaohongshu'], title='面试经验笔记')])

    async def model(stage, data, choice, schema):
        current = 'merge' if stage == 'compose' and 'existing_cited_answers' in data else stage
        calls.append(current)
        if current == 'assess':
            if stop == 'split':
                if calls.count('assess') < 3:
                    return {'malformed': 'split'}
                if calls.count('assess') == 4:
                    raise provider_error()
            if stop == 'quota':
                raise provider_error()
            if stop == 'invalid':
                return {}
            if stop == 'timeout':
                raise TimeoutError()
            accepted.append(data['documents_with_paragraph_ids'][0]['platform'])
        if current == 'merge':
            if stop == 'merge-quota':
                raise provider_error()
            if stop == 'merge-timeout':
                raise TimeoutError()
            if stop == 'merge-error':
                raise RuntimeError('private')
            if stop == 'merge-invalid':
                return {}
        if stage == 'compose':
            materials = data['approved_materials']
            if current == 'merge' and stop == 'merge-omission':
                materials = materials[:1]
            refs = [dict(doc_id=m['doc_id'], evidence_id=m.get('references', m.get('evidence'))[0]['evidence_id'])
                    for m in materials]
            return dict(answer_blocks=[dict(goal_id='g1', text='合成综合结果。', citations=refs)])
        result = await fixture.model(stage, data, choice, schema)
        if stage == 'queries':
            for q in result['queries']:
                q['query'] += ' ' + str(calls.count('queries'))
        return result

    monkeypatch.setattr(diandian_turn, 'query_for_workflow', query)
    runtime.runner, runtime.execute = model, read
    return runtime, calls, accepted


def request(previous=None, question='天津大学计算机学院夏令营面试分享'):
    return TurnRequest(**(body(previous.task_id, previous.scope_version, question) if previous else body(question=question)))


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['diandian', 'notes'])
async def test_paid_assessment_stop_keeps_only_previously_validated_part(tmp_path, monkeypatch, mode):
    runtime, calls, accepted = scenario(tmp_path, monkeypatch, 'split', mode=mode)
    result = await runtime.start('alice', request())
    assert result.state == 'completed'
    assert len(accepted) == 1 and [c.platform for c in result.cards] == accepted
    assert result.cards[0].url == URLS[accepted[0]] and result.cards[0].read_text.startswith('合成原文')
    assert not result.answer_blocks and result.platform_reasons['model'] == 'quota_unavailable'
    assert calls[-4:] == ['assess'] * 4 and calls.count('assess') == 4
    assert 'private' not in result.model_dump_json()


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['quota', 'invalid', 'timeout'])
async def test_unread_links_survive_interruption_without_becoming_evidence(tmp_path, monkeypatch, failure):
    runtime, calls, _ = scenario(tmp_path, monkeypatch, failure, leads=True, mode='notes')
    result = await runtime.start('alice', request())
    assert result.state == 'completed' and result.can_continue
    assert [x.url for x in result.zhihu_candidates] == [URLS['zhihu']]
    assert [x.url for x in result.xiaohongshu_candidates] == [URLS['xiaohongshu']]
    assert all(result.platform_status[p] == 'partial' for p in ('zhihu', 'xiaohongshu'))
    assert not result.answer_blocks and not result.cards and not result.checked_source_links
    assert '合成原文' not in result.model_dump_json() and 'merge' not in calls


@pytest.mark.asyncio
@pytest.mark.parametrize('question', ['再找一些', '重新搜索', '天津大学计算机学院夏令营面试分享'])
async def test_avoid_repeating_old_candidates_only_when_more_requested(tmp_path, monkeypatch, question):
    runtime, _, _ = scenario(tmp_path, monkeypatch, leads=True, mode='notes')
    first = await runtime.start('alice', request())
    assert first.zhihu_candidates and first.xiaohongshu_candidates
    # The main search box starts a new task; the follow-up box keeps the current one.
    followup = request() if question.startswith('天津大学') else request(first, question)
    second = await runtime.start('alice', followup)
    assert second.state == 'completed'
    for links in [second.zhihu_candidates, second.xiaohongshu_candidates]:
        assert bool(links) == (question != '再找一些')
    assert runtime.view(runtime.store.turn('alice', first.task_id, first.turn_id)) == first


@pytest.mark.asyncio
async def test_newly_read_full_text_after_an_unread_candidate_is_new_evidence(tmp_path, monkeypatch):
    runtime, _, _ = scenario(tmp_path, monkeypatch, leads='upgrade', mode='notes')
    first = await runtime.start('alice', request())
    second = await runtime.start('alice', request(first, '再找一些'))
    assert {c.platform for c in second.cards} == {'xiaohongshu', 'zhihu'}
    assert not second.zhihu_candidates and not second.xiaohongshu_candidates


@pytest.mark.asyncio
@pytest.mark.parametrize('failure', ['', 'quota', 'timeout', 'invalid', 'omission', 'error'])
async def test_merge_status_preserves_links_but_never_prints_raw_upstream(tmp_path, monkeypatch, failure):
    runtime, calls, _ = scenario(tmp_path, monkeypatch, 'merge-' + failure)
    view = await runtime.start('alice', request())
    assert view.state == 'completed'
    assert {c.url for block in view.answer_blocks for c in block.citations} == set(URLS.values())
    assert '点点' not in view.model_dump_json() and 'private' not in view.model_dump_json()
    assert view.diandian_reports[0].references[0].read_status == 'source_link'
    if failure:
        assert view.platform_status['xiaohongshu'] == 'partial'
        assert view.platform_reasons['xiaohongshu'] == 'assessment_unavailable'
        assert '未纳入总结' in view.answer_blocks[-1].text
        if failure == 'quota':
            assert calls.count('merge') == 1 and view.platform_reasons['model'] == 'quota_unavailable'
    else:
        assert view.platform_status['xiaohongshu'] == 'completed'
        assert len(view.answer_blocks) == 1 and calls.count('merge') == 1


@pytest.mark.asyncio
async def test_interrupted_extension_preserves_prior_window_not_unread_claim(tmp_path):
    fixture = ReadingFixture('valuable_tail')
    _, _, runtime = setup(tmp_path, fixture)
    calls = []

    async def model(stage, *args):
        calls.append(stage)
        if stage == 'assess' and fixture.windows:
            raise provider_error()
        return await fixture.model(stage, *args)

    runtime.runner = model
    result = await runtime.start('alice', request())
    assert len(fixture.searches) == 1 and calls[-2:] == ['assess', 'assess']
    assert result.state == 'completed' and len(result.cards) == 1
    assert result.platform_reasons['model'] == 'quota_unavailable'
    assert FACT in result.cards[0].read_text and FACT not in result.cards[0].summary
    assert not result.answer_blocks


@pytest.mark.asyncio
async def test_more_cannot_redisplay_an_old_full_card_as_unread(tmp_path, monkeypatch):
    runtime, _, _ = scenario(tmp_path, monkeypatch, leads='downgrade', mode='notes')
    first = await runtime.start('alice', request())
    assert {c.platform for c in first.cards} == set(URLS)
    second = await runtime.start('alice', request(first, '再找一些'))
    assert not second.zhihu_candidates and not second.xiaohongshu_candidates
    assert not second.answer_blocks and not second.cards


@pytest.mark.asyncio
async def test_cancel_during_split_cannot_restore_a_late_receipt(tmp_path, monkeypatch):
    runtime, calls, _ = scenario(tmp_path, monkeypatch, 'split')
    original = runtime.runner
    req = request()

    async def cancel(stage, *args):
        if stage == 'assess' and calls.count('assess') == 3:
            runtime.store.cancel('alice', req.task_id, req.turn_id)
        return await original(stage, *args)

    runtime.runner = cancel
    result = await runtime.start('alice', req)
    assert result.state == 'cancelled'
    assert not result.cards and not result.answer_blocks and not result.diandian_reports
    assert not result.checked_source_links and not result.zhihu_candidates and not result.xiaohongshu_candidates
    assert not runtime.store.completed('alice', req.task_id)
