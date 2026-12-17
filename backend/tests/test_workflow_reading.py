"""A user's selected reading can inform an answer without changing public evidence."""
import asyncio

import httpx
import pytest

from baoyan.modules.information_search.api import SearchBlock, SearchResponse, Source
from baoyan.modules.xiaohongshu.library.organization import LinkInput, link_data
from baoyan.modules.xiaohongshu.library.store import LibraryStore, freeze
from test_search_workflow import body, setup
from test_workflow_wechat_retry import ARTICLE, ChallengeFixture

ANSWER = 'https://www.zhihu.com/question/765/answer/982'
TEXT = '面试中先问到了我做过的电极实验，老师还问了仪器的校准方法。'


class ReadingFixture(ChallengeFixture):
    candidate = ANSWER

    async def execute(self, payload, owner, **kwargs):
        if payload.sources != ['zhihu']:
            return await super().execute(payload, owner, **kwargs)
        source = Source(platform='zhihu', title='面试分享', url=self.candidate + '?from=share',
                        read_status='excerpt_only', excerpt='摘录不能当成原文')
        return SearchResponse(blocks=[SearchBlock(status='no_evidence', sources=[source],
                                                   blocked_sources=[], points=[])])


def create(tmp_path):
    fixture = ReadingFixture()
    owner, app, runtime = setup(tmp_path, fixture)
    runtime.library = LibraryStore(tmp_path / 'library.sqlite')
    runtime.library.init()
    client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='http://test')
    return runtime, fixture, owner, client


def bookmark(runtime, url, *, owner='alice', text=TEXT, warnings=None):
    snap = link_data(LinkInput(url=url, title='用户收藏标题不参与', excerpt='摘录不能当成原文'))
    data = snap.model_dump(exclude={'sha256'})
    data.update(text=text, warnings=['个人浏览器读取的正文'] if warnings is None else warnings)
    item = runtime.library.capture(owner, freeze(data))
    return dict(item_id=str(item.id), expected_revision=item.revision, snapshot_sha256=item.snapshot_sha256)


async def start(client):
    req = body()
    result = await client.post('/w/workflow/turns', json=req)
    assert result.status_code == 200, result.text
    view = result.json()
    assert view['zhihu_candidates'][0]['url'] == ANSWER
    assert view['wechat_verification']['url'] == ARTICLE
    path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
    return path, view


@pytest.mark.asyncio
@pytest.mark.parametrize('candidate', [ANSWER, 'https://zhuanlan.zhihu.com/p/656272801'])
async def test_reading_with_share_link_stays_private_across_followup(tmp_path, candidate):
    runtime, fixture, _, client = create(tmp_path)
    fixture.candidate = candidate
    async with client:
        req = body()
        first = (await client.post('/w/workflow/turns', json=req)).json()
        assert first['zhihu_candidates'][0]['url'] == candidate
        path = f"/w/workflow/tasks/{req['task_id']}/turns/{req['turn_id']}"
        chosen = bookmark(runtime, candidate + '?from=mobile')
        result = await client.post(path + '/reading', json=chosen)
        assert result.status_code == 200
        assert result.json()['quotes'] == [TEXT]
        fixture.calls.clear()
        follow = body(first['task_id'], first['scope_version'], question='继续找面试经验')
        answer = await client.post('/w/workflow/turns', json=follow)
        assert answer.status_code == 200
        assert TEXT not in str(fixture.calls) and TEXT not in answer.text
        assert TEXT not in str(runtime.store.completed('alice', first['task_id']))
        assert (await client.post(path + '/reading', json=chosen)).status_code == 409


