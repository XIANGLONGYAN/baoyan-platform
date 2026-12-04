"""Verify the built Zhihu follow UI with an isolated workbench and fixture upstream."""

from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch

import httpx
import httpx2
from playwright.sync_api import expect, sync_playwright
import uvicorn

from baoyan.accounts import AccountSettings
from baoyan.jobs import build_queue
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.zhihu.connector import ZhihuSearch
from baoyan.web import create_web_app


ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web
from test_zhihu_connector import ANSWER

PROOF = Path(os.environ.get("BAOYAN_ZHIHU_FOLLOW_PROOF", ROOT / "var/zhihu-follow-proof"))
QUERY = "示例大学 夏令营"
TITLE = "示例大学夏令营面经"
OTHER_TITLE = "另一所大学夏令营经验"
URL = ANSWER["Url"]
FOLLOW_API = "/web-api/information-search/follows"


def check_page(browser, origin, client, width, tick, report):
    with browser.new_context(viewport={"width": width, "height": 900}) as context:
        context.add_cookies([
            {"name": cookie.name, "value": cookie.value, "domain": "127.0.0.1", "path": cookie.path}
            for cookie in client.cookies.jar
        ])
        page = context.new_page()
        page.goto(origin + "/research/unified?source=")
        search_panel = page.get_by_text("定时关注与近期来源", exact=True)
        search_panel.click()
        page.get_by_label("知乎关注关键词").fill(QUERY)
        page.get_by_role("button", name="添加知乎关注").click()
        follow = page.locator("article").filter(has=page.get_by_role("heading", name=QUERY, exact=True))
        expect(follow.get_by_text("知乎索引线索 · 未启用", exact=True)).to_be_visible()
        tick(0)
        with page.expect_response(lambda r: FOLLOW_API in r.url and r.request.method == "PATCH") as enabling:
            follow.get_by_role("button", name="启用", exact=True).click()
        assert enabling.value.status == 204
        expect(follow.get_by_text("知乎索引线索 · 已启用", exact=True)).to_be_visible()
        follow.screenshot(path=PROOF / f"{width}-enabled.png")
        tick(2)
        page.goto(origin + "/research/messages?digest=messages&tools=wechat")
        page.get_by_label("消息类型").select_option("zhihu")
        row = page.locator("li").filter(has=page.get_by_role("heading", name=TITLE, exact=True))
        expect(row.get_by_role("link", name="打开知乎原文")).to_have_attribute("href", URL)
        expect(page.get_by_role("heading", name=OTHER_TITLE, exact=True)).to_have_count(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        row.screenshot(path=PROOF / f"{width}-inbox.png")
        expect(page.get_by_role("dialog", name="选择你想关注的来源")).to_have_count(0)
        row.get_by_role("button", name="标记已读").click()
        expect(row.get_by_role("button", name="已读", exact=True)).to_be_disabled()
        page.get_by_label("只看未读").check()
        expect(row).to_have_count(0)

        page.goto(origin + "/research/unified?source=")
        page.get_by_text("定时关注与近期来源", exact=True).click()
        follow.get_by_role("button", name="暂停", exact=True).click()
        expect(follow.get_by_text("知乎索引线索 · 未启用", exact=True)).to_be_visible()
        tick(0)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        follow.screenshot(path=PROOF / f"{width}-paused.png")

        page.goto(origin + "/research/messages?digest=messages&tools=wechat")
        expect(row.get_by_role("button", name="已读", exact=True)).to_be_disabled()
        page.goto(origin + "/research/unified?source=")
        page.get_by_text("定时关注与近期来源", exact=True).click()
        page.once("dialog", lambda dialog: dialog.dismiss())
        follow.get_by_role("button", name="移除", exact=True).click()
        expect(follow).to_be_visible()
        page.once("dialog", lambda dialog: dialog.accept())
        follow.get_by_role("button", name="移除", exact=True).click()
        empty = page.get_by_text("还没有关注的对象。")
        expect(empty).to_be_visible()
        empty.locator("..").screenshot(path=PROOF / f"{width}-removed.png")
        with page.expect_response(lambda r: "/information-search/zhihu-inbox?" in r.url) as inbox:
            page.goto(origin + "/research/messages?digest=messages&tools=wechat")
        assert inbox.value.ok and inbox.value.json()["items"] == []
        expect(page.get_by_label("消息类型")).to_be_visible()
        expect(row).to_have_count(0)
        report["viewports"].append(width)
        print(f"{width}px: create, enable, periodic delivery, source, read, pause and remove passed", flush=True)


def run(report):
    calls = []

    def upstream(request):
        assert request.url.host == "developer.zhihu.com"
        assert request.headers["Authorization"] == "Bearer synthetic-only"
        calls.append(request.url.path)
        if request.url.path == "/api/v1/quota":
            return httpx2.Response(200, json={"Code": 0, "Data": [
                {"APIID": "zhihu_search", "RemainingQuota": 1},
            ]})
        assert request.url.path == "/api/v1/content/zhihu_search"
        assert request.url.params["Query"] == QUERY
        return httpx2.Response(200, json={"Code": 0, "Data": {"Items": [
            {**ANSWER, "Title": TITLE, "ContentText": "示例大学夏令营面试摘要"},
            {**ANSWER, "Title": OTHER_TITLE, "ContentID": "43", "ContentText": "异校面试",
             "Url": "https://www.zhihu.com/question/2/answer/43"},
        ]}})

    def connector(*, quota_lock=None):
        return ZhihuSearch("synthetic-only", transport=httpx2.MockTransport(upstream), quota_lock=quota_lock)

    with TemporaryDirectory(prefix="zhihu-follow-browser-") as directory, socket.socket() as listener:
        root = Path(directory)
        account_dir = root / "accounts"
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        settings = Settings(root / "data", "synthetic-browser-key", collection_enabled=False)
        with (
            patch.object(ZhihuSearch, "from_environment", side_effect=connector),
            patch.dict(os.environ, {"ACCOUNT_DATA_DIR": str(account_dir)}),
            patch.object(test_web, "HEADERS", {"Origin": origin, "X-Workspace-Client": "web"}),
        ):
            app = create_web_app(settings, account_settings=AccountSettings(account_dir, public_origin=origin),
                                 frontend_dir=ROOT / "frontend/dist", enqueue=lambda _: None)
            queue, _ = build_queue(settings)
            periodic = next(task for task in queue.read_periodic(datetime(2026, 11, 22, 10, 7))
                            if task.name == "baoyan.information_search.follows")

            worker = ThreadPoolExecutor(max_workers=1)

            def tick(expected_calls):
                before = len(calls)
                worker.submit(queue.execute, periodic).result(timeout=10)
                assert len(calls) - before == expected_calls

            server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
            thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(.05)
                assert server.started
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        executable_path=os.environ.get("BAOYAN_CHROMIUM_EXECUTABLE"),
                        chromium_sandbox=sys.platform.startswith("linux"),
                    )
                    for width in (1280, 375):
                        with httpx.Client(base_url=origin, trust_env=False) as client:
                            test_web.signup(client, account_dir, email=f"zhihu-{width}@example.com")
                            check_page(browser, origin, client, width, tick, report)
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                worker.submit(queue.storage.close).result(timeout=10)
                worker.shutdown()
                queue.storage.close()


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    checkout = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=ROOT, text=True).split()
    report = {"commit": checkout[0], "parents": checkout[1:], "status": "failed", "viewports": [],
              "scope": "Real frontend, cookie API, Huey and SQLite with simulated Zhihu HTTP responses."}
    try:
        run(report)
        report["status"] = "passed"
    finally:
        (PROOF / "report.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
