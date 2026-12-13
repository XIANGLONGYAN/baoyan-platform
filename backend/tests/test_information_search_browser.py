import asyncio
from threading import BoundedSemaphore, Event
import pytest

from baoyan.modules.information_search import browser


@pytest.fixture
def isolated_batch(monkeypatch):
    # Exercise a fresh driver even when a previous real browser is still warm.
    class Batch(browser._WindowsBatch):
        _current = None
        _processes = BoundedSemaphore(2)
        idle_seconds = 0.1

    monkeypatch.setattr(browser, '_WindowsBatch', Batch)
    return Batch


@pytest.mark.asyncio
async def test_public_reader_retries_a_failed_launch_without_overlapping_cleanup(monkeypatch, isolated_batch):
    from baoyan.web_sources import WebError

    attempts = []
    release, first, second = Event(), Event(), Event()

    async def launch(stack):
        attempt = len(attempts)
        attempts.append(attempt)
        if attempt < 2:
            async def retiring():
                (first if attempt == 0 else second).set()
                await asyncio.to_thread(release.wait, 5)
            stack.push_async_callback(retiring)
            raise browser.BrowserError('failed launch')
        return 'recovered'

    async def read(process, document, saved):
        return process

    monkeypatch.setattr(browser, '_launch', launch)
    monkeypatch.setattr(browser, '_read_page', read)
    try:
        for closing in (first, second):
            with pytest.raises(browser.BrowserError):
                await asyncio.wrap_future(isolated_batch.submit(None, False))
            assert await asyncio.to_thread(closing.wait, 3)
        with pytest.raises(WebError, match='OFFICIAL_BROWSER_BUSY'):
            isolated_batch.submit(None, False)
    finally:
        release.set()
    assert await asyncio.to_thread(isolated_batch._processes.acquire, True, 3)
    isolated_batch._processes.release()
    assert await asyncio.wrap_future(isolated_batch.submit(None, False)) == 'recovered'


@pytest.mark.asyncio
@pytest.mark.parametrize('cancel', [False, True])
async def test_public_reader_retires_failed_batch_before_reusing_a_slot(monkeypatch, isolated_batch, cancel):
    from types import SimpleNamespace

    appeared, closed, retired = Event(), Event(), Event()

    async def fake_launch(stack):
        stack.callback(retired.set)

        async def open_context(**options):
            assert options == {'service_workers': 'block', 'accept_downloads': False}

            async def new_page():
                appeared.set()
                if cancel:
                    await asyncio.Event().wait()
                raise browser.BrowserError('fixture')

            async def close():
                closed.set()

            return SimpleNamespace(new_page=new_page, close=close)

        return SimpleNamespace(new_context=open_context)

    monkeypatch.setattr(browser, '_launch', fake_launch)
    document = ('https://college.example.edu.cn/a', 'text/html', b'<article></article>')
    future = asyncio.wrap_future(isolated_batch.submit(document, False))
    assert await asyncio.to_thread(appeared.wait, 3)
    if cancel:
        future.cancel()
        with pytest.raises(asyncio.CancelledError):
            await future
    else:
        with pytest.raises(browser.BrowserError):
            await future
    assert await asyncio.to_thread(retired.wait, 3)
    assert closed.is_set() and isolated_batch._current is None


def test_public_reader_isolated_loop_survives_slow_exit_across_callers(monkeypatch, isolated_batch):
    launched, loops = [], []
    closing, allow_exit, finished = Event(), Event(), Event()

    async def launch(stack):
        number = len(launched)
        launched.append(number)

        async def close():
            if number == 0:
                closing.set()
                await asyncio.to_thread(allow_exit.wait, 5)
            else:
                finished.set()

        stack.push_async_callback(close)
        return number

    async def render(number, downloaded, saved):
        loops.append(asyncio.get_running_loop())
        return number

    async def read():
        result = await asyncio.wrap_future(isolated_batch.submit(None, False))
        assert loops[-1] is not asyncio.get_running_loop()
        return result

    monkeypatch.setattr(browser, '_launch', launch)
    monkeypatch.setattr(browser, '_read_page', render)
    try:
        assert asyncio.run(read()) == 0
        assert closing.wait(3)
        assert asyncio.run(read()) == 1
        # A second idle interval must not tie up both processes in teardown.
        assert not finished.wait(isolated_batch.idle_seconds * 2)
        assert asyncio.run(read()) == 1
        assert launched == [0, 1] and loops[1] is loops[2]
    finally:
        allow_exit.set()
    assert finished.wait(3)


