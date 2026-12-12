"""Exercise the authenticated workspace against stateful, isolated API fixtures."""
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright
from reading_outreach_browser import SITE, fixture


def verify(browser, width):
    page = browser.new_page(viewport={"width": width, "height": 900}, locale="zh-CN", reduced_motion="reduce")
    school = "【示例】杭州电子科技大学"
    projects = [
        {"id": "project-one", "revision": 1, "data": {"school": school, "department": "计算机科学与技术学院", "checklist": [{"id": "cv", "title": "上传成绩单", "done": False}]}},
        {"id": "project-two", "revision": 3, "data": {"school": "【示例】复旦大学", "checklist": [{"id": "cv", "title": "上传成绩单", "done": False}]}},
    ]
    deadline = {"id": "deadline-one", "project_id": "project-one", "title": school, "due_at": "2026-12-16T10:00:00Z", "kind": "application", "dismissed": False}
    task = {"id": "task-one", "revision": 2, "data": {"title": "核对面试材料", "state": "open", "due_day": "2026-12-19"}}
    today = {"date": "2026-12-12", "next_reset_at": "2099-12-13T00:00:00+08:00", "card": None, "total_days": 0, "streak_days": 0}
    problems = []
    page.on("pageerror", lambda error: problems.append(str(error)))

    def routes(method, path, query, body):
        if path == "/applications/projects":
            return {"items": projects, "total": len(projects)}
        if method == "GET" and path in ("/applications/projects/project-one", "/applications/projects/project-two"):
            return next(project for project in projects if path.endswith("/" + project["id"]))
        if path == "/applications/reminders":
            return {"items": [deadline, deadline]}
        if path.startswith("/applications/reminders/deadline-one/") and method == "POST":
            deadline["dismissed"] = path.endswith("/dismiss")
            return {}
        if path == "/applications/tasks":
            return {"items": [task], "total": 1}
        if method == "PATCH" and path == "/applications/tasks/task-one":
            assert body["expected_revision"] == task["revision"]
            task.update(data=body["data"], revision=task["revision"] + 1)
            return task
        if method == "PATCH" and path == "/applications/projects/project-two":
            assert body["expected_revision"] == projects[1]["revision"]
            projects[1].update(data=body["data"], revision=projects[1]["revision"] + 1)
            return projects[1]
        if path in ("/daily-checkin", "/daily-checkin/today"):
            if method == "POST":
                today.update(card={"fortune": "小吉", "message": "今日宜仔细核对", "good": [{"id": "1", "title": "准备", "reason": "列出待办"}],
                    "bad": [{"id": "2", "title": "熬夜", "reason": "规律作息"}]}, total_days=1, streak_days=1)
            return today
        return None

    fixture(page, routes)
    page.goto(SITE + "/workspace")
    expect(page.get_by_role("heading", level=1)).to_have_text("今天，把眼前的一件事做好。")
    inbox = page.get_by_role("region", name="消息中心")
    expect(inbox.get_by_text("4 条待处理")).to_be_visible()
    expect(inbox.get_by_role("listitem")).to_have_count(4)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    proof = Path(os.environ.get("BAOYAN_UI_PROOF_ROOT") or os.environ["TMPDIR"])
    page.screenshot(path=proof / f"workspace-messages-{width}.png", full_page=True)
    for source, target in (("院校公告", "/notices"), ("经验与信息", "/research")):
        page.get_by_role("button", name=source).click()
        page.get_by_label("搜索内容").fill("  软件&研究  ")
        with page.expect_request(lambda request: "/web-api/" in request.url):
            page.get_by_role("search").get_by_role("button", name="搜索", exact=True).click()
        dest = urlsplit(page.url)
        assert dest.path == target and parse_qs(dest.query) == {"q": ["软件&研究"]}, dest
        page.goto(SITE + "/workspace")
    inbox.get_by_role("button", name="截止", exact=True).click()
    expect(inbox.get_by_role("listitem")).to_have_count(1)
    inbox.get_by_role("link").click()
    expect(page.get_by_role("heading", name="材料准备")).to_be_visible()
    page.goto(SITE + "/workspace")
    inbox.get_by_role("button", name="截止", exact=True).click()
    inbox.get_by_role("button", name="完成", exact=False).click()
    expect(inbox.get_by_text("3 条待处理")).to_be_visible()
    inbox.get_by_role("button", name="恢复", exact=False).click()
    expect(inbox.get_by_text("4 条待处理")).to_be_visible()
    inbox.get_by_role("button", name="待办", exact=True).click()
    fudan = inbox.get_by_role("listitem").filter(has_text="复旦大学")
    fudan.get_by_role("link").click()
    expect(page.get_by_role("textbox", name="材料名称")).to_have_value("上传成绩单")
    page.goto(SITE + "/workspace")
    inbox.get_by_role("button", name="待办", exact=True).click()
    fudan.get_by_role("button", name="完成", exact=False).click()
    expect(fudan.get_by_role("button", name="恢复", exact=False)).to_be_enabled()
    assert not projects[0]["data"]["checklist"][0]["done"]
    assert projects[1]["data"]["checklist"][0]["done"]
    inbox.get_by_role("button", name="完成核对面试材料").click()
    expect(inbox.get_by_role("button", name="恢复核对面试材料")).to_be_enabled()
    inbox.get_by_role("button", name="恢复核对面试材料").click()
    expect(inbox.get_by_role("button", name="完成核对面试材料")).to_be_enabled()
    page.get_by_role("button", name="打卡抽签").click()
    expect(page.get_by_text("宜 · 准备")).to_be_visible()
    page.reload()
    expect(page.get_by_role("heading", name="小吉")).to_be_visible()
    page.route("**/web-api/applications/reminders?*", lambda route: route.fulfill(status=503, json={"error": "unavailable"}))
    page.reload()
    retry = inbox.get_by_role("button", name="重新读取申请截止和提醒")
    expect(retry).to_be_visible()
    expect(inbox.get_by_role("link", name="核对面试材料")).to_be_visible()
    page.unroute("**/web-api/applications/reminders?*")
    retry.click()
    expect(inbox.get_by_text("3 条待处理")).to_be_visible()
    assert not problems, problems
    page.context.close()
    print(f"{width}px workspace actions, search, fortune, partial failure and recovery: PASS", flush=True)


