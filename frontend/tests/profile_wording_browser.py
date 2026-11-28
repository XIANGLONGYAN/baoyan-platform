"""Pages built on the student's profile use its latest confirmed revision, offer no revision picker and call it 个人画像.

The built frontend runs against the real web app (accounts, profile intake, applications and materials in SQLite).
Start requests for interview, materials, outreach and mentor matching are answered by the test, and
the mentor program's own service calls, the mentor search history and capability flags are fixtures: no model,
queue, mentor service or network is used.
"""
import gc
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

# Allow lazy modules and account reads to settle on shared development and CI hosts.
expect.set_options(timeout=20000)

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = ROOT / "var/profile-wording-proof"
WIDTHS = (1440, 390)
# 学术画像 inside the mentor program describes the mentor, not the student.
STUDENT_PROFILE_WORDS = re.compile(r"个人资料|研究画像|档案|最新确认版")
OLD_PICKERS = 'select[name="profile-version"], select[name="review-profile"], select[name="outreach-profile"]'
VISIBLE_TEXT = """() => { const root = document.querySelector('#main-content');
  return [root.innerText, ...[...root.querySelectorAll('option')].map(option => option.textContent),
    ...[...root.querySelectorAll('[aria-label], [placeholder], [title]')]
      .flatMap(node => ['aria-label', 'placeholder', 'title'].map(name => node.getAttribute(name) || ''))].join('\\n'); }"""
OVERFLOW = "() => document.documentElement.scrollWidth - innerWidth"
PROFILE = {
    "application": {"progress": ["提前了解与准备"]}, "path": {"accepted_paths": ["学术硕士"]}, "goal": {"goals": ["准备申请材料"]},
    "background": {"school": "【示例】某大学", "major": "新闻传播学", "entry_year": 2027, "qualification": "尚未确认"},
    "english": {"languages": ["暂无可补充信息"]},
    "experience": {"status": "有相关经历或成果", "manual_story": "【示例】参与校级课题，负责访谈整理与编码。"},
    "interests": {"clarity": "有大致兴趣", "custom_topic": "平台传播与公共议题"},
    "methods": {"accepted_methods": ["质性研究"]}, "transition": {"cross_scope": "接受相近或交叉领域"},
    "career": {"routes": ["尚不确定"]}, "priorities": {"selected": ["研究契合"]},
    "location": {"mode": "地区不限"}, "strategy": {"strategy": "尚不确定"}, "constraints": {"mode": "暂无限制"},
}
DISCOVERY = "6f1c2b8e-0000-4000-8000-00000000d001"
MENTOR_RUN = "6f1c2b8e-0000-4000-8000-00000000b001"
# A finished mentor search made with the older profile revision; outreach must still send the latest one.
DISCOVERY_JOB = {"id": DISCOVERY, "status": "succeeded", "stage": "complete", "created_at": "2026-11-20T08:00:00Z",
                 "updated_at": "2026-11-20T08:05:00Z", "request": {"question": "【示例】平台传播方向导师", "profile_revision": 1},
                 "result": {"candidates": [{"name": "【示例】王老师", "school": "【示例】某大学", "department": "新闻学院"}]}}
ENDPOINTS = {"interview": "/interview/prepared-sessions", "materials": "/materials/smart",
             "outreach": "/mentor-outreach/jobs", "mentor": "/mentor-matching/start"}
MENTOR_CONFIG = {"steps": [["profile", "读取资料"], ["match", "比较导师"]], "live_available": False}
MENTOR_PREVIEW = {"target": "【示例】平台传播与公共议题", "experience": "【示例】参与校级课题，负责访谈整理与编码。",
                  "source": {"profile_revision": 2}, "target_evidence": [{"quote": "【示例】平台传播与公共议题"}], "preparation_evidence": []}


def ready(field):
    """Report the capability as configured without configuring a model."""
    def handle(route):
        response = route.fetch()
        route.fulfill(response=response, json={**response.json(), field: True})
    return handle


def browser_context(browser, client, width):
    context = browser.new_context(viewport={"width": width, "height": 900}, locale="zh-CN")
    context.add_cookies([{"name": c.name, "value": c.value, "domain": "127.0.0.1", "path": c.path} for c in client.cookies.jar])
    return context


def settled(page, name, width):
    expect(page.get_by_label("称呼", exact=True)).to_have_count(0)
    """No student-profile wording or revision picker, no horizontal scroll; keep a screenshot."""
    expect(page.locator(OLD_PICKERS)).to_have_count(0)
    words = STUDENT_PROFILE_WORDS.findall(page.evaluate(VISIBLE_TEXT))
    assert not words, (name, width, words)
    assert page.evaluate(OVERFLOW) <= 0, (name, width, page.evaluate(OVERFLOW))
    page.screenshot(path=PROOF / f"{width}-{name}.png", full_page=True)


