"""Profile-dependent pages use the latest revision and call it 个人画像; outreach paper lookup does not require or send it.

The built frontend runs against the real web app (accounts, profile intake, applications and materials in SQLite).
Start requests for interview, materials, outreach and mentor matching are answered by the test, and
the saved-favorite list and capability flags are fixtures: no model, queue, mentor service or external network is used.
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

from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = ROOT / "var/profile-wording-proof"
WIDTHS = (1440, 390)
# 学术画像 inside the mentor program describes the mentor, not the student.
# Allow lazy modules and account reads to settle on shared development and CI hosts.
expect.set_options(timeout=20000)

STUDENT_PROFILE_WORDS = re.compile(r"个人资料|(?<!学术|个人)画像|档案|最新确认版")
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
FAVORITE_ID = '6f1c2b8e-0000-4000-8000-00000000f001'
FAVORITES = {'items': [{'id': FAVORITE_ID, 'target': {'name': '\u3010\u793a\u4f8b\u3011\u738b\u8001\u5e08', 'school': '\u3010\u793a\u4f8b\u3011\u67d0\u5927\u5b66', 'department': '\u65b0\u95fb\u5b66\u9662'}, 'preferences': {'archived': False}}],
             'total': 1, 'active': 1, 'archived': 0}
ENDPOINTS = {"interview": "/interview/prepared-sessions", "materials": "/materials/smart",
             "outreach": "/mentor-outreach/jobs", "mentor": "/mentor-discovery/jobs"}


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
        page.route("**/web-api/mentor-discovery/jobs", hold("mentor"))
        page.route("**/web-api/mentor-discovery/capabilities", ready("ready"))
        page.route("**/web-api/mentor-intents?*", lambda route: route.fulfill(json=FAVORITES))

        def start(name, button):
            expect(button).to_be_enabled()
            settled(page, name, width)
            # A request event can arrive before its route handler records the payload. Wait until
            # the controlled response completes before inspecting the request and its side effects.
            with page.expect_response(lambda r: r.request.method == "POST" and r.url.split("?")[0].endswith("/web-api" + ENDPOINTS[name])):
                button.click()
            # 生成草稿 drafts from the latest confirmed profile by default; there is no version picker.
            if name == "materials": assert sent[name]["use_profile"] is True
            assert sent[name]["profile_revision"] == latest, (name, width, sent[name])
            result[name] = sent[name]["profile_revision"]

        page.goto(origin + "/interview")
        start("interview", page.get_by_role("button", name="开始练习"))
        expect(page.get_by_role("alert").filter(has_text="后台暂时无法开始")).to_be_visible()
        settled(page, "interview", width)

        # 个人陈述 is no longer offered; 其他 is the kind that drafts through /materials/smart with a profile revision.
        page.goto(origin + "/materials?view=new&kind=custom")
        page.get_by_label("材料名称", exact=True).fill("【示例】申请材料")
        start("materials", page.get_by_role("button", name="生成草稿", exact=True))

        # 简历修改 is now AI 审阅 inside the resume editor; its old address opens 申请材料.
        page.goto(origin + "/resume-review")
        expect(page).to_have_url(origin + "/materials")

        page.goto(origin + f"/mentor-outreach?intent={FAVORITE_ID}")
        expect(page.get_by_role('combobox', name='意向导师', exact=True)).to_have_value('【示例】王老师 · 【示例】某大学 · 新闻学院')
        settled(page, 'outreach', width)
        with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/mentor-outreach/jobs')):
            page.get_by_role('button', name='核对论文和项目').click()
        assert sent['outreach']['intent_id'] == FAVORITE_ID
        assert 'profile_revision' not in sent['outreach']
        result['outreach_without_profile'] = True

        page.goto(origin + "/mentor-matching")
        expect(page).to_have_url(origin + '/mentor-discovery')
        button = page.get_by_role('button', name='开始查找导师', exact=True)
        expect(button).to_be_enabled()
        with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith(ENDPOINTS['mentor'])):
            button.click()
        assert sent['mentor']['profile_revision'] == latest
        assert sent['mentor']['question'] == ''
        assert page.locator('iframe.mentor-workspace-frame').count() == 0
        assert page.evaluate(OVERFLOW) <= 0
        result['mentor'] = latest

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
    pages = [("interview", "/interview", "开始练习"), ("materials", "/materials?view=new&kind=custom", "生成草稿"),
             ("resume", "/materials?view=new", "生成草稿")]
    with browser_context(browser, client, width) as context:
        page = context.new_page()
        for name, path, button in pages:
            page.goto(origin + path)
            prompt = page.locator("#main-content").locator("p, span").filter(has_text=re.compile(r"^先完善个人画像。$"))
            if name in ('materials', 'resume'):
                # Making materials no longer requires a profile: the checkbox starts unchecked and the button stays enabled.
                expect(prompt).to_have_count(0)
                if name == 'materials': page.get_by_label('材料名称', exact=True).fill('【示例】申请材料')
                expect(page.get_by_role('checkbox', name='参考我的个人画像')).not_to_be_checked()
                expect(page.get_by_role('link', name='去完善')).to_have_attribute('href', '/profile')
                expect(page.get_by_role('button', name=button)).to_be_enabled()
                settled(page, f"no-profile-{name}", width)
                continue
            expect(prompt).to_have_count(1)
            expect(prompt.get_by_role("link", name="个人画像", exact=True)).to_have_attribute("href", "/profile")
            expect(page.get_by_role("button", name=button)).to_be_disabled()
            settled(page, f"no-profile-{name}", width)
        page.route('**/web-api/mentor-outreach/capabilities', ready('ready'))
        page.route('**/web-api/mentor-intents?*', lambda route: route.fulfill(json=FAVORITES))
        captured = []
        def start_without_profile(route):
            if route.request.method != 'POST': return route.continue_()
            captured.append(route.request.post_data_json)
            route.fulfill(status=503, json={'detail': {'code':'QUEUE_UNAVAILABLE'}})
        page.route('**/web-api/mentor-outreach/jobs', start_without_profile)
        page.goto(origin + f'/mentor-outreach?intent={FAVORITE_ID}')
        button = page.get_by_role('button', name='核对论文和项目')
        expect(button).to_be_enabled()
        with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/mentor-outreach/jobs')):
            button.click()
        assert captured[0]['intent_id'] == FAVORITE_ID and 'profile_revision' not in captured[0]
        settled(page, 'no-profile-outreach', width)
        page.goto(origin + '/mentor-matching')
        expect(page).to_have_url(origin + '/mentor-discovery')
        expect(page.get_by_role('button', name='开始查找导师', exact=True)).to_be_disabled()
        expect(page.get_by_role('link', name='完善研究画像', exact=True)).to_have_attribute('href', '/application-profile')
        page.route('**/web-api/mentor-discovery/capabilities', ready('ready'))
        page.reload()
        page.get_by_role('combobox', name='查找方式').select_option('question')
        page.locator('textarea[name="research-goal"]').fill('平台传播')
        expect(page.get_by_role('button', name='开始查找导师', exact=True)).to_be_enabled()
        page.goto(origin + "/interview")
        page.locator("#main-content").get_by_role("link", name="个人画像", exact=True).click()
        expect(page).to_have_url(re.compile(r"/profile$"))
    return dict(width=width, prompt_pages=[name for name, _, _ in pages], outreach_without_profile=True,
                discovery_supports_search_without_profile=True)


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
        server = uvicorn.Server(uvicorn.Config(
            app, log_level="warning", access_log=False, timeout_graceful_shutdown=5,
        ))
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
                        "start requests, capability flags and saved favorites are fixtures; mentor discovery sends the latest "
                        "profile, while outreach lookup sends no profile.")
    try:
        main()
        report["status"] = "passed"
    finally:
        (PROOF/"report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(report, flush=True)