@pytest.mark.asyncio
async def test_public_articles_do_not_share_same_origin_storage(monkeypatch):
    if not browser.browser_executable():
        pytest.skip('System Chromium is not available')
    url = 'https://college.example.edu.cn/notice'
    monkeypatch.setattr(browser, 'download', lambda *args: pytest.fail('unexpected network access'))
    for user in ('first', 'second'):
        content = (
            '<article></article><script>'
            'document.querySelector("article").textContent=localStorage.getItem("fixture") || "empty";'
            f'localStorage.setItem("fixture","{user}");'
            '</script>'
        ).encode()
        html = await browser.render_public_article(url, ('edu.cn',), (url, 'text/html', content))
        assert '<article>empty</article>' in html


def test_managed_browser_cache_takes_precedence_over_system_install(monkeypatch):
    monkeypatch.delenv('BAOYAN_CHROMIUM_EXECUTABLE', raising=False)
    monkeypatch.setenv('PLAYWRIGHT_BROWSERS_PATH', '/srv/service/browser')
    monkeypatch.setattr(browser.shutil, 'which', lambda _: '/usr/bin/chromium')
    assert browser.browser_executable() is None
    monkeypatch.setenv('BAOYAN_CHROMIUM_EXECUTABLE', '/custom/chrome')
    assert browser.browser_executable() == '/custom/chrome'


def test_soft_error_pages_do_not_supply_admissions_evidence():
    assert browser.is_unavailable_page('页面不存在 - 大学研究生院', '招生通知')
    assert browser.is_unavailable_page('招生通知', '请完成人机验证后查看该通知')
    assert not browser.is_unavailable_page('硕士研究生报名安排', '网上报名时间截至9月15日。')


@pytest.mark.asyncio
@pytest.mark.parametrize('delay_ms', [0, 1100])
async def test_browser_renders_dynamic_official_text(tmp_path, monkeypatch, delay_ms):
    from baoyan.modules.official_notices import reader
    from baoyan.web_sources import NativeSettings
    # CI without a system browser still verifies portal selection and the HTTP reader.
    if not browser.browser_executable():
        pytest.skip('System Chromium is not available')
    url = 'https://college.example.edu.cn/notice'
    body = '示例学院公布夏令营报名安排，申请材料应在九月十五日前提交。' * 3
    html = '<html><head><title>学院通知</title></head><body><nav>' + ('站点导航 ' * 30) + '</nav><article></article><script src="/data.js"></script></body></html>'
    requests = []

    def fetch(target, domains):
        requests.append(target)
        if target == url:
            return target, 'text/html;charset=utf-8', html.encode()
        assert target == 'https://college.example.edu.cn/data.js'
        script = f'setTimeout(() => document.querySelector("article").textContent="{body}", {delay_ms});'
        return target, 'application/javascript;charset=utf-8', script.encode()

    monkeypatch.setattr(browser, 'download', fetch)
    result = await browser.read_in_browser(url)
    assert result['text'] == body
    assert result['url'] == url
    assert requests == [url, 'https://college.example.edu.cn/data.js']

    monkeypatch.setattr(reader, 'download', fetch)
    source = await reader.NoticeWeb(NativeSettings('fixture-key', 'fixture-model')).read(url)
    assert source['_retrieval_method'] == 'browser'
    assert source['text'].endswith(body)
    assert '站点导航' not in source['text']
    assert source['url'] == url
    assert requests == [url, 'https://college.example.edu.cn/data.js',
                        url, url, 'https://college.example.edu.cn/data.js']


@pytest.mark.asyncio
async def test_saved_article_renders_the_downloaded_document_without_refetching(monkeypatch):
    if not browser.browser_executable():
        pytest.skip('System Chromium is not available')
    from baoyan.modules.xiaohongshu.library.public_article_body import parse_public_article
    url = 'https://mp.weixin.qq.com/s/sample-post'
    html = b'<h1 id="activity-name">Title</h1><article id="js_content"></article><script src="/body.js"></script>'
    loaded = []
    def fetch(target, domains):
        loaded.append(target)
        assert target == 'https://mp.weixin.qq.com/body.js'
        return target, 'application/javascript', b'document.querySelector("article").textContent="Rendered source";'
    monkeypatch.setattr(browser, 'download', fetch)
    document = (url, 'text/html;charset=utf-8', html)
    rendered = await browser.render_public_article(url, ('mp.weixin.qq.com',), document)
    assert parse_public_article('wechat', url, url, rendered) == ('Title', 'Rendered source')
    assert loaded == ['https://mp.weixin.qq.com/body.js']


