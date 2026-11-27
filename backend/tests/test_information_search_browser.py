import pytest

from baoyan.modules.information_search import browser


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
