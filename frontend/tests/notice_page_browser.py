"""Run the built announcement page against an isolated application and SQLite."""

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
import uvicorn
from playwright.sync_api import expect, sync_playwright

from baoyan.accounts import AccountSettings
from baoyan.modules.information_search import official
from baoyan.modules.official_notices import service
from baoyan.modules.official_notices.store import NoticeStore
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from baoyan.web_sources import WebError

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_official_notices as fixture
import test_web

PROOF = Path(os.environ.get("BAOYAN_NOTICE_PROOF") or ROOT / "var/notice-page-proof")
SEARCH = "/web-api/information-search/search"
JOBS = "/web-api/notices/jobs"
NO_MATCH = "验收场景无匹配"
UNAVAILABLE = "验收场景官网不可用"
QUESTIONS = ("合成大学", "合成院系", "推荐免试")


async def search_fixture(owner, query, *, notices_only=False):
    assert notices_only, "The announcement page must use the notice-only search"
    if query == NO_MATCH:
        return []
    if query == UNAVAILABLE:
        raise WebError("OFFICIAL_CONNECTION_FAILED")
    assert query in QUESTIONS, query
    source = fixture.source()
    return [dict(
        platform="official", url=source["url"], title=source["title"], excerpt=source["text"],
        match_text=source["text"] + "\n合成院系", read_status="readable", retrieval_method="browser",
    )]


def check_page(browser, width, origin, client, user, database_path, result):
    with browser.new_context(viewport={"width": width, "height": 900}) as context:
        context.add_cookies([
            dict(name=cookie.name, value=cookie.value, domain="127.0.0.1", path=cookie.path)
            for cookie in client.cookies.jar
        ])
        page = context.new_page()
        page.goto(origin + "/notices")
        expect(page.get_by_role("heading", name="消息速递")).to_be_visible()
        expect(page.get_by_role("dialog", name="选择你想关注的来源")).to_have_count(0)
        expect(page.get_by_role("heading",name="最新消息")).to_be_visible()
        page.get_by_role("button",name="＋ 管理关注").click()
        page.get_by_role("link",name="公告搜索与订阅").click()
        page.get_by_text("查找学校与学院公告", exact=True).click()
        search = page.get_by_role("region", name="搜索官方公告")
        submit = search.get_by_role("button", name="搜索公告")
        expect(submit).to_be_disabled()

        def screenshot(locator, label):
            name = f"notice-{width}-{label}.png"
            locator.screenshot(path=PROOF / name)
            return name

        def run_query(question):
            search.get_by_label("学校、学院或公告关键词").fill(question)
            with page.expect_response(lambda r: r.url.endswith(SEARCH) and r.request.method == "POST") as pending:
                submit.click()
            response = pending.value
            assert response.status == 200
            assert response.request.post_data_json == {
                "query": question, "sources": ["official"], "official_notices_only": True,
            }
            expect(search.get_by_role("heading", name=f"“{question}”的搜索结果")).to_be_visible()
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            return response.json()["blocks"][0]

        for question, state, message, label in [
            (NO_MATCH, "no_evidence", "未找到公告", "empty"),
            (UNAVAILABLE, "source_blocked", "官网来源暂不可用", "unavailable"),
        ]:
            block = run_query(question)
            assert block["status"] == state and not block["sources"]
            expect(search.get_by_role("status")).to_contain_text(message)
            expect(search.get_by_role("button", name="提取并保存通知")).to_have_count(0)
            result["queries"].append(dict(
                input=question, status=state, screenshot=screenshot(search, label),
            ))
            print(f"{width}px {question}: {state}", flush=True)

        source = fixture.source()
        for label, question in zip(("school", "department", "keyword"), QUESTIONS, strict=True):
            block = run_query(question)
            assert block["status"] == "evidence"
            assert [hit["url"] for hit in block["sources"]] == [source["url"]]
            link = search.get_by_role("link", name=source["title"], exact=True)
            expect(link).to_have_attribute("href", source["url"])
            result["queries"].append(dict(
                input=question, status="evidence", source_url=source["url"],
                screenshot=screenshot(search, label),
            ))
            print(f"{width}px {label}: verified displayed source and request", flush=True)

        with page.expect_response(lambda r: r.url.endswith(JOBS) and r.request.method == "POST") as pending:
            link.locator("..").get_by_role("button", name="提取并保存通知").click()
        response = pending.value
        assert response.status == 202
        criteria = response.request.post_data_json["criteria"]
        assert criteria["source_urls"] == [source["url"]]
        assert criteria["max_pages"] == criteria["max_searches"] == 1
        job_id = response.json()["id"]
        job_panel = page.locator(".notice-job")
        expect(job_panel.get_by_role("status")).to_contain_text("保存1条通知线索", timeout=15000)
        detail_response = client.get(JOBS + "/" + job_id, headers=test_web.HEADERS)
        assert detail_response.status_code == 200
        job = detail_response.json()
        assert job["status"] == "succeeded" and len(job["notice_ids"]) == 1
        notice_id, = job["notice_ids"]
        reopened = NoticeStore(database_path)
        stored, = reopened.list(user["id"]).model_dump(mode="json")["items"]
        assert stored["id"] == notice_id and stored["source"]["url"] == source["url"]
        assert stored["source"]["sha256"] == source["sha256"]
        saved_screenshot = screenshot(job_panel, "saved")
        library = page.locator(".notice-library")
        year_filter = library.get_by_label("入学年份")
        phase_filter = library.get_by_label("招生阶段")
        expect(year_filter).to_be_visible()
        expect(phase_filter).to_be_visible()
        assert library.locator("input,select").count() == 2
        with page.expect_response(lambda r: "/notices/records?" in r.url and "entry_year=2099" in r.url):
            year_filter.fill("2099")
        expect(library.get_by_text("没有匹配的通知。")).to_be_visible()
        year_filter.fill("")
        actual_phase = stored["data"]["phase"]
        other_phase = next(value for value in phase_filter.locator("option").evaluate_all(
            "(options) => options.map(option => option.value)"
        ) if value and value != actual_phase)
        with page.expect_response(lambda r: "/notices/records?" in r.url and f"phase={other_phase}" in r.url):
            phase_filter.select_option(other_phase)
        expect(library.get_by_text("没有匹配的通知。")).to_be_visible()
        phase_filter.select_option(actual_phase)
        expect(library.get_by_role("link", name=source["title"], exact=False)).to_be_visible()
        page.locator(".notice-library").get_by_role("link", name=source["title"], exact=False).click()
        notice = page.get_by_role("region", name="通知详情")
        page.reload()
        expect(notice.get_by_role("heading", name=source["title"], exact=True)).to_be_visible()
        expect(notice.get_by_role("link", name="核对原始官网页面")).to_have_attribute("href", source["url"])
        result["save"] = dict(
            status="succeeded", job_id=job_id, notice_id=notice_id, source_url=source["url"],
            source_sha256=source["sha256"], saved_screenshot=saved_screenshot,
            detail_screenshot=screenshot(notice, "reopened"),
        )
        print(f"{width}px saved and reopened {notice_id} from {source['url']}", flush=True)
        page.get_by_text("管理院校与学院关注", exact=True).click()
        follows = page.get_by_role("region", name="关注高校与学院")
        periodic = follows.get_by_role("checkbox", name="定时检查官网")
        expect(periodic).to_be_enabled()
        expect(periodic).not_to_be_checked()
        periodic.check()
        expect(follows.get_by_role("checkbox", name="启用登录时自动检查")).to_be_checked()
        clock = follows.get_by_label("检查时间（北京时间）")
        interval = follows.get_by_role("combobox", name="检查间隔", exact=True)
        expect(clock).to_have_value("12:00")
        expect(interval).to_have_value("1440")
        clock.fill("12:07")
        interval.select_option("custom")
        custom = follows.get_by_label("自定义间隔（分钟）")
        custom.fill("9")
        expect(follows.get_by_role("alert")).to_be_visible()
        custom.fill("97")
        for index in range(3):
            follows.get_by_label("高校", exact=True).nth(index).fill("合成大学")
            follows.get_by_label("学院", exact=True).nth(index).fill(f"合成院系{index}")
        with page.expect_response(lambda r: r.url.endswith("/notices/following") and r.request.method == "PUT") as pending_follow:
            follows.get_by_role("button", name="保存关注设置").click()
        follow_response = pending_follow.value
        assert follow_response.status == 200 and follow_response.json()["periodic"] is True
        assert follow_response.request.post_data_json["periodic"] is True
        assert follow_response.json()["schedule"] == {"time_of_day": "12:07", "interval_minutes": 97}
        assert follow_response.json()["next_check_at"]
        expect(follows.get_by_text("下次检查", exact=False)).to_be_visible()
        expect(clock).to_have_value("12:07")
        expect(custom).to_have_value("97")
        expect(periodic).to_be_checked()
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        result["periodic_enabled"] = True


