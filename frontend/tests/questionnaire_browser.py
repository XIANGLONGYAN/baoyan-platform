"""Questionnaire viewport, partial confirmation, account draft and resume reuse: real API/SQLite.

Only resume extraction is synthetic. Runs in sandboxed Chromium in CI.
"""
import json
from copy import deepcopy
import os
import socket
import sys
import threading
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

import httpx
import uvicorn
from playwright.sync_api import expect, sync_playwright

import profile_browser as profile
from baoyan.accounts import AccountSettings
from baoyan.modules.profile_intake import assist
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app
from test_profile_intake_original import confirmation

ROOT = Path(__file__).resolve().parents[2]
PROOF = ROOT / 'var/questionnaire-proof'

# Synthetic resume extraction, kept here so this test does not depend on profile_browser internals.
FACTS = {'name': '', 'phone': '', 'email': '', 'school': '【示例】华东某大学', 'major': '新闻传播学', 'rank': '5', 'cohort': '90',
         'rank_basis': '专业成绩排名', 'grade_value': '88.5', 'grade_scale': '100分制',
         'english': [{'type': 'CET-6', 'language': '英语', 'score': '600', 'scale': ''}],
         'experiences': [{'name': '【示例】校园媒体调研', 'organization': '', 'role': '主要参与者', 'period': '2025.03 – 2025.06', 'topic': '',
                          'tasks': [], 'types': ['调研、访谈与分析'], 'contribution': '负责问卷设计', 'outcomes': []}]}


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


def open_page(browser, client, width):
    context, page = profile.open_page(browser, client, width)
    context.add_init_script(DROP_PARSE)  # lets a test lose one parse response, as a dropped connection
    return context, page


async def synthetic_model(_settings, operation, content):
    profile.model_calls.append(operation)
    assert operation == 'parse-resume' and '【示例】' in content
    return deepcopy(FACTS), {'provider': 'synthetic'}


def fit(page, frame, width, actions=True):
    assert page.evaluate('document.documentElement.scrollHeight <= innerHeight + 2'), page.evaluate('[document.documentElement.scrollHeight, innerHeight]')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert frame.evaluate('document.documentElement.scrollHeight <= innerHeight + 2')
    assert frame.evaluate('document.documentElement.scrollWidth <= innerWidth')
    if actions:
        for selector in ('#prev', '#next'):
            expect(frame.locator(selector)).to_be_visible()
            assert frame.locator(selector).evaluate('(node) => { const r=node.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }')
    if width == 390:
        expect(frame.locator('#chapter-toggle')).to_be_visible()
    else:
        expect(frame.get_by_role('navigation', name='问卷章节')).to_be_visible()


def frame_of(page):
    expect(page.locator('iframe')).to_be_visible()
    return profile.questionnaire(page)


def section(frame, name, width):
    if width == 390:
        frame.locator('#chapter-toggle').click()
    frame.get_by_role('navigation', name='问卷章节').get_by_role('button', name=name, exact=True).click()


def consent(page):
    dialog = page.get_by_role('dialog', name='保存到个人资料', exact=True)
    expect(dialog.get_by_role('button', name='保存到个人资料')).to_be_disabled()
    dialog.get_by_role('checkbox', name='同意保存并处理我填写的资料。').check()
    dialog.get_by_role('button', name='保存到个人资料').click()


