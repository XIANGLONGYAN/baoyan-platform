"""Do not lose in-progress archive changes or a legacy watch's pending tail on quota stop."""
from datetime import timedelta
from hashlib import sha256

import pytest

from baoyan.modules.official_notices import following, store
from test_notice_quota import STOP, TAIL, FLAG, host


@pytest.mark.parametrize('mode', ['new', 'same_day', 'older', 'undated', 'wrong_parent'])
def test_pre_index_pending_links_need_verified_new_publication(host, monkeypatch, mode):
    monkeypatch.delenv(FLAG)
    if mode == 'older':
        host.clock += timedelta(days=1)
    elif mode != 'same_day':
        host.clock -= timedelta(days=1)
    host.prepare()
    host.clock += timedelta(days=2)
    failed = host.tick()
    assert failed['error'] == 'MODEL_QUOTA'
    # The pre-index release retained only a verified listing and queued refs.
    failed['_follow'].pop('listings')
    state = failed['_state']
    state.pop('quota_detail', None)
    tail = next(ref for ref in state['pending'] if state['refs'][ref]['url'] == TAIL)
    if mode == 'wrong_parent':
        state['refs'][tail]['from_url'] = 'https://other.edu.cn/section'
    host.store.save(failed)
    if mode == 'undated':
        model = host.model

        async def undated(*args):
            extraction, usage, name = await model(*args)
            if args[2]['url'] == TAIL:
                extraction.notice.published_on = extraction.notice.published_quote = None
            return extraction, usage, name

        host.model = undated
    host.rows = host.rows[:2]
    host.clock += timedelta(days=31)
    host.store = store.NoticeStore(host.store.path)
    host.store.init()
    host.store.recover()
    host.limit = None
    assert not host.tick()
    host.save()
    assert not host.tick()['error']
    delivered = [item.url for item in host.daily()]
    assert (TAIL in delivered) == (mode == 'new')
    assert (TAIL in host.reads) == (mode != 'wrong_parent')
    assert not host.daily('two')
    assert not host.tick()['error']
    assert [item.url for item in host.daily()] == delivered


def test_revised_notice_survives_quota_stop_then_leaves_current_list(host, monkeypatch):
    monkeypatch.delenv(FLAG)
    host.prepare()
    host.limit = None
    assert not host.tick()['error']
    original = host.store.notice('one', None, url=STOP)
    host.store.read_notice('one', original['id'])
    read = host.read

    async def corrected(url):
        page = await read(url)
        if url == STOP:
            page['text'] += '\n面试地点更正。'
            page['sha256'] = sha256(page['text'].encode()).hexdigest()
        return page

    host.read = corrected
    host.limit = STOP
    assert host.tick()['error'] == 'MODEL_QUOTA'
    host.clock += timedelta(days=31)
    host.rows = host.rows[:1]
    host.limit = None
    assert not host.tick()
    host.save()
    assert not host.tick()['error']
    assert [item.url for item in host.daily()] == [STOP]
    revision = host.store.notice('one', original['id'])
    assert revision['revision'] == 2 and revision['unread']
    host.store.read_notice('one', original['id'])
    host.clock += timedelta(days=1)
    assert not host.tick()['error'] and not host.daily()
    assert not host.store.notice('one', original['id'])['unread']
    assert not following.feed(host.store, 'two').total
