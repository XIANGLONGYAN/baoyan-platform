"""个人资料, 入门问卷 and 我的资料 navigation in the built app, at desktop and narrow widths.

Real accounts, API and SQLite. The only model call (从简历补全 → parse-resume) returns a fixed
synthetic result; nothing reaches the network. All seeded data is fictional and marked 【示例】."""
import asyncio
import gc
import json
import os
import re
import socket
import subprocess
import sys
import threading
import time
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from uuid import uuid4

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

from baoyan.accounts import AccountSettings
from baoyan.modules.mentor_matching.api import Gateway
from baoyan.modules.profile_intake import assist
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web
from mentor_contract import disciplines, mentor_intake

PROOF = ROOT / "var/profile-proof"
AREAS = ["我的资料", "导师推荐", "信息搜集", "面试准备", "申请进度"]
TABS = ["入门问卷", "个人资料", "申请材料"]
TILES = ["基本情况", "成绩与语言", "经历与成果", "研究兴趣", "目标与偏好"]
RESUME_TILES = {"基本情况", "成绩与语言", "经历与成果"}
NAME = "合成测试用户"  # display name test_web.signup gives every account
STUDENT = {
    "application": {"progress": ["正在准备材料", "已联系导师"]},
    "path": {"accepted_paths": ["学术型硕士", "直接攻读博士"], "primary": "学术型硕士", "after_master": "倾向继续读博"},
    "goal": {"goals": ["哪些导师真正研究我感兴趣的问题", "我与目标导师之间还存在哪些差距"]},
    "background": {"school": "【示例】华东某大学", "major": "新闻传播学", "entry_year": 2027, "qualification": "尚未确认，较有把握",
                   "rank": 3, "cohort": 86, "rank_basis": "专业成绩排名", "grade_value": 89.6, "grade_scale": "100分制"},
    "english": {"languages": ["英语"], "exams": {"六级": {"status": "已出成绩", "score": "612"}, "雅思": {"status": "已出成绩", "score": "7.0"}}},
    "experience": {"status": "有相关经历或成果", "projects": [
        {"name": "【示例】短视频平台中的公共议题传播", "period": "2025.03 – 至今", "types": ["科研与学术研究"], "contribution": "负责访谈设计与 20 份访谈编码"},
        {"name": "【示例】地方媒体融合转型中的编辑角色", "period": "2024.12", "types": ["课程论文与专题学习"], "outcomes": [{"name": "获优秀论文", "status": "已完成"}]},
        {"name": "【示例】某市融媒体中心", "period": "2024.07 – 2024.09", "types": ["专业实践与实习"], "role": "新媒体编辑"}],
        "independent_outcomes": [{"type": "竞赛获奖", "name": "【示例】广告艺术大赛", "award": "省级二等奖", "date": "2024.05", "contribution": "负责策划"}]},
    "skills": {"additional_skills": ["访谈与田野调查", "统计与数据分析"]},
    "interests": {"clarity": "有大致方向，尚不具体", "accepted_topics": ["平台治理", "算法与公共讨论"], "future_goal": {"priority_domains": ["新闻传播学", "数字媒体"]}},
    "methods": {"accepted_methods": ["调研与实证研究", "文献与文本研究"], "primary": "调研与实证研究"},
    "transition": {"cross_scope": "本专业及相近领域", "attitude": "接受相近方向，愿意补充必要基础"},
    "career": {"routes": ["高校或科研机构的研究工作"]},
    "priorities": {"selected": ["指导与团队相处", "研究内容契合"], "primary": "指导与团队相处"},
    "location": {"mode": "有地区偏好或限制", "preferred_regions": ["上海", "北京", "浙江"]},
    "strategy": {"strategy": "挑战与较匹配目标兼顾"},
    "constraints": {"mode": "暂无硬性条件"},
}
# The questionnaire may save long answers: four 6000-character fields put the profile over 64 KiB of UTF-8.
LONG = "【示例】" + "长" * 5990
LONG_STUDENT = deepcopy(STUDENT)
LONG_STUDENT["experience"]["manual_story"] = LONG_STUDENT["interests"]["custom_topic"] = LONG
LONG_STUDENT["application"]["notes"] = LONG_STUDENT["english"]["notes"] = LONG
assert len(json.dumps(LONG_STUDENT, ensure_ascii=False).encode()) > 65_536
RESUME_TEXT = "【示例】林同学\n华东某大学 新闻传播学\n均分 88.5/100 专业排名 5/90\nCET-6 600\n校园媒体调研 主要参与者"
FACTS = {"name": "", "phone": "", "email": "", "school": "【示例】华东某大学", "major": "新闻传播学", "rank": "5", "cohort": "90",
         "rank_basis": "专业成绩排名", "grade_value": "88.5", "grade_scale": "100分制",
         "english": [{"type": "CET-6", "language": "英语", "score": "600", "scale": ""}],
         "experiences": [{"name": "【示例】校园媒体调研", "organization": "", "role": "主要参与者", "period": "2025.03 – 2025.06", "topic": "",
                          "tasks": [], "types": ["调研、访谈与分析"], "contribution": "负责问卷设计", "outcomes": []}]}
