"""Delayed public admissions pages and partial PDF downloads, with a real private feed."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

import baoyan.accounts as accounts
from baoyan.modules.official_notices import following as f, reader, service, store as storage
from baoyan.modules.official_notices.schemas import PageExtraction
from test_official_notices import TEXT, data, source


@pytest.mark.parametrize('case', [
    'access', 'empty', 'verification', 'coming', 'unconfirmed', 'pdf_only', 'fake_pdf', 'optional', 'temporary',
    'body_changed', 'pdf_changed', 'prior_pdf_changed',
])
def test_scheduled_recovery_after_notice_leaves_first_page(tmp_path, monkeypatch, case):
    clock = datetime(2026, 8, 31, 4, tzinfo=timezone.utc)
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(f, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    store = storage.NoticeStore(tmp_path / 'private.sqlite3')
    store.init()
    section = source()['url']
    target = f.FollowTarget(school='合成大学', department='合成院系', source_url=section)
    f.add_verified(store, 'one', target)
    original = [section + '/base']
    url = section + '/new'
    listing = original
    extracted = []
    state = 'full'
    title = source()['title']
    body = TEXT + '\n合成院系'
    doc = body + '\n附件内容第一版'
    extra = '<a href="/first.pdf">附表一</a>' if case == 'prior_pdf_changed' else ''

    def download(link, domains):
        if link.endswith('.pdf'):
            if state == 'broken' and link.endswith('second.pdf'):
                if case == 'fake_pdf':
                    return link, 'text/html', ('<title>统一认证</title>' + '请登录后再访问。' * 10).encode()
                raise service.WebError('OFFICIAL_HTTP_ERROR')
            return link, 'application/pdf', b'%PDF-1.7\n' + doc.encode() + b'\n%%EOF'
        assert link == url
        if state == 'access':
            html = '<title>访问受限</title><body>您所在的网络不是校内，请使用校内网络</body>'
        elif state == 'empty':
            html = f'<title>{title}</title><article></article>'
        elif state == 'coming':
            html = (f'<title>{title}</title><article>发布时间：2026年9月1日 合成院系 {title}'
                    '正文正在更新，请稍后访问。浏览次数：120</article>')
        elif state == 'verification':
            html = f'<title>{title}</title><article>请完成安全验证后继续访问。' + '您正在访问的内容需要安全检查。' * 6 + '</article>'
        else:
            text = body
            if case in ('pdf_only', 'fake_pdf'):
                text = title + '\n合成院系\n发布时间：2026年9月1日\n详情见附件。'
            html = f'<title>{title}</title><article>{text}{extra}<a href="/second.pdf">附件下载</a></article>'
        return link, 'text/html', html.encode()

    monkeypatch.setattr(reader, 'download', download)
    page = SimpleNamespace(extract_text=lambda: doc)
    monkeypatch.setattr('pypdf.PdfReader', lambda stream: SimpleNamespace(pages=[page]))

    class Web:
        async def read(self, link):
            if link == section:
                links = [{'role': 'detail', 'url': u, 'label': title} for u in listing]
                return source() | {'_discovery': {
                    'kind': 'section', 'identity_text': '合成大学合成院系', 'links': links}}
            if link == url:
                return reader.direct_read(link, service.DOMAINS)
            return source(TEXT + '\n合成院系') | {'url': link}

    async def model(config, criteria, article, refs, facts):
        notice = data()
        if article['url'] == url:
            extracted.append(article['text'])
            if state == 'unconfirmed':
                notice = None
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    def tick():
        nonlocal clock
        identifier = f.dispatch_due(store, lambda _: None, instant=clock)
        assert identifier
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        assert job['status'] == 'succeeded' and job['usage']['fetch_requests'] <= 8
        assert f.finish(store, job) is None
        assert not f.feed(store, 'other').total
        clock += timedelta(days=1)
        return f.feed(store, 'one')

    assert tick().total == 0
    listing = [url] + original
    if case in ('access', 'empty', 'verification', 'coming', 'unconfirmed', 'pdf_only', 'fake_pdf'):
        state = 'broken' if case in ('pdf_only', 'fake_pdf') else case
        for _ in range(5):
            assert not tick().total
            listing = original
        if case != 'unconfirmed':
            assert not extracted
        state = 'full'
        assert tick().unread == 1
    elif case in ('optional', 'body_changed', 'pdf_changed', 'prior_pdf_changed'):
        state = 'broken'
        assert tick().unread == 1
    else:
        assert tick().unread == 1
    first = f.feed(store, 'one').items[0]
    identifier = str(first.notice.id)
    store.read_notice('one', identifier)
    if case == 'temporary':
        state = 'broken'
        assert tick().unread == 0
        assert '附件内容第一版' in store.notice('one', identifier)['source']['text']
    listing = original
    state = 'full'
    if case == 'body_changed':
        body += '\n新增面试安排，报到地点改至第二教学楼。'
    if case == 'prior_pdf_changed':
        doc += '\n第一份附件追加面试安排。'
    recovered = tick()
    assert recovered.total == 1
    assert recovered.unread == int(case in ('body_changed', 'prior_pdf_changed'))
    assert '附件内容第一版' in store.notice('one', identifier)['source']['text']
    assert 'OFFICIAL_HTTP_ERROR' not in recovered.items[0].notice.warnings
    if case in ('optional', 'pdf_changed'):
        assert recovered.items[0].id == first.id and recovered.items[0].notice.revision == 2
    if case == 'pdf_changed':
        doc += '\n新增面试安排，报到地点改至第二教学楼。'
        listing = [url] + original
        changed = tick()
        assert changed.unread == 1 and changed.items[0].kind == 'updated'
    store.read_notice('one', identifier)
    listing = [url] + original
    assert not tick().unread
    with store.db() as db:
        events = db.execute('SELECT COUNT(*) FROM notice_follow_news WHERE owner=?', ('one',)).fetchone()[0]
    assert events == (2 if case in ('pdf_changed', 'body_changed', 'prior_pdf_changed') else 1)


def test_frequent_schedule_backs_off_without_delaying_new_details():
    from baoyan.modules.official_notices.follow_index import previous_lists, prioritize

    section = source()['url']
    url = section + '/pending'
    fresh = section + '/fresh'
    clock = datetime(2026, 8, 31, 4, tzinfo=timezone.utc)
    state = {'sections': {section: {}}, 'sources': {section: {'url': section}},
             'processed': [section, url], 'unconfirmed_details': [url]}
    mark = clock.isoformat()
    context = {'background': True, 'since': mark, 'cutoff': mark, 'listings': {
        section: {'known': [url], 'baseline': [], 'waiting': [{'url': url, 'attempts': 0, 'since': mark}]}}}
    job = {'_state': state, '_follow': context, 'trace': []}
    links = [{'url': url, 'role': 'detail', 'label': '招生通知'}]

    def next_check(minutes):
        context['listings'] = previous_lists(job)
        context['cutoff'] = (clock + timedelta(minutes=minutes)).isoformat()
        return [item['url'] for item in prioritize(job, section, links)]

    assert next_check(10) == [url]
    links.append({'url': fresh, 'role': 'detail', 'label': '新增公告'})
    assert next_check(20) == [fresh]
    state.update(processed=[section, fresh], unconfirmed_details=[])
    assert next_check(70) == [url, fresh]
    assert context['listings'][section]['waiting'][0]['since'] == mark
