"""个人资料, 入门问卷 and 我的资料 navigation in the built app, at desktop and narrow widths.

Real accounts, API and SQLite. Certificate recognition returns a fixed server-side
synthetic result; nothing reaches the network. All seeded data is fictional and marked 【示例】."""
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

# Allow lazy modules and account reads to settle on shared development and CI hosts.
expect.set_options(timeout=20000)

from baoyan.accounts import AccountSettings
from baoyan.modules.materials import certificates
from PIL import Image
from io import BytesIO
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "backend/tests"))
import test_web

PROOF = Path(os.getenv("BAOYAN_UI_PROOF_ROOT", str(ROOT / "var"))) / "profile-proof"
AREAS = ["我的资料", "导师推荐", "信息搜集", "面试准备", "申请进度"]
TABS = ["入门问卷", "个人画像", "我的材料"]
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
# The questionnaire's 保存到个人资料 calls this bridge (workspace-adapter submitCollection); the
# test calls it with a complete synthetic profile instead of answering all 18 questions.
SAVE = """(s) => { window.__probe = null; window.__workspaceCall('confirm', { profile: { schema_version: 'baoyan_student_profile.v1.0', student_profile: s },
  state: window.__workspaceGetSnapshot() }).then(() => { window.__probe = 'saved'; }, e => { window.__probe = e.message; }); }"""
SAVE_WITH_CONTACT = SAVE.replace("student_profile: s }", "student_profile: s.student, contact: s.contact }")
model_calls = []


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
    page.evaluate("""async () => { await new Promise(requestAnimationFrame); await Promise.all(document.getAnimations().filter(a => a.effect?.getComputedTiming().iterations !== Infinity).map(a => a.finished.catch(() => {}))); }""")
    page.screenshot(path=PROOF / f"{name}-{width}.png", full_page=full, animations="disabled")


def accept_dialog(dialog):
    dialog.accept()


def open_page(browser, client, width):
    context = browser.new_context(viewport={"width": width, "height": 900 if width > 600 else 844}, locale="zh-CN", timezone_id="Asia/Shanghai")
    context.set_default_timeout(20000)
    context.add_cookies([dict(name=c.name, value=c.value, domain="127.0.0.1", path="/") for c in client.cookies.jar])
    # Keep 不迷鹿 out of the way of bottom-right controls; it is a user preference, not under test here.
    context.add_init_script("try { localStorage.setItem('yanlu.bumilu.hidden', 'true'); } catch {}")
    page = context.new_page()
    page.on("dialog", accept_dialog)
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
    """New user: 我的资料 → 入门问卷, visit flips it to 个人资料; resume hook; direct questionnaire saves and three-way merge; account menu."""
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + "/workspace")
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

        frame.evaluate("() => { page = 17; render(); }")
        expect(frame.locator("#next")).to_have_text("保存")
        expect(frame.locator(".layout")).not_to_contain_text("画像", use_inner_text=True)
        no_overflow(page)
        shot(page, "intake-final", width)
        with page.expect_response(lambda r: r.url.endswith("/profile-intake/original/confirm")) as saved:
            frame.evaluate(SAVE, LONG_STUDENT)
            expect(page.get_by_role("dialog")).to_have_count(0)
        assert saved.value.status == 200
        expect(page).to_have_url(re.compile(re.escape(origin) + r"/profile(?:\?from=questionnaire)?$"))
        latest = status(client)["latest"]
        assert latest["profile_revision"] == 1 and latest["questionnaire_state"] is not None
        expect(page.locator(".pb-head")).to_contain_text("【示例】华东某大学")

        # A save on 个人资料 is newer than the questionnaire answers.
        tile(page, "择校偏好").get_by_role("button", name="编辑", exact=True).click()
        goals = page.get_by_role("dialog", name="择校偏好", exact=True)
        goals.get_by_label("申请策略", exact=True).select_option("以挑战性目标为主")
        # The whole profile, long answers included, is sent again for a one-field section save.
        with page.expect_response(lambda r: r.url.endswith("/profile-intake/confirm")) as long_save:
            goals.get_by_role("button", name="保存", exact=True).click()
        assert long_save.value.status == 200 and len(long_save.value.request.post_data_buffer) > 65_536
        expect(page.locator("p.pb-saved[role=status]")).to_have_text("已保存到个人画像。")
        latest = status(client)["latest"]
        assert latest["profile_revision"] == 2 and latest["questionnaire_state"] is None
        assert latest["student_profile"]["experience"]["manual_story"] == LONG

        page.goto(origin + "/application-profile")
        frame = questionnaire(page)
        frame.evaluate(SAVE, STUDENT)
        expect(page.get_by_role("dialog")).to_have_count(0)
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
        expect(panel).to_contain_text(email.split("@")[0])
        expect(panel).to_contain_text(email)
        box = panel.bounding_box()
        assert box["x"] >= 0 and box["x"] + box["width"] <= width, box
        shot(page, "menu", width, full=False)
        page.keyboard.press("Escape")
        expect(panel).to_be_hidden()
        expect(trigger).to_be_focused()
        trigger.click()
        expect(panel).to_be_visible()
        page.locator(".pb-key-numbers dt").first.click()
        expect(panel).to_be_hidden()
        trigger.focus()
        page.keyboard.press("Enter")
        expect(panel).to_be_visible()
        page.keyboard.press("Tab")
        expect(panel.get_by_role("button", name="退出登录")).to_be_focused()
        page.keyboard.press("Enter")
        expect(page).to_have_url(re.compile(r"/login"))
        return dict(questionnaire_revisions=[1, 3], page_revision=2, direct_save_without_dialog=True, resume_uploads=len(files))