def test_notice_api_uses_article_heading_before_site_h1_and_falls_back_to_document_title(monkeypatch):
    from test_information_search import URL, workbench
    from baoyan.modules.information_search import official
    if not browser.browser_executable():
        pytest.skip('System Chromium is not available')
    pages = {
        'article': ('通知列表 - 天津大学', '<header><h1>软件学院</h1></header><article><h1>夏令营报名通知</h1>'),
        'fallback': ('2026夏令营通知 - 天津大学软件学院', '<h1>软件学院</h1><article>'),
        'news': ('学术交流大会召开 - 学院通知公告', '<header><h1>软件学院</h1></header><article>'),
    }
    root = 'https://cs.tju.edu.cn/'
    async def search(self, query):
        return [{'url':root+key+'.html','title':'夏令营'} for key in pages]
    def download(url, domains):
        title, content = pages[url.rsplit('/', 1)[1].split('.')[0]]
        html = f'<meta charset="utf-8"><title>{title}</title>{content}<p>{"本次活动为夏令营，申请材料要求和时间安排详见下文。" * 5}</p></article>'
        return url, 'text/html;charset=utf-8', html.encode()
    monkeypatch.setattr(official.NativeSettings, 'from_env', lambda: object())
    monkeypatch.setattr(official.NativeWeb, 'search', search)
    monkeypatch.setattr(browser, 'download', download)
    response = workbench(None).post(URL, json={'query':'夏令营','sources':['official'],'official_notices_only':True})
    assert response.status_code == 200
    rows = response.json()['blocks'][0]['sources']
    assert {(r['title'],r['retrieval_method']) for r in rows} == {
        ('夏令营报名通知','browser'), ('2026夏令营通知','browser')}


@pytest.mark.asyncio
@pytest.mark.parametrize("extra", [0, 2])
async def test_official_dynamic_body_uses_code_points_and_preserves_truncation(monkeypatch, extra):
    import json
    from baoyan.modules.official_notices import reader, service
    from baoyan.modules.official_notices.schemas import PageExtraction
    from baoyan.web_sources import NativeSettings
    from test_official_notices import TEXT, data

    if not browser.browser_executable():
        pytest.skip("System Chromium is not available")
    url = "https://college.example.edu.cn/notice"
    prefix = "\U0001f4c4\U00020000" + TEXT.replace("\n", " ") + " "
    article_text = prefix + "\u7532" * (18000 + extra - len(prefix))
    script = f"document.querySelector('article').textContent={json.dumps(article_text)};"
    html = f'<meta charset="utf-8"><title>Synthetic notice</title><article></article><script>{script}</script>'

    def download(target, domains):
        assert target == url
        return target, "text/html;charset=utf-8", html.encode()

    monkeypatch.setattr(reader, "download", download)
    monkeypatch.setattr(browser, "download", download)
    snapshot = await reader.NoticeWeb(NativeSettings("fixture", "fixture")).read(url)
    assert snapshot["url"] == url and snapshot["_retrieval_method"] == "browser"
    assert snapshot["text"].split("\n", 1)[1] == article_text[:18000]
    assert snapshot["text_truncated"] is bool(extra)
    notice, warnings = service.validate(PageExtraction(notice=data(), follow_refs=[]), snapshot, [])
    assert notice is not None
    assert ("SOURCE_TEXT_TRUNCATED" in warnings) is bool(extra)


