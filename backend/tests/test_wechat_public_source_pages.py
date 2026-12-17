import asyncio, json
from unittest.mock import AsyncMock
import pytest
from baoyan.modules.message_sources import wechat_search as ws
from baoyan.modules.information_search import follow_runner as runner
from baoyan.web_sources import WebError
BIZ = 'MzA3ODAwMDMxMQ=='
PAGE = 'https://example.edu.cn/detail.htm'

def configure(monkeypatch):
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({BIZ: [{'url': PAGE, 'body_selector': '.article'}]}))

def make_hit(mid, readable=True):
    h = ws.WeChatHit(title=mid, url='https://mp.weixin.qq.com/s/' + mid, publisher='account' if readable else '', read_status='readable' if readable else 'verification_required')
    h._article_key = (BIZ, mid, '1')
    h._publisher_id = BIZ if readable else ''
    return h

@pytest.mark.parametrize('config', ['[]', '{', '{"invalid":[]}', json.dumps({BIZ: [{'url': 'http://127.0.0.1'}]}), json.dumps({BIZ: [{'url': PAGE, 'body_selector': '['}]}), json.dumps({BIZ: [{'url': PAGE, 'extra': True}]})])
def test_invalid_config(monkeypatch, config):
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', config)
    with pytest.raises(WebError) as exc:
        ws.publisher_public_pages()
    assert exc.value.code == 'WECHAT_SEARCH_CONFIGURATION'

def test_disabled_keeps_original_path(monkeypatch):
    monkeypatch.delenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', raising=False)
    original = AsyncMock(return_value='unchanged')
    monkeypatch.setattr(runner, '_search_unlisted_original', original)
    assert asyncio.run(runner.search_unlisted_publisher({'publisher_id': BIZ}, {})) == 'unchanged'
    original.assert_awaited_once()

def test_explicit_body_scope(monkeypatch):
    html = '<div class="sidebar"><a href="https://mp.weixin.qq.com/s/side">side</a></div><div class="article"><p>https://mp.weixin.qq.com/s/body</p></div>'
    monkeypatch.setattr(ws, 'download', lambda *a, **k: (PAGE, 'text/html', html))
    assert set(ws.public_article_links(PAGE)) == {'https://mp.weixin.qq.com/s/side', 'https://mp.weixin.qq.com/s/body'}
    assert set(ws.public_article_links(PAGE, body_selector='.article')) == {'https://mp.weixin.qq.com/s/body'}
    assert ws.public_article_links(PAGE, body_selector='.missing') == {}

@pytest.mark.parametrize('mode', ['empty', 'unreachable', 'old_and_new', 'same_key_verified', 'normal_outage'])
def test_optional_merge_and_fallback(monkeypatch, mode):
    configure(monkeypatch)
    old = make_hit('100')
    new = make_hit('200')
    blocked = make_hit('100', False)

    def links(*a, **k):
        if mode == 'unreachable':
            raise OSError('offline')
        return {} if mode == 'empty' else {'https://mp.weixin.qq.com/s/100': None}
    monkeypatch.setattr(ws, 'public_article_links', links)
    public = [blocked] if mode == 'same_key_verified' else [old]
    normal = [old] if mode == 'same_key_verified' else [new]
    monkeypatch.setattr(runner, 'search_wechat', AsyncMock(return_value=ws.WeChatResults(items=public)))
    orig = AsyncMock(side_effect=WebError('MODEL_NOT_CONFIGURED') if mode == 'normal_outage' else None, return_value=ws.WeChatResults(items=normal))
    monkeypatch.setattr(runner, '_search_unlisted_original', orig)
    result = asyncio.run(runner.search_unlisted_publisher({'publisher_id': BIZ}, {'publisher_id': BIZ}))
    orig.assert_awaited_once()
    expected = ['200'] if mode in ('empty', 'unreachable') else ['100'] if mode in ('same_key_verified', 'normal_outage') else ['100', '200']
    assert [h.source_key()[1] for h in result.items] == expected
    assert all((ws.verified_identity(h) for h in result.items))