def record_put(client, record):
    return call(client, 'PUT', '/profile-intake/records/' + record['id'], json=dict(record=record,
        expected_revision=status(client)['latest']['profile_revision'], request_id=str(uuid4())))


def editor(page):
    return page.locator('dialog.pb-editor[open]')


def save_editor(page):
    editor(page).get_by_role('button', name='保存', exact=True).click()
    expect(editor(page)).to_have_count(0)
    expect(page.locator('p.pb-saved[role=status]')).to_have_text('已保存到个人画像。')


def image_bytes():
    output = BytesIO()
    Image.new('RGB', (640, 420), 'ivory').save(output, 'PNG')
    return output.getvalue()


def portfolio_journey(browser, origin, width, client):
    confirm(client, STUDENT)
    saved = status(client)['latest']
    basic = {**saved['basic'], 'name': '【示例】林同学', 'phone': '13800000000', 'email': 'lin@example.org',
             'undergraduate_start': '2023-09', 'undergraduate_end': '2027-06', 'id_number': '110101200401010011'}
    saved = call(client, 'PUT', '/profile-intake/basic', json=dict(basic=basic, expected_revision=saved['profile_revision'], request_id=str(uuid4())))
    certificate = call(client, 'POST', '/materials/files', files={'file': ('【示例】省赛奖状.png', image_bytes(), 'image/png')}, data={'category': 'award_certificate'})
    award = next(record for record in saved['resume_records'] if record['category'] == 'competition')
    award['file_ids'] = [certificate['id']]; award['featured'] = True
    record_put(client, award)
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + '/profile')
        expect(page.locator('.pb-identity h2')).to_have_text('【示例】林同学')
        expect(page.locator('.pb-head')).to_contain_text('2023-09 — 2027-06')
        expect(page.locator('.pb-head')).to_contain_text('平台治理')
        expect(page.locator('.pb-key-numbers dt')).to_have_text(['均分', '排名', '语言成绩'])
        expect(page.get_by_label('均分：89.6/100', exact=True)).to_be_visible()
        expect(page.get_by_label('排名：3/86', exact=True)).to_be_visible()
        expect(page.get_by_label('语言成绩：612六级', exact=True)).to_be_visible()
        expect(page.get_by_role('tab')).to_have_count(0)
        expect(page.locator('.pb-history')).to_be_visible()
        expect(page.locator('.pb-goals')).to_be_visible()
        expect(page.get_by_text('正在读取证书记录…', exact=True)).to_be_hidden()
        left, right = page.evaluate("() => ['.pb-history', '.pb-goals'].map(selector => document.querySelector(selector).getBoundingClientRect().toJSON())")
        if width == 1440:
            assert abs(left['y'] - right['y']) < 2 and left['x'] + left['width'] < right['x'] and 1.8 <= left['width'] / right['width'] <= 2.5, (left, right)
            page.evaluate('window.scrollTo(0, 650)')
            assert page.locator('.pb-goals').evaluate('(el) => getComputedStyle(el).position') == 'sticky'
            sticky_top = page.locator('.pb-goals').bounding_box()['y']
            assert 120 <= sticky_top <= 140, sticky_top
            page.evaluate('window.scrollTo(0, 0)')
        else:
            assert left['y'] + left['height'] <= right['y']
        # The name card stores/replaces the account-bound current resume, with a visible upload date.
        current = page.locator('.pb-current-resume')
        expect(current).to_contain_text('未上传简历')
        page.get_by_label('上传或替换当前简历', exact=True).set_input_files(resume_file('【示例】名片简历.txt'))
        expect(current).to_contain_text('【示例】名片简历.txt')
        expect(current.locator('time')).to_be_visible()
        with page.expect_file_chooser() as chooser:
            current.get_by_role('button', name='替换', exact=True).click()
        chooser.value.set_files(resume_file('【示例】名片新版简历.txt', '【示例】新版名片简历'))
        expect(current).to_contain_text('【示例】名片新版简历.txt')
        expect(current.get_by_role('button', name='替换', exact=True)).to_be_enabled()
        page.get_by_label('上传或替换当前简历', exact=True).set_input_files(resume_file('【示例】名片简历.txt'))
        expect(current).to_contain_text('【示例】名片简历.txt')
        assert len([f for f in call(client, 'GET', '/materials/files') if f['category'] == 'resume']) == 2
        featured = page.get_by_role('region', name='精选', exact=True)
        award_card = featured.get_by_role('article', name=award['name'], exact=True)
        award_card.get_by_role('button', name='翻面看奖状').click()
        expect(award_card.get_by_role('img')).to_be_visible()
        shot(page, 'featured-flip', width)
        award_card.get_by_role('button', name='返回正面').click()
        expect(award_card.get_by_role('button', name=award['name'])).to_be_visible()
        award_card.get_by_role('button', name=award['name']).click()
        expect(page.locator('.pb-detail h2')).to_have_text(award['name'])
        expect(page.locator('.pb-detail')).to_contain_text(certificate['filename'])
        expect(page.locator('.pb-detail').get_by_role('img')).to_be_visible()
        page.get_by_role('button', name='← 履历').click()
        expect(featured).to_be_visible()
        expect(page.get_by_role('region', name='技能与证书', exact=True)).to_contain_text('访谈与田野调查')
        expect(page.get_by_role('region', name='语言考试', exact=True)).to_contain_text('英语')
        shot(page, 'portfolio', width)
        award_row = page.get_by_role('region', name='竞赛获奖', exact=True).get_by_role('article', name=award['name'], exact=True)
        award_row.get_by_role('button', name='编辑', exact=True).click()
        expect(editor(page).get_by_role('button', name='上传文件', exact=True)).to_have_count(0)
        editor(page).get_by_role('checkbox', name=certificate['filename'], exact=True).uncheck()
        save_editor(page)
        award_row.get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_role('checkbox', name=certificate['filename'], exact=True).check()
        save_editor(page)
        assert certificate['id'] in next(r for r in status(client)['latest']['resume_records'] if r['id'] == award['id'])['file_ids']
        # Imported skills/languages remain editable, and nested project outcomes remain visible.
        skills = page.get_by_role('region', name='技能与证书', exact=True)
        skills.get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_role('checkbox', name='编程与计算建模', exact=True).check()
        save_editor(page)
        expect(skills).to_contain_text('编程与计算建模')
        language_info = page.get_by_role('region', name='语言考试', exact=True).get_by_role('article', name='语言信息', exact=True)
        language_info.get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_role('checkbox', name='日语', exact=True).check()
        save_editor(page)
        expect(language_info).to_contain_text('日语')
        course_project = page.get_by_role('region', name='科研经历', exact=True).get_by_role('article', name='【示例】地方媒体融合转型中的编辑角色', exact=True)
        course_project.get_by_role('button', name='【示例】地方媒体融合转型中的编辑角色', exact=True).click()
        expect(page.locator('.pb-detail')).to_contain_text('获优秀论文')
        page.get_by_role('button', name='← 履历').click()


        # Create, pin, edit and delete a record; all writes use the confirmed account identity.
        research = page.get_by_role('region', name='科研经历', exact=True)
        research.get_by_role('button', name='新增科研经历').click()
        editor(page).get_by_label('名称', exact=True).fill('【示例】新增研究')
        editor(page).get_by_label('角色', exact=True).fill('负责人')
        editor(page).get_by_label('单位', exact=True).fill('【示例】实验室')
        editor(page).get_by_label('开始年月', exact=True).fill('2025-03')
        editor(page).get_by_label('结束年月', exact=True).fill('2025-06')
        editor(page).get_by_label('描述', exact=True).fill('【示例】负责数据分析\n【示例】完成访谈编码')
        editor(page).get_by_label('置顶到精选').check()
        editor(page).get_by_label('精选顺序').fill('0')
        editor(page).get_by_label(certificate['filename'], exact=True).check()
        with page.expect_response(lambda r: '/profile-intake/records/' in r.url and r.request.method == 'PUT') as created:
            save_editor(page)
        owner = call(client, 'GET', '/auth/me')['id']
        assert created.value.request.headers['x-workspace-user'] == owner
        expect(featured).to_contain_text('【示例】新增研究')
        new = next(record for record in status(client)['latest']['resume_records'] if record['name'] == '【示例】新增研究')
        card = research.get_by_role('article', name='【示例】新增研究', exact=True)
        card.get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_label('名称', exact=True).fill('【示例】已修改研究')
        save_editor(page)
        expect(research).to_contain_text('【示例】已修改研究')
        assert next(record for record in status(client)['latest']['resume_records'] if record['id'] == new['id'])['file_ids'] == [certificate['id']]
        research.get_by_role('article', name='【示例】已修改研究', exact=True).get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_role('button', name='删除这条履历').click()
        expect(editor(page)).to_have_count(0)
        expect(research.get_by_role('article', name='【示例】已修改研究', exact=True)).to_have_count(0)
        assert new['id'] not in [record['id'] for record in status(client)['latest']['resume_records']]

        # Editing migrated records must preserve the source slot and rich questionnaire fields.
        education = page.get_by_role('region', name='教育与成绩', exact=True)
        before = next(record for record in status(client)['latest']['resume_records'] if record['category'] == 'education')
        education.get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_label('本科专业', exact=True).fill('【示例】计算传播')
        save_editor(page)
        after = next(record for record in status(client)['latest']['resume_records'] if record['id'] == before['id'])
        assert (after['source_section'], after['source_key']) == (before['source_section'], before['source_key'])
        assert after['details']['rank'] == before['details']['rank']
        expect(page.locator('.pb-head')).to_contain_text('【示例】计算传播')

        # Basic edits retain sensitive optional fields and update the header; the school link opens the canonical education record.
        page.get_by_role('button', name='编辑基本情况').click()
        expect(editor(page).get_by_label('姓名', exact=True)).to_have_value('【示例】林同学')
        expect(editor(page).get_by_label('身份证号（可选）', exact=True)).to_have_value(basic['id_number'])
        editor(page).get_by_label('手机', exact=True).fill('13900000000')
        editor(page).get_by_label('本科毕业年月', exact=True).fill('2027-07')
        save_editor(page)
        assert status(client)['latest']['basic']['id_number'] == basic['id_number']
        expect(page.locator('.pb-head')).to_contain_text('2027-07')
        page.get_by_role('button', name='编辑基本情况').click()
        editor(page).get_by_role('button', name='编辑本科背景').click()
        expect(editor(page).get_by_label('本科专业', exact=True)).to_have_value('【示例】计算传播')
        editor(page).get_by_role('button', name='取消', exact=True).click()

        # Dirty-close rejection and route blocking must retain the open form and its draft.
        page.get_by_role('button', name='编辑基本情况').click()
        editor(page).get_by_label('姓名', exact=True).fill('【示例】未保存姓名')
        page.remove_listener('dialog', accept_dialog)
        page.once('dialog', lambda dialog: dialog.dismiss())
        editor(page).get_by_role('button', name='关闭', exact=True).click()
        expect(editor(page)).to_be_visible()
        expect(editor(page).get_by_label('姓名', exact=True)).to_have_value('【示例】未保存姓名')
        page.on('dialog', accept_dialog)
        editor(page).get_by_role('button', name='取消', exact=True).click()
        assert status(client)['latest']['basic']['name'] == '【示例】林同学'

        # A stale editor is rejected, keeps the draft, and reloads only after explicit discard.
        education.get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_label('本科专业', exact=True).fill('【示例】过期资料草稿')
        latest = status(client)['latest']
        call(client, 'PUT', '/profile-intake/basic', json=dict(basic=latest['basic'], expected_revision=latest['profile_revision'], request_id=str(uuid4())))
        editor(page).get_by_role('button', name='保存', exact=True).click()
        expect(editor(page).get_by_role('alert')).to_contain_text('刚在别处更新')
        expect(editor(page).get_by_label('本科专业', exact=True)).to_have_value('【示例】过期资料草稿')
        editor(page).get_by_role('button', name='读取最新内容').click()
        expect(editor(page)).to_have_count(0)
        assert status(client)['latest']['student_profile']['background']['major'] == '【示例】计算传播'

        # Three goal groups expose only their own controls and preserve the other groups and facts.
        expect(page.locator('.pb-target')).to_contain_text('学术型硕士')
        for title in ('研究兴趣', '升学目标', '择校偏好'):
            expect(page.get_by_role('region', name=title, exact=True)).to_be_visible()
        page.get_by_role('region', name='升学目标', exact=True).get_by_role('button', name='编辑').click()
        expect(editor(page).get_by_label('地区', exact=True)).to_have_count(0)
        editor(page).get_by_label('发展备注（可选）', exact=True).fill('【示例】继续读博')
        save_editor(page)
        page.get_by_role('region', name='择校偏好', exact=True).get_by_role('button', name='编辑').click()
        expect(editor(page).get_by_role('group', name='升学路径', exact=True)).to_have_count(0)
        editor(page).get_by_label('硬性条件', exact=True).select_option('有必须满足的条件')
        editor(page).get_by_label('必须满足的条件', exact=True).fill('【示例】必须有明确资助')
        save_editor(page)
        latest = status(client)['latest']
        assert latest['student_profile']['career']['notes'] == '【示例】继续读博'
        assert latest['student_profile']['constraints']['hard_constraints']['其他条件稍后补充']['description'] == '【示例】必须有明确资助'
        assert latest['student_profile']['background']['major'] == '【示例】计算传播'
        shot(page, 'goals', width)

        # /files redirects to the unified page; new accounts have only the documents folder.
        file_folders = call(client, 'GET', '/materials/folders')
        assert len(file_folders) == 1 and file_folders[0]['system_key'] == 'documents'
        page.goto(origin + '/files')
        expect(page).to_have_url(origin + '/materials')
        expect(page.get_by_role('heading', level=1)).to_contain_text('我的材料')
        documents = page.get_by_role('region', name='做好的材料文件夹', exact=True)
        expect(documents).to_be_visible()
        before_ids = {record['id'] for record in status(client)['latest']['resume_records']}
        before_calls = len(model_calls)
        with page.expect_file_chooser() as chooser:
            documents.get_by_role('button', name='上传到做好的材料', exact=True).click()
        chooser.value.set_files({'name': '【示例】新证书.png', 'mimeType': 'image/png', 'buffer': image_bytes()})
        uploaded_certificate = documents.get_by_role('button', name=re.compile('^【示例】新证书.jpg'))
        expect(uploaded_certificate).to_be_visible()
        assert len(model_calls) == before_calls
        uploaded_certificate.click()
        preview = page.get_by_role('dialog', name='【示例】新证书.jpg', exact=True)
        expect(preview.get_by_role('img')).to_be_visible()
        preview.get_by_role('button', name='识别证书', exact=True).click()
        image_consent = page.get_by_role('dialog', name='识别证书', exact=True)
        expect(image_consent).to_contain_text('这张图片会发给 AI 识别。请先确认图片里没有身份证号、手机号等个人信息，或已遮挡。')
        expect(image_consent.get_by_role('button', name='确认识别', exact=True)).to_be_disabled()
        assert len(model_calls) == before_calls
        no_overflow(page); shot(page, 'image-consent', width, full=False)
        image_consent.get_by_role('button', name='取消', exact=True).click()
        expect(image_consent).to_be_hidden()
        expect(preview).to_be_visible()
        assert len(model_calls) == before_calls
        preview.get_by_role('button', name='识别证书', exact=True).click()
        page.keyboard.press('Escape')
        expect(image_consent).to_be_hidden()
        expect(preview).to_be_visible()
        assert len(model_calls) == before_calls
        preview.get_by_role('button', name='识别证书', exact=True).click()
        consent = image_consent.get_by_role('checkbox', name='我已确认图片中没有上述个人信息，或已遮挡。', exact=True)
        expect(consent).not_to_be_checked()
        consent.check()
        assert len(model_calls) == before_calls
        with page.expect_response(lambda r: r.url.endswith('/recognize') and r.request.method == 'POST') as recognized:
            image_consent.get_by_role('button', name='确认识别', exact=True).click()
        assert recognized.value.ok
        assert recognized.value.request.post_data_json['image_consent'] is True
        assert recognized.value.request.headers['x-workspace-user'] == owner
        expect(image_consent).to_be_hidden()
        expect(preview.get_by_role('status').filter(has_text='识别出')).to_have_text('识别出 2 条新记录，去个人画像确认')
        assert len(model_calls) == before_calls + 1
        assert {record['id'] for record in status(client)['latest']['resume_records']} == before_ids
        no_overflow(page); shot(page, 'recognition-result', width, full=False)
        page.get_by_role('link', name='去个人画像确认', exact=True).click()
        expect(page.locator('.inline-notice')).to_contain_text('有 2 条来自证书的新记录待确认')
        page.get_by_role('button', name='逐条确认', exact=True).click()
        confirmation = page.get_by_role('dialog', name='确认识别记录')
        expect(confirmation.get_by_role('button', name='确认选中记录')).to_be_disabled()
        expect(confirmation).to_contain_text('获奖人与姓名不一致')
        confirmation.get_by_label('名称', exact=True).first.fill('【示例】已核对奖项')
        confirmation.get_by_role('checkbox', name='写入第 1 条').check()
        shot(page, 'recognition-check', width, full=False)
        confirmation.get_by_role('button', name='确认选中记录').click()
        expect(confirmation).to_be_hidden()
        expect(page.get_by_role('status')).to_contain_text('已保存到个人画像。')
        expect(page.locator('.inline-notice')).to_contain_text('有 1 条来自证书的新记录待确认')
        page.goto(origin + '/materials')
        latest = status(client)['latest']
        inserted = [record for record in latest['resume_records'] if record['id'] not in before_ids]
        assert len(inserted) == 1 and inserted[0]['name'] == '【示例】已核对奖项' and len(inserted[0]['file_ids']) == 1
        assert not any(record['name'] == '【示例】未选奖项' for record in latest['resume_records'])
        recognized_file = next(file for file in call(client, 'GET', '/materials/files') if file['id'] == inserted[0]['file_ids'][0])
        assert recognized_file['filename'] == '2025-06_【示例】已核对奖项_一等奖.jpg'
        documents.get_by_role('button', name=re.compile('^' + re.escape(recognized_file['filename']))).click()
        preview = page.get_by_role('dialog', name=recognized_file['filename'], exact=True)
        expect(preview.get_by_role('img')).to_be_visible()
        # Recover still-unconfirmed suggestions after reload; viewing them never calls the model.
        preview.get_by_role('button', name='查看识别记录').click()
        expect(preview.get_by_role('status').filter(has_text='识别出')).to_have_text('识别出 1 条新记录，去个人画像确认')
        assert len(model_calls) == before_calls + 1
        page.reload()
        documents.get_by_role('button', name=re.compile('^' + re.escape(recognized_file['filename']))).click()
        preview.get_by_role('button', name='查看识别记录').click()
        expect(preview.get_by_role('status').filter(has_text='识别出')).to_contain_text('识别出 1 条新记录')
        preview.get_by_role('link', name='去个人画像确认', exact=True).click()
        expect(page.locator('.inline-notice')).to_contain_text('有 1 条来自证书的新记录待确认')
        assert len(model_calls) == before_calls + 1
        # The new preview has no delete control; verify the actual API still protects linked evidence.
        rejected = client.delete('/web-api/materials/files/' + recognized_file['id'], headers=test_web.HEADERS)
        assert rejected.status_code == 409 and rejected.json()['detail']['code'] == 'FILE_IN_USE', rejected.text
        assert any(f['id'] == recognized_file['id'] for f in call(client, 'GET', '/materials/files'))

        # Current resume replacement/deduplication uses the profile's existing name card.
        page.get_by_label('上传或替换当前简历', exact=True).set_input_files(resume_file('【示例】简历一.txt', '【示例】文件夹简历一'))
        expect(current).to_contain_text('【示例】简历一.txt')
        expect(page.get_by_label('上传或替换当前简历', exact=True)).to_be_enabled()
        with page.expect_file_chooser() as chooser:
            current.get_by_role('button', name='替换', exact=True).click()
        chooser.value.set_files(resume_file('【示例】简历二.txt', '【示例】另一份简历'))
        expect(current).to_contain_text('【示例】简历二.txt')
        # The input is disabled while an upload is in flight; setting files on it would be dropped silently.
        upload = page.get_by_label('上传或替换当前简历', exact=True)
        expect(upload).to_be_enabled()
        upload.set_input_files(resume_file('【示例】简历一.txt', '【示例】文件夹简历一'))
        expect(current).to_contain_text('【示例】简历一.txt')
        expect(current.get_by_role('button', name='替换', exact=True)).to_be_enabled()
        resumes = [file for file in call(client, 'GET', '/materials/files') if file['category'] == 'resume']
        assert len(resumes) == 4 and sum(file['current_resume'] for file in resumes) == 1
        page.goto(origin + '/materials')
        for resume in resumes:
            expect(documents.get_by_role('button', name=re.compile('^' + re.escape(resume['filename'])))).to_be_visible()
        # Top-level upload uses the same default folder. Non-images never offer certificate recognition.
        page.get_by_label('上传材料文件', exact=True).set_input_files(resume_file('【示例】补充材料.txt', '【示例】补充材料'))
        documents.get_by_role('button', name=re.compile('^【示例】补充材料.txt')).click()
        text_preview = page.get_by_role('dialog', name='【示例】补充材料.txt', exact=True)
        expect(text_preview.locator('pre')).to_have_text('【示例】补充材料')
        expect(text_preview.get_by_role('button', name='识别证书', exact=True)).to_have_count(0)
        assert len(model_calls) == before_calls + 1
        text_preview.get_by_role('button', name='关闭', exact=True).click()
        no_overflow(page); shot(page, 'folders', width)
        return dict(crud=True, featured_flip=True, goals=True, conflict_keeps_draft=True, files=True,
                    recognition_selected_only=True, recovered_without_model=True, linked_delete_rejected=True,
                    resume_deduplicated=True, files_redirect=True, image_consent_required=True)



