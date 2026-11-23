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
async def test_browser_renders_dynamic_official_text(tmp_path, monkeypatch):
    # CI without a system browser still verifies portal selection and the HTTP reader.
    if not browser.browser_executable():
        pytest.skip('System Chromium is not available')
    url = 'https://college.example.edu.cn/notice'
    body = '示例学院公布夏令营报名安排，申请材料应在九月十五日前提交。' * 3
    html = '<html><head><title>学院通知</title></head><body><article></article><script src="/data.js"></script></body></html>'
    requests = []

    def fetch(target, domains):
        requests.append(target)
        if target == url:
            return target, 'text/html;charset=utf-8', html.encode()
        assert target == 'https://college.example.edu.cn/data.js'
        script = f'document.querySelector("article").textContent="{body}";'
        return target, 'application/javascript;charset=utf-8', script.encode()

    monkeypatch.setattr(browser, 'download', fetch)
    result = await browser.read_in_browser(url)
    assert result['text'] == body
    assert result['url'] == url
    assert requests == [url, 'https://college.example.edu.cn/data.js']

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
