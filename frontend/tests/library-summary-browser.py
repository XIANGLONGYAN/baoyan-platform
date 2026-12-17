"""After npm run build, run with the project's Python Playwright + Chromium."""

import asyncio
import json
import os
import re
import sys
from contextlib import ExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

from fastapi import FastAPI, Header
from fastapi.testclient import TestClient
from playwright.async_api import async_playwright, expect

from baoyan.modules.xiaohongshu.library.api import create_router
from baoyan.modules.xiaohongshu.library.store import LibraryStore
from baoyan.web_sources import WebError
from baoyan.modules.information_search import api as search_api
from baoyan.modules.official_notices.store import NoticeStore
from baoyan.modules.xiaohongshu.store import TaskStore


DIST = Path(os.getenv("BAOYAN_FRONTEND_DIST", Path(__file__).resolve().parents[1] / "dist"))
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
        await author.goto(PAGE + "?scope=library")
        await author.get_by_role("checkbox", name="选择资料").check()
        await author.locator("details.favorites-summary > summary").click()
        await author.get_by_role("button", name="开始整理").click()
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
            await viewer.get_by_role("navigation", name="收藏文件夹").get_by_role("button", name="目标学校").click()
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
            await page.goto(PAGE + "?scope=library")
            source = page.get_by_label("来源", exact=True)
            async with page.expect_response(lambda r: BASE + "/items" in r.url and "kind=" + kind in r.url):
                await source.select_option(kind)
            assert parse_qs(urlsplit(page.url).query).get("kind") == [kind]
            await expect(source).to_have_value(kind)
        assert not any(path.endswith("/sources") for path, _ in requests)
        restoring = True
        await page.goto(PAGE + "?scope=library")
        await page.locator(".library-tools").get_by_role("button", name="粘贴链接").click()
        await page.get_by_label("原文链接", exact=True).fill("https://mp.weixin.qq.com/s/synthetic")
        await expect(page.get_by_label("收藏至")).to_have_value("")
        async with page.expect_response(lambda r: r.url.endswith(BASE + "/links") and r.request.method == "POST"):
            await page.get_by_role("button", name="保存链接").click()
        assert restored == [BASE + "/links"]
    finally:
        await context.close()