def questionnaire_merge(browser, origin, width, client):
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + '/application-profile')
        frame = questionnaire(page)
        frame.evaluate(SAVE_WITH_CONTACT, dict(student=STUDENT, contact=dict(name='', phone='', email='')))
        expect(page.get_by_role('dialog')).to_have_count(0)
        expect(page).to_have_url(re.compile(re.escape(origin) + r'/profile(?:\?from=questionnaire)?$'))
        page.get_by_role('button', name='编辑基本情况').click()
        editor(page).get_by_label('姓名', exact=True).fill('【示例】林同学')
        editor(page).get_by_label('手机', exact=True).fill('+86 138-0000 0000')
        editor(page).get_by_label('邮箱', exact=True).fill('lin@example.org')
        save_editor(page)
        contact = status(client)['latest']['original_profile']['contact']
        assert contact == dict(name='【示例】林同学', phone='+86 138-0000 0000', email='lin@example.org')
        page.get_by_role('region', name='教育与成绩', exact=True).get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_label('本科专业', exact=True).fill('软件工程')
        save_editor(page)
        page.get_by_role('region', name='择校偏好', exact=True).get_by_role('button', name='编辑', exact=True).click()
        editor(page).get_by_label('申请策略', exact=True).select_option('以挑战性目标为主')
        save_editor(page)
        assert status(client)['latest']['original_profile']['contact'] == contact
        # Invalid email is rejected by browser validation; it cannot reach the save endpoint.
        page.get_by_role('button', name='编辑基本情况').click()
        editor(page).get_by_label('邮箱', exact=True).fill('not-an-email')
        before = status(client)['latest']['profile_revision']
        editor(page).get_by_role('button', name='保存', exact=True).click()
        assert not editor(page).get_by_label('邮箱', exact=True).evaluate('(field) => field.checkValidity()')
        assert status(client)['latest']['profile_revision'] == before
        editor(page).get_by_role('button', name='取消', exact=True).click()
        page.goto(origin + '/application-profile')
        frame = questionnaire(page)
        answers = deepcopy(STUDENT)
        answers['priorities'] = dict(answers['priorities'], selected=['地区与城市'])
        frame.evaluate(SAVE_WITH_CONTACT, dict(student=answers, contact=dict(name='', phone='', email='')))
        expect(page.get_by_role('dialog')).to_have_count(0)
        expect(page).to_have_url(re.compile(re.escape(origin) + r'/profile(?:\?from=questionnaire)?$'))
        latest = status(client)['latest']
        assert latest['profile_revision'] == before + 1
        assert latest['student_profile']['background']['major'] == '软件工程'
        assert latest['student_profile']['strategy']['strategy'] == '以挑战性目标为主'
        assert latest['student_profile']['priorities']['selected'] == ['地区与城市']
        assert latest['original_profile']['contact'] == contact
        expect(page.locator('.pb-head')).to_contain_text('软件工程')
        no_overflow(page); shot(page, 'questionnaire-merged', width)
        return dict(contact_retained=True, newer_page_edits_retained=True, questionnaire_changes_merged=True)