def with_profile(browser, origin, client, latest, project, width):
    sent = {}
    def hold(name, reply=None):
        def handle(route):
            if route.request.method != "POST":
                return route.continue_()
            sent[name] = route.request.post_data_json
            if reply:
                return route.fulfill(json=reply)
            route.fulfill(status=503, json={"detail": {"code": "QUEUE_UNAVAILABLE"}})
        return handle
    result = dict(width=width)
    with browser_context(browser, client, width) as context:
        page = context.new_page()
        page.route("**/web-api/interview/capabilities", ready("ready"))
        page.route("**/web-api/materials/capabilities", ready("generation_ready"))
        page.route("**/web-api/mentor-outreach/capabilities", ready("ready"))
        page.route("**/web-api/interview/prepared-sessions", hold("interview"))
        page.route("**/web-api/materials/smart", hold("materials"))
        page.route("**/web-api/mentor-outreach/jobs", hold("outreach"))
        page.route("**/web-api/mentor-matching/start", hold("mentor", {"id": MENTOR_RUN, "profile_revision": latest, "duplicate": False}))
        page.route("**/web-api/mentor-discovery/jobs", lambda route: route.fulfill(json=[DISCOVERY_JOB]))
        page.route(f"**/web-api/mentor-discovery/jobs/{DISCOVERY}", lambda route: route.fulfill(json=DISCOVERY_JOB))
        page.route("**/web-api/mentor-matching/config", lambda route: route.fulfill(json=MENTOR_CONFIG))
        page.route("**/web-api/mentor-matching/profile/**", lambda route: route.fulfill(json=MENTOR_PREVIEW))
        page.route("**/web-api/mentor-matching/runs/**", lambda route: route.fulfill(json={"status": "awaiting_input", "trace": [], "can_retry": False}))

        def start(name, button):
            expect(button).to_be_enabled()
            settled(page, name, width)
            # A request event can arrive before its route handler records the payload. Wait until
            # the controlled response completes before inspecting the request and its side effects.
            with page.expect_response(lambda r: r.request.method == "POST" and r.url.split("?")[0].endswith("/web-api" + ENDPOINTS[name])):
                button.click()
            if name == "materials": assert sent[name]["use_profile"] is True
            assert sent[name]["profile_revision"] == latest, (name, width, sent[name])
            result[name] = sent[name]["profile_revision"]

        page.goto(origin + "/interview")
        start("interview", page.get_by_role("button", name="开始练习"))
        expect(page.get_by_role("alert").filter(has_text="后台暂时无法开始")).to_be_visible()
        settled(page, "interview", width)

        page.goto(origin + "/materials?view=new&kind=statement")
        start("materials", page.get_by_role("button", name="3. 开始制作"))

        # 简历修改 is now AI 审阅 inside the resume editor; its old address opens 申请材料.
        page.goto(origin + "/resume-review")
        expect(page).to_have_url(origin + "/materials")

        page.goto(origin + "/mentor-outreach")
        page.locator('select[name="source-discovery"]').select_option(DISCOVERY)
        expect(page.locator('select[name="target-candidate"]')).to_contain_text("【示例】王老师")
        start("outreach", page.get_by_role("button", name="查找论文并准备依据"))

        page.goto(origin + "/mentor-matching")
        start("mentor", page.get_by_role("button", name="生成导师推荐"))
        frame = page.frame_locator("iframe.mentor-workspace-frame")
        expect(frame.get_by_text("个人画像待完善")).to_be_visible()
        expect(frame.locator("#profile-status")).to_have_text("已确认")
        mentor_text = frame.locator("body").inner_text()
        assert not STUDENT_PROFILE_WORDS.findall(mentor_text), STUDENT_PROFILE_WORDS.findall(mentor_text)
        expect(page.get_by_role("button", name="读取推荐")).to_be_visible()
        settled(page, "mentor", width)

        # The application keeps the revision it was saved with, although the editor no longer shows it.
        before = client.get(f"/web-api/applications/projects/{project}", headers=test_web.HEADERS).json()
        page.goto(origin + f"/applications?project={project}")
        program = page.locator('input[name="program"]')
        expect(program).to_be_visible()
        settled(page, "application", width)
        program.fill(f"夏令营（{width}核对）")
        with page.expect_response(lambda r: r.url.endswith(f"/web-api/applications/projects/{project}") and r.request.method == "PATCH") as saved:
            page.get_by_role("button", name="保存项目").click()
        assert saved.value.ok, saved.value.text()
        assert saved.value.request.post_data_json["data"]["profile_revision"] == 1
        after = client.get(f"/web-api/applications/projects/{project}", headers=test_web.HEADERS).json()
        assert after["revision"] == before["revision"] + 1 and after["data"]["program"] == f"夏令营（{width}核对）"
        assert after["data"]["profile_revision"] == 1, after["data"]
        expect(page.get_by_role("status").filter(has_text="已保存").first).to_be_visible()
        result["application_profile_revision"] = after["data"]["profile_revision"]
    return result



