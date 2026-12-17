from baoyan.modules.official_notices.store import NoticeStore

import pytest

from baoyan.modules.message_sources.scheduled import RETRY_SECONDS, Rule, Scope, dispatch, save, state
from baoyan.web_sources import WebError


@pytest.mark.parametrize('channel,code,retry', [
    ('zhihu', 'ZHIHU_UNAVAILABLE', True),
    ('zhihu', 'ZHIHU_HTTP_503', True),
    ('zhihu', 'ZHIHU_HTTP_502', True),
    ('diandian', 'DIANDIAN_BROWSER_UNAVAILABLE', True),
    ('xiaohongshu', 'DIANDIAN_BROWSER_UNAVAILABLE', True),
    ('zhihu', 'ZHIHU_HTTP_401', False),
    ('diandian', 'DIANDIAN_LOGIN_REQUIRED', False),
    ('diandian', 'DIANDIAN_VERIFICATION_REQUIRED', False),
])
def test_same_day_recovery_without_duplicate_or_clock_drift(tmp_path, channel, code, retry):
    notices = NoticeStore(tmp_path/'notices')
    notices.init()
    db = tmp_path/'messages.sqlite'
    rule = Rule(enabled=True, keywords=['推免'], scopes=[Scope(school='天津大学')], time_of_day='12:00')
    save(db, 'a', channel, rule, 1000)
    calls = []

    async def collect(owner, source, scope, word):
        calls.append((owner, source, word))
        if len(calls) == 2:
            raise WebError(code)
        if len(calls) == 1:
            return []
        return [('item', '推免', 'https://example.org/notice', '天津大学')]

    def run(now):
        dispatch(db, notices, collect, clock=lambda: now, owner_active=lambda owner: owner == 'a')

    def status():
        return next(c for c in state(db, notices, 'a').channels if c.channel == channel)

    run(1000)
    noon = status().due
    run(noon)
    run(noon + RETRY_SECONDS - 1)
    assert len(calls) == 2
    run(noon + RETRY_SECONDS)
    assert len(calls) == (3 if retry else 2)
    assert status().due == noon + 86400
    assert status().error == (None if retry else code)
    assert len(state(db, notices, 'a').items) == int(retry)
    run(noon + 86400)
    assert len(state(db, notices, 'a').items) == 1
    assert not state(db, notices, 'b').items


@pytest.mark.parametrize('channel,lease_seconds', [('web', 120), ('zhihu', 120), ('diandian', 300)])
@pytest.mark.parametrize('interrupt_retry,fail_again', [(False, False), (True, False), (True, True)])
def test_interrupted_claim_preserves_exactly_one_transient_retry(tmp_path, channel, lease_seconds,
                                                                interrupt_retry, fail_again):
    notices = NoticeStore(tmp_path/'notices')
    notices.init()
    db = tmp_path/'messages.sqlite'
    rule = Rule(enabled=True, keywords=['推免'], scopes=[Scope(school='天津大学')], time_of_day='12:00')
    save(db, 'a', channel, rule, 1000)
    calls = []

    async def collect(owner, source, scope, word):
        calls.append((owner, source, word))
        if len(calls) == 1:
            return []
        if len(calls) == (3 if interrupt_retry else 2):
            raise RuntimeError('worker stopped without completing claim')
        if len(calls) in (2, 3) or (fail_again and len(calls) == 4):
            raise WebError('FOLLOW_TEMPORARILY_UNAVAILABLE')
        return [('new', '招生', 'https://example.org/new', '天津大学')]

    def tick(now):
        dispatch(db, notices, collect, clock=lambda: now, owner_active=lambda owner: owner == 'a')

    def status():
        return next(c for c in state(db, notices, 'a').channels if c.channel == channel)

    tick(1000)
    noon = status().due
    if interrupt_retry:
        tick(noon)
    stopped = noon + (RETRY_SECONDS if interrupt_retry else 0)
    with pytest.raises(RuntimeError):
        tick(stopped)
    resumed = stopped + lease_seconds
    tick(resumed - 1)
    assert len(calls) == (3 if interrupt_retry else 2)
    tick(resumed)
    if not interrupt_retry:
        assert status().due == noon
        tick(resumed + RETRY_SECONDS - 1)
        assert len(calls) == 3
    tick(resumed + RETRY_SECONDS)
    assert len(calls) == 4
    assert status().due == noon + 86400
    assert len(state(db, notices, 'a').items) == int(not fail_again)
    tick(noon + 86400)
    assert len(state(db, notices, 'a').items) == 1
    assert not state(db, notices, 'b').items