def test_dynamic_notice_tail_changes_version_without_advancing_truncated_baseline(tmp_path, monkeypatch):
    from datetime import datetime, timedelta, timezone
    import hashlib
    import json
    from baoyan.modules.official_notices import following, reader, service
    from baoyan.modules.official_notices.schemas import PageExtraction
    from baoyan.web_sources import NativeSettings
    from test_following import configured_store
    from test_official_notices import TEXT, data, source

    if not browser.browser_executable():
        pytest.skip("System Chromium is not available")
    monkeypatch.setenv("DEEPSEEK_API_KEY", "synthetic-only")
    store = configured_store(tmp_path)
    department = "\u5b66\u96620"
    url = "https://college.example.edu.cn/notice.html"
    prefix = "\U0001f4c4\U00020000" + TEXT.replace("\n", " ") + " " + department + " "
    body_limit = prefix.ljust(18000, "\u7532")
    full_body = body_limit

    def download(target, domains):
        assert target == url
        script = f"document.querySelector('article').textContent={json.dumps(full_body)};"
        html = f'<meta charset="utf-8"><title>Synthetic notice</title><article></article><script>{script}</script>'
        return target, "text/html;charset=utf-8", html.encode()

    monkeypatch.setattr(reader, "download", download)
    monkeypatch.setattr(browser, "download", download)
    browser_web = reader.NoticeWeb(NativeSettings("fixture", "fixture"))

    def engine(job, db):
        target = job["_follow"]["department"]
        page = source(TEXT + "\n" + target)
        page["url"] = url if target == department else f"https://college.example.edu.cn/{target}.html"

        class Web:
            async def search(self, query):
                return [{"url": page["url"], "title": page["title"]}]

            async def read(self, reference):
                return await browser_web.read(reference) if reference == url else page

        async def model(*_):
            notice = data()
            notice.department = target
            return PageExtraction(notice=notice, follow_refs=[]), {"total_tokens": 1}, "synthetic"

        return service.run(job, db, web=Web(), model=model)

    baseline = None
    initial = datetime.now(timezone.utc)
    for cycle, (suffix, revision) in enumerate((("", 1), (" appended", 2), (" revised", 3), (" revised", 3))):
        full_body = body_limit + suffix
        _, identifier = following.start(store, "one", instant=initial + timedelta(days=cycle))
        assert identifier
        first_id = identifier
        while identifier:
            service.execute(identifier, store, engine=engine)
            identifier = following.finish(store, store.get(identifier))
        record = store.notice("one", None, url=url)
        assert record["revision"] == revision
        assert record["source"]["text"].split("\n", 1)[1] == body_limit
        assert record["source"]["sha256"] == hashlib.sha256(full_body.encode()).hexdigest()
        assert record["source"]["text_truncated"] is bool(suffix)
        assert ("SOURCE_TEXT_TRUNCATED" in store.get(first_id)["warnings"]) is bool(suffix)
        prior = following.read(store, "one")["targets"][0]["last_success_at"]
        if cycle == 0:
            baseline = prior
        assert baseline and prior == baseline
        assert following.feed(store, "one").total == int(cycle > 0)
    assert store.get(first_id)["usage"]["model_requests"] == 0


@pytest.mark.asyncio
@pytest.mark.parametrize('network_works', [True, False])
async def test_official_candidate_reuses_one_checked_download_on_browser_failure(monkeypatch, network_works, isolated_batch):
    from baoyan.modules.information_search import official
    from baoyan.modules.official_notices import reader
    from baoyan.web_sources import WebError

    url = 'https://college.example.edu.cn/official-announcement.html'
    content = '该学院提供报名日期、申请材料清单和资格核对方法。' * 5
    html = ('<title>招生安排</title><article>' + content + '</article>').encode()
    calls = []
    browser_attempts = []

    def fetch(target, domains):
        assert 'edu.cn' in domains
        calls.append(target)
        if not network_works:
            raise WebError('OFFICIAL_CONNECTION_FAILED')
        return target, 'text/html;charset=utf-8', html

    def fail_browser():
        browser_attempts.append(True)
        raise browser.BrowserError('unavailable')

    monkeypatch.setattr(browser, 'download', fetch)
    monkeypatch.setattr(reader, 'download', fetch)
    monkeypatch.setattr(browser, 'async_playwright', fail_browser)
    if network_works:
        page, method = await official.read_candidate(url)
        assert page['url'] == url and content in page['text'] and method == 'official_reader'
        assert browser_attempts == [True]
    else:
        with pytest.raises(WebError) as error:
            await official.read_candidate(url)
        assert error.value.code == 'OFFICIAL_CONNECTION_FAILED'
        assert not browser_attempts
    assert calls == [url]