def journey(browser, client, origin, width):
    context, page = open_page(browser, client, width)
    with context:
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        page.goto(origin + '/application-profile')
        frame = frame_of(page)
        fit(page, frame, width)
        for text in ('在此设备保存进度', '资料如何使用', '研路寄语'):
            expect(frame.get_by_text(text, exact=False)).to_have_count(0)
        expect(frame.locator('input[type=file]')).to_be_visible()
        frame.locator('#next').click()
        frame.get_by_role('checkbox', name='正在准备材料', exact=True).check()
        with page.expect_response(lambda r: r.url.endswith('/original/draft') and r.request.method == 'POST'):
            frame.locator('#next').click()
        profile.wait_for(lambda: profile.call(client, 'GET', '/profile-intake/original/state')['state']['page'] == 1, 'page was not auto-saved')
        assert profile.call(client, 'GET', '/profile-intake')['latest'] is None
        fit(page, frame, width)
        page.reload()
        expect(page.get_by_text('上次保存：', exact=False)).to_be_visible()
        expect(page.get_by_role('button', name='继续填写', exact=True)).to_be_visible()
        expect(page.get_by_role('button', name='重新填一遍', exact=True)).to_be_visible()
        page.get_by_role('button', name='继续填写', exact=True).click()
        frame = frame_of(page)
        expect(frame.locator('#chapter-toggle')).to_contain_text('第 2/18 题')
        section(frame, '个人背景', width)
        frame.get_by_label('本科院校', exact=True).fill('【示例】部分填写大学')
        # A long question scrolls inside the frame; actions stay in the viewport.
        frame.get_by_label('本科专业', exact=True).fill('计算机科学')
        with page.expect_download() as download:
            page.get_by_role('button', name='下载', exact=True).click()
        answers = json.loads(Path(download.value.path()).read_text())
        assert answers['questionnaire']['data']['background']['major'] == '计算机科学'
        frame.locator('#question').evaluate('(node) => node.scrollTop = node.scrollHeight')
        fit(page, frame, width)
        frame.evaluate("() => { d('interests').ai = {messages: [{role: 'user', text: '【示例】希望研究平台治理'}], model_usage: {requested_model: 'internal-model-hide'}, source: sourceSignature()}; }")
        section(frame, '核对与保存', width)
        expect(frame.get_by_role('heading', name='待补充项')).to_be_visible()
        expect(frame.locator('#question').locator(':scope > *')).to_have_count(3)
        for text in ('下载填写结果', '复制结果', '生成个人简历', '润色简历', '简历联系信息', '其他导出格式', 'JSON', '提示词', '使用反馈', '模型详情', '能力准备', '生成申请建议', '下载与备份'):
            expect(frame.get_by_text(text, exact=False)).to_have_count(0)
        expect(frame.locator('#question')).not_to_contain_text('internal-model-hide')
        frame.get_by_text('查看或修改原始回答', exact=True).click()
        expect(frame.get_by_text('【示例】希望研究平台治理', exact=False)).to_be_visible()
        assert frame.locator('.summary strong').first.evaluate('(node) => parseFloat(getComputedStyle(node).fontSize) >= 14')
        frame.get_by_text('查看或修改原始回答', exact=True).click()
        fit(page, frame, width, actions=False)
        page.screenshot(path=PROOF / f'final-{width}.png')
        frame.get_by_role('button', name='保存到个人资料', exact=True).click()
        consent(page)
        expect(page).to_have_url(origin + '/profile?from=questionnaire')
        expect(page.get_by_role('link', name='去材料制作', exact=True)).to_have_attribute('href', '/materials')
        latest = profile.status(client)['latest']
        assert latest['student_profile']['background']['school'] == '【示例】部分填写大学'
        assert latest['gaps'] and latest['profile_revision'] == 1
        page.goto(origin + '/application-profile')
        expect(page.get_by_role('button', name='继续填写', exact=True)).to_be_visible()
        page.screenshot(path=PROOF / f'partial-status-{width}.png')
        page.get_by_role('button', name='继续填写', exact=True).click()
        frame = frame_of(page)
        page.get_by_role('button', name='清空', exact=True).click()
        dialog = page.get_by_role('dialog', name='清空问卷？')
        expect(dialog).to_contain_text('清空问卷里的答案？已保存到个人资料的内容不受影响。')
        page.screenshot(path=PROOF / f'clear-confirm-{width}.png')
        dialog.get_by_role('button', name='取消', exact=True).click()
        assert frame.evaluate('window.__workspaceGetSnapshot().page') == 18
        page.get_by_role('button', name='清空', exact=True).click()
        page.get_by_role('dialog').get_by_role('button', name='清空', exact=True).click()
        profile.wait_for(lambda: profile.call(client, 'GET', '/profile-intake/original/state')['state']['page'] == -1, 'clear was not saved')
        assert profile.status(client)['latest'] == latest
        assert frame.evaluate('Object.values(window.__workspaceGetSnapshot().questionnaire.data).every(v=>Object.values(v).every(x=>x == null || x === "" || (Array.isArray(x)&&!x.length)))')
        assert not errors, errors