@pytest.mark.parametrize('publication,known,skip_normal', [(110, False, True), (110, True, False),
                                                          (90, False, False), (130, False, False)])
def test_public_source_is_preferred_only_for_verified_unseen_fresh_item(monkeypatch, publication, known, skip_normal):
    configure(monkeypatch)
    hit = make_hit('100')
    hit._published_at = publication
    monkeypatch.setattr(ws, 'public_article_links', lambda *a, **k: {hit.url: None})
    monkeypatch.setattr(runner, 'search_wechat', AsyncMock(return_value=ws.WeChatResults(items=[hit])))
    normal = AsyncMock(return_value=ws.WeChatResults(items=[]))
    monkeypatch.setattr(runner, '_search_unlisted_original', normal)
    options = {'publisher_id': BIZ, 'short_links': {json.dumps(hit.source_key()): hit.url} if known else {}}
    result = asyncio.run(runner.search_unlisted_publisher(
        {'publisher_id': BIZ, 'follow_started_at': 100}, options, checked_at=120,
    ))
    assert result.items == [hit]
    assert normal.await_count == (0 if skip_normal else 1)


@pytest.mark.parametrize('recurring', [True, False])
def test_slow_reviewed_batch_has_extra_time_only_when_scheduled(monkeypatch, recurring):
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({BIZ: [
        {'url': PAGE, 'body_selector': '.article', 'public_only': True},
    ]}))
    hit = make_hit('100', True)
    monkeypatch.setattr(ws, 'public_article_links', lambda *a, **k: {hit.url: None})
    timeout = asyncio.timeout
    monkeypatch.setattr(asyncio, 'timeout', lambda seconds: timeout(seconds / 50))

    async def slow_read(*args, **kwargs):
        await asyncio.sleep(20 / 50)
        return ws.WeChatResults(items=[hit])

    monkeypatch.setattr(runner, 'search_wechat', slow_read)
    check = runner.search_unlisted_publisher(
        {'publisher_id': BIZ, 'public_column_only': True}, {'publisher_id': BIZ},
        checked_at=120 if recurring else None, follow={'recurring': recurring},
    )
    if recurring:
        assert asyncio.run(check).items == [hit]
    else:
        with pytest.raises(WebError, match='FOLLOW_TEMPORARILY_UNAVAILABLE'):
            asyncio.run(check)


@pytest.mark.parametrize('blocked,empty', [(False,False),(True,False),(False,True)])
def test_reviewed_column_only_does_not_search_outside_its_public_feed(monkeypatch, blocked, empty):
    monkeypatch.setenv('BAOYAN_WECHAT_PUBLIC_SOURCE_PAGES', json.dumps({BIZ:[
        {'url': PAGE, 'body_selector': '.article', 'public_only': True},
    ]}))
    hit = make_hit('100', not blocked)
    monkeypatch.setattr(ws, 'public_article_links', lambda *a, **k: {} if empty else {hit.url: None})
    search = AsyncMock(return_value=ws.WeChatResults(items=[hit]))
    monkeypatch.setattr(runner, 'search_wechat', search)
    normal = AsyncMock()
    monkeypatch.setattr(runner, '_search_unlisted_original', normal)
    if empty:
        with pytest.raises(WebError, match='FOLLOW_TEMPORARILY_UNAVAILABLE'):
            asyncio.run(runner.search_unlisted_publisher({'publisher_id':BIZ, 'public_column_only':True}, {'publisher_id':BIZ}))
        search.assert_not_awaited()
    else:
        result = asyncio.run(runner.search_unlisted_publisher({'publisher_id':BIZ, 'public_column_only':True}, {'publisher_id':BIZ}))
        assert result.items == [hit]
        assert runner.wechat_check_error(result.items) == ('VERIFICATION_REQUIRED' if blocked else None)
    normal.assert_not_awaited()