def empty_and_reduced(browser, origin, width, client):
    context, page = open_page(browser, client, width)
    with context:
        page.emulate_media(reduced_motion='reduce')
        page.goto(origin + '/profile')
        expect(page.get_by_role('link', name='去入门问卷', exact=True)).to_have_attribute('href', '/application-profile')
        expect(page.get_by_role('heading', level=1)).to_have_text('个人画像')
        expect(page.get_by_role('button',name='用 AI 修改')).to_be_visible()
        expect(page.get_by_role('link', name='去文件夹', exact=True)).to_have_attribute('href', '/files')
        expect(page.locator('.pb-key-numbers')).to_have_count(0)
        expect(page.locator('.pb-category-empty')).to_have_count(0)
        entries = page.get_by_label('还可以添加', exact=True)
        expect(entries).to_contain_text('还可以添加')
        expect(entries.get_by_role('button')).to_have_count(10)
        entries.get_by_role('button', name='科研经历', exact=True).click()
        expect(editor(page)).to_be_visible()
        editor(page).get_by_role('button', name='取消', exact=True).click()
        if width == 390: assert page.locator('.pb-goals').evaluate('(el) => getComputedStyle(el).position') == 'static'
        shot(page, 'empty-reduced-motion', width)
        page.get_by_role('button', name='编辑基本情况').click()
        editor(page).get_by_label('姓名', exact=True).fill('【示例】新同学')
        expect(editor(page)).not_to_contain_text('DeepSeek')
        editor(page).get_by_role('checkbox', name='同意保存我的个人画像并用于智能功能。', exact=True).check()
        save_editor(page)
        expect(page.locator('.pb-identity h2')).to_have_text('【示例】新同学')
        page.get_by_label('还可以添加', exact=True).get_by_role('button', name='论文与成果', exact=True).click()
        editor(page).get_by_label('名称', exact=True).fill('【示例】新论文')
        save_editor(page)
        expect(page.get_by_role('region', name='论文与成果', exact=True).get_by_role('article')).to_have_count(1)
        expect(page.locator('.pb-key-numbers')).to_have_count(0)
        page.get_by_role('region', name='论文与成果', exact=True).get_by_role('button', name='新增论文与成果').click()
        editor(page).get_by_label('名称', exact=True).fill('【示例】专利')
        editor(page).get_by_label('成果类型', exact=True).select_option('专利')
        save_editor(page)
        expect(page.get_by_role('region', name='论文与成果', exact=True).get_by_role('article')).to_have_count(2)
        page.get_by_role('article', name='【示例】新论文', exact=True).get_by_role('button', name='【示例】新论文').click()
        expect(page.locator('.pb-detail h2')).to_have_text('【示例】新论文')
        page.get_by_role('button', name='← 履历').click()
        expect(page.locator('.pb-target')).to_contain_text('未填写目标')
        page.goto(origin + '/files')
        expect(page).to_have_url(origin + '/materials')
        expect(page.get_by_role('region', name='做好的材料文件夹', exact=True)).to_contain_text('还没有材料，可以上传文件或开始制作。')
        expect(page.locator('.material-folder')).to_have_count(1)
        no_overflow(page); shot(page, 'empty-files-reduced-motion', width)
        return dict(empty_categories=10, reduced_motion_usable=True, first_save_consent=True)