# The questionnaire's 保存到个人资料 calls this bridge (workspace-adapter submitCollection); the
# test calls it with a complete synthetic profile instead of answering all 18 questions.
SAVE = """(s) => { window.__probe = null; window.__workspaceCall('confirm', { profile: { schema_version: 'baoyan_student_profile.v1.0', student_profile: s },
  state: window.__workspaceGetSnapshot() }).then(() => { window.__probe = 'saved'; }, e => { window.__probe = e.message; }); }"""
SAVE_WITH_CONTACT = SAVE.replace("student_profile: s }", "student_profile: s.student, contact: s.contact }")
model_calls = []
MODEL_GATE = threading.Event()  # cleared to hold the synthetic model, as a slow extraction
MODEL_GATE.set()
# Lose the next resume extraction response after the server has finished it, as a dropped connection would.
DROP_PARSE = """(() => {
  const original = window.fetch;
  window.fetch = async (...args) => {
    const response = await original(...args);
    if (window.__dropNextParse && String(args[0]?.url ?? args[0]).includes('/assist/parse-resume')) {
      window.__dropNextParse = false;
      await response.text();
      throw new TypeError('Failed to fetch');
    }
    return response;
  };
})();"""
SERVER = {}  # the running app's stores and gates


class SaveGate:
    """Hold the next 个人资料 save before the app sees it, so the page can be used while a save is slow."""
    def __init__(self, app):
        self.app, self.armed, self.arrived, self.release = app, threading.Event(), threading.Event(), threading.Event()

    def arm(self):
        self.arrived.clear(); self.release.clear(); self.armed.set()

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and scope["path"] == "/web-api/profile-intake/confirm" and self.armed.is_set():
            self.armed.clear(); self.arrived.set()
            await asyncio.to_thread(self.release.wait, 30)
        return await self.app(scope, receive, send)


def mentor_accepts(client):
    """Mentor matching's own Node intake on what it would be handed for this account's latest revision."""
    owner = call(client, "GET", "/auth/me")["id"]
    latest = status(client)["latest"]["profile_revision"]
    return mentor_intake(Gateway(SERVER["profiles"], lambda: "").profile(owner, latest))


async def synthetic_model(_settings, operation, content):
    model_calls.append(operation)
    assert operation == "parse-resume" and "【示例】" in content
    assert await asyncio.to_thread(MODEL_GATE.wait, 30)
    return deepcopy(FACTS), {"provider": "synthetic"}


def call(client, method, path, **kwargs):
    response = client.request(method, "/web-api" + path, headers=test_web.HEADERS, **kwargs)
    assert response.status_code < 300, (path, response.status_code, response.text[:300])
    return response.json() if response.content else None


def status(client):
    return call(client, "GET", "/profile-intake")


def confirm(client, profile):
    latest = status(client)["latest"]
    return call(client, "POST", "/profile-intake/confirm", json=dict(
        student_profile=profile, expected_revision=latest["profile_revision"] if latest else 0, request_id=str(uuid4()),
        confirmed=True, data_processing_consent=True, allow_incomplete=True))


def upload(client, name, text):
    return call(client, "POST", "/materials/files", files={"file": (name, text.encode(), "text/plain")}, data={"current_resume": "true"})


def resume_file(name, text=RESUME_TEXT):
    return {"name": name, "mimeType": "text/plain", "buffer": text.encode()}


def wait_for(check, message, timeout=15):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if check():
            return
        time.sleep(0.2)
    raise AssertionError(message)


def no_overflow(page):
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), f"horizontal overflow on {page.url}"


def shot(page, name, width, full=True):
    if full:
        page.evaluate("scrollTo(0, 0)")  # a full-page capture taken mid-scroll draws the sticky header mid-page
    page.screenshot(path=PROOF / f"{name}-{width}.png", full_page=full)


def open_page(browser, client, width):
    context = browser.new_context(viewport={"width": width, "height": 900 if width > 600 else 844}, locale="zh-CN", timezone_id="Asia/Shanghai")
    context.set_default_timeout(20000)
    context.add_cookies([dict(name=c.name, value=c.value, domain="127.0.0.1", path="/") for c in client.cookies.jar])
    # Keep 不迷鹿 out of the way of bottom-right controls; it is a user preference, not under test here.
    context.add_init_script("try { localStorage.setItem('yanlu.bumilu.hidden', 'true'); } catch {}")
    context.add_init_script(DROP_PARSE)
    page = context.new_page()
    page.on("dialog", lambda dialog: dialog.accept())
    return context, page


def tile(page, title):
    return page.get_by_role("region", name=title, exact=True)


def questionnaire(page):
    # Returning users see the saved questionnaire status before resuming its answers.
    resume = page.get_by_role("button", name="继续填写", exact=True)
    expect(page.locator("iframe.original-questionnaire-frame").or_(resume)).to_be_visible()
    if resume.is_visible():
        resume.click()
    frame = page.locator("iframe.original-questionnaire-frame").element_handle().content_frame()
    frame.wait_for_function("() => typeof window.__workspaceCall === 'function' && typeof window.__workspaceGetSnapshot === 'function'")
    return frame


