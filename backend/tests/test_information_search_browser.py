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