async def check_search_bookmarks(browser, width):
    context = await browser.new_context(viewport={"width": width, "height": 850})
    phases = []
    sources = ["official", "wechat", "xiaohongshu", "zhihu"]
    search_path = "/web-api/information-search"
    search_page = "/research/unified"
    timestamp = "2026-11-23T10:00:00Z"
    saved_official = dict(
        platform="official", title="已收藏的在线公告",
        url="https://example.edu.cn/notices/one?utm_source=search",
        read_status="readable",
    )
    long_title = "未收藏的在线公告" + "研🔎" * 246
    unsaved_official = dict(
        saved_official, title=long_title, url="https://example.edu.cn/notices/two?year=2026",
        excerpt="招生公告摘要",
    )
    legacy_official = dict(
        unsaved_official, title="历史调研的未存公告" + "研🔎" * 247 + "尾",
        url="https://example.edu.cn/notices/three",
    )
    zhihu_lead = dict(
        platform="zhihu", title="名单检索的待核对线索",
        url="https://www.zhihu.com/question/123/answer/456#source",
        read_status="excerpt_only",
    )
    cached = [
        dict(source=dict(saved_official, title="缓存中的公告", url=saved_official["url"].split("?")[0]),
             saved_item_id="official-item", fetched_at=1795428000),
        dict(source=legacy_official, fetched_at=1795428000),
    ]
    resources = ExitStack()
    library = LibraryStore(Path(resources.enter_context(TemporaryDirectory())) / "library.sqlite3")
    library.init()
    app = FastAPI()
    app.include_router(create_router(library, None, None, lambda: "u1"))
    api = resources.enter_context(TestClient(app))
    resources.enter_context(patch(
        "baoyan.modules.official_notices.reader.direct_read", side_effect=WebError("FIXTURE_UNAVAILABLE"),
    ))

    async def route_request(route):
        path = urlsplit(route.request.url).path
        if path == "/web-api/auth/me":
            value = dict(id="u1", email="one@example.test", display_name="验收", is_verified=True)
        elif path == "/web-api/mentor-discovery/jobs/report-1":
            value = {"status": "succeeded", "result": {"candidates": [
                {"name": "示例导师", "school": "目标学校", "department": "目标学院"},
                {"name": "另一导师", "school": "目标学校", "department": "目标学院"},
            ]}}
        elif path == search_path + "/topic-plan":
            payload = route.request.post_data_json
            scoped = payload.get("discovery_id") == "report-1"
            selected = payload.get("sources")
            phases.append(("plan", selected))
            if payload["query"] in {"测试单来源限制", "留在原渠道的查询"}:
                return await route.fulfill(json=dict(cached=cached, covered=["official"], online=sources, estimates={}))
            value = dict(cached=[] if scoped or selected == sources else cached, covered=[],
                         online=selected or ["zhihu" if scoped else "official"], estimates={})
        elif path == search_path + "/topic-source":
            payload = route.request.post_data_json
            scoped = payload.get("discovery_id") == "report-1"
            selected = payload["sources"]
            phases.append(("source", selected))
            if payload["query"] in {"测试单来源限制", "留在原渠道的查询"}:
                return await route.fulfill(json={"blocks": [{"status": "source_blocked", "sources": [],
                    "points": [], "blocked_sources": ["official", "wechat", "xiaohongshu", "zhihu"]}]})
            if payload["query"] == "测试公开来源协作":
                block = {"status": "no_evidence", "sources": [], "points": [], "blocked_sources": []}
                if selected == ["xiaohongshu"]:
                    block.update(status="source_blocked", blocked_sources=["xiaohongshu"],
                        unavailable_reasons={"xiaohongshu": "login_required"})
                elif selected == ["wechat"]:
                    block.update(status="source_blocked", blocked_sources=["wechat"],
                        unavailable_reasons={"wechat": "verification_required"}, sources=[
                            dict(platform="wechat", title="公众号文章", read_status="verification_required",
                                 url="https://mp.weixin.qq.com/s/fixture"),
                            dict(platform="wechat", title="无链接条目", read_status="unavailable", url=""),
                        ])
                elif selected == ["zhihu"]:
                    block.update(status="source_blocked", blocked_sources=["zhihu"], busy_sources=["zhihu"],
                                 unavailable_reasons={"zhihu": "not_configured"})
                elif selected == ["official"]:
                    block.update(status="evidence", sources=[saved_official])
                return await route.fulfill(json={"blocks": [block]})
            assert payload["sources"] == ["zhihu" if scoped else "official"]
            value = {"blocks": [{
                "status": "no_evidence" if scoped else "evidence",
                "sources": [] if scoped else [saved_official, unsaved_official],
                "unattributed_sources": [zhihu_lead] if scoped else [],
                "points": [], "blocked_sources": [],
            }]}
        elif path == search_path + "/follows":
            value = {"follows": []}
        elif path in (BASE + "/folders", BASE + "/summaries", "/web-api/xhs/tasks"):
            value = []
        elif path in (BASE + "/saved-link", BASE + "/links"):
            response = api.request(
                route.request.method, path + ("?" + urlsplit(route.request.url).query if path.endswith("saved-link") else ""),
                json=route.request.post_data_json if route.request.method == "POST" else None,
            )
            return await route.fulfill(status=response.status_code, json=response.json())
        elif path == BASE + "/items":
            value = {"items": [], "total": 0, "tags": []}
        elif path == BASE + "/items/official-item":
            value = dict(
                id="official-item", kind="official", title=saved_official["title"], active=True,
                revision=1, fetched_at=timestamp, tags=[], note="",
                snapshot=dict(title=saved_official["title"], text="该收藏的固定正文", warnings=[]),
            )
        elif path.startswith("/web-api/"):
            value = {}
        elif path in (search_page, "/research", "/research/library"):
            return await route.fulfill(path=DIST / "index.html")
        elif path.startswith("/assets/"):
            return await route.fulfill(path=DIST / "assets" / Path(path).name)
        else:
            return await route.fulfill(status=404)
        await route.fulfill(json=value)

    try:
        await context.route("**/*", route_request)
        page = await context.new_page()
        await page.goto(ORIGIN + search_page + "?source=")
        await expect(page.get_by_role("heading", name="经验搜集", exact=True)).to_be_visible()
        await expect(page.get_by_text("调研记录", exact=True)).to_be_visible()
        await page.get_by_label("你想了解什么？").fill("目标学校招生材料")
        await page.get_by_role("button", name="开始搜索").click()
        results = page.get_by_role("region", name="检索结果", exact=True)
        saved_card = results.locator(".wechat-result").filter(has_text=saved_official["title"])
        unsaved_card = results.locator(".wechat-result").filter(has_text=unsaved_official["title"])
        await expect(unsaved_card.get_by_role("button", name="收藏", exact=True)).to_be_visible()
        await expect(unsaved_card.get_by_role("link", name="查看已收藏资料")).to_have_count(0)
        await expect(page.get_by_text("缓存中的公告")).to_have_count(0)
        legacy_card = page.get_by_role("region", name="已存资料").locator(".wechat-result")
        assert len(unsaved_official["title"]) == 500 and len(legacy_official["title"]) > 500
        for card, source in ((unsaved_card, unsaved_official), (legacy_card, legacy_official)):
            async with page.expect_response(lambda r: r.url.endswith(BASE + "/links") and r.request.method == "POST") as capture:
                await card.get_by_role("button", name="收藏", exact=True).click()
            response = await capture.value
            assert response.status == 200, await response.text()
            captured = await response.json()
            await expect(card.get_by_role("link", name="查看已收藏资料")).to_have_attribute(
                "href", "/research/library?item=" + captured["id"],
            )
            reopened = LibraryStore(library.path)
            reopened.init()
            item = reopened.get("u1", captured["id"])
            assert item.title == item.snapshot.title == source["title"][:500]
            assert item.url == item.snapshot.url == source["url"]
            assert item.snapshot.preview == source["excerpt"]
            assert not item.snapshot.text and not item.snapshot.text_truncated
            assert item.snapshot_sha256 == item.snapshot.sha256 == captured["snapshot_sha256"]
        link = saved_card.get_by_role("link", name="查看已收藏资料")
        await expect(link).to_have_attribute("href", "/research/library?item=official-item")
        await link.click()
        await expect(page.get_by_text("该收藏的固定正文")).to_be_visible()

        await page.goto(ORIGIN + search_page + "?discovery=report-1&candidate=0")
        await page.get_by_label("检索来源").select_option("zhihu")
        await page.get_by_role("button", name="开始搜索").click()
        leads = page.get_by_role("region", name="待核对知乎线索", exact=True)
        await expect(leads.get_by_role("button", name="收藏", exact=True)).to_be_visible()
        await expect(leads.get_by_role("link", name="查看已收藏资料")).to_have_count(0)
        panel = page.get_by_role("region", name="来源与授权")
        await expect(panel).to_have_count(0)
        await leads.get_by_role("button", name=zhihu_lead["title"], exact=True).click()
        await expect(page.get_by_role("dialog").get_by_role("link", name="打开平台原文")).to_have_attribute("href", zhihu_lead["url"])
        await page.keyboard.press("Escape")

        await page.goto(ORIGIN + search_page + "?q=测试公开来源协作&source=public")
        await expect(page.get_by_label("你想了解什么？")).to_have_value("测试公开来源协作")
        chooser = page.get_by_label("检索来源")
        await expect(chooser).to_have_value("public")
        assert await chooser.locator("option").all_text_contents() == [
            "按问题选择来源", "跨来源搜索", "学校 / 学院官网", "微信公众号", "小红书", "知乎",
        ]
        await page.get_by_role("button", name="开始搜索").click()
        await expect(results.get_by_role("link", name=saved_official["title"])).to_have_attribute("href", saved_official["url"])
        await expect(page.get_by_role("button", name="开始搜索")).to_be_enabled()
        await results.get_by_role("button", name="公众号文章", exact=True).click()
        article_dialog = page.get_by_role("dialog")
        await expect(article_dialog.get_by_role("link", name="打开平台原文")).to_have_attribute("href", "https://mp.weixin.qq.com/s/fixture")
        await expect(article_dialog.get_by_text("原文需要平台验证")).to_have_count(0)
        await page.keyboard.press("Escape")
        await expect(results.get_by_text("无链接条目")).to_have_count(0)
        await expect(panel).to_have_count(0)
        await expect(page.get_by_text(re.compile("需处理|需要登录授权|原文需验证|原文暂不可读|暂时无法读取|采集队列繁忙"))).to_have_count(0)
        await expect(chooser).to_have_value("public")
        assert ("plan", sources) in phases
        assert all(("source", [name]) in phases for name in sources)
        assert ("source", ["qq"]) not in phases
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        platform_names = dict(official="学校 / 学院官网", wechat="微信公众号",
            xiaohongshu="小红书", zhihu="知乎")
        for selected in platform_names:
            start = len(phases)
            await chooser.select_option(selected)
            assert parse_qs(urlsplit(page.url).query)["source"] == [selected]
            await page.reload()
            await expect(chooser).to_have_value(selected)
            await page.get_by_label("你想了解什么？").fill("测试单来源限制")
            await page.get_by_role("button", name="开始搜索").click()
            if selected == "official":
                await expect(page.get_by_role("region", name="已存资料")).to_be_visible()
            else:
                await expect(page.get_by_text("暂无相关资料。", exact=True)).to_be_visible()
            await expect(panel).to_have_count(0)
            assert phases[start:] == [("plan", [selected]), ("source", [selected])]

        start = len(phases)
        await page.goto(ORIGIN + search_page + "?source=qq&mode=research&q=留在原渠道的查询")
        chooser = page.get_by_label("检索来源")
        await expect(chooser).to_have_value("retired")
        await expect(page.get_by_text("微信QQ", exact=False)).to_have_count(0)
        await page.get_by_role("button", name="开始搜索").click()
        await expect(page.get_by_text("此链接指定的检索来源已下线，请重新选择来源后搜索。")).to_be_visible()
        assert len(phases) == start
        await chooser.select_option("wechat")
        await page.get_by_role("button", name="开始搜索").click()
        await expect(page.get_by_text("暂无相关资料。", exact=True)).to_be_visible()
        assert phases[start:] == [("plan", ["wechat"]), ("source", ["wechat"])]
    finally:
        await context.close()
        resources.close()