def run(report):
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)

        workers = []

        def enqueue(identifier):
            def engine(job, store):
                return service.run(job, store, web=fixture.Web(), model=fixture.model)

            worker = threading.Thread(target=service.execute, args=(identifier, app.state.notices),
                                      kwargs={"engine": engine}, daemon=True)
            workers.append(worker)
            worker.start()

        app = create_web_app(
            Settings(root / "data", "test-server-key", collection_enabled=False),
            account_settings=AccountSettings(data_dir=root / "accounts", public_origin=origin),
            frontend_dir=ROOT / "frontend/dist", enqueue=lambda _: None, notice_enqueue=enqueue,
        )
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with (
            patch.object(official, "search_official", search_fixture),
            patch.dict(os.environ, {"DEEPSEEK_API_KEY": "test-fixture-key"}, clear=False),
            patch.object(test_web, "HEADERS", {"Origin": origin, "X-Workspace-Client": "web"}),
        ):
            thread.start()
            try:
                for _ in range(100):
                    if server.started:
                        break
                    time.sleep(.05)
                assert server.started
                executable = os.environ.get("BAOYAN_CHROMIUM_EXECUTABLE")
                with httpx.Client(base_url=origin, trust_env=False) as client, sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=executable, chromium_sandbox=sys.platform.startswith("linux"))
                    for width in (1440, 375):
                        user = test_web.signup(client, root / "accounts", email=f"notice-{width}@example.com")
                        result = {"width": width, "queries": []}
                        report["viewports"].append(result)
                        check_page(browser, width, origin, client, user, app.state.notices.path, result)
                    browser.close()
            finally:
                server.should_exit = True
                thread.join(timeout=10)
                assert not thread.is_alive()
                for worker in workers:
                    worker.join(timeout=15)
                    assert not worker.is_alive()


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    checkout = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", "HEAD"], text=True, cwd=ROOT).split()
    report = {
        "commit": checkout[0], "parents": checkout[1:], "status": "failed", "viewports": [],
        "scope": "Real Chromium, authenticated application, API, task execution and SQLite; external search, reading and model use fixtures.",
    }
    try:
        print(f"Announcement page build checkout: {' '.join(checkout)}", flush=True)
        run(report)
        report["status"] = "passed"
    finally:
        (PROOF / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