def new_user_and_questionnaire(browser, origin, width, client, email):
    """New user: 我的资料 → 入门问卷, visit flips it to 个人资料; resume hook; 保存到个人资料 and the overwrite confirm; account menu."""
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + "/")
        # CSS locator: below 900px the top nav is hidden (drawer instead) but its link target must still follow the flag.
        mine = page.locator('.primary-nav a:text-is("我的资料")')
        expect(mine).to_have_attribute("href", "/application-profile")
        with page.expect_response(lambda r: r.url.endswith("/profile-intake/original/visit")) as visit:
            if width > 900:
                mine.click()
            else:
                page.get_by_role("button", name="打开导航").click()
                drawer = page.locator(".drawer-nav")
                expect(drawer.locator("h3")).to_have_text(AREAS)
                drawer.get_by_role("link", name="入门问卷", exact=True).click()
        assert visit.value.status == 204
        expect(page).to_have_url(origin + "/application-profile")
        expect(page.get_by_role("heading", level=1)).to_contain_text("入门问卷")
        tabs = page.get_by_role("navigation", name="我的资料内的功能")
        expect(tabs.get_by_role("link")).to_have_text(TABS)
        expect(tabs.get_by_role("link", name="入门问卷")).to_have_attribute("aria-current", "page")
        for gone in ("导入原画像", "已保存档案", "下载确认画像"):
            expect(page.get_by_text(gone)).to_have_count(0)
        expect(mine).to_have_attribute("href", "/profile")
        assert status(client)["questionnaire_started"] is True

        # A resume chosen in the questionnaire becomes the current resume; choosing it again adds no copy.
        frame = questionnaire(page)
        picker = frame.locator('input[type="file"][aria-label="上传个人材料"]')
        picker.set_input_files(resume_file("【示例】问卷简历.txt"))
        wait_for(lambda: (call(client, "GET", "/materials/current-resume") or {}).get("filename") == "【示例】问卷简历.txt",
                 "questionnaire resume was not stored as the current resume")
        picker.set_input_files([])
        picker.set_input_files(resume_file("【示例】问卷简历.txt"))
        page.wait_for_timeout(1500)
        files = call(client, "GET", "/materials/files")
        assert [(f["filename"], f["current_resume"]) for f in files] == [("【示例】问卷简历.txt", True)], files
        # A → B → A: B is stored and becomes current; choosing A again only moves the mark back, no third file.
        writes = []
        page.on("request", lambda r: writes.append((r.method, r.url.split("/web-api")[1])) if "/web-api/materials/" in r.url and r.method != "GET" else None)
        picker.set_input_files(resume_file("【示例】问卷简历二.txt", "【示例】另一份问卷简历"))
        wait_for(lambda: (call(client, "GET", "/materials/current-resume") or {}).get("filename") == "【示例】问卷简历二.txt",
                 "the second questionnaire resume did not become current")
        picker.set_input_files(resume_file("【示例】问卷简历.txt"))
        wait_for(lambda: (call(client, "GET", "/materials/current-resume") or {}).get("filename") == "【示例】问卷简历.txt",
                 "choosing the first resume again did not make it current")
        files = call(client, "GET", "/materials/files")
        assert sorted((f["filename"], f["current_resume"]) for f in files) == [("【示例】问卷简历.txt", True), ("【示例】问卷简历二.txt", False)], files
        page.wait_for_timeout(500)  # let Playwright deliver the request events
        assert writes == [("POST", "/materials/files"), ("PUT", "/materials/current-resume")], repr(writes)
        no_overflow(page)
        shot(page, "intake", width)

        frame.evaluate("() => { page = 18; render(); }")
        expect(frame.get_by_role("button", name="保存到个人资料")).to_be_visible()
        expect(frame.locator(".layout")).not_to_contain_text("画像", use_inner_text=True)
        no_overflow(page)
        shot(page, "intake-final", width)
        with page.expect_response(lambda r: r.url.endswith("/profile-intake/original/confirm")) as saved:
            frame.evaluate(SAVE, LONG_STUDENT)
            consent = page.get_by_role("dialog", name="保存到个人资料", exact=True)
            consent.get_by_role("checkbox").check()
            consent.get_by_role("button", name="保存到个人资料").click()
        assert saved.value.status == 200
        expect(page).to_have_url(re.compile(re.escape(origin) + r"/profile(?:\?from=questionnaire)?$"))
        latest = status(client)["latest"]
        assert latest["profile_revision"] == 1 and latest["questionnaire_state"] is not None
        expect(tile(page, "基本情况")).to_contain_text("【示例】华东某大学")

        # A save on 个人资料 is newer than the questionnaire answers.
        goals = tile(page, "目标与偏好")
        goals.get_by_role("button", name="编辑目标与偏好").click()
        goals.get_by_label("申请策略", exact=True).select_option("以挑战性目标为主")
        # The whole profile, long answers included, is sent again for a one-field section save.
        with page.expect_response(lambda r: r.url.endswith("/profile-intake/confirm")) as long_save:
            goals.get_by_role("button", name="保存", exact=True).click()
        assert long_save.value.status == 200 and len(long_save.value.request.post_data_buffer) > 65_536
        expect(goals.get_by_role("status")).to_have_text("已保存。")
        latest = status(client)["latest"]
        assert latest["profile_revision"] == 2 and latest["questionnaire_state"] is None
        assert latest["student_profile"]["experience"]["manual_story"] == LONG

        page.goto(origin + "/application-profile")
        frame = questionnaire(page)
        frame.evaluate(SAVE, STUDENT)
        dialog = page.locator("dialog[open]")
        expect(dialog.get_by_role("heading")).to_have_text("用问卷答案更新个人资料？")
        no_overflow(page)
        shot(page, "overwrite", width, full=False)
        dialog.get_by_role("button", name="取消", exact=True).click()
        expect(page.locator("dialog[open]")).to_have_count(0)
        frame.wait_for_function("() => window.__probe != null")
        assert frame.evaluate("() => window.__probe") == "已取消，个人资料未更新。"
        assert status(client)["latest"]["profile_revision"] == 2
        frame.evaluate(SAVE, STUDENT)
        page.locator("dialog[open]").get_by_role("button", name="更新", exact=True).click()
        expect(page).to_have_url(re.compile(re.escape(origin) + r"/profile(?:\?from=questionnaire)?$"))
        latest = status(client)["latest"]
        assert latest["profile_revision"] == 3 and latest["questionnaire_state"] is not None

        # Account menu: name, login email, closes on Escape and outside click, keyboard reaches 退出登录.
        # Fresh load: a client-side navigation moves focus to #main-content on the next frame, which would race these focus checks.
        page.goto(origin + "/profile")
        expect(tile(page, "基本情况")).to_be_visible()
        trigger = page.get_by_role("button", name=re.compile("^账号："))
        panel = page.locator(".account-menu-panel")
        expect(trigger).to_have_attribute("aria-expanded", "false")
        trigger.click()
        expect(panel).to_be_visible()
        expect(panel).to_contain_text(NAME)
        expect(panel).to_contain_text(email)
        box = panel.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width, box
        shot(page, "menu", width, full=False)
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        expect(trigger).to_be_focused()
        trigger.click()
        expect(panel).to_be_visible()
        page.get_by_role("heading", level=1).click()
        expect(panel).to_be_hidden()
        trigger.focus()
        page.keyboard.press("Enter")
        expect(panel).to_be_visible()
        page.keyboard.press("Tab")
        expect(panel.get_by_role("button", name="退出登录")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(r"/login"))
        return dict(questionnaire_revisions=[1, 3], page_revision=2, overwrite_cancel_kept_revision=2, resume_uploads=len(files))