async def check_xhs_clues(browser, width):
    context = await browser.new_context(
        viewport={"width": width, "height": 850}, permissions=["clipboard-read", "clipboard-write"],
    )
    original = "https://www.xiaohongshu.com/explore/"
    titles = ["平台有摘要", "平台仅标题", "未命名笔记", "平台可读正文", "手工补录收藏", "从个人浏览器保存的收藏"]
    links = [original + str(n) * 24 for n in range(1, 7)]
    for i in (2, 3):
        links[i] += "?xsec_token=browser_fixture&xsec_source=pc_feed"
    private_warnings = {4: "用户补充的正文", 5: "个人浏览器读取的正文"}
    warning = "小红书平台标题，正文未读取"

    async def route_request(route):
        path = urlsplit(route.request.url).path
        if path == "/web-api/auth/me":
            value = dict(id="u1", email="one@example.test", display_name="验收", is_verified=True)
        elif path == "/web-api/information-search/topic-plan" and route.request.post_data_json["query"] == "私人资料":
            value = dict(cached=[
                dict(source=dict(platform="xiaohongshu", title=titles[i], url=links[i], read_status="excerpt_only",
                    excerpt="我的已有私人正文"), saved_item_id=str(i), user_supplied_text=True, fetched_at=1795428000)
                for i in (4, 5)
            ], covered=[], online=[], estimates={})
        elif path == "/web-api/information-search/topic-plan":
            value = dict(cached=[dict(source=dict(platform="xiaohongshu", title="不算命中的旧标题",
                url=links[0], read_status="excerpt_only"), fetched_at=1795428000)],
                covered=[], online=["xiaohongshu"], estimates={})
        elif path == "/web-api/information-search/topic-source":
            sources = [
                dict(platform="xiaohongshu", title=title, url=url,
                     read_status="readable" if i == 3 else "excerpt_only",
                     excerpt="平台摘要文本" if i == 0 else "已读取的正文摘要" if i == 3 else "")
                for i, (title, url) in enumerate(zip(titles[:4], links[:4]))
            ]
            value = {"blocks": [{
                "blocked_sources": [], "points": [], "status": "evidence", "sources": sources,
            }]}
        elif path.startswith(BASE + "/items/"):
            i = int(path[-1])
            body = "我的已有私人正文" if i in (4, 5) else "已经核验并入库的正文" if i == 3 else ""
            value = dict(
                id=str(i), kind="xhs", title=titles[i] if i != 2 else links[i], active=True,
                url=links[i], revision=1, fetched_at="2026-11-23T10:00:00Z", tags=[], note="",
                snapshot=dict(title=titles[i], text=body,
                    warnings=[private_warnings[i]] if i in private_warnings else [warning] if i == 1 else []),
            )
        elif path in (BASE + "/folders", BASE + "/summaries", "/web-api/xhs/tasks"):
            value = []
        elif path == BASE + "/items":
            value = {"items": [], "total": 0, "tags": []}
        elif path == "/web-api/xhs/tasks/task-clues":
            date = "2026-11-23T10:00:00Z"
            value = dict(id="task-clues",status="partial",created_at=date,
                error=dict(code="LOGIN_REQUIRED", message="正文未读取"),
                request=dict(mode="collect", keywords=["面经"], limits={"max_notes": 5}),
                result=dict(counts=dict(searches=1, notes_read=1), sources=[
                    dict(note_id=str(i+1)*24, title=title, source_url=url, fetched_at=date,
                         detail_read=i==3, text="采集返回的正文" if i==3 else "未经证实的旧字段")
                    for i,(title,url) in enumerate(zip(titles[:4],links[:4]))
                ]))
        elif path.startswith("/web-api/"):
            value = {}
        elif path in ("/research/unified", "/research/library", "/research/task-clues"):
            return await route.fulfill(path=DIST / "index.html")
        elif path.startswith("/assets/"):
            return await route.fulfill(path=DIST / "assets" / Path(path).name)
        else:
            return await route.fulfill(status=404)
        await route.fulfill(json=value)

    try:
        await context.route("**/*", route_request)
        page = await context.new_page()
        await page.goto(ORIGIN + "/research/unified?source=")
        await page.get_by_label("想了解什么？").fill("面试经验")
        await page.get_by_label("检索来源").select_option("xiaohongshu")
        await page.get_by_role("button", name="开始搜索").click()
        results = page.get_by_role("region", name="检索结果", exact=True)
        cards = results.locator(".wechat-result")
        await expect(cards).to_have_count(4)
        await expect(page.get_by_role("region", name="已存资料")).to_have_count(0)
        await expect(page.get_by_text("不算命中的旧标题")).to_have_count(0)
        await expect(cards.nth(0).get_by_text("平台摘要文本", exact=True)).to_be_visible()
        await cards.nth(0).locator('h4 button').click()
        dialog = page.get_by_role('dialog')
        await expect(dialog.get_by_text('来源摘要', exact=True)).to_be_visible()
        await expect(dialog.get_by_text('平台摘要文本', exact=True)).to_be_visible()
        await page.keyboard.press('Escape')
        await cards.nth(1).locator('h4 button').click()
        await expect(dialog.get_by_text('暂无已读取正文', exact=True)).to_have_count(0)
        await dialog.get_by_role('button', name='复制标题').click()
        assert await page.evaluate("navigator.clipboard.readText()") == titles[1]
        await page.keyboard.press('Escape')
        await cards.nth(2).locator('h4 button').click()
        await expect(dialog.get_by_role('button', name='复制标题')).to_have_count(0)
        await expect(dialog.get_by_role('link', name='打开小红书原文')).to_have_attribute('href', links[2])
        await page.keyboard.press('Escape')
        await expect(cards.nth(3).get_by_role("button", name="收藏")).to_be_visible()
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth")

        for i in (1, 2, 3):
            await page.goto(PAGE + "?item=" + str(i))
            await expect(page.get_by_role("link", name="打开原文")).to_have_attribute("href", links[i])
            if i == 1:
                await page.get_by_role("button", name="阅读笔记").click()
                await page.get_by_role("dialog").get_by_role("button", name="复制标题").click()
                assert await page.evaluate("navigator.clipboard.readText()") == titles[i]
            elif i == 2:
                await expect(page.get_by_role("button", name="复制标题")).to_have_count(0)
                await expect(page.get_by_role("button", name="复制标题")).to_have_count(0)
            else:
                await expect(page.get_by_text("已经核验并入库的正文", exact=True)).to_be_visible()
                await expect(page.get_by_text("正文未读取", exact=False)).to_have_count(0)
            await expect(page.get_by_role("img", name=re.compile("二维码"))).to_have_count(0)

        await page.goto(ORIGIN + "/research/task-clues")
        await expect(page.get_by_text("已搜索 1 次，已读取 1 篇正文", exact=True)).to_be_visible()
        await expect(page.get_by_text("已保留本次搜索的候选线索与原链接，正文暂未读取。")).to_be_visible()
        await expect(page.get_by_text("完成扫码登录", exact=False)).to_have_count(0)
        await expect(page.get_by_role("button", name="复制标题")).to_have_count(2)
        await page.get_by_label("只看已读正文").check()
        await expect(page.locator(".xhs-source")).to_have_count(1)
        await expect(page.locator(".xhs-source-link")).to_have_attribute("href", links[3])
        await page.get_by_text("查看采集内容").click()
        await expect(page.get_by_role("region", name="笔记正文")).to_have_text("采集返回的正文")
        await expect(page.get_by_text("未经证实的旧字段")).to_have_count(0)

        for i in (4, 5):
            await page.goto(ORIGIN + "/research/unified?source=")
            await page.get_by_label("想了解什么？").fill("私人资料")
            await page.get_by_label("检索来源").select_option("xiaohongshu")
            await page.get_by_role("button", name="开始搜索").click()
            saved = page.get_by_role("region", name="已存资料")
            card = saved.locator(".wechat-result").filter(has=page.get_by_role("heading", name=titles[i]))
            await expect(card.get_by_text("我的已有私人正文", exact=True)).to_be_visible()
            await expect(card.get_by_text("来源摘要", exact=False)).to_have_count(0)
            await expect(card.get_by_text("个人收藏正文", exact=False)).to_be_visible()
            action = card.get_by_role("link", name="查看已收藏资料")
            await expect(action).to_have_attribute("href", "/research/library?item=" + str(i))
            await action.click()
            await expect(page.get_by_text(private_warnings[i], exact=True)).to_be_visible()
    finally:
        await context.close()


