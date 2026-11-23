"""After npm run build, run with the project's Python Playwright + Chromium."""

import asyncio
import os
import re
import sys
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.async_api import async_playwright, expect


DIST = Path(__file__).resolve().parents[1] / "dist"
ORIGIN = "http://localhost:5173"
PAGE = ORIGIN + "/research/library"
BASE = "/web-api/information-library"


async def check(browser, status, width):
    context = await browser.new_context(viewport={"width": width, "height": 850})
    started, finish, ready = asyncio.Event(), asyncio.Event(), asyncio.Event()
    detail_reads = 0
    viewer = None
    saves = []
    record = dict(
        id="r1",
        status="running",
        title="跨页整理",
        question="本次整理问题",
        model_requests=1,
        created_at="2026-11-23T10:00:00Z",
        source_ids=["s1"],
        sources=[
            dict(title="已选原文", text="报名原话", fetched_at="2026-11-23T10:00:00Z")
        ],
    )

    async def route_request(route):
        nonlocal detail_reads
        path = urlsplit(route.request.url).path
        if path == "/web-api/auth/me":
            value = dict(
                id="u1", email="one@example.test", display_name="验收", is_verified=True
            )
        elif path == BASE + "/summaries" and route.request.method == "POST":
            started.set()
            await finish.wait()
            record["status"] = status
            if status == "succeeded":
                record["result"] = {
                    "paragraphs": [
                        {"text": "带引用的结论", "source_id": "s1", "quote": "报名原话"}
                    ]
                }
            else:
                record["error"] = "LIBRARY_SUMMARY_FAILED"
            ready.set()
            value = record
        elif path == BASE + "/summaries":
            # In the second scenario the selected record is outside the recent list.
            value = [record] if started.is_set() and status == "succeeded" else []
        elif path == BASE + "/summaries/r1":
            if route.request.frame.page == viewer:
                detail_reads += 1
            value = record
        elif path == BASE + "/folders/f1/notes/r1" and route.request.method == "POST":
            assert route.request.post_data_json == {}
            saves.append(path)
            return await route.fulfill(status=204)
        elif path == BASE + "/folders/f1/notes":
            value = [record] if saves else []
        elif path == BASE + "/folders":
            value = [{"id": "f1", "name": "目标学校"}]
        elif path == BASE + "/capabilities":
            value = {"model_configured": True}
        elif path == BASE + "/items":
            value = {
                "items": [
                    dict(
                        id="s1",
                        active=True,
                        title="已选原文",
                        snapshot_sha256="hash",
                        tags=[],
                        kind="official",
                        fetched_at=record["created_at"],
                    )
                ],
                "total": 1,
            }
        elif path == "/web-api/xhs/tasks":
            value = []
        elif path.startswith("/web-api/"):
            value = {}
        elif path == "/research/library":
            return await route.fulfill(path=DIST / "index.html")
        elif path.startswith("/assets/"):
            return await route.fulfill(path=DIST / "assets" / Path(path).name)
        else:
            return await route.fulfill(status=404)
        await route.fulfill(json=value)

    try:
        await context.route("**/*", route_request)
        author = await context.new_page()
        await author.goto(PAGE)
        await author.get_by_role("checkbox", name="选择资料").check()
        await author.get_by_role("button", name="确认所选正文并生成整理").click()
        await asyncio.wait_for(started.wait(), 5)
        viewer = await context.new_page()
        async with viewer.expect_response(
            lambda r: urlsplit(r.url).path == BASE + "/summaries/r1"
        ) as detail:
            await viewer.goto(PAGE + "?summary=r1")
        assert (await (await detail.value).json())["status"] == "running"
        article = viewer.locator(".information-summary-result")
        await expect(article.get_by_role("status")).to_contain_text("正在整理")
        finish.set()
        await asyncio.wait_for(ready.wait(), 5)
        if status == "succeeded":
            await expect(article.get_by_role("status")).to_contain_text(
                "已完成", timeout=9000
            )
            await expect(article.get_by_text("带引用的结论")).to_be_visible()
            await expect(
                article.get_by_role("link", name="查看引用资料")
            ).to_have_attribute("href", re.compile(r"\?item=s1&summary=r1$"))
            await article.get_by_label("笔记文件夹").select_option("f1")
            await article.get_by_role("button", name="保存为文件夹笔记").click()
            await expect(article.get_by_text("已保存", exact=True)).to_be_visible()
            assert len(saves) == 1
            await viewer.get_by_label("浏览文件夹").select_option("f1")
            await expect(viewer.get_by_role("link", name="文件夹笔记 · 跨页整理")).to_be_visible()
        else:
            await expect(article.get_by_role("status")).to_contain_text(
                "未完成", timeout=9000
            )
            await expect(article.get_by_role("alert")).to_contain_text(
                "LIBRARY_SUMMARY_FAILED"
            )
            assert (
                await article.get_by_role("button", name="保存为文件夹笔记").count()
                == 0
            )
        assert detail_reads >= 2
        terminal_reads = detail_reads
        await asyncio.sleep(3)
        assert detail_reads == terminal_reads
    finally:
        finish.set()
        await context.close()