def browse_edit_conflict_replace(browser, origin, width, client):
    """个人资料 browse view, one section edit and save, the conflict reload, the resume 替换 flow, nav fit."""
    confirm(client, STUDENT)
    upload(client, "【示例】旧简历.txt", "【示例】旧简历 华东某大学")
    context, page = open_page(browser, client, width)
    confirms = []
    page.on("request", lambda r: confirms.append(r.url) if r.url.endswith("/profile-intake/confirm") else None)
    with context:
        page.goto(origin + "/profile")
        expect(page.get_by_role("heading", level=1)).to_contain_text(NAME)
        expect(page.locator(".pb-id .sub")).to_contain_text("【示例】华东某大学")
        expect(page.locator(".tile h2")).to_have_text(TILES)
        scores = tile(page, "成绩与语言")
        expect(scores.locator(".pb-stats dt")).to_have_text(["成绩", "专业成绩排名", "六级", "雅思"])
        expect(scores.locator(".pb-stats dd")).to_have_text(["89.6/100", "3/86", "612", "7.0"])
        expect(page.locator(".pb-year")).to_have_text(["2025", "2024"])
        expect(tile(page, "研究兴趣")).to_contain_text("平台治理")
        expect(tile(page, "目标与偏好")).to_contain_text("挑战与较匹配目标兼顾")
        resume = page.locator(".pb-resume")
        expect(resume).to_contain_text("【示例】旧简历.txt")
        expect(resume).to_contain_text(re.compile(r"\d+月\d+日上传"))
        for title in TILES:
            edit = page.get_by_role("button", name=f"编辑{title}")
            expect(edit).to_be_visible()
            assert edit.evaluate("e => getComputedStyle(e).opacity") == "1", title  # always visible, not hover-only
        expect(page.locator("main")).not_to_contain_text(re.compile(r"\bv\d|版本|画像"), use_inner_text=True)
        no_overflow(page)
        shot(page, "profile", width)

        scores.get_by_role("button", name="编辑成绩与语言").click()
        expect(scores).to_have_class(re.compile(r"\bis-editing\b"))
        # The tile being edited grows; its neighbour keeps its own height (no stretched empty space).
        gap = page.evaluate("""() => { const t = [...document.querySelectorAll('.tile')].find(e => e.querySelector('h2').textContent === '基本情况');
          return t.getBoundingClientRect().bottom - t.lastElementChild.getBoundingClientRect().bottom; }""")
        assert gap <= 40, gap
        if width > 1080:
            assert tile(page, "基本情况").bounding_box()["height"] < scores.bounding_box()["height"]
        scores.get_by_label("总人数", exact=True).fill("")
        scores.get_by_role("button", name="保存", exact=True).click()
        expect(scores.get_by_role("alert")).to_have_text("排名与总人数要一起填写。")
        assert not confirms
        scores.get_by_label("总人数", exact=True).fill("86")
        scores.get_by_label("成绩", exact=True).fill("91.2")
        no_overflow(page)
        shot(page, "edit", width)
        scores.get_by_role("button", name="保存", exact=True).click()
        expect(scores.get_by_role("status")).to_have_text("已保存。")
        expect(scores.locator(".pb-stats dd").first).to_have_text("91.2/100")
        latest = status(client)["latest"]
        saved = latest["student_profile"]
        assert latest["profile_revision"] == 2 and latest["questionnaire_state"] is None and saved["background"]["grade_value"] == 91.2
        assert saved["english"]["exams"] == STUDENT["english"]["exams"] and len(saved["experience"]["projects"]) == 3

        # Another save lands while 基本情况 is open: the save is refused and the form reloads the latest values.
        basic = tile(page, "基本情况")
        basic.get_by_role("button", name="编辑基本情况").click()
        basic.get_by_label("本科专业", exact=True).fill("【示例】页面修改的专业")
        other = deepcopy(saved)
        other["background"].update(major="【示例】别处保存的专业", minor="【示例】别处保存的辅修")
        confirm(client, other)
        with page.expect_response(lambda r: r.url.endswith("/profile-intake/confirm")) as clash:
            basic.get_by_role("button", name="保存", exact=True).click()
        assert clash.value.status == 409
        expect(basic.get_by_role("alert")).to_contain_text("刚在别处更新过")
        expect(basic.get_by_label("本科专业", exact=True)).to_have_value("【示例】别处保存的专业")
        expect(basic.get_by_label("辅修（可选）", exact=True)).to_have_value("【示例】别处保存的辅修")
        assert status(client)["latest"]["profile_revision"] == 3
        shot(page, "conflict", width)
        basic.get_by_label("本科专业", exact=True).fill("【示例】页面修改的专业")
        basic.get_by_role("button", name="保存", exact=True).click()
        expect(basic.get_by_role("status")).to_have_text("已保存。")
        latest = status(client)["latest"]
        background = latest["student_profile"]["background"]
        assert latest["profile_revision"] == 4 and background["major"] == "【示例】页面修改的专业" and background["minor"] == "【示例】别处保存的辅修"

        # Cross-discipline target: written as the questionnaire's catalog object; mentor matching accepts it.
        first, second = disciplines()[0], disciplines()[51]
        interests = tile(page, "研究兴趣")
        for target in (first, second):
            interests.get_by_role("button", name="编辑研究兴趣").click()
            interests.get_by_label("跨方向", exact=True).select_option("想跨到其他学科")
            if target is first:
                interests.get_by_role("button", name="保存", exact=True).click()
                expect(interests.get_by_role("alert")).to_have_text("请选择想转向的学科。")
            interests.get_by_label("目标学科门类", exact=True).select_option(target["group"])
            interests.get_by_label("目标学科", exact=True).select_option(target["id"])
            interests.get_by_role("button", name="保存", exact=True).click()
            expect(interests.get_by_role("status")).to_have_text("已保存。")
            expect(interests).to_contain_text(target["name"])
            transition = status(client)["latest"]["student_profile"]["transition"]
            # An edited target replaces the whole object, so no id or name of the earlier discipline remains.
            assert transition["target_discipline"] == {**target, "selection_source": "user_selected"}, transition
            assert mentor_accepts(client)["accepted"], mentor_accepts(client)
        expect(interests).not_to_contain_text(first["name"])

        # 暂无硬性条件 → a written condition: stored as the questionnaire's hard_constraints entry; mentor matching accepts it.
        goals = tile(page, "目标与偏好")
        goals.get_by_role("button", name="编辑目标与偏好").click()
        goals.get_by_label("硬性条件", exact=True).select_option("有必须满足的条件")
        goals.get_by_role("button", name="保存", exact=True).click()
        expect(goals.get_by_role("alert")).to_have_text("请写明必须满足的条件。")
        goals.get_by_label("必须满足的条件", exact=True).fill("【示例】必须有明确资助")
        goals.get_by_role("button", name="保存", exact=True).click()
        expect(goals.get_by_role("status")).to_have_text("已保存。")
        expect(goals).to_contain_text("【示例】必须有明确资助")
        constraints = status(client)["latest"]["student_profile"]["constraints"]
        assert constraints["mode"] == "有必须满足的条件" and not constraints["description"], constraints
        assert constraints["hard_constraints"] == {"其他条件稍后补充": {"description": "【示例】必须有明确资助"}}, constraints
        assert mentor_accepts(client)["accepted"], mentor_accepts(client)

        # A slow save: while it is in flight its form is locked and no other section opens; afterwards a new draft stays open.
        gate = SERVER["save_gate"]
        scores = tile(page, "成绩与语言")
        scores.get_by_role("button", name="编辑成绩与语言").click()
        scores.get_by_label("成绩", exact=True).fill("92.5")
        gate.arm()
        try:
            scores.get_by_role("button", name="保存", exact=True).click()
            assert gate.arrived.wait(10)
            expect(scores.get_by_label("成绩", exact=True)).to_be_disabled()
            for title in TILES:
                if title != "成绩与语言":
                    expect(page.get_by_role("button", name=f"编辑{title}")).to_be_disabled()
            page.get_by_role("button", name="编辑基本情况").click(force=True)
            expect(tile(page, "基本情况").get_by_label("辅修（可选）", exact=True)).to_have_count(0)
            no_overflow(page)
            shot(page, "slow-save", width, full=False)
        finally:
            gate.release.set()
        expect(scores.get_by_role("status")).to_have_text("已保存。")
        basic = tile(page, "基本情况")
        basic.get_by_role("button", name="编辑基本情况").click()
        basic.get_by_label("辅修（可选）", exact=True).fill("【示例】保存之后的草稿")
        page.wait_for_timeout(1000)
        expect(basic.get_by_label("辅修（可选）", exact=True)).to_have_value("【示例】保存之后的草稿")
        assert status(client)["latest"]["student_profile"]["background"]["grade_value"] == 92.5
        basic.get_by_role("button", name="取消", exact=True).click()

        # 替换: the new file becomes current, the old one stays in the file store; re-choosing it adds nothing.
        posts = []
        page.on("request", lambda r: posts.append(r.url) if r.method == "POST" and r.url.endswith("/materials/files") else None)
        with page.expect_file_chooser() as chooser:
            resume.get_by_role("button", name="替换").click()
        chooser.value.set_files(resume_file("【示例】新简历.txt"))
        expect(resume).to_contain_text("【示例】新简历.txt")
        assert call(client, "GET", "/materials/current-resume")["filename"] == "【示例】新简历.txt"
        files = call(client, "GET", "/materials/files")
        assert sorted(f["filename"] for f in files) == ["【示例】新简历.txt", "【示例】旧简历.txt"]
        assert [f["filename"] for f in files if f["current_resume"]] == ["【示例】新简历.txt"]
        with page.expect_file_chooser() as chooser:
            resume.get_by_role("button", name="替换").click()
        chooser.value.set_files(resume_file("【示例】新简历.txt"))
        page.wait_for_timeout(1000)
        expect(resume.get_by_role("button", name="替换")).to_be_enabled()
        assert len(posts) == 1 and len(call(client, "GET", "/materials/files")) == 2
        # The file stored before this page opened, chosen again: the mark moves back, nothing is stored again.
        with page.expect_file_chooser() as chooser:
            resume.get_by_role("button", name="替换").click()
        chooser.value.set_files(resume_file("【示例】旧简历.txt", "【示例】旧简历 华东某大学"))
        expect(resume).to_contain_text("【示例】旧简历.txt")
        assert call(client, "GET", "/materials/current-resume")["filename"] == "【示例】旧简历.txt"
        assert len(posts) == 1 and len(call(client, "GET", "/materials/files")) == 2
        no_overflow(page)
        shot(page, "replaced", width, full=False)

        fits = {}
        if width > 900:
            for size in (1024, 1100, 1280):
                page.set_viewport_size({"width": size, "height": 700})
                page.goto(origin + "/profile")
                expect(page.locator(".primary-nav a")).to_have_text(["首页", *AREAS])
                expect(page.get_by_role("navigation", name="我的资料内的功能").get_by_role("link")).to_have_text(TABS)
                fits[size] = page.evaluate("""() => {
                  const bar = document.querySelector('.app-header-bar'), links = [...document.querySelectorAll('.primary-nav a')];
                  return { bar: bar.getBoundingClientRect().height, overflow: bar.scrollWidth - bar.clientWidth,
                    tallest: Math.max(...links.map(a => a.getBoundingClientRect().height)),
                    clear: links.at(-1).getBoundingClientRect().right <= document.querySelector('.header-actions').getBoundingClientRect().left,
                    page: document.documentElement.scrollWidth <= innerWidth }; }""")
                assert fits[size] == {"bar": 60, "overflow": 0, "tallest": 36, "clear": True, "page": True}, (size, fits[size])
                page.screenshot(path=PROOF / f"nav-{size}.png", clip={"x": 0, "y": 0, "width": size, "height": 120})
        return dict(revisions=status(client)["latest"]["profile_revision"], conflict_status=clash.value.status, resume_files=2,
                    mentor_contract="accepted", nav=fits)