def without_profile(browser, origin, client, width):
    pages = [("interview", "/interview", "开始练习"), ("materials", "/materials?view=new&kind=statement", "3. 开始制作"),
             ("resume", "/materials?view=new", "3. 开始制作"), ("outreach", "/mentor-outreach", "查找论文并准备依据"),
             ("mentor", "/mentor-matching", None)]
    with browser_context(browser, client, width) as context:
        page = context.new_page()
        for name, path, button in pages:
            page.goto(origin + path)
            prompt = page.locator("#main-content").locator("p, span").filter(has_text=re.compile(r"^先完善个人画像。$"))
            if name in ('materials', 'resume'):
                expect(prompt).to_have_count(0)
                expect(page.get_by_role('checkbox', name='参考我的个人画像')).not_to_be_checked()
                expect(page.get_by_role('link', name='去完善')).to_have_attribute('href', '/profile')
                expect(page.get_by_role('button', name=button)).to_be_enabled()
                settled(page, f"no-profile-{name}", width)
                continue
            expect(prompt).to_have_count(1)
            expect(prompt.get_by_role("link", name="个人画像", exact=True)).to_have_attribute("href", "/profile")
            if button:
                expect(page.get_by_role("button", name=button)).to_be_disabled()
            elif name == "resume":
                expect(page.get_by_role("radio", name="从履历生成")).to_be_disabled()
            else:
                expect(page.get_by_role("button", name="生成导师推荐")).to_have_count(0)
            settled(page, f"no-profile-{name}", width)
        page.goto(origin + "/interview")
        page.locator("#main-content").get_by_role("link", name="个人画像", exact=True).click()
        expect(page).to_have_url(re.compile(r"/profile$"))
    return dict(width=width, prompt_pages=[name for name, _, _ in pages])


def seed(client):
    for revision in (0, 1):
        confirmed = client.post("/web-api/profile-intake/confirm", headers=test_web.HEADERS, json={
            "student_profile": PROFILE, "expected_revision": revision, "request_id": str(uuid.uuid4()),
            "confirmed": True, "data_processing_consent": True})
        assert confirmed.status_code < 300, confirmed.text
    status = client.get("/web-api/profile-intake", headers=test_web.HEADERS).json()
    assert [row["profile_revision"] for row in status["revisions"]] == [2, 1], status["revisions"]
    project = client.post("/web-api/applications/projects", headers=test_web.HEADERS, json={"request_id": str(uuid.uuid4()), "data": {
        "school": "【示例】复旦大学", "department": "新闻学院", "program": "夏令营", "cycle": "夏令营", "stage": "preparing",
        "profile_revision": 1, "deadline": None, "interview_at": None, "follow_up_at": None, "source_url": None, "notes": "",
        "checklist": [], "contacts": [], "offer": None, "archived": False}})
    assert project.status_code < 300 and project.json()["data"]["profile_revision"] == 1, project.text
    return status["latest"]["profile_revision"], project.json()["id"]


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)
        app = create_web_app(Settings(root/"data", "test-server-key", collection_enabled=False),
                             account_settings=AccountSettings(data_dir=root/"accounts", public_origin=origin),
                             frontend_dir=ROOT/"frontend/dist", enqueue=lambda _: None, notice_enqueue=lambda _: None)
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with patch.object(test_web, "HEADERS", {"Origin": origin, "X-Workspace-Client": "web"}):
            worker.start()
            try:
                for _ in range(200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with (httpx.Client(base_url=origin, trust_env=False) as student, httpx.Client(base_url=origin, trust_env=False) as newcomer,
                      sync_playwright() as pw):
                    test_web.signup(student, root/"accounts", "profile-twice@example.org")
                    test_web.signup(newcomer, root/"accounts", "no-profile@example.org")
                    latest, project = seed(student)
                    browser = pw.chromium.launch(executable_path=os.getenv("BAOYAN_CHROMIUM_EXECUTABLE"),
                                                 chromium_sandbox=sys.platform.startswith("linux"))
                    for width in WIDTHS:
                        report["checks"].append(with_profile(browser, origin, student, latest, project, width))
                        report["checks"].append(without_profile(browser, origin, newcomer, width))
                    browser.close()
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive()
                gc.collect()


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    commits = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=ROOT, text=True).split()
    report = dict(checkout=commits[0], parents=commits[1:], checks=[], status="failed",
                  scope="Built application, real accounts, profile intake, applications and materials APIs on SQLite; "
                        "start requests, capability flags, mentor search history and mentor program responses are fixtures.")
    try:
        main()
        report["status"] = "passed"
    finally:
        (PROOF/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(report, flush=True)
