from datetime import datetime, timezone
from functools import partial
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from baoyan.modules.information_search import diandian, xhs_queue
from baoyan.modules.message_sources import scheduled as schedule, scheduled_sources as sources
from baoyan.modules.message_sources.latest import latest
from baoyan.modules.official_notices.store import NoticeStore
from baoyan.modules.xiaohongshu import sessions
from baoyan.modules.xiaohongshu.connector import client
from baoyan.web_sources import WebError


NOTE = 'https://www.xiaohongshu.com/explore/' + 'a' * 24
TITLE = '天津大学化学系夏令营'
SCOPE = schedule.Scope(school='天津大学', department='化学系')


def ref(url=NOTE, title=TITLE, **fields):
    return dict(title=title, url=url, **fields)


def reply(*refs):
    return dict(references=list(refs), reference_count=len(refs))


@pytest.fixture
def settings(tmp_path, monkeypatch):
    monkeypatch.setenv('XHS_DIANDIAN_ENABLED', '1')
    monkeypatch.setattr(sessions, 'personal_sessions', lambda: False)
    monkeypatch.setattr(client, 'isolated_demo_owner', lambda: None)
    return SimpleNamespace(data_dir=tmp_path, collection_enabled=True, database=tmp_path/'tasks.sqlite3')


@pytest.mark.parametrize('channel', ['diandian', 'xiaohongshu'])
def test_scheduled_title_only_survives_login_recovery_and_deduplicates(settings, monkeypatch, channel):
    path = settings.data_dir/'messages.sqlite3'
    notices = NoticeStore(settings.data_dir/'notices.sqlite3')
    notices.init()
    rule = schedule.Rule(enabled=True, keywords=['夏令营'], scopes=[SCOPE], time_of_day='12:00')
    start = 1000
    schedule.save(path, 'owner', channel, rule, start)
    noon = next(c.due for c in schedule.state(path, notices, 'owner').channels if c.channel == channel)
    initial = ref(NOTE[:-1] + 'b', title=TITLE + '旧帖')
    signed = NOTE + '?xsec_token=fixture'
    answer = AsyncMock(side_effect=[
        reply(initial),
        WebError('DIANDIAN_LOGIN_REQUIRED'),
        reply(initial, ref(signed), ref(NOTE.replace('explore', 'discovery/item'))),
        reply(ref(NOTE + '?xsec_token=new', read_text=TITLE + '后来读到了正文')),
    ])
    monkeypatch.setattr(diandian, 'search', answer)
    supplemental = AsyncMock(side_effect=AssertionError('No retry on login failure or matched title'))
    monkeypatch.setattr(xhs_queue, 'search_queued_xhs', supplemental)
    monkeypatch.setattr(sessions, 'personal_sessions', lambda: True)

    def tick(when):
        schedule.dispatch(path, notices, partial(sources.collect, settings, enqueue=object()),
                          clock=lambda: when, owner_active=lambda _: True)
        return schedule.state(path, notices, 'owner')

    assert not tick(start).items
    status = tick(noon)
    assert not status.items and next(c.error for c in status.channels if c.channel == channel) == 'DIANDIAN_LOGIN_REQUIRED'
    assert schedule.resume_after_login(path, 'other', now=noon + 10) == 0
    assert schedule.resume_after_login(path, 'owner', now=noon + 10) == 1
    resumed = tick(noon + 11)
    event, = resumed.items
    assert (event.title, event.url, event.excerpt) == (TITLE, signed, '')
    assert next(c.due for c in resumed.channels if c.channel == channel) == noon + 86400
    assert tick(noon + 86400).items == resumed.items
    view = partial(latest, notices, settings.data_dir/'absent', channel='wechat', message_path=path,
                   now=datetime.fromtimestamp(noon + 12, tz=timezone.utc))
    item, = view('owner').items
    assert (item.source, item.url, item.title) == ('小红书', signed, TITLE)
    assert not view('other').items
    assert answer.await_count == 4
    supplemental.assert_not_awaited()