def contact_survives_and_questionnaire_merges(browser, origin, width, client):
    """Contact on 个人资料, kept across section saves; a later questionnaire save keeps the newer page edits."""
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + "/application-profile")
        frame = questionnaire(page)
        frame.evaluate(SAVE_WITH_CONTACT, dict(student=STUDENT, contact=dict(name="", phone="", email="")))
        consent = page.get_by_role("dialog", name="保存到个人资料", exact=True)
        consent.get_by_role("checkbox").check()
        consent.get_by_role("button", name="保存到个人资料").click()
        expect(page).to_have_url(re.compile(re.escape(origin) + r"/profile(?:\?from=questionnaire)?$"))
        basic = tile(page, "基本情况")
        basic.get_by_role("button", name="编辑基本情况").click()
        basic.get_by_label("本科专业", exact=True).fill("软件工程")
        basic.get_by_label("姓名（可选）", exact=True).fill("【示例】林同学")
        basic.get_by_label("手机（可选）", exact=True).fill("+86 138-0000 0000")
        basic.get_by_label("邮箱（可选）", exact=True).fill("lin@example.org")
        no_overflow(page)
        shot(page, "contact-edit", width)
        basic.get_by_role("button", name="保存", exact=True).click()
        expect(basic.get_by_role("status")).to_have_text("已保存。")
        for text in ("【示例】林同学", "+86 138-0000 0000", "lin@example.org", "软件工程"):
            expect(basic).to_contain_text(text)
        no_overflow(page)
        shot(page, "contact", width)
        contact = status(client)["latest"]["original_profile"]["contact"]
        assert contact == dict(name="【示例】林同学", phone="+86 138-0000 0000", email="lin@example.org"), contact
        # A later section save keeps the contact.
        goals = tile(page, "目标与偏好")
        goals.get_by_role("button", name="编辑目标与偏好").click()
        goals.get_by_label("申请策略", exact=True).select_option("以挑战性目标为主")
        goals.get_by_role("button", name="保存", exact=True).click()
        expect(goals.get_by_role("status")).to_have_text("已保存。")
        assert status(client)["latest"]["original_profile"]["contact"] == contact
        # Bad values are refused before anything is sent.
        basic.get_by_role("button", name="编辑基本情况").click()
        basic.get_by_label("邮箱（可选）", exact=True).fill("not-an-email")
        basic.get_by_role("button", name="保存", exact=True).click()
        expect(basic.get_by_role("alert")).to_have_text("邮箱格式不正确。")
        basic.get_by_role("button", name="取消", exact=True).click()

        # The questionnaire reopens with its older answers; changing a different answer keeps the page edits.
        revision = status(client)["latest"]["profile_revision"]
        page.goto(origin + "/application-profile")
        frame = questionnaire(page)
        answers = deepcopy(STUDENT)
        answers["priorities"] = dict(answers["priorities"], selected=["地区与城市"])
        frame.evaluate(SAVE_WITH_CONTACT, dict(student=answers, contact=dict(name="", phone="", email="")))
        page.locator("dialog[open]").get_by_role("button", name="更新", exact=True).click()
        expect(page).to_have_url(re.compile(re.escape(origin) + r"/profile(?:\?from=questionnaire)?$"))
        latest = status(client)["latest"]
        assert latest["profile_revision"] == revision + 1 and latest["questionnaire_state"] is not None
        assert latest["student_profile"]["background"]["major"] == "软件工程"
        assert latest["student_profile"]["strategy"]["strategy"] == "以挑战性目标为主"
        assert latest["student_profile"]["priorities"]["selected"] == ["地区与城市"]
        basic = tile(page, "基本情况")
        for text in ("【示例】林同学", "+86 138-0000 0000", "lin@example.org", "软件工程"):
            expect(basic).to_contain_text(text)
        expect(tile(page, "目标与偏好")).to_contain_text("以挑战性目标为主")
        no_overflow(page)
        shot(page, "contact-merged", width)
        return dict(revision=latest["profile_revision"])