@pytest.mark.asyncio
@pytest.mark.parametrize('url', [ANSWER, ARTICLE, ARTICLE + '?pass_ticket=no-export', ANSWER + '?userinfo=private'])
async def test_explicit_supplement_is_scoped_and_does_not_change_turn(tmp_path, url):
    runtime, fixture, owner, client = create(tmp_path)
    async with client:
        path, view = await start(client)
        chosen = bookmark(runtime, url)
        fixture.calls.clear()
        result = await client.post(path + '/reading', json=chosen)
        assert result.status_code == 200, result.text
        assert result.json() == dict(text='Supported answer', quotes=[TEXT])
        assert [s for s, _ in fixture.calls] == ['assess', 'compose']
        assert TEXT in str(fixture.calls)
        assert all(x not in str(fixture.calls) for x in [
            'no-export', 'userinfo', '摘录不能当成原文', '用户收藏标题不参与', chosen['item_id']])
        assert fixture.calls[-1][1]['existing_findings']
        again = (await client.get(path)).json()
        assert again['answer_blocks'] == view['answer_blocks']
        assert again['wechat_verification'] == view['wechat_verification']
        assert again['platform_status'] == view['platform_status']
        assert TEXT not in str(runtime.store.completed(owner[0], view['task_id']))
        owner[0] = 'bob'
        assert (await client.post(path + '/reading', json=chosen)).status_code in {404, 409}


@pytest.mark.asyncio
@pytest.mark.parametrize('reason', ['other_user', 'other_article', 'other_question', 'question_only',
                                     'empty', 'manual', 'archived', 'stale', 'tampered', 'injected', 'late'])
async def test_no_model_call_for_unselected_or_unusable_article(tmp_path, reason):
    runtime, fixture, _, client = create(tmp_path)
    async with client:
        path, view = await start(client)
        url = {'other_article': ANSWER + '3', 'other_question': ANSWER.replace('765', '766'),
               'question_only': ANSWER.split('/answer')[0]}.get(reason, ANSWER)
        chosen = bookmark(runtime, url, owner='bob' if reason == 'other_user' else 'alice',
                          text='' if reason == 'empty' else TEXT,
                          warnings=['用户提供的正文'] if reason == 'manual' else None)
        if reason == 'archived':
            with runtime.library.db() as db:
                db.execute('UPDATE information_items SET active=0')
        if reason == 'stale':
            chosen['expected_revision'] += 1
        if reason == 'tampered':
            chosen['snapshot_sha256'] = '0' * 64
        if reason == 'injected':
            chosen['text'] = 'arbitrary body'
        if reason == 'late':
            await client.post('/w/workflow/turns', json=body(view['task_id'], view['scope_version']))
        fixture.calls.clear()
        response = await client.post(path + '/reading', json=chosen)
        assert response.status_code in {404, 409, 422}, response.text
        assert not fixture.calls


@pytest.mark.asyncio
@pytest.mark.parametrize('change', ['archive', 'new_turn', 'recovered'])
async def test_recheck_after_generation(tmp_path, change):
    runtime, fixture, _, client = create(tmp_path)
    async with client:
        path, view = await start(client)
        chosen = bookmark(runtime, ANSWER)
        started, release = asyncio.Event(), asyncio.Event()

        async def slow(stage, data, *args):
            if stage == 'compose' and 'existing_findings' in data:
                started.set()
                await release.wait()
            return await fixture.model(stage, data, *args)

        runtime.runner = slow
        pending = asyncio.create_task(client.post(path + '/reading', json=chosen))
        await asyncio.wait_for(started.wait(), 5)
        if change == 'archive':
            with runtime.library.db() as db:
                db.execute('UPDATE information_items SET active=0')
        elif change == 'new_turn':
            await client.post('/w/workflow/turns', json=body(view['task_id'], view['scope_version']))
        else:
            row = runtime.store.claim_recovery('alice', view['task_id'], view['turn_id'])
            runtime.store.rollback_recovery(row)
        release.set()
        result = await pending
        assert result.status_code in {404, 409}, result.text
        assert TEXT not in result.text


@pytest.mark.asyncio
async def test_discarded_foreign_or_invented_claim_is_not_accepted(tmp_path):
    runtime, fixture, _, client = create(tmp_path)
    async with client:
        path, view = await start(client)
        chosen = bookmark(runtime, ANSWER)
        fixture.bad_quote = True
        response = await client.post(path + '/reading', json=chosen)
        assert response.status_code == 502
        fixture.bad_quote = False

        async def discard(stage, data, *args):
            result = await fixture.model(stage, data, *args)
            assert stage == 'assess'
            result['items'][0].update(decision='discard', contributions=[])
            return result
        runtime.runner = discard
        assert (await client.post(path + '/reading', json=chosen)).json() == dict(text='', quotes=[])

        async def wrong(stage, data, *args):
            result = await fixture.model(stage, data, *args)
            if stage == 'compose':
                result['answer_blocks'][0]['citations'][0]['doc_id'] = 'different'
            return result
        runtime.runner = wrong
        assert (await client.post(path + '/reading', json=chosen)).json() == dict(
            text='Evidence-based material', quotes=[TEXT])
        assert (await client.get(path)).json()['cards'] == view['cards']