async def check_library_actions(browser, width):
    context = await browser.new_context(viewport={"width": width, "height": 850})
    with TemporaryDirectory() as tmp:
        store = LibraryStore(Path(tmp) / "library.sqlite3")
        store.init()
        app = FastAPI()
        def owner(x_test_owner: str = Header(default="u1")):
            return x_test_owner

        app.include_router(create_router(store, None, None, owner))
        tasks = TaskStore(Path(tmp) / "tasks.db")
        notices = NoticeStore(Path(tmp) / "notices.db")
        notices.init()
        app.include_router(search_api.create_router(Path(tmp) / "messages.db", None, owner,
                                                    source_stores=(tasks, notices, store)))
        plans, requests = [], []
        source = search_api.Source(title="往届面试经验", platform="zhihu",
                                   url="https://www.zhihu.com/question/1/answer/2",
                                   excerpt="往届申请人的面试记录", read_status="excerpt_only")
        def block(items):
            return search_api.SearchBlock(status="evidence" if items else "no_evidence",
                                          sources=items, points=[], blocked_sources=[])
        async def source_results(owner, message_path, xhs_search, query, mentor, platforms, **kwargs):
            return block([source.model_copy(update={"title":"新找到的申请经验"})] if "zhihu" in platforms else [])

        with TestClient(app) as api, patch("baoyan.modules.information_search.experience.build_block",
                                           return_value=block([source])) as candidates, patch.object(search_api,"build_block",source_results):
            created, release = asyncio.Event(), asyncio.Event()

            async def route_request(route):
                url = urlsplit(route.request.url)
                endpoint = url.path.removeprefix("/web-api/information-search/")
                if endpoint in ("experience-recommendations", "topic-plan", "topic-source"):
                    requests.append((endpoint, route.request.post_data_json))
                if endpoint == "topic-plan":
                    assert route.request.post_data_json["exclude_saved"] is True
                    plans.append(route.request.post_data_json["query"])
                if url.path.startswith((BASE + "/", "/web-api/information-search/")):
                    response = api.request(route.request.method, url.path + "?" + url.query,
                                           content=route.request.post_data,
                                           headers={"Content-Type": "application/json"})
                    if (url.path == BASE + "/folders" and route.request.method == "POST"
                            and route.request.post_data_json["name"] == "稍后返回"):
                        assert response.is_success
                        created.set()
                        await asyncio.wait_for(release.wait(), 15)
                    return await route.fulfill(status=response.status_code, body=response.content,
                                               content_type="application/json")
                if url.path == "/web-api/auth/me":
                    return await route.fulfill(json={"id":"u1", "email":"one@example.test",
                                                     "display_name":"验收", "is_verified":True})
                if url.path.startswith("/web-api/"):
                    return await route.fulfill(json=[])
                if url.path.startswith("/assets/"):
                    return await route.fulfill(path=DIST / url.path.lstrip("/"))
                return await route.fulfill(path=DIST / "index.html")

            await context.route("**/*", route_request)
            page = await context.new_page()
            await page.goto(PAGE)
            dialog = page.get_by_role("dialog")
            create = page.get_by_role("button", name="新建文件夹")
            empty = page.locator(".information-empty").get_by_role("button", name="粘贴链接")
            await empty.click()
            await expect(dialog.get_by_label("原文链接")).to_be_focused()
            await page.keyboard.press("Escape")
            await expect(empty).to_be_focused()

            async def screenshot(name):
                if directory := os.environ.get("BAOYAN_LIBRARY_SCREENSHOTS"):
                    await page.screenshot(path=Path(directory) / f"{width}-{name}.png")

            await screenshot("toolbar")
            await create.click()
            name = dialog.get_by_label("文件夹名称")
            await expect(name).to_be_focused()
            await name.fill("厦大夏令营")
            await screenshot("folder")
            await name.press("Enter")
            await expect(dialog).to_have_count(0)
            await expect(page.get_by_role("navigation", name="收藏文件夹").get_by_role("button", name="厦大夏令营")).to_have_attribute("aria-current", "page")
            folder_url = page.url
            folder_id = parse_qs(urlsplit(folder_url).query)["folder"][0]
            assert api.get(BASE + "/folders/" + folder_id + "/notes", headers={"x-test-owner":"u2"}).status_code == 404

            await page.route("**" + BASE + "/folders", lambda route: route.fulfill(
                status=503, json={"detail": "temporary failure"}), times=1)
            await create.click()
            await name.fill("厦大夏令营")
            await name.press("Enter")
            await expect(dialog.get_by_role("alert")).to_be_visible()
            await expect(name).to_have_value("厦大夏令营")
            await page.keyboard.press("Escape")
            await expect(create).to_be_focused()
            await create.click()
            await name.fill("稍后返回")
            await name.press("Enter")
            await asyncio.wait_for(created.wait(), 5)
            await page.keyboard.press("Escape")
            await page.locator(".library-tools").get_by_role("button", name="粘贴链接").click()
            address = dialog.get_by_label("原文链接")
            await address.fill("https://mp.weixin.qq.com/s/library-dialog-example")
            await dialog.get_by_label("标题（可选）").fill("夏令营报名资料")
            await dialog.get_by_label("可取得的原文").fill("请准备个人简历和成绩单。")
            release.set()
            folders = page.get_by_role("navigation", name="收藏文件夹")
            await expect(folders.get_by_role("button", name="稍后返回")).to_have_count(1)
            await expect(folders.get_by_role("button", name="厦大夏令营")).to_have_attribute("aria-current", "page")
            await expect(address).to_have_value("https://mp.weixin.qq.com/s/library-dialog-example")
            await expect(dialog.get_by_label("标题（可选）")).to_have_value("夏令营报名资料")
            await expect(dialog.get_by_label("可取得的原文")).to_have_value("请准备个人简历和成绩单。")
            await expect(dialog.get_by_label("收藏至").locator("option:checked")).to_have_text("厦大夏令营")
            await screenshot("link")
            await dialog.get_by_role("button", name="保存链接").click()
            await dialog.get_by_role("link", name="查看已收藏资料").click()
            await page.reload()
            await expect(page.get_by_text("请准备个人简历和成绩单。", exact=True).last).to_be_visible()
            await page.get_by_role("navigation", name="收藏文件夹").get_by_role("button", name="厦大夏令营").click()
            await expect(page.get_by_role("link", name="夏令营报名资料", exact=True)).to_be_visible()
    await context.close()