async def certificate_model(config, instructions, payload, schema, **kwargs):
    assert payload == {'task': 'extract_certificate'} and len(kwargs['images']) == 1
    model_calls.append('certificate')
    return certificates.Extraction(items=[
        certificates.CertificateItem(name='【示例】新奖项', level='一等奖', organization='【示例】组委会', time='2025-06', recipient='另一位同学'),
        certificates.CertificateItem(name='【示例】未选奖项', level='二等奖', time='2025-07', recipient='【示例】林同学'),
    ]), {}, 'stub'


def main():
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(directory)
        app = create_web_app(Settings(root/'data', 'test-server-key', collection_enabled=False),
            account_settings=AccountSettings(data_dir=root/'accounts', public_origin=origin),
            frontend_dir=ROOT/'frontend/dist', enqueue=lambda _: None, notice_enqueue=lambda _: None)
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
        worker = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        with patch.object(test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}), patch.object(certificates, 'json_completion', certificate_model), patch.dict(os.environ, {'MODEL_API_KEY': 'synthetic-key'}):
            worker.start()
            try:
                for _ in range(1200):
                    if server.started: break
                    time.sleep(.05)
                assert server.started
                with sync_playwright() as pw:
                    browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), chromium_sandbox=sys.platform.startswith('linux'))
                    for width in (1440, 390):
                        result = dict(width=width)
                        for label, action in [('navigation', new_user_and_questionnaire), ('portfolio', portfolio_journey), ('empty', empty_and_reduced), ('merge', questionnaire_merge)]:
                            with httpx.Client(base_url=origin, trust_env=False) as client:
                                email = f'{label}-{width}@example.org'
                                test_web.signup(client, root/'accounts', email)
                                result[label] = action(browser, origin, width, client, email) if label == 'navigation' else action(browser, origin, width, client)
                        report['viewports'].append(result)
                    browser.close()
            finally:
                server.should_exit = True; worker.join(10); assert not worker.is_alive(); gc.collect()


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    report = dict(checkout=subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=ROOT, text=True).strip(), viewports=[], status='failed',
                  scope='Built application, real accounts/API/SQLite, synthetic certificate model; no external model or network.')
    try:
        main(); report['status'] = 'passed'
    finally:
        (PROOF/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
        print(report, flush=True)