@pytest.mark.asyncio
@pytest.mark.parametrize('mode', ['malformed', 'expand'])
async def test_revocation_precedes_model_retry_or_next_body_window(tmp_path, mode):
    runtime, fixture, _, client = create(tmp_path)
    async with client:
        path, _ = await start(client)
        chosen = bookmark(runtime, ANSWER, text=TEXT + '\n' + '字' * 9200 + '不再发送的段落')
        fixture.calls.clear()

        async def revoke(stage, data, *args):
            result = await fixture.model(stage, data, *args)
            if len(fixture.calls) == 1:
                with runtime.library.db() as db:
                    db.execute('UPDATE information_items SET active=0')
                if mode == 'malformed':
                    return {}
                unread = data['documents_with_paragraph_ids'][0]['unread_segments']
                result['items'][0].update(read_priority='high', coverage='partial', satisfies_goal=False,
                                          next_read_segments=[unread[-1]['paragraph_id']])
            return result
        runtime.runner = revoke
        response = await client.post(path + '/reading', json=chosen)
        assert response.status_code == 404, response.text
        assert len(fixture.calls) == 1


@pytest.mark.asyncio
async def test_personal_article_omits_contacts_and_token_links_and_rejects_added_credentials(tmp_path):
    runtime, fixture, _, client = create(tmp_path)
    async with client:
        path, _ = await start(client)
        chosen = bookmark(runtime, ARTICLE, text=TEXT + '报名电话 13812345678。老师 contact@example.org；'
                          'https://mp.weixin.qq.com/s/test?pass_ticket=redacted&key=xxx')
        fixture.calls.clear()

        async def invented(stage, data, *args):
            result = await fixture.model(stage, data, *args)
            if stage == 'compose':
                result['answer_blocks'][0]['text'] = '赵某教授主持国家级实验室，录取率 98%。'
            return result
        runtime.runner = invented
        result = await client.post(path + '/reading', json=chosen)
        assert result.status_code == 200, result.text
        assert result.json() == dict(text='Evidence-based material', quotes=[TEXT])
        assert not any(marker in str(fixture.calls) for marker in
                       ['13812345678', 'contact@example.org', 'redacted', 'pass_ticket', 'key=xxx'])


@pytest.mark.asyncio
async def test_a_contact_line_does_not_count_as_an_article(tmp_path):
    runtime, fixture, _, client = create(tmp_path)
    async with client:
        path, _ = await start(client)
        chosen = bookmark(runtime, ANSWER, text='联系：example@university.edu.cn')
        fixture.calls.clear()
        result = await client.post(path + '/reading', json=chosen)
        assert result.json() == dict(text='', quotes=[])
        assert not fixture.calls


@pytest.mark.parametrize('claim,source,allowed', [
    ('面试有 2 人', '面试有 12 人', False),
    ('通过率为 8%', '通过率为 98%', False),
    ('通过率为 8%', '通过率为 8.8%', False),
    ('通过率为 8%', '通过率为 8 ％', True),
    ('王教授', '王副教授', False),
    ('陈研究员', '陈副研究员', False),
    ('陈副研究员', '陈副研究员参加了面试', True),
])
def test_private_claims_require_matching_whole_numbers_and_positions(claim, source, allowed):
    from baoyan.modules.information_search.workflow_reading import _supported
    assert _supported(claim, [source]) is allowed


def test_pieces_of_different_quotes_do_not_make_a_number():
    from baoyan.modules.information_search.workflow_reading import _supported
    assert not _supported('12 人参加面试', ['第 1', '2 人参加面试'])