async def check_account_switch(browser):
    """User A selects favorites, then this tab learns the session is user B.

    B must not see A's titles or selection counts, and an organize request
    started by B must not carry A's ids. Drafts stay on baoyan.information-picks.<userId>.
    """
    context = await browser.new_context(viewport={"width": 1440, "height": 850})
    users = {
        "a": dict(id="account-a", email="a@example.test", display_name="甲同学", is_verified=True),
        "b": dict(id="account-b", email="b@example.test", display_name="乙同学", is_verified=True),
    }
    current = {"who": "a"}
    a_items = [
        dict(id="11111111-1111-4111-8111-111111111111", title="甲同学未公开的收藏",
             snapshot_sha256="a" * 64, active=True, tags=[], kind="official",
             fetched_at="2026-11-23T10:00:00Z", excerpt="甲的摘录"),
        dict(id="22222222-2222-4222-8222-222222222222", title="甲同学的第二份资料",
             snapshot_sha256="b" * 64, active=True, tags=[], kind="wechat",
             fetched_at="2026-11-23T10:00:00Z", excerpt="甲的另一摘录"),
    ]
    b_item = dict(id="33333333-3333-4333-8333-333333333333", title="乙同学的资料",
                  snapshot_sha256="c" * 64, active=True, tags=[], kind="zhihu",
                  fetched_at="2026-11-23T11:00:00Z", excerpt="乙的摘录")
    a_ids = {row["id"] for row in a_items}
    a_titles = [row["title"] for row in a_items]
    organize = []

    def catalog(owner):
        rows = a_items if owner == users["a"]["id"] else [b_item]
        return {"items": rows, "total": len(rows), "tags": []}

    async def route_request(route):
        path = urlsplit(route.request.url).path
        method = route.request.method
        if path == "/web-api/auth/me":
            value = users[current["who"]]
        elif path == BASE + "/items":
            owner = route.request.headers.get("x-workspace-user") or users[current["who"]]["id"]
            value = catalog(owner)
        elif path == BASE + "/summaries" and method == "POST":
            body = route.request.post_data_json
            organize.append({
                "user": route.request.headers.get("x-workspace-user"),
                "body": body,
            })
            chosen = body["items"][0]["id"] if body.get("items") else b_item["id"]
            source = b_item if chosen == b_item["id"] else a_items[0]
            value = dict(
                id="44444444-4444-4444-8444-444444444444",
                status="succeeded",
                title=body.get("title") or "资料整理",
                question=body.get("question") or "",
                model_requests=1,
                total_tokens=0,
                created_at="2026-11-23T12:00:00Z",
                source_ids=[source["id"]],
                sources=[dict(title=source["title"], text="固定正文", url="https://example.edu.cn/a",
                              fetched_at=source["fetched_at"])],
                result={"paragraphs": []},
            )
        elif path in (BASE + "/summaries", BASE + "/folders", "/web-api/xhs/tasks"):
            value = []
        elif path == BASE + "/capabilities":
            value = {"model_configured": True}
        elif path.startswith("/web-api/"):
            value = {}
        elif path == "/research/library":
            return await route.fulfill(path=DIST / "index.html")
        elif path.startswith("/assets/"):
            return await route.fulfill(path=DIST / "assets" / Path(path).name)
        else:
            return await route.fulfill(status=404)
        await route.fulfill(json=value)

    async def stored_picks(page):
        return await page.evaluate("""() => {
          const rows = {};
          for (let index = 0; index < sessionStorage.length; index++) {
            const key = sessionStorage.key(index);
            if (key && key.startsWith('baoyan.information-picks')) rows[key] = sessionStorage.getItem(key);
          }
          return rows;
        }""")

    def leaked(blob):
        return [secret for secret in (*a_ids, *a_titles) if secret in blob]

    try:
        await context.route("**/*", route_request)
        page = await context.new_page()
        await page.goto(PAGE + "?scope=library")
        await expect(page.locator(".account-chip")).to_have_attribute("aria-label", "账号：a")
        rows = page.locator(".information-list li")
        await expect(rows).to_have_count(2)
        await rows.nth(0).get_by_role("checkbox", name="选择资料").check()
        await rows.nth(1).get_by_role("checkbox", name="选择资料").check()
        summary = page.locator("details.favorites-summary > summary")
        await expect(summary).to_contain_text("已选 2 条")
        if not await page.locator("details.favorites-summary[open]").count():
            await summary.click()
        await expect(page.locator(".information-summary").get_by_role("status").first).to_contain_text(
            "已选2份：甲同学未公开的收藏、甲同学的第二份资料"
        )
        await expect(page.locator(".filing-bar").get_by_role("button", name="移到文件夹")).to_be_visible()
        await page.wait_for_function(
            """(id) => {
              const raw = sessionStorage.getItem('baoyan.information-picks.account-a') || '';
              return raw.includes(id) && sessionStorage.getItem('baoyan.information-picks') === null;
            }""",
            arg=a_items[1]["id"],
        )
        drafts = await stored_picks(page)
        assert set(drafts) == {"baoyan.information-picks.account-a"}
        saved = json.loads(drafts["baoyan.information-picks.account-a"])
        assert [row["id"] for row in saved] == [row["id"] for row in a_items]
        assert b_item["id"] not in drafts["baoyan.information-picks.account-a"]

        current["who"] = "b"
        async with page.expect_response(lambda response: urlsplit(response.url).path == "/web-api/auth/me") as switched:
            await page.evaluate("() => window.dispatchEvent(new Event('focus'))")
        assert (await (await switched.value).json())["id"] == users["b"]["id"]
        await expect(page.locator(".account-chip")).to_have_attribute("aria-label", "账号：b")
        await expect(page.get_by_role("link", name="乙同学的资料", exact=True)).to_be_visible()
        for title in a_titles:
            await expect(page.get_by_text(title)).to_have_count(0)
        await expect(summary).to_have_text("整理与笔记")
        await expect(page.locator(".filing-bar").get_by_role("button", name="移到文件夹")).to_have_count(0)
        panel = await page.locator("details.favorites-summary").text_content()
        assert panel is not None and "已选0份" in panel
        assert "已选 2 条" not in panel and "已选2份" not in panel
        assert leaked(panel) == []
        drafts = await stored_picks(page)
        assert leaked(json.dumps(drafts, ensure_ascii=False)) == []
        assert "baoyan.information-picks" not in drafts
        assert organize == []

        await page.locator(".information-list li").get_by_role("checkbox", name="选择资料").check()
        await expect(summary).to_contain_text("已选 1 条")
        if not await page.locator("details.favorites-summary[open]").count():
            await summary.click()
        await expect(page.locator(".information-summary").get_by_role("status").first).to_contain_text(
            "已选1份：乙同学的资料"
        )
        for title in a_titles:
            await expect(page.get_by_text(title)).to_have_count(0)
        async with page.expect_request(
            lambda request: request.method == "POST" and urlsplit(request.url).path == BASE + "/summaries"
        ) as captured:
            await page.get_by_role("button", name="开始整理").click()
        request = await captured.value
        body = request.post_data_json
        assert request.headers.get("x-workspace-user") == users["b"]["id"]
        assert [item["id"] for item in body["items"]] == [b_item["id"]]
        assert leaked(json.dumps(body, ensure_ascii=False)) == []
        assert len(organize) == 1
        assert organize[0]["body"]["items"] == body["items"]
        drafts = await stored_picks(page)
        assert set(drafts) == {"baoyan.information-picks.account-b"}
        own = json.loads(drafts["baoyan.information-picks.account-b"])
        assert [row["id"] for row in own] == [b_item["id"]]
        assert leaked(json.dumps(drafts, ensure_ascii=False)) == []
    finally:
        await context.close()


