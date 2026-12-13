from datetime import timedelta
import hashlib
import json

import pytest

from baoyan.modules.official_notices import following, reader, service
from test_notice_registered import configure
from test_notice_quota import BASE, DATE, FIRST, SECTION, TITLE, host

OLD = TITLE + '一'
NEW = TITLE + '二'


def establish(host, monkeypatch, case='normal'):
    configure(host, monkeypatch)
    if case == 'missing':
        host.rows = [(BASE, OLD, '')]
    job = host.tick()
    assert not host.daily() and host.reads == [SECTION]
    if case in ('legacy', 'corrupt'):
        index = job['_follow']['listings'][SECTION]
        index.pop('registered_marks', None)
        if case == 'corrupt':
            index['registered_marks'] = {BASE: ['invalid', 'secret']}
        host.store.save(job)
    host.rows = [(BASE, NEW, DATE)]
    if case in ('same_day', 'unchanged_title', 'future', 'older'):
        host.rows = [(BASE, OLD if case == 'unchanged_title' else NEW,
                      {'same_day': '2026-08-31', 'future': '2026-09-02', 'older': '2026-08-30'}.get(case, DATE))]
    original = host.read
    extract = host.model

    async def read(url):
        if url != BASE:
            return await original(url)
        host.reads.append(url)
        title = OLD if case == 'title' else NEW
        stamp = '2026-08-31' if case == 'date' else DATE
        header = 'article-header' if case != 'header' else 'other'
        html = (f'<title>{title}</title><div class="{header}"><div class="article-submit">'
                f'<span class="article-date">发布日期：{stamp}</span></div></div>'
                f'<h1>{title}</h1><p>发布时间：2026年9月1日</p>'
                '<p>申请对象须具备推免资格，材料提交要求请自行核对。申请截止时间为2026年9月25日17:00。</p>')
        page = reader.direct_read(url, service.DOMAINS, downloaded=(url, 'text/html', html.encode()))
        if case == 'truncated':
            page['text_truncated'] = True
        if case == 'offsite':
            page['url'] = 'https://other.edu.cn/notice/2.htm'
        return page

    async def model(config, criteria, page, refs, facts):
        result, usage, name = await extract(config, criteria, page, refs, facts)
        if page['url'] != BASE:
            return result, usage, name
        result.notice.title = OLD if case == 'model' else NEW
        result.notice.identity_evidence = [NEW]
        result.notice.year_quote = NEW
        if case == 'undated':
            result.notice.published_on = None
        return result, usage, name

    host.read, host.model = read, model
    return job


def test_dated_reissue_once_and_quota_recovery(host, monkeypatch):
    first = establish(host, monkeypatch)
    marks = first['_follow']['listings'][SECTION]['registered_marks']
    assert marks == {BASE: ['2026-08-31', hashlib.sha256(OLD.encode()).hexdigest()]}
    assert OLD not in json.dumps(marks, ensure_ascii=False)
    host.limit = BASE
    stop = host.tick()
    assert stop['error'] == 'MODEL_QUOTA'
    assert [item.url for item in host.daily()] == [BASE] and not host.daily('two')
    assert not host.tick() and not host.store.notice('one', None, url=BASE)
    host.limit = None
    host.clock += timedelta(days=2)
    host.save()
    restored = host.tick()
    assert restored['status'] == 'succeeded'
    assert following.feed(host.store, 'one').total == 1 and not host.daily()
    record = host.store.notice('one', None, url=BASE)
    assert record['data']['title'] == NEW and record['unread']
    host.store.read_notice('one', record['id'])
    host.tick()
    assert not following.feed(host.store, 'one').unread
    assert host.reads.count(BASE) == 2 and not host.daily()


@pytest.mark.parametrize('case', ['legacy', 'corrupt', 'missing', 'same_day', 'unchanged_title', 'future', 'older',
                                  'title', 'header', 'date', 'truncated', 'offsite', 'model', 'undated'])
def test_reissue_requires_both_dated_rows_and_matching_detail(host, monkeypatch, case):
    establish(host, monkeypatch, case)
    job = host.tick()
    assert not job['error'] and not host.daily()
    assert not host.store.notice('one', None, url=BASE)
    assert not following.feed(host.store, 'one').total
    if case in ('legacy', 'corrupt', 'missing', 'same_day', 'unchanged_title', 'future', 'older'):
        assert BASE not in host.reads
    elif case in ('model', 'undated'):
        assert host.calls == [BASE]
    else:
        assert BASE in host.reads and not host.calls


def test_normal_reissue_after_fresh_article_is_idempotent(host, monkeypatch):
    establish(host, monkeypatch)
    host.rows.append((FIRST, TITLE + '三', DATE))
    job = host.tick()
    assert job['status'] == 'succeeded'
    assert host.reads == [SECTION, SECTION, FIRST, BASE]
    assert {item.url for item in host.daily()} == {BASE, FIRST}
    assert not host.daily('two') and not host.store.notice('two', None, url=BASE)
    record = host.store.notice('one', None, url=BASE)
    assert host.store.read_notice('one', record['id'])
    host.rows[0] = (BASE, TITLE + '修订', DATE)
    host.tick()
    assert not host.store.notice('one', None, url=BASE)['unread']
    assert host.reads.count(BASE) == 1 and following.feed(host.store, 'one').total == 2


def test_no_read_when_paused_or_permission_revoked(host, monkeypatch):
    establish(host, monkeypatch)
    state = following.read(host.store, 'one')
    following.save(host.store, 'one', following.FollowWrite(
        expected_revision=state['revision'], targets=[host.target], entry_year=2027,
        enabled=False, periodic=True, schedule=following.NoticeSchedule(interval_minutes=10)))
    assert not host.tick()
    host.save()
    host.active = False
    assert not host.tick() and host.reads == [SECTION] and not host.daily()


def test_reissue_never_retried_from_vanished_link(host, monkeypatch):
    establish(host, monkeypatch, 'offsite')
    assert host.tick()['warnings']
    host.rows = [(FIRST, TITLE + '其他公告', DATE)]
    host.tick()
    assert host.reads.count(BASE) == 1 and not host.store.notice('one', None, url=BASE)