@pytest.mark.asyncio
async def test_title_links_are_not_reading_evidence_or_official_documents(settings, monkeypatch):
    from baoyan.modules.information_search import official

    read = AsyncMock(side_effect=AssertionError('No unrelated web fetch during the XHS tick'))
    monkeypatch.setattr(official, 'read_candidate', read)
    valid = ref('https://xhslink.com/one', canonical_url=NOTE)
    record = reply(valid, ref('https://example.edu.cn/a'), ref(NOTE[:-1]+'c', title='南开大学化学系夏令营'),
                   ref(NOTE[:-1]+'e', title='天津大学数学系夏令营'))
    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=record))
    assert await sources.collect(settings, 'u', 'diandian', SCOPE, '夏令营') == [('a'*24, TITLE, NOTE, '')]
    assert not await diandian.collect_sources(reply(valid))
    read.assert_not_awaited()


@pytest.mark.parametrize('bad', [
    ref('https://xhslink.cn/short'), ref(NOTE + '/extra'), ref(NOTE + '/verify'),
    ref(NOTE.replace('.com', '.com.evil')), ref('https://example.edu.cn/notice', canonical_url=NOTE),
    ref(NOTE, canonical_url=NOTE[:-1]+'1'), ref(NOTE, canonical_url='https://xiaohongshu.com/login'),
    ref(NOTE.replace('https://', 'https://name@')), ref('http://xiaohongshu.com/ai_chat'),
    ref(NOTE, title='  '), ref(NOTE, title=None), ref(None),
])
@pytest.mark.asyncio
async def test_no_baseline_from_invalid_reference(settings, monkeypatch, bad):
    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=reply(bad)))
    with pytest.raises(WebError) as error:
        await sources.collect(settings, 'u', 'diandian', SCOPE, '夏令营')
    assert error.value.code == 'DIANDIAN_REFERENCES_UNREADABLE'


@pytest.mark.asyncio
async def test_readable_duplicate_is_preferred(settings, monkeypatch):
    first = ref(title='天津大学夏令营')
    second = dict(first, read_text='化学系报名')
    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=reply(first, second)))
    assert await sources.collect(settings, 'u', 'diandian', SCOPE, '夏令营') == [
        ('a'*24, '天津大学夏令营', NOTE, '化学系报名')]


@pytest.mark.parametrize('owner', ['owner', 'other', '', None])
@pytest.mark.asyncio
async def test_empty_search_supplements_only_bound_owner(settings, monkeypatch, owner):
    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=reply(ref(title='其他学校夏令营'))))
    monkeypatch.setattr(client, 'isolated_demo_owner', lambda: owner)
    other = NOTE[:-1] + 'b'
    normal = AsyncMock(return_value=[ref(other, excerpt=''), ref(NOTE, title='无关主题'), ref('https://example.edu.cn/')])
    monkeypatch.setattr(xhs_queue, 'search_queued_xhs', normal)
    enqueue = object()
    results = await sources.collect(settings, 'owner', 'diandian', SCOPE, '夏令营', enqueue=enqueue)
    if owner == 'owner':
        assert normal.await_count == 1 and normal.call_args.args[1:] == (enqueue, 'owner', '天津大学 化学系 夏令营')
        assert results == [('a'*23+'b', TITLE, other, '')]
    else:
        assert results == []
        normal.assert_not_awaited()


