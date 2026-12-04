"""Exercise the built task page and inline login with synthetic HTTP responses."""
import os
from pathlib import Path
import time
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


DIST = Path(__file__).resolve().parents[1] / "dist"
ORIGIN = "http://localhost:5173"
# Synthetic 1px PNG; never store an active login code in test evidence.
PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII="

SECOND_PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAAAADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC"


def check(browser, width, exhausted=False, initially_expired=False):
    page = browser.new_page(viewport={"width": width, "height": 850})
    page.add_init_script("""window.falseExpiry = false;
      new MutationObserver(records => {
        for (const record of records) for (const node of record.addedNodes)
          if (node.textContent?.includes('二维码已过期，可获取新二维码。')) window.falseExpiry = true;
      }).observe(document, {subtree:true, childList:true});""")
    path = "/research/owner-task"
    task = dict(id="owner-task", status="failed", request={"mode": "collect", "keywords": ["导师评价"]},
                result={}, error={"code": "LOGIN_REQUIRED"}, created_at="2026-11-24T00:00:00Z",
                login_retry_available=not exhausted, login_demo_qr_available=not exhausted,
                login_retry_exhausted=exhausted)
    qr_calls = []
    retried = []

    def serve(route):
        url = urlsplit(route.request.url).path
        if url == "/web-api/auth/me":
            payload = dict(id="owner", email="sample@example.test", display_name="测试账号", is_verified=True)
        elif url.endswith("/demo-login-qr"):
            qr_calls.append(urlsplit(route.request.url).query)
            if width == 390 and len(qr_calls) == 2:
                route.fulfill(status=503, json={"detail": {"code": "LOGIN_QR_UNAVAILABLE", "message": "换码失败"}})
                return
            lifetime = -1 if initially_expired and len(qr_calls) == 1 else 194
            payload = {"image": PNG if len(qr_calls) == 1 else SECOND_PNG, "qr_id": str(len(qr_calls)), "expires_at": int(time.time()) + lifetime}
        elif url.endswith("/retry-login"):
            retried.append(url)
            task.update(status="succeeded", error=None, login_retry_available=False, login_demo_qr_available=False)
            payload = task
        elif url.endswith("/xhs/tasks"):
            payload = [task]
        elif url.endswith("/xhs/tasks/owner-task"):
            payload = task
        elif url.startswith("/web-api/"):
            payload = {}
        else:
            asset = DIST / url.lstrip("/")
            route.fulfill(path=asset if asset.is_file() else DIST / "index.html")
            return
        route.fulfill(json=payload)

    try:
        page.route(ORIGIN + "/**", serve)
        page.goto(ORIGIN + path)
        if exhausted:
            expect(page.get_by_text("本任务已重试一次", exact=False)).to_be_visible()
            assert not qr_calls and not retried
        else:
            dialog = page.locator("dialog[open]")
            if initially_expired:
                expect(dialog.get_by_text("二维码已过期，可获取新二维码。")).to_be_visible()
                expect(dialog.locator("img")).to_have_count(0)
            else:
                expect(dialog.locator("img")).to_be_visible()
                assert not page.evaluate("window.falseExpiry"), "valid QR briefly shown as expired"
            assert dialog.bounding_box()["width"] <= width
            dialog.get_by_role("button", name="获取新二维码").click()
            if width == 390:
                expect(dialog.get_by_role("alert")).to_be_visible()
                expect(dialog.locator("img")).to_have_count(0)
                dialog.get_by_role("button", name="关闭").click()
                page.get_by_role("button", name="在工作台扫码登录").click()
            expect(dialog.locator("img")).to_be_visible()
            expect(dialog.locator("img")).to_have_attribute("src", "data:image/png;base64," + SECOND_PNG)
            screenshots = os.environ.get("XHS_QA_SCREENSHOTS")
            if screenshots:
                page.screenshot(path=str(Path(screenshots) / f"扫码恢复-{width}.png"))
            expect(page.get_by_text("这次调研已完成")).to_be_visible(timeout=9000)
            assert qr_calls == (["", "replace_qr=1", ""] if width == 390 else ["", "replace_qr=1"])
            assert retried == ["/web-api/xhs/tasks/owner-task/retry-login"]
        assert page.url == ORIGIN + path
    finally:
        page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        with pw.chromium.launch(channel=os.environ.get("XHS_QA_BROWSER", "chromium")) as browser:
            check(browser, 1280)
            check(browser, 1280, initially_expired=True)
            check(browser, 390)
            check(browser, 390, exhausted=True)
            print("Desktop/mobile inline QR, original task recovery and exhausted state passed.")
