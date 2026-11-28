"""Render a public university article in an isolated Chromium context."""
import asyncio
import hashlib
import os
import re
import shutil
from pathlib import Path
from threading import BoundedSemaphore
from urllib.parse import urlsplit

from playwright.async_api import Error as BrowserError, TimeoutError as BrowserTimeout, async_playwright

from baoyan.modules.official_notices.reader import MAX_BYTES, download
from baoyan.web_sources import DEFAULT_DOMAINS, WebError, official_url


SLOTS = BoundedSemaphore(2)
MAX_RESOURCES = 16


def is_unavailable_page(title, text):
    # University CMS and access gateways sometimes serve an error template with HTTP 200.
    markers = re.compile(r'网页(?:已删除|不存在|无法访问)|页面(?:不存在|未找到|走丢|无法访问)|'
                         r'访问(?:受限|被拒绝)|请输入验证码|请完成(?:安全|人机)验证|'
                         r'access denied|page not found|checking your browser|verify you are human|'
                         r'^(?:error\s*)?(?:403|404|502|503)\b', re.I)
    return bool(markers.search(title) or markers.search(text.strip()[:240]))


def browser_executable():
    configured = os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE')
    if configured:
        return configured
    if os.environ.get('PLAYWRIGHT_BROWSERS_PATH'):
        return None  # Use the release-matched browser prepared for this service.
    for candidate in ('chromium', 'chromium-browser', 'google-chrome', 'msedge'):
        if path := shutil.which(candidate):
            return path
    if os.name == 'nt':
        for base in ('PROGRAMFILES', 'PROGRAMFILES(X86)'):
            for relative in ('Google/Chrome/Application/chrome.exe', 'Microsoft/Edge/Application/msedge.exe'):
                path = Path(os.environ.get(base, '')) / relative
                if path.is_file():
                    return str(path)
    return None  # Use Playwright's installed Chromium build.


async def read_in_browser(url):
    url = official_url(url)
    if not url:
        raise WebError('OFFICIAL_URL_REQUIRED')
    return await _render(url, DEFAULT_DOMAINS)


async def render_public_article(url, domains, document):
    """Render already-downloaded HTML with the same bounded public-network policy."""
    if not official_url(url, domains) or not official_url(document[0], domains):
        raise WebError('OFFICIAL_REDIRECT_BLOCKED')
    return await _render(url, domains, document=document)