@pytest.mark.asyncio
@pytest.mark.parametrize('code', ['UPSTREAM_TIMEOUT', 'NO_READABLE_EVIDENCE', 'LOGIN_REQUIRED', 'VERIFICATION_REQUIRED'])
async def test_supplement_can_keep_search_cards_but_must_stop_for_auth(settings, monkeypatch, code):
    from baoyan.modules.information_search.xhs import XhsSearchUnavailable

    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=reply(ref(title='其他学校'))))
    monkeypatch.setattr(sessions, 'personal_sessions', lambda: True)
    issue = XhsSearchUnavailable(code, [ref(), ref(NOTE[:-1]+'b', title='天津大学冬令营'), ref('https://example.edu.cn/')])
    normal = AsyncMock(side_effect=issue)
    monkeypatch.setattr(xhs_queue, 'search_queued_xhs', normal)
    collect = sources.collect(settings, 'owner', 'xiaohongshu', SCOPE, '夏令营', enqueue=object())
    if code in ('LOGIN_REQUIRED', 'VERIFICATION_REQUIRED'):
        with pytest.raises(WebError) as error:
            await collect
        assert error.value.code == 'DIANDIAN_' + code
    else:
        assert await collect == [('/explore/'+'a'*24, TITLE, NOTE, '')]
    normal.assert_awaited_once()


@pytest.mark.parametrize('school,title,expected', [
    ('上海交通大学', '上交计算机夏令营经验', True),
    ('上海交通大学', '上交集成电路夏令营考核', True),
    ('上海交通大学', '保研上交｜夏令营经验', True),
    ('北京大学', '北大计算机夏令营面经', True),
    ('中国科学技术大学', '2026年中科大夏令营经验', True),
    ('浙江大学', '浙大化学夏令营', True),
    ('西安交通大学', '西交计算机夏令营', True),
    ('上海交通大学', '天津大学夏令营，要求上交材料', False),
    ('上海交通大学', '上交夏令营申请表的注意事项', False),
    ('上海交通大学', '上交夏令营所需材料要注意什么？', False),
    ('上海交通大学', '上交材料清单，夏令营报名', False),
    ('上海交通大学', '上交个人信息前请注意，夏令营', False),
    ('北京大学', '东北大学计算机夏令营', False),
    ('北京大学', '西北大学夏令营', False),
    ('北京大学', '北大计算机面试、东北大学夏令营', False),
    ('北京大学', '北大计算机面试、西北大学夏令营', False),
    ('北京大学', '北大计算机面试、西北大学生命科学学院夏令营', False),
    ('北京大学', '北大夏令营｜大学生经验分享', True),
    ('北京大学', '北大夏令营看重全国大学生物理实验竞赛吗？', True),
    ('北京大学', '北大夏令营看重大学生数学建模竞赛吗？', True),
    ('北京大学', '北大计算机面试、西北大学生物多样性夏令营', False),
    ('北京大学', '北大计算机面试、中国科学院大学夏令营', False),
    ('北京大学', '北大夏令营看重中国大学生计算机设计大赛吗？', True),
    ('北京大学', '北大计算机面试、电子科技大学夏令营', False),
    ('北京大学', '北大夏令营面试经验（本科：中国科学院大学）', True),
    ('北京大学', '北京大学计算机面试（另附清华大学夏令营攻略）', False),
    ('北京大学', '北大计算机面试（另附清华大学夏令营攻略）', False),
    ('北京大学', '北大计算机面试、西北大学生科院夏令营', False),
    ('北京大学', '北大计算机面试、西北大学生态学夏令营', False),
    ('北京大学', '北大计算机面试、西北大学生物学夏令营', False),
    ('北京大学', '北大计算机面试、西北大学生物信息学夏令营', False),
    ('北京大学', '北大夏令营、西北大学生物信息学面试', True),
    ('北京大学', '北大夏令营、北大计算机面试、西北大学生态学夏令营', True),
    ('北京大学', '北大夏令营、西北大学生命科学学院面试', True),
    ('北京大学', '北大附中夏令营', False),
    ('武汉大学', '武大郎参加夏令营', False),
    ('同济大学', '同济医院夏令营', False),
    ('西安交通大学', '西交利物浦大学夏令营', False),
    ('上海交通大学', '上交计算机保研经验', False),
])
@pytest.mark.asyncio
async def test_full_school_watch_accepts_only_campus_title_shorthand(settings, monkeypatch, school, title, expected):
    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=reply(ref(title=title))))
    scope = schedule.Scope(school=school)
    hits = await sources.collect(settings, 'owner', 'xiaohongshu', scope, '夏令营')
    assert bool(hits) is expected


