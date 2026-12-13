"""Only unchanged, proven historical article redirects are non-blocking."""
from datetime import datetime, timedelta, timezone
import json

import pytest

import baoyan.accounts as accounts
from baoyan.modules.message_sources.latest import latest
from baoyan.modules.official_notices import following as f, reader, service, store as storage
from baoyan.modules.official_notices.schemas import PageExtraction
from test_notice_title_alerts import ARTICLE, EXTERNAL, FLAG, ORIGIN, SECTION, TITLE, listing, network
from test_official_notices import TEXT, data, source


@pytest.mark.parametrize('mode', [
    'stable', 'undated_recovery', 'new', 'title_changed', 'date_changed', 'article_changed',
    'body_error', 'other_error', 'missing_day', 'future', 'same_day', 'no_identity',
    'disabled', 'wrong_redirect', 'new_old_url', 'new_body', 'other_target', 'other_unit', 'empty_title',
])
def test_only_proven_historical_redirect_is_nonblocking(tmp_path, monkeypatch, network, mode):
    requests, redirects = network
    clock = datetime(2026, 9, 1, 16, tzinfo=timezone.utc)  # September 2 in Shanghai
    monkeypatch.setattr(storage, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(f, 'now', lambda: clock.isoformat())
    monkeypatch.setattr(accounts, 'can_run_background_job', lambda owner: owner == 'one')
    monkeypatch.setenv('DEEPSEEK_API_KEY', 'synthetic-only')
    if mode == 'disabled':
        monkeypatch.delenv(FLAG)
    if mode == 'wrong_redirect':
        redirects[ARTICLE] = (302, 'https://other.edu.cn/notices/123.html')
    store = storage.NoticeStore(tmp_path / 'notices.sqlite3')
    store.init()
    f.add_verified(store, 'one', f.FollowTarget(school='合成大学', department='合成院系', source_url=SECTION))
    old = '2026-09-01'
    stamp = {'missing_day': '', 'same_day': '2026-09-02', 'future': '2026-09-03'}.get(mode, old)
    other = ORIGIN + '/zs/234.html'
    baseline = (ARTICLE, TITLE, stamp)
    if mode == 'other_unit':
        baseline = (ARTICLE, '【硕士招生】外语学院2027年统考招生专业目录速览', stamp)
    if mode == 'empty_title':
        baseline = (ARTICLE, '招生方式与流程', stamp)
    rows = [baseline]
    ready = False
    response_error = 'OFFICIAL_REDIRECT_BLOCKED'
    remote = reader.NoticeWeb(service.NativeSettings('synthetic', 'synthetic'),
                              domains=service.DOMAINS, school_scoped=True)

    class Web:
        async def read(self, url):
            if url == SECTION:
                page = listing(rows)
                if mode == 'no_identity':
                    page['_discovery']['identity_text'] = '合成大学公告 合成院系'
                return page
            if ready:
                text = TEXT.replace('9月1日', '9月3日') if mode == 'new_body' else TEXT
                return source(text + '\n合成院系') | {'url': url}
            if url == other and mode == 'body_error':
                raise service.WebError('OFFICIAL_CONTENT_UNAVAILABLE')
            return await remote.read(url)

    async def model(*_):
        assert ready
        notice = data()
        if mode == 'new_body':
            notice.published_on = clock.astimezone(f.SHANGHAI).date()
            notice.published_quote = '发布时间：2026年9月3日'
        if mode == 'undated_recovery':
            notice.published_on = notice.published_quote = None
        return PageExtraction(notice=notice, follow_refs=[]), {}, 'synthetic'

    def tick(expected=None, alerts=0, articles=0):
        nonlocal clock
        identifier = f.dispatch_due(store, lambda _: None, instant=clock)
        assert identifier
        service.execute(identifier, store, engine=lambda job, db: service.run(job, db, web=Web(), model=model))
        job = store.get(identifier)
        assert not job.get('error') and EXTERNAL not in json.dumps(job) and 'Our_Synthetic' not in json.dumps(job)
        assert f.finish(store, job) is None
        state = f.read(store, 'one')
        target = state['targets'][0]
        assert target['last_error'] == expected
        if not expected:
            assert not state['last_error'] and target['last_success_at'] == clock.isoformat()
        assert len(latest(store, tmp_path/'unused.db', 'one', 'official', clock).items) == alerts
        assert f.feed(store, 'one').total == articles and not f.feed(store, 'other').total
        if not ready:
            assert any(x['step'] == 'read_failed' and x['error'] == response_error for x in job['trace'])
        clock += timedelta(days=1)
        return job

    if mode in ('missing_day', 'same_day', 'future', 'no_identity', 'disabled', 'wrong_redirect', 'other_unit', 'empty_title'):
        tick(response_error)
        tick(response_error)
        return
    first = tick()
    assert first['status'] == 'partial' and not first['notice_ids']
    if mode in ('new', 'new_old_url', 'other_error', 'body_error'):
        redirects[other] = (301 if mode == 'other_error' else 302, EXTERNAL)
        rows.append((other, TITLE + '（补充）', old if mode == 'new_old_url' else '2026-09-03'))
        tick('OFFICIAL_CONTENT_UNAVAILABLE' if mode == 'body_error' else response_error,
             alerts=int(mode == 'new'))
    elif mode == 'title_changed':
        rows = [(ARTICLE, TITLE + '（修订）', stamp)]
        tick(response_error)
    elif mode == 'date_changed':
        rows = [(ARTICLE, TITLE, '2026-08-31')]
        tick(response_error)
    elif mode == 'article_changed':
        redirects[ARTICLE] = (302, EXTERNAL + '_different')
        tick(response_error)
    elif mode == 'new_body':
        ready = True
        tick(alerts=1, articles=1)
        tick(articles=1)
    elif mode == 'other_target':
        redirects[ARTICLE] = (302, 'https://other.edu.cn/123.html')
        tick(response_error)
    else:
        tick()
        assert requests == [ARTICLE, ARTICLE]
        ready = True
        tick()
        assert store.notice('one', None, url=ARTICLE)
        ready = False
        tick(response_error)


@pytest.mark.parametrize('short,neighbors,expected', [
    ('材工学院', 2, True), ('材工学院', 1, False),
    ('材料学院', 2, False), ('理工学院', 2, False), ('材化学院', 2, False),
])
def test_short_label_is_not_a_same_name_or_a_standalone_identity(monkeypatch, short, neighbors, expected):
    from baoyan.modules.official_notices import title_alerts

    monkeypatch.setenv(FLAG, '1')
    unit = '材料科学与工程学院'
    day = '2026-09-01'
    labels = [(ARTICLE, f'【硕士招生】{short}2027年统考招生目录', day)]
    labels += [(ORIGIN + f'/zs/50{i}.html', f'合成大学{unit}博士招生第{i}批', day)
               for i in range(neighbors)]
    page = listing(labels)
    context = {'school': '合成大学', 'department': unit, 'background': True,
               'cutoff': '2026-09-02T04:00:00+00:00', 'listings': {SECTION: {'baseline': [ARTICLE]}}}
    job = {'_follow': context, '_state': {'sections': {SECTION: {}}, 'sources': {SECTION: page}}}
    error = title_alerts.ArticleRedirect(ARTICLE, 'synthetic-test-key')
    assert title_alerts.historical_redirect(job, SECTION, error) == expected
    assert 'synthetic-test-key' not in json.dumps(job)


def test_redirect_exception_does_not_print_article_identifier(monkeypatch):
    from baoyan.modules.official_notices import title_alerts

    monkeypatch.setenv(FLAG, '1')
    with pytest.raises(title_alerts.ArticleRedirect) as exc:
        title_alerts.check_location(ARTICLE, EXTERNAL)
    assert 'Our_Synthetic' not in repr(exc.value) + str(exc.value)