def empty_sections_and_resume_fill(browser, origin, width, client):
    """No profile yet: every tile empty with its entries; 从简历补全 proposes values the user ticks; consent asked once."""
    call(client, "PATCH", "/account/profile", json={"university": "【示例】旧填写大学", "major": "【示例】旧填写专业"})
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + "/profile")
        expect(page.locator(".pb-id .sub")).to_have_text("补全背景、经历与目标。")
        expect(page.locator(".pb-resume")).to_contain_text("未上传")
        expect(page.locator(".tile.is-empty")).to_have_count(5)
        for title in TILES:
            section = tile(page, title)
            expect(section.get_by_text("未填写。")).to_be_visible()
            expect(section.get_by_role("link", name="用入门问卷填写")).to_have_attribute("href", "/application-profile")
            expect(section.get_by_role("button", name="上传简历")).to_have_count(1 if title in RESUME_TILES else 0)
        no_overflow(page)
        shot(page, "empty", width)

        basic = tile(page, "基本情况")
        basic.get_by_role("button", name="编辑基本情况").click()
        expect(basic.get_by_label("本科院校", exact=True)).to_have_value("【示例】旧填写大学")
        expect(basic.get_by_label("本科专业", exact=True)).to_have_value("【示例】旧填写专业")
        expect(basic.locator('input[type="checkbox"][required]')).to_have_count(1)
        basic.get_by_role("button", name="取消", exact=True).click()

        calls = len(model_calls)
        experience = tile(page, "经历与成果")
        with page.expect_file_chooser() as chooser:
            experience.get_by_role("button", name="上传简历").click()
        chooser.value.set_files(resume_file("【示例】我的简历.txt"))
        dialog = page.locator("dialog[open]")
        expect(dialog.get_by_role("heading")).to_have_text("从简历补全经历与成果")
        read = dialog.get_by_role("button", name="读取简历")
        expect(read).to_be_disabled()
        dialog.get_by_label("同意将简历文字发送至 DeepSeek").check()
        # A slow extraction: closing and reopening the dialog joins the request in flight; the model is called once.
        MODEL_GATE.clear()
        try:
            read.click()
            wait_for(lambda: len(model_calls) == calls + 1, "the extraction did not reach the model")
            expect(dialog.get_by_role("button", name="正在读取…")).to_be_disabled()
            dialog.get_by_role("button", name="取消", exact=True).click()
            expect(page.locator("dialog[open]")).to_have_count(0)
            experience.get_by_role("button", name="从简历补全").click()
            dialog = page.locator("dialog[open]")
            expect(dialog.get_by_role("button", name="正在读取…")).to_be_disabled()
        finally:
            MODEL_GATE.set()
        expect(dialog.get_by_role("checkbox", name=re.compile("【示例】校园媒体调研"))).to_be_checked()
        assert len(model_calls) == calls + 1
        dialog.get_by_role("button", name="填入所选").click()
        expect(dialog.get_by_role("alert")).to_have_text("请先勾选同意保存。")
        assert status(client)["latest"] is None
        dialog.get_by_label("同意保存我的个人资料").check()
        no_overflow(page)
        shot(page, "fill", width, full=False)
        dialog.get_by_role("button", name="填入所选").click()
        expect(page.locator("dialog[open]")).to_have_count(0)
        expect(experience).to_contain_text("【示例】校园媒体调研")
        latest = status(client)["latest"]
        assert latest["profile_revision"] == 1 and "本科背景未填写" in latest["gaps"]
        assert [p["name"] for p in latest["student_profile"]["experience"]["projects"]] == ["【示例】校园媒体调研"]

        # Same resume, another section: proposals come from the first extraction; unticked items are not saved.
        scores = tile(page, "成绩与语言")
        scores.get_by_role("button", name="从简历补全").click()
        dialog = page.locator("dialog[open]")
        expect(dialog.get_by_role("checkbox", name=re.compile("六级"))).to_be_checked()
        dialog.get_by_role("checkbox", name=re.compile("排名")).uncheck()
        dialog.get_by_role("button", name="填入所选").click()
        expect(page.locator("dialog[open]")).to_have_count(0)
        expect(scores.locator(".pb-stats dt")).to_have_text(["成绩", "六级"])
        background = status(client)["latest"]["student_profile"]["background"]
        assert background["grade_value"] == 88.5 and background["rank"] is None and len(model_calls) == calls + 1
        no_overflow(page)
        shot(page, "filled", width)

        # A lost response: the retry reuses the request id, so the server replays the result and the model is not called again.
        with page.expect_file_chooser() as chooser:
            page.locator(".pb-resume").get_by_role("button", name="替换").click()
        chooser.value.set_files(resume_file("【示例】另一份简历.txt", RESUME_TEXT + "\n【示例】另一版"))
        expect(page.locator(".pb-resume")).to_contain_text("【示例】另一份简历.txt")
        before = len(model_calls)
        tile(page, "基本情况").get_by_role("button", name="从简历补全").click()
        dialog = page.locator("dialog[open]")
        dialog.get_by_label("同意将简历文字发送至 DeepSeek").check()
        page.evaluate("window.__dropNextParse = true")
        dialog.get_by_role("button", name="读取简历").click()
        expect(dialog.get_by_role("alert")).to_have_text("读取没有成功，请稍后重试。")
        assert len(model_calls) == before + 1
        dialog.get_by_role("button", name="读取简历").click()
        expect(dialog.get_by_role("checkbox", name=re.compile("本科院校"))).to_be_visible()
        assert len(model_calls) == before + 1
        dialog.get_by_role("button", name="取消", exact=True).click()
        return dict(model_calls=len(model_calls) - calls, revisions=2)


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        origin = f"http://127.0.0.1:{listener.getsockname()[1]}"
        root = Path(directory)
        app = create_web_app(Settings(root / "data", "test-server-key", collection_enabled=False),
                             account_settings=AccountSettings(data_dir=root / "accounts", public_origin=origin),
                             frontend_dir=ROOT / "frontend/dist", enqueue=lambda _: None, notice_enqueue=lambda _: None)
        SERVER["profiles"] = app.state.profiles
        SERVER["save_gate"] = SaveGate(app)
        server = uvicorn.Server(uvicorn.Config(SERVER["save_gate"], log_level="warning", access_log=False))
        worker = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
        with (patch.object(assist, "call_model", synthetic_model),
              patch.dict(os.environ, {"DEEPSEEK_API_KEY": "synthetic-key-never-sent", "DEEPSEEK_MODEL": "deepseek-flash"}),
              patch.object(test_web, "HEADERS", {"Origin": origin, "X-Workspace-Client": "web"})):
            worker.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    time.sleep(.05)
                assert server.started
                expect.set_options(timeout=15000)
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv("BAOYAN_CHROMIUM_EXECUTABLE"),
                                                 chromium_sandbox=sys.platform.startswith("linux"))
                    for width in (1440, 390):
                        result = dict(width=width)
                        with httpx.Client(base_url=origin, trust_env=False) as fresh, httpx.Client(base_url=origin, trust_env=False) as seeded, \
                                httpx.Client(base_url=origin, trust_env=False) as newcomer, httpx.Client(base_url=origin, trust_env=False) as merger:
                            emails = {name: f"{name}-{width}@example.org" for name in ("fresh", "seeded", "newcomer", "merger")}
                            for name, client in (("fresh", fresh), ("seeded", seeded), ("newcomer", newcomer), ("merger", merger)):
                                test_web.signup(client, root / "accounts", emails[name])
                            result["questionnaire"] = new_user_and_questionnaire(browser, origin, width, fresh, emails["fresh"])
                            result["profile"] = browse_edit_conflict_replace(browser, origin, width, seeded)
                            result["empty"] = empty_sections_and_resume_fill(browser, origin, width, newcomer)
                            result["merge"] = contact_survives_and_questionnaire_merges(browser, origin, width, merger)
                        report["viewports"].append(result)
                    browser.close()
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive()
                gc.collect()


if __name__ == "__main__":
    PROOF.mkdir(parents=True, exist_ok=True)
    commits = subprocess.check_output(["git", "rev-list", "--parents", "-n", "1", "HEAD"], cwd=ROOT, text=True).split()
    report = dict(checkout=commits[0], parents=commits[1:], viewports=[], status="failed",
                  scope="Built application, authenticated API and SQLite; the resume extraction model result is synthetic.")
    try:
        main()
        report["status"] = "passed"
    finally:
        (PROOF / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf8")
        print(report, flush=True)