async def check_list_states(browser, width):
    context = await browser.new_context(viewport={"width": width, "height": 850})
    await context.add_init_script("localStorage.setItem('digest-setup:u1', 'done')")
    released = asyncio.Event()
    fail = True
    library_total = 0

    async def serve(route):
        path = urlsplit(route.request.url).path
        if path == "/web-api/auth/me":
            value = dict(id="u1", email="one@example.test", is_verified=True)
        elif path in (BASE + "/items", "/web-api/information-messages/alerts"):
            await released.wait()
            if fail:
                return await route.fulfill(status=503, json={"detail": "读取失败"})
            items = [dict(id="current-item", active=True, title="上一次读取的收藏", tags=[],
                          kind="official", fetched_at="2026-11-29T00:00:00Z", snapshot_sha256="hash")]
            if path == BASE + "/items":
                value = dict(items=items[:library_total], total=library_total, tags=[])
            else:
                value = dict(items=[], total=0, tags=[])
        elif path == "/web-api/information-messages/sources":
            value = dict(subscriptions=[], suggestions=[])
        elif path == "/web-api/notices/following":
            value = dict(targets=[])
        elif path in ("/web-api/notices/following/feed", "/web-api/notices/platform"):
            value = dict(items=[])
        elif path == "/web-api/information-search/follows":
            # A malformed list must not take down the entire messages view.
            value = [] if fail else dict(follows=[], accounts=[])
        elif path.startswith("/web-api/"):
            value = []
        else:
            asset = DIST / path.lstrip("/")
            return await route.fulfill(path=asset if asset.is_file() else DIST / "index.html")
        await route.fulfill(json=value)

    await context.route(ORIGIN + "/**", serve)
    page = await context.new_page()
    try:
        await page.goto(PAGE)
        await expect(page.get_by_text("正在读取资料…", exact=True)).to_be_visible()
        released.set()
        await expect(page.get_by_role("button", name="重试", exact=True)).to_be_visible(timeout=15000)
        await expect(page.get_by_text("共0条收藏记录", exact=True)).to_have_count(0)
        fail = False
        await page.get_by_role("button", name="重试", exact=True).click()
        await expect(page.get_by_text("共0条收藏记录", exact=True)).to_be_visible()
        empty_state = page.get_by_role("heading", name="这里还没有收藏")
        await expect(empty_state).to_be_visible()

        fail = True
        await page.evaluate("window.dispatchEvent(new Event('visibilitychange'))")
        retry = page.get_by_role("button", name="重试", exact=True)
        await expect(retry).to_be_visible(timeout=15000)
        await expect(page.get_by_text("共0条收藏记录", exact=True)).to_have_count(0)
        await expect(empty_state).to_have_count(0)

        library_total = 1
        fail = False
        await retry.click()
        count = page.get_by_text("共1条收藏记录", exact=True)
        saved = page.get_by_role("link", name="上一次读取的收藏", exact=True)
        await expect(count).to_be_visible()
        await expect(saved).to_be_visible()

        fail = True
        await page.evaluate("window.dispatchEvent(new Event('visibilitychange'))")
        await expect(retry).to_be_visible(timeout=15000)
        await expect(count).to_have_count(0)
        await expect(saved).to_have_count(0)

        fail = False
        await retry.click()
        await expect(count).to_be_visible()
        await expect(saved).to_be_visible()

        released.clear()
        fail = True
        await page.goto(ORIGIN + "/research/messages?digest=messages&tools=wechat")
        await expect(page.get_by_text("正在读取消息…", exact=True)).to_be_visible()
        await expect(page.get_by_text("暂无消息。", exact=True)).to_have_count(0)
        released.set()
        await expect(page.get_by_text("部分消息读取失败，请刷新。", exact=True)).to_be_visible(timeout=15000)
        await page.get_by_role("button", name="管理定时关注", exact=True).click()
        dialog = page.get_by_role("dialog", name="管理定时关注")
        retry_follows = dialog.get_by_role("button", name="重试读取关注列表", exact=True)
        await expect(retry_follows).to_be_visible(timeout=15000)
        await expect(page.get_by_text("暂无消息。", exact=True)).to_have_count(0)
        fail = False
        await retry_follows.click()
        await expect(retry_follows).to_have_count(0)
        await expect(dialog.get_by_role("button", name="搜索并关注", exact=True)).to_be_visible()
        await dialog.get_by_role("button", name="关闭", exact=True).click()
        await page.get_by_role("button", name="刷新消息", exact=True).click()
        await expect(page.get_by_text("暂无消息。", exact=True)).to_be_visible()
        await page.get_by_role("checkbox", name="只看未读", exact=True).check()
        await expect(page.get_by_text("没有符合当前筛选条件的消息。", exact=True)).to_be_visible()
    finally:
        released.set()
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
            print("Private library source filters and unfiled link capture send compatible requests at 375px.")
            await check_account_switch(browser)
            print("Switching accounts hides the previous selection and keeps its ids out of the next organize request.")
            for width in (1440, 375):
                await check_list_states(browser, width)
                await check_library_actions(browser, width)
                await check_search_bookmarks(browser, width)
                await check_xhs_clues(browser, width)
            print("XHS candidate sources retain reliable titles, optional attributed previews and available links.")
            print("Saved results open their fixed text; long-title result saves through the library API and survives reopen.")
        finally:
            await browser.close()


if __name__ == "__main__":
    asyncio.run(main())