def resume_and_complete(browser, client, origin, width):
    uploaded = client.post(origin + '/web-api/materials/files', headers=profile.test_web.HEADERS,
                           data={'current_resume': 'true'}, files={'file': ('【示例】当前简历.txt', profile.RESUME_TEXT.encode(), 'text/plain')})
    assert uploaded.status_code == 201, uploaded.text
    before = len(profile.model_calls)
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + '/application-profile')
        frame = frame_of(page)
        expect(frame.locator('input[type=file]')).to_have_count(0)
        expect(frame.get_by_role('button', name='用当前简历自动填写：【示例】当前简历.txt', exact=True)).to_be_visible()
        frame.get_by_role('checkbox', name='同意提取简历信息，请先移除不愿提供的私人信息。').check()
        page.evaluate('window.__dropNextParse = true')
        frame.get_by_role('button', name='用当前简历自动填写：【示例】当前简历.txt').click()
        expect(frame.get_by_text('连接中断，请重试。', exact=True)).to_be_visible()
        assert len(profile.model_calls) == before + 1
        frame.get_by_role('checkbox', name='同意提取简历信息，请先移除不愿提供的私人信息。').check()
        frame.get_by_role('button', name='用当前简历自动填写：【示例】当前简历.txt').click()
        expect(frame.get_by_role('button', name='确认并填入问卷')).to_be_visible()
        expect(frame.get_by_text('勾选的才会填入', exact=True)).to_be_visible()
        assert len(profile.model_calls) == before + 1
        assert len(profile.call(client, 'GET', '/materials/files')) == 1
        fit(page, frame, width)
        page.screenshot(path=PROOF / f'current-resume-{width}.png')
        frame.get_by_role('button', name='替换', exact=True).click()
        expect(frame.locator('input[type=file]')).to_be_visible()
        # A completed saved questionnaire opens its status instead of the embedded document.
        body = confirmation()
        body['state'] = {'questionnaire': {'v': 6, 'data': {}, 'resume': {}}, 'page': 18, 'completion': {'is_complete': True}}
        saved = profile.call(client, 'POST', '/profile-intake/original/confirm', json=body)
        assert saved['profile_revision'] == 1
        page.reload()
        expect(page.get_by_role('link', name='去个人资料修改', exact=True)).to_have_attribute('href', '/profile')
        expect(page.get_by_role('button', name='重新填一遍', exact=True)).to_be_visible()
        expect(page.get_by_text('上次保存：', exact=False)).to_be_visible()
        expect(page.locator('iframe')).to_have_count(0)
        page.screenshot(path=PROOF / f'complete-status-{width}.png')
        page.get_by_role('button', name='重新填一遍', exact=True).click()
        page.get_by_role('dialog').get_by_role('button', name='重新填写').click()
        frame = frame_of(page)
        expect(frame.get_by_role('button', name='用当前简历自动填写：【示例】当前简历.txt')).to_be_visible()
        profile.wait_for(lambda: profile.call(client, 'GET', '/profile-intake/original/state')['state']['page'] == -1, 'restart was not saved')
        assert profile.status(client)['latest'] == saved


def save_from_top(browser, client, origin, width):
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + '/application-profile')
        frame = frame_of(page)
        frame.locator('#next').click()
        frame.get_by_role('checkbox', name='正在准备材料', exact=True).check()
        page.get_by_role('button', name='保存', exact=True).click()
        consent(page)
        expect(page).to_have_url(origin + '/profile?from=questionnaire')
        saved = profile.status(client)['latest']
        assert saved['student_profile']['application']['progress'] == ['正在准备材料']
        assert saved['gaps'] and saved['questionnaire_state']['page'] == 0
        page.screenshot(path=PROOF / f'top-save-{width}.png')


def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    expect.set_options(timeout=15000)
    with TemporaryDirectory() as directory, socket.socket() as listener:
        listener.bind(('127.0.0.1', 0))
        origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
        root = Path(directory)
        app = create_web_app(Settings(root / 'data', 'synthetic-test-key', collection_enabled=False),
                             account_settings=AccountSettings(root / 'accounts', public_origin=origin),
                             frontend_dir=ROOT / 'frontend/dist', enqueue=lambda _: None, notice_enqueue=lambda _: None)
        server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
        worker = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True)
        with patch.object(assist, 'call_model', synthetic_model), patch.dict(os.environ, {'DEEPSEEK_API_KEY': 'synthetic-never-sent', 'DEEPSEEK_MODEL': 'deepseek-flash'}), patch.object(profile.test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}):
            worker.start()
            try:
                for _ in range(200):
                    if server.started:
                        break
                    time.sleep(.05)
                assert server.started
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), chromium_sandbox=sys.platform.startswith('linux'))
                    try:
                        for width in (1440, 390):
                            for name, run in [('partial', journey), ('resume', resume_and_complete), ('top', save_from_top)]:
                                with httpx.Client(base_url=origin, trust_env=False) as client:
                                    profile.test_web.signup(client, root / 'accounts', f'{name}-{width}@example.org')
                                    run(browser, client, origin, width)
                    finally:
                        browser.close()
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive()
    (PROOF / 'report.json').write_text(json.dumps({'status': 'passed', 'widths': [1440, 390], 'model': 'synthetic'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