def verify_paginated_inbox(browser):
    page = browser.new_page(reduced_motion="reduce")
    records = {
        "/applications/projects": [{"id": f"p{i}", "data": {"school": f"示例院校{i}"}} for i in range(101)],
        "/applications/tasks": [{"id": f"t{i}", "data": {"title": f"事项{i}", "state": "open"}} for i in range(101)],
    }
    records["/applications/tasks"][-1]["data"].update(project_id="p100", due_day="2026-12-15")
    offsets = {path: [] for path in records}

    def routes(method, path, query, body):
        if path in records:
            offset, limit = int(query["offset"][0]), int(query["limit"][0])
            offsets[path].append(offset)
            items = records[path]
            return {"items": items[offset:offset + limit], "total": len(items)}
        if path == "/applications/reminders":
            return {"items": []}
        if path == "/daily-checkin/today":
            return {"date": "2026-12-12", "next_reset_at": "2099-12-12T16:00:00Z", "card": None,
                    "total_days": 0, "streak_days": 0}
        return None

    fixture(page, routes)
    page.goto(SITE + "/workspace")
    inbox = page.locator(".workspace-inbox")
    expect(inbox.get_by_text("101 条待处理")).to_be_visible()
    expect(inbox.get_by_role("listitem").first).to_contain_text("事项100")
    expect(inbox.get_by_role("listitem").first).to_contain_text("示例院校100")
    assert all(values == [0, 100] for values in offsets.values()), offsets
    page.context.close()


if __name__ == "__main__":
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get("BAOYAN_CHROMIUM_EXECUTABLE"), args=["--no-sandbox"])
        for width in (1440, 390):
            verify(browser, width)
        verify_paginated_inbox(browser)
        browser.close()
