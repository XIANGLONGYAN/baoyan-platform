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


def check(browser, width, exhausted=False):
    page = browser.new_page(viewport={"width": width, "height": 850})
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
            qr_calls.append(url)
            payload = {"image": PNG, "expires_at": int(time.time()) + 230}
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
            expect(dialog.locator("img")).to_be_visible()
            assert dialog.bounding_box()["width"] <= width
            screenshots = os.environ.get("XHS_QA_SCREENSHOTS")
            if screenshots:
                page.screenshot(path=str(Path(screenshots) / f"扫码恢复-{width}.png"))
            expect(page.get_by_text("这次调研已完成")).to_be_visible(timeout=9000)
            assert qr_calls == ["/web-api/xhs/tasks/owner-task/demo-login-qr"]
            assert retried == ["/web-api/xhs/tasks/owner-task/retry-login"]
        assert page.url == ORIGIN + path
    finally:
        page.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        with pw.chromium.launch(channel=os.environ.get("XHS_QA_BROWSER", "chromium")) as browser:
            check(browser, 1280)
            check(browser, 390)
            check(browser, 390, exhausted=True)
            print("Desktop/mobile inline QR, original task recovery and exhausted state passed.")
