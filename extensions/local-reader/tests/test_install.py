"""Load the actual packaged extension into a temporary browser, with a synthetic workbench."""
from pathlib import Path
from tempfile import TemporaryDirectory
from zipfile import ZipFile
import os

from playwright.sync_api import expect, sync_playwright


def test_install():
    root = Path(__file__).resolve().parents[3]
    archive = Path(os.getenv("BAOYAN_FRONTEND_DIST", root / "frontend/dist")) / "assets/local-article-reader.zip"
    with TemporaryDirectory() as tmp, sync_playwright() as pw:
        package = Path(tmp) / "reader"
        with ZipFile(archive) as bundle:
            bundle.extractall(package)
        for case in ("skip", "changed", "connect", "retry"):
            ctx = pw.chromium.launch_persistent_context(
                Path(tmp) / case, channel="chromium", headless=True,
                ignore_default_args=["--disable-extensions"],
                args=["--enable-unsafe-extension-debugging"],
            )
            try:
                page = ctx.pages[0]
                user = "fixture"
                page.route("https://yanluai.cn/**", lambda r:
                           r.fulfill(json={"id": user}) if r.request.url.endswith("/auth/me")
                           else r.fulfill(content_type="text/html", body="<html></html>"))
                page.goto("https://yanluai.cn/research")
                page.evaluate("""() => {
                  document.documentElement.dataset.yanluReaderUser='fixture';
                  window.connected=0;
                  addEventListener('yanlu-reader-connected',()=>window.connected++);
                }""")
                cdp = ctx.browser.new_browser_cdp_session()
                with ctx.expect_page(timeout=9000) as opened:
                    cdp.send("Extensions.loadUnpacked", {"path": str(package)})
                setup = opened.value
                button = setup.get_by_role("button", name="连接并返回工作台")
                expect(button).to_be_enabled()
                worker = ctx.service_workers[0]
                binding = "async () => (await chrome.storage.local.get('binding')).binding"
                assert not worker.evaluate(binding)
                if case == "retry":
                    page.evaluate("window.dismissed=0;addEventListener('yanlu-reader-offer-closed',()=>window.dismissed++)")
                    with setup.expect_event("close"):
                        setup.get_by_text("暂时跳过").click()
                    page.wait_for_function("dismissed===1")
                    assert not worker.evaluate("async () => Object.keys(await chrome.storage.session.get(null)).length")
                    page.bring_to_front()
                    page.evaluate("""() => {
                      document.body.innerHTML='<button data-yanlu-connect-reader>连接已安装的阅读器</button>';
                      document.querySelector('button').click();
                    }""")
                    assert len(ctx.pages) == 1
                    with ctx.expect_page() as retry:
                        page.get_by_role("button", name="连接已安装的阅读器").click()
                    setup = retry.value
                    button = setup.get_by_role("button", name="连接并返回工作台")
                    expect(button).to_be_enabled()
                    assert not worker.evaluate(binding)
                    page.bring_to_front()
                    page.evaluate("""document.querySelector('button').addEventListener(
                        'yanlu-reader-offer', event=>window.offered=event.detail, {once:true})""")
                    page.get_by_role("button", name="连接已安装的阅读器").click()
                    page.wait_for_function("window.offered==='opened'", timeout=5000)
                    assert len(ctx.pages) == 2
                    assert worker.evaluate("async () => Object.keys(await chrome.storage.session.get(null)).length") == 1
                if case == "changed":
                    user = "other"
                    page.evaluate("document.documentElement.dataset.yanluReaderUser='other'")
                    button.click()
                    expect(setup.get_by_role("status")).to_contain_text("扩展菜单")
                else:
                    with setup.expect_event("close"):
                        (button if case in ("connect", "retry") else setup.get_by_text("暂时跳过")).click()
                paired = case in ("connect", "retry")
                assert page.evaluate("window.connected") == int(paired)
                assert worker.evaluate(binding) == (
                    {"origin": "https://yanluai.cn", "userId": "fixture"} if paired else None
                )
            finally:
                ctx.close()