async def _render(url, domains, *, document=None):
    if not SLOTS.acquire(blocking=False):
        raise WebError('OFFICIAL_BROWSER_BUSY')
    try:
        async with asyncio.timeout(22), async_playwright() as playwright:
            browser = await playwright.chromium.launch(
                executable_path=browser_executable() or playwright.chromium.executable_path,
                chromium_sandbox=True, timeout=6000,
                args=['--host-resolver-rules=MAP * ~NOTFOUND', '--disable-background-networking'],
            )
            try:
                context = await browser.new_context(service_workers='block', accept_downloads=False)
                page = await context.new_page()
                final_url, content_type, content = document or await asyncio.to_thread(download, url, domains)
                if 'html' not in content_type.lower():
                    raise WebError('OFFICIAL_FORMAT_UNSUPPORTED')
                origin = urlsplit(final_url)
                remaining = MAX_RESOURCES
                served_document = False

                async def serve(route):
                    nonlocal remaining, served_document
                    req = route.request
                    if not served_document and req.url == final_url and req.is_navigation_request():
                        served_document = True
                        await route.fulfill(body=content, content_type=content_type, headers={
                            'Content-Security-Policy': "default-src 'self'; script-src 'self' 'unsafe-inline'; "
                            "style-src 'self' 'unsafe-inline'; connect-src 'self'; worker-src 'none'; "
                            "frame-src 'none'; object-src 'none'; form-action 'none'; base-uri 'self'",
                        })
                        return
                    target = urlsplit(req.url)
                    if (not remaining or req.method != 'GET' or
                            req.resource_type not in {'script', 'stylesheet', 'xhr', 'fetch'} or
                            (target.scheme, target.netloc) != (origin.scheme, origin.netloc)):
                        await route.abort()
                        return
                    remaining -= 1
                    try:
                        # All HTTP traffic uses the existing DNS-pinned, size-limited public reader.
                        resource_url, mime, body = await asyncio.to_thread(download, req.url, (origin.hostname,))
                        if urlsplit(resource_url).netloc != origin.netloc:
                            raise WebError('OFFICIAL_REDIRECT_BLOCKED')
                        await route.fulfill(body=body, content_type=mime)
                    except WebError:
                        await route.abort()

                await context.route('**/*', serve)
                await context.route_web_socket('**/*', lambda socket: socket.close())
                await page.goto(final_url, wait_until='domcontentloaded', timeout=10000)
                selector = 'article, .v_news_content, .wp_articlecontent, .TRS_Editor, .snr, #vsb_content'
                if document is not None:
                    try:
                        await page.wait_for_load_state('networkidle', timeout=2500)
                    except BrowserTimeout:
                        pass
                else:
                    # A quiet network may precede a site's timer-driven render.
                    # Wait for the article itself; navigation text is not article evidence.
                    try:
                        if not await page.locator(selector).count():
                            await page.wait_for_load_state('networkidle', timeout=2500)
                        await page.wait_for_function("""selector => {
                            const articles = [...document.querySelectorAll(selector)];
                            return articles.length
                                ? articles.some(node => node.innerText?.trim().length >= 60)
                                : (document.querySelector('main, [role="main"]') || document.body)?.innerText.trim().length >= 60;
                        }""", arg=selector, timeout=2500)
                    except BrowserTimeout:
                        if await page.locator(selector).count():
                            raise WebError('OFFICIAL_PAGE_UNREADABLE') from None
                if page.url != final_url or not served_document:
                    raise WebError('OFFICIAL_REDIRECT_BLOCKED')
                if document is not None:
                    # Refuse very large rendered documents before transferring them to Python.
                    return await page.evaluate("() => {const html=document.documentElement.outerHTML; return html.length<=2097152 ? html : ''}")
                full_body = await page.evaluate("""([selector, maxLength]) => {
                    const nodes = [...document.querySelectorAll(selector)];
                    const article = nodes.map(n => n.innerText?.trim()).find(t => t && t.length >= 60);
                    const text = (article || document.querySelector('main, [role="main"]')?.innerText ||
                        document.body?.innerText || '').trim().toWellFormed();
                    return text.length <= maxLength ? text : null;
                }""", [selector, MAX_BYTES])
                if full_body is None:
                    raise WebError('OFFICIAL_PAGE_TOO_LARGE')
                encoded_body = full_body.encode('utf-8')
                if len(encoded_body) > MAX_BYTES:
                    raise WebError('OFFICIAL_PAGE_TOO_LARGE')
                body = full_body[:18000]
                digest = hashlib.sha256(encoded_body).hexdigest()
                title = await page.title()
                if len(body) < 60 or is_unavailable_page(title, body):
                    raise WebError('OFFICIAL_PAGE_UNREADABLE')
                publisher = await page.evaluate("""() => [
                    document.querySelector('meta[property="og:site_name"]')?.content,
                    document.querySelector('header, [role="banner"]')?.innerText,
                    document.querySelector('footer, [role="contentinfo"]')?.innerText,
                ].filter(Boolean).map(value => value.trim().slice(0, 500)).join(' ')""")
                site_name = await page.evaluate("""() => document.querySelector('meta[property="og:site_name"]')?.content || ''""")
                heading = await page.evaluate("""() => {
                    for (const selector of ['article h1', '.arti_title, .sbt', 'main h1', 'h1']) {
                        for (const node of document.querySelectorAll(selector)) {
                            if (node.closest('nav, footer, [role="banner"]') ||
                                (node.closest('header') && !node.closest('article, main'))) continue;
                            if (node.innerText?.trim()) return node.innerText.trim();
                        }
                    }
                    return '';
                }""")
                links = await page.evaluate("""() => Array.from(document.querySelectorAll('a[href]'))
                    .filter(a => a.host === location.host && a.textContent.trim().length >= 4)
                    .slice(0, 250).map(a => ({url:a.href, label:a.textContent.trim().slice(0, 300)}))""")
                return {'links': links, 'title': title, 'text': body, 'text_truncated': len(full_body) > len(body), 'sha256': digest,
                        'url': final_url, 'publisher_text': publisher,
                        'site_name': site_name.strip()[:150], 'article_heading': heading[:300]}
            finally:
                await browser.close()
    except (BrowserError, TimeoutError, OSError):
        raise WebError('OFFICIAL_BROWSER_UNAVAILABLE') from None
    finally:
        SLOTS.release()
