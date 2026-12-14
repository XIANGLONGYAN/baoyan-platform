"""Questionnaire viewport, partial confirmation, account draft and resume reuse: real API/SQLite.

Resume extraction and profile conversations are synthetic. Runs in sandboxed Chromium in CI.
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
    if (window.__dropNextConfirm && String(args[0]?.url ?? args[0]).includes('/original/confirm')) {
      window.__dropNextConfirm = false;
      await response.text();
      throw new TypeError('Failed to fetch');
    }
    if (window.__dropReview && String(args[0]?.url ?? args[0]).endsWith('/profile-intake/review')) {
      window.__dropReview = false;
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
    if operation == 'profile-review':
        data = json.loads(content)
        if data['stage'] == '单次修改' and data['records']:
            return dict(summary='已核对项目和住宿要求。', question='', changes=[
                dict(field='experience', record=1, value='清洗问卷并复核结果'),
                dict(field='supplement', record=0, value='不需要住宿')]), {}
        final = data['stage'] in ('最终核对', '单次修改')
        return dict(summary='已核对研究方向和地区。', question='' if final else data['stage'] + '，还有要补充的吗？',
                    changes=[dict(field='topic', record=0, value='城市交通'), dict(field='regions', record=0, value='杭州')]), {}
    profile.model_calls.append(operation)
    assert operation == 'parse-resume' and '【示例】' in content
    return deepcopy(FACTS), {'provider': 'synthetic'}


def fit(page, frame, width, actions=True):
    assert page.locator('.site-footer').evaluate('(node)=>node.getBoundingClientRect().top + scrollY >= innerHeight - 2')
    assert page.locator('iframe').evaluate('(node)=>node.getBoundingClientRect().bottom + scrollY <= innerHeight + 2')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert frame.evaluate('document.documentElement.scrollHeight <= innerHeight + 2')
    assert frame.evaluate('document.documentElement.scrollWidth <= innerWidth')
    if actions:
        for selector in ('#prev', '#next'):
            expect(frame.locator(selector)).to_be_visible()
            assert frame.locator(selector).evaluate('(node) => { const r=node.getBoundingClientRect(); return r.top >= 0 && r.bottom <= innerHeight; }')
    if width == 390:
        expect(frame.locator('#chapter-toggle')).to_be_visible()
        assert frame.evaluate("""document.getElementById('chapter-toggle').getBoundingClientRect().bottom
            <= document.querySelector('main').getBoundingClientRect().top""")
    else:
        expect(frame.get_by_role('navigation', name='问卷章节')).to_be_visible()


def frame_of(page):
    expect(page.locator('iframe')).to_be_visible()
    return profile.questionnaire(page)


def section(frame, name, width):
    if width == 390:
        frame.locator('#chapter-toggle').click()
    frame.get_by_role('navigation', name='问卷章节').get_by_role('button', name=name, exact=True).click()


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
        expect(frame.get_by_role('button', name='上传简历', exact=True)).to_be_visible()
        expect(frame.get_by_role('button', name='粘贴文字介绍', exact=True)).to_be_visible()
        expect(frame.get_by_role('button', name='跳过，开始填写', exact=True)).to_be_visible()
        expect(frame.get_by_role('button', name='上传简历')).to_have_count(1)
        expect(frame.get_by_text('选择简历文件')).to_have_count(0)
        expect(frame.locator('input[type=checkbox]')).to_have_count(0)
        page.screenshot(path=PROOF / f'start-{width}.png')
        frame.locator('#next').click()
        # An unanswered question never blocks 下一步 (question 1 is skipped here, then answered after coming back).
        def saved_second_question(response):
            return (response.url.endswith('/original/draft') and response.request.method == 'POST'
                    and response.request.post_data_json['state']['page'] == 1 and response.ok)

        with page.expect_response(saved_second_question):
            frame.locator('#next').click()
        expect(frame.locator('#chapter-toggle')).to_contain_text('第 2/18 题')
        expect(frame.locator('#error')).to_have_text('')
        frame.locator('#prev').click()
        expect(frame.locator('#chapter-toggle')).to_contain_text('第 1/18 题')
        frame.get_by_role('checkbox', name='正在准备材料', exact=True).check()
        with page.expect_response(saved_second_question):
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
        # Reproduce the reported save failure: half grades, rank and an undecided year.
        frame.get_by_label('均分 / 绩点', exact=True).fill('88')
        frame.get_by_label('本人排名', exact=True).fill('5')
        frame.evaluate("() => { d('background').entry_year='尚未确定'; }")
        expect(frame.get_by_text('核对与保存', exact=True)).to_have_count(0)
        page.screenshot(path=PROOF / f'partial-{width}.png')
        dialogs = []
        page.on('dialog', lambda dialog: (dialogs.append(dialog.message), dialog.dismiss()))
        page.get_by_role('button', name='保存', exact=True).click()
        expect(page.get_by_role('dialog')).to_have_count(0)
        expect(page).to_have_url(origin + '/profile?from=questionnaire')
        expect(page.get_by_role('link', name='去材料制作', exact=True)).to_have_attribute('href', '/materials')
        latest = profile.status(client)['latest']
        assert latest['student_profile']['background']['school'] == '【示例】部分填写大学'
        assert latest['gaps'] and latest['profile_revision'] == 1
        assert latest['student_profile']['background']['grade_value'] is None
        assert latest['student_profile']['background']['rank'] is None
        page.goto(origin + '/application-profile')
        expect(page.get_by_role('button', name='继续填写', exact=True)).to_be_visible()
        page.get_by_role('button', name='继续填写', exact=True).click()
        frame = frame_of(page)
        # Leaving with new edits must not show an interception dialog.
        frame.get_by_label('本科专业', exact=True).fill('【示例】待续写专业')
        page.locator('.section-tabs a[href="/profile"]').click()
        expect(page.get_by_role('dialog')).to_have_count(0)
        assert not dialogs
        page.goto(origin + '/application-profile')
        expect(page.get_by_role('button', name='继续填写', exact=True)).to_be_visible()
        page.screenshot(path=PROOF / f'partial-status-{width}.png')
        page.get_by_role('button', name='继续填写', exact=True).click()
        frame = frame_of(page)
        page.get_by_role('button', name='清空', exact=True).click()
        dialog = page.get_by_role('dialog', name='清空问卷？')
        expect(dialog).to_contain_text('清空问卷里的答案？已保存到个人画像的内容不受影响。')
        page.screenshot(path=PROOF / f'clear-confirm-{width}.png')
        dialog.get_by_role('button', name='取消', exact=True).click()
        assert frame.evaluate('window.__workspaceGetSnapshot().page') == 3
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
        expect(frame.get_by_role('button', name='用当前简历', exact=True)).to_be_visible()
        page.evaluate('window.__dropNextParse = true')
        frame.get_by_role('button', name='用当前简历').click()
        expect(frame.get_by_text('连接中断，请重试。', exact=True)).to_be_visible()
        assert len(profile.model_calls) == before + 1
        frame.get_by_role('button', name='用当前简历').click()
        expect(frame.get_by_role('button', name='确认并填入问卷')).to_be_visible()
        expect(frame.get_by_text('勾选的才会填入', exact=True)).to_be_visible()
        assert len(profile.model_calls) == before + 1
        assert len(profile.call(client, 'GET', '/materials/files')) == 1
        fit(page, frame, width)
        page.screenshot(path=PROOF / f'current-resume-{width}.png')
        with page.expect_file_chooser():
            frame.get_by_role('button', name='替换', exact=True).click()
        frame.get_by_role('button', name='粘贴文字介绍', exact=True).click()
        frame.get_by_label('文字介绍', exact=True).fill(profile.RESUME_TEXT)
        calls = len(profile.model_calls)
        frame.get_by_role('button', name='识别文字', exact=True).click()
        # The previous result stays on screen until the new one arrives; wait for this recognition to finish.
        profile.wait_for(lambda: len(profile.model_calls) == calls + 1, 'text was not recognized')
        expect(frame.get_by_role('button', name='识别文字', exact=True)).to_be_enabled()
        expect(frame.get_by_role('button', name='确认并填入问卷')).to_be_visible()
        expect(frame.locator('#question input[type=checkbox]:checked')).to_have_count(0)
        frame.get_by_role('checkbox', name='院校：【示例】华东某大学', exact=True).check()
        frame.get_by_role('button', name='确认并填入问卷').click()
        frame.wait_for_function("d('background').school === %s" % json.dumps(FACTS['school']))
        assert not frame.evaluate("d('background').major")
        # A completed saved questionnaire opens its status instead of the embedded document.
        body = confirmation()
        body['state'] = {'questionnaire': {'v': 6, 'data': {}, 'resume': {}}, 'page': 18, 'completion': {'is_complete': True}}
        saved = profile.call(client, 'POST', '/profile-intake/original/confirm', json=body)
        assert saved['profile_revision'] == 1
        page.reload()
        expect(page.get_by_role('link', name='去个人画像修改', exact=True)).to_have_attribute('href', '/profile')
        expect(page.get_by_role('button', name='重新填一遍', exact=True)).to_be_visible()
        expect(page.get_by_text('上次保存：', exact=False)).to_be_visible()
        expect(page.locator('iframe')).to_have_count(0)
        page.screenshot(path=PROOF / f'complete-status-{width}.png')
        page.get_by_role('button', name='重新填一遍', exact=True).click()
        page.get_by_role('dialog').get_by_role('button', name='重新填写').click()
        frame = frame_of(page)
        expect(frame.get_by_role('button', name='用当前简历')).to_be_visible()
        profile.wait_for(lambda: profile.call(client, 'GET', '/profile-intake/original/state')['state']['page'] == -1, 'restart was not saved')
        assert profile.status(client)['latest'] == saved


def save_from_top(browser, client, origin, width):
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + '/application-profile')
        frame = frame_of(page)
        frame.locator('input[type=file]').set_input_files(profile.resume_file('【示例】上传简历.txt'))
        expect(frame.get_by_role('button', name='确认并填入问卷')).to_be_visible()
        expect(frame.locator('#question input[type=checkbox]:checked')).to_have_count(0)
        frame.locator('#next').click()
        frame.get_by_role('checkbox', name='正在准备材料', exact=True).check()
        page.evaluate('window.__dropNextConfirm = true')
        page.get_by_role('button', name='保存', exact=True).click()
        expect(page.get_by_role('alert')).to_have_text('连接中断，请重试。')
        expect(page.get_by_role('dialog')).to_have_count(0)
        page.get_by_role('button', name='保存', exact=True).click()
        expect(page).to_have_url(origin + '/profile?from=questionnaire')
        saved = profile.status(client)['latest']
        assert saved['student_profile']['application']['progress'] == ['正在准备材料']
        assert saved['gaps'] and saved['questionnaire_state']['page'] == 0
        assert saved['profile_revision'] == 1  # lost response retries the original request id
        page.screenshot(path=PROOF / f'top-save-{width}.png')



def measure_questions(browser, client, origin):
    rows, checked = [], 0
    # Legacy drafts may point at the removed review page; resume them at the final real question.
    profile.call(client, 'POST', '/profile-intake/original/draft', json={
        'state': {'questionnaire': {'v': 6, 'data': {}, 'resume': {}}, 'page': 18,
                  'completion': {'is_complete': False}}, 'expected_revision': 0})
    context, page = open_page(browser, client, 1440)
    with context:
        page.goto(origin + '/application-profile')
        page.get_by_role('button', name='继续填写', exact=True).click()
        frame = frame_of(page)
        assert frame.evaluate('window.__workspaceGetSnapshot().page') == 17
        expect(frame.locator('#next')).to_have_text('保存')
        for width, height in [(1440, 900), (1366, 768)]:
            page.set_viewport_size({'width': width, 'height': height})
            page.wait_for_timeout(150)  # settle the measured iframe height after resize
            for index in range(18):
                frame.evaluate('(i) => { page=i;render(); }', index)
                row = frame.locator('#question').evaluate('(n) => ({key:questions[page][0],question:questions[page][1],width:parent.innerWidth,height:parent.innerHeight,content:n.scrollHeight,viewport:n.clientHeight})')
                rows.append(row)
                if width == 1440 and row['key'] not in ('background', 'experience'):
                    assert row['content'] <= row['viewport'], row
                # Every initial choice may open a branch. Its follow-up remains available collapsed.
                if row['key'] not in ('background', 'experience'):
                    count = frame.locator('#question > .options').first.locator('input').count() if frame.locator('#question > .options').count() else 0
                    for option in range(count):
                        frame.evaluate('(i) => { state.data={};view.expanded={};page=i;render(); }', index)
                        frame.locator('#question > .options').first.locator('input').nth(option).check()
                        # A chosen answer opens its follow-up questions by itself; only the question area may scroll,
                        # never the page.
                        follow = frame.locator('#question > details')
                        if follow.count():
                            assert follow.first.evaluate('(n) => n.open'), (row, option)
                            checked += 1
                        assert frame.evaluate('document.documentElement.scrollWidth <= innerWidth')
                        assert frame.evaluate('document.documentElement.scrollHeight <= innerHeight + 2'), (row, option)
                    frame.evaluate('(i) => { state.data={};view.expanded={};page=i;render(); }', index)
                fit(page, frame, width)
                expect(frame.get_by_text('核对与保存', exact=True)).to_have_count(0)
                if index in (0, 6, 9, 17):
                    page.screenshot(path=PROOF / f'question-{index + 1}-{width}.png')
            expect(frame.locator('#next')).to_have_text('保存')
            expect(frame.get_by_role('button', name='下一步', exact=True)).to_have_count(0)
        frame.locator('#next').click()
        expect(page).to_have_url(origin + '/profile?from=questionnaire')
        expect(page.get_by_role('dialog')).to_have_count(0)
    assert checked > 10, checked  # many questions open their follow-up questions once an answer is chosen
    (PROOF / 'measure-after.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2))


def review_journey(browser, client, origin, width):
    context, page = open_page(browser, client, width)
    with context:
        page.goto(origin + '/application-profile')
        frame = frame_of(page)
        frame.evaluate("() => {page=17; render();}")
        expect(page.locator('.bumilu-character')).to_be_hidden()
        frame.locator('#review-profile').click()
        panel = page.get_by_role('dialog', name='和研路核对画像')
        expect(panel.get_by_text('开始核对')).to_be_disabled()
        panel.get_by_role('checkbox').check()
        panel.get_by_text('开始核对').click()
        ids = []
        def track_review(request):
            if request.url.endswith('/profile-intake/review'):
                ids.append(request.post_data_json['request_id'])
        page.on('request', track_review)
        for i, answer in enumerate(('参与校园出行问卷分析', '想在杭州做城市交通研究', '')):
            expect(panel).to_contain_text(f'第 {i+1} / 3 轮')
            if answer:
                panel.get_by_role('textbox').fill(answer)
                if i == 0:
                    with patch.object(assist, 'call_model', side_effect=assist.AssistanceError('MODEL_QUOTA', '模拟限流', 429)):
                        panel.get_by_text('发送回答').click()
                        expect(panel.get_by_role('alert')).to_contain_text('限流')
                else:
                    page.evaluate('window.__dropReview = true')
                    panel.get_by_text('发送回答').click()
                    expect(panel.get_by_role('alert')).to_be_visible()
                expect(panel.get_by_role('textbox')).to_have_value(answer)
                panel.get_by_text('发送回答').click()
            else:
                panel.get_by_text('跳过本轮').click()
        expect(panel.get_by_text('核对整理结果')).to_be_visible()
        assert ids[0] != ids[1] and ids[2] == ids[3] and ids[1] != ids[2]
        assert profile.status(client)['latest'] is None
        expect(panel.get_by_text('确认保存')).to_be_disabled()
        panel.get_by_role('checkbox', name='研究方向').check()
        panel.get_by_label('研究方向的新内容').fill('绿色交通')
        panel.get_by_text('确认保存').click()
        expect(page).to_have_url(origin + '/profile?from=questionnaire')
        latest = profile.status(client)['latest']['student_profile']
        assert latest['interests']['custom_topic'] == '绿色交通' and not latest['location']['preferred_regions']
        page.get_by_role('button', name='用 AI 修改').click()
        edit = page.get_by_role('dialog', name='用一句话修改画像')
        edit.get_by_role('textbox').fill('希望去杭州')
        edit.get_by_role('checkbox').check()
        edit.get_by_text('查看修改建议').click()
        edit.get_by_role('checkbox', name='意向地区').check()
        edit.get_by_text('确认保存').click()
        expect(edit).to_have_count(0)
        page.reload()
        expect(page.locator('.pb-target')).to_contain_text('杭州')
        assert profile.status(client)['latest']['student_profile']['interests']['custom_topic'] == '绿色交通'

        payload = confirmation(profile.status(client)['latest']['profile_revision'])
        payload['profile']['student_profile']['supplement'] = {'text': '需要住宿'}
        profile.call(client, 'POST', '/profile-intake/original/confirm', json=payload)
        page.reload()
        page.get_by_role('button', name='用 AI 修改').click()
        edit.get_by_role('textbox').fill('项目贡献改为清洗问卷并复核结果，不需要住宿')
        edit.get_by_role('checkbox').check()
        edit.get_by_text('查看修改建议').click()
        expect(edit.get_by_text('原内容 · 本人训练基线并完成12次实验', exact=True)).to_be_visible()
        expect(edit.get_by_text('原内容 · 需要住宿', exact=True)).to_be_visible()
        edit.get_by_role('checkbox', name='合成课程项目 · 本人贡献').check()
        edit.get_by_role('checkbox', name='补充说明').check()
        page.screenshot(path=PROOF / f'review-confirm-{width}.png')
        edit.get_by_text('确认保存').click()
        expect(edit).to_have_count(0)
        current = profile.status(client)['latest']['student_profile']
        assert current['experience']['projects'][0]['topic'] == '原始研究内容'
        assert current['experience']['projects'][0]['contribution'] == '清洗问卷并复核结果'
        assert current['supplement']['notes'] == '不需要住宿' and not current['supplement'].get('text')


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
                            for name, run in [('partial', journey), ('resume', resume_and_complete), ('top', save_from_top), ('review', review_journey)]:
                                with httpx.Client(base_url=origin, trust_env=False) as client:
                                    profile.test_web.signup(client, root / 'accounts', f'{name}-{width}@example.org')
                                    run(browser, client, origin, width)
                        with httpx.Client(base_url=origin, trust_env=False) as client:
                            profile.test_web.signup(client, root / 'accounts', 'measure@example.org')
                            measure_questions(browser, client, origin)
                    finally:
                        browser.close()
            finally:
                server.should_exit = True
                worker.join(timeout=10)
                assert not worker.is_alive()
    (PROOF / 'report.json').write_text(json.dumps({'status': 'passed', 'widths': [1440, 390], 'model': 'synthetic'}, ensure_ascii=False))


if __name__ == '__main__':
    main()