@pytest.mark.asyncio
async def test_short_school_lead_keeps_department_boundary(settings, monkeypatch):
    monkeypatch.setattr(diandian, 'search', AsyncMock(return_value=reply(ref(title='北大计算机夏令营'))))
    scope = schedule.Scope(school='北京大学', department='化学系')
    assert not await sources.collect(settings, 'owner', 'xiaohongshu', scope, '夏令营')


@pytest.mark.parametrize('title, body, expected', [
    ('北大计算机夏令营、清华大学化学系推免面试经验', '', False),
    ('北大计算机夏令营', '另附清华大学化学系考核安排。', False),
    ('北大化学系面试，浙大计算机夏令营', '', False),
    ('北大化学系夏令营、清华大学计算机面试经验', '', True),
    ('复旦面试、北大化学系夏令营', '', True),
    ('北大夏令营经验', '化学系面试安排', True),
])
def test_campus_shorthand_does_not_mix_departments_across_schools(title, body, expected):
    assert sources._matches_note(['北京大学', '化学系', '夏令营'], title, body) is expected


@pytest.mark.parametrize('terms, title, body, expected', [
    (['北京大学', '夏令营'], '北大计算机面试、清华大学夏令营', '', False),
    (['北京大学', '夏令营'], '清华大学夏令营、北京大学计算机面试', '', False),
    (['北京大学', '夏令营'], '北京大学计算机面试、清华大学夏令营', '', False),
    (['北京大学', '夏令营'], '北大夏令营、清华大学计算机面试', '', True),
    (['北京大学', '夏令营'], '北京大学夏令营经验', '', True),
    (['北京大学', '夏令营'], '北京大学计算机面试', '附清华大学夏令营安排', False),
    (['北京大学', '化学系', '夏令营'], '北京大学化学系夏令营、清华大学计算机面试', '', True),
    (['清华大学', '夏令营'], '北大计算机面试、清华大学夏令营', '', True),
    (['清华大学', '夏令营'], '北大夏令营、清华大学计算机面试', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、东北大学夏令营', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学夏令营', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学生命科学学院夏令营', '', False),
    (['北京大学', '夏令营'], '北大夏令营｜大学生经验分享', '', True),
    (['北京大学', '夏令营'], '北大夏令营看重全国大学生物理实验竞赛吗？', '', True),
    (['北京大学', '夏令营'], '北大夏令营看重大学生数学建模竞赛吗？', '', True),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学生物多样性夏令营', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、中国科学院大学夏令营', '', False),
    (['北京大学', '夏令营'], '北大夏令营看重中国大学生计算机设计大赛吗？', '', True),
    (['北京大学', '夏令营'], '北大计算机面试、电子科技大学夏令营', '', False),
    (['北京大学', '夏令营'], '北大夏令营面试经验（本科：中国科学院大学）', '', True),
    (['北京大学', '夏令营'], '北京大学计算机面试（另附清华大学夏令营攻略）', '', False),
    (['北京大学', '夏令营'], '北大计算机面试（另附清华大学夏令营攻略）', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学生科院夏令营', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学生态学夏令营', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学生物学夏令营', '', False),
    (['北京大学', '夏令营'], '北大计算机面试、西北大学生物信息学夏令营', '', False),
    (['北京大学', '夏令营'], '北大夏令营、西北大学生物信息学面试', '', True),
    (['北京大学', '夏令营'], '北大夏令营、西北大学生态学夏令营', '', True),
    (['北京大学', '夏令营'], '北大夏令营、西北大学生命科学学院面试', '', True),
    (['北京大学', '夏令营'], '北大夏令营、东北大学计算机面试', '', True),
])
def test_school_and_keyword_roundup_keeps_topic_on_selected_school(terms, title, body, expected):
    assert sources._matches_note(terms, title, body) is expected