async def check_filters(browser):
    context = await browser.new_context(viewport={"width": 375, "height": 850})
    requests = []
    restoring = False
    restored = []

    async def route_request(route):
        url = urlsplit(route.request.url)
        path = url.path
        if path == "/web-api/auth/me":
            value = dict(id="u1", email="one@example.test", display_name="验收", is_verified=True)
        elif restoring and route.request.method == "POST" and path in (BASE + "/items", BASE + "/links"):
            payload = route.request.post_data_json
            assert "folder_id" in payload and payload["folder_id"] is None
            restored.append(path)
            value = {"id": "s1", "active": True}
        elif restoring and path == BASE + "/saved":
            value = {"id": "s1", "active": False}
        elif restoring and path == BASE + "/folders":
            value = [{"id": "f1", "name": "原文件夹"}]
        elif path in (BASE + "/items", BASE + "/sources"):
            kind = parse_qs(url.query).get("kind", [None])[0]
            requests.append((path, kind))
            if path.endswith("/sources") and kind not in (None, "xhs", "notice"):
                return await route.fulfill(status=422, json={"detail": "unsupported kind"})
            value = {"items": [], "total": 0, "tags": []}
            if restoring and path.endswith("/sources"):
                value = {"total": 1, "items": [{
                    "title": "已存小红书正文", "excerpt": "合成原文", "origin_path": "/research/task-1",
                    "fetched_at": "2026-11-23T10:00:00Z",
                    "capture": {"kind": "xhs", "task_id": "task-1", "note_id": "note-1"},
                }]}
        elif path in (BASE + "/folders", BASE + "/summaries", "/web-api/xhs/tasks"):
            value = []
        elif path.startswith("/web-api/"):
            value = {}
        elif path == "/research/library":
            return await route.fulfill(path=DIST / "index.html")
        elif path.startswith("/assets/"):
            return await route.fulfill(path=DIST / "assets" / Path(path).name)
        else:
            return await route.fulfill(status=404)
        await route.fulfill(json=value)

    try:
        await context.route("**/*", route_request)
        page = await context.new_page()
        for kind in ("wechat", "zhihu", "official", "message", "xhs", "notice"):
            await page.goto(PAGE)
            await page.get_by_text("筛选来源与标签", exact=True).click()
            source = page.get_by_label("来源", exact=True)
            async with page.expect_response(lambda r: BASE + "/items" in r.url and "kind=" + kind in r.url):
                await source.select_option(kind)
            assert parse_qs(urlsplit(page.url).query).get("kind") == [kind]
            async with page.expect_response(lambda r: BASE + "/sources" in r.url) as response:
                await page.get_by_role("button", name="搜索已存资料").click()
            assert (await response.value).status == 200
            expected = kind if kind in ("xhs", "notice") else ""
            assert parse_qs(urlsplit(page.url).query).get("kind", [""]) == [expected]
            await expect(source).to_have_value(expected)
            await expect(page.get_by_text("没有找到已存正文")).to_be_visible()
        await page.goto(PAGE + "?scope=history&kind=wechat")
        await expect(page.get_by_text("没有找到已存正文")).to_be_visible()
        await expect(page).to_have_url(re.compile(r"\?scope=history$"))
        assert all(kind in (None, "xhs", "notice") for path, kind in requests if path.endswith("/sources"))

        restoring = True
        await page.goto(PAGE + "?scope=history")
        await expect(page.get_by_label("收藏至")).to_have_value("")
        async with page.expect_response(lambda r: r.url.endswith(BASE + "/items") and r.request.method == "POST"):
            await page.get_by_role("button", name="收藏到信息库").click()
        await page.goto(PAGE)
        await page.get_by_text("粘贴链接添加资料", exact=True).click()
        await page.get_by_label("原文链接", exact=True).fill("https://mp.weixin.qq.com/s/synthetic")
        await expect(page.get_by_label("收藏至")).to_have_value("")
        async with page.expect_response(lambda r: r.url.endswith(BASE + "/links") and r.request.method == "POST"):
            await page.get_by_role("button", name="保存链接").click()
        assert restored == [BASE + "/items", BASE + "/links"]
    finally:
        await context.close()


async def main():
    async with async_playwright() as pw:
        executable = os.environ.get("BAOYAN_CHROMIUM_EXECUTABLE")
        browser = await pw.chromium.launch(
            executable_path=executable,
            channel=None if executable else "chromium",
            chromium_sandbox=sys.platform.startswith("linux"),
        )
        try:
            await check(browser, "succeeded", 1440)
            print("Library summary reaches success and saves a visible folder note at 1440px.")
            await check(browser, "failed", 375)
            print("Library summary outside the recent list reaches failure at 375px.")
            await check_filters(browser)
            print("Library/history filters and both unfiled capture controls send compatible requests at 375px.")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
