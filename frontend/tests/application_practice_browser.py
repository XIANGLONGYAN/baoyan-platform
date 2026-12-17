"""Exercise the built application → pinned resume → practice → rewrite flow with synthetic data."""
import argparse
import os
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event,Thread
from unittest.mock import patch

import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'backend/tests'))
from baoyan.accounts import AccountSettings
from baoyan.web import create_web_app
from baoyan.jobs import build_queue
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.interview import service
from test_guided_interview import seed,fixture_model
import test_web


def verify(origin):
    proof=ROOT/'var/guided-proof'
    proof.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path,
            args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required'])
        page=browser.new_page(permissions=['camera','microphone'])
        page.add_init_script("Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[],cancel(){},speak(u){setTimeout(()=>u.onstart?.(),4);setTimeout(()=>u.onend?.(),120)}}});")
        page.goto(origin+'/applications')
        page.get_by_label('邮箱',exact=True).fill('first@example.com')
        page.get_by_label('密码',exact=True).fill(test_web.PASSWORD)
        page.get_by_role('button',name='登录工作台').click()
        expect(page.get_by_role('link',name='练这场面试').first).to_be_visible(timeout=15000)
        practice = page.get_by_role('link', name='练这场面试').first.get_attribute('href')
        page.goto(origin + '/interview')
        expect(page.locator('.interview-setup')).to_be_visible()
        expect(page.locator('.practice-start')).to_have_count(0)
        expect(page.get_by_role('link', name='题库', exact=True).first).to_be_visible()

        def no_binding(route):
            response = route.fetch()
            route.fulfill(response=response, json={**response.json(), 'material_refs': []})

        def old_version_missing(route):
            response = route.fetch()
            route.fulfill(response=response, json=[v for v in response.json() if v['revision'] != 1])

        for path, handler in [('**/web-api/applications/projects/*', no_binding),
                              ('**/web-api/materials/documents/*/versions', old_version_missing)]:
            page.route(path, handler)
            page.goto(origin + practice)
            page.get_by_role('button', name='针对简历练 3 题').click()
            start = page.get_by_role('button', name='确认简历，开始练习')
            if handler == no_binding:
                expect(page.get_by_label('使用的简历')).to_have_value('')
                expect(start).to_be_disabled()
                page.get_by_label('使用的简历').select_option(index=1)
            else:
                expect(page.get_by_text('之前选定的版本不可用，请重新选择。')).to_be_visible()
                expect(page.get_by_label('简历版本')).to_have_value('')
                expect(start).to_be_disabled()
                page.get_by_label('简历版本').select_option('2')
            expect(start).to_be_enabled()
            page.unroute(path, handler)

        for video in (False,True):
            page.goto(origin+'/applications')
            if video:
                page.locator('.application-library a:has(.project-name)').first.click()
                expect(page.get_by_role('link',name='项目概览')).to_be_visible()
            page.get_by_role('link',name='练这场面试').first.click()
            page.get_by_role('button',name='完整模拟一场' if video else '针对简历练 3 题').click()
            page.get_by_role('radio',name='视频面试' if video else '文字面试').check()
            expect(page.get_by_label('简历版本')).to_have_value('1')
            expect(page.get_by_text('面试时间（北京）',exact=False)).to_contain_text('09:30')
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            for control in page.locator('.guided-options input, .guided-options select').all():
                assert control.evaluate("el => el.getBoundingClientRect().right <= innerWidth")
            page.screenshot(path=proof/('setup-mobile.jpg' if video else 'setup.jpg'), full_page=True)
            page.get_by_role('button',name='确认简历，开始练习').click()
            n=6 if video else 3
            for i in range(n):
                if video:
                    box=page.get_by_label('我的回答',exact=True)
                else:
                    box=page.locator('#practice-answer')
                expect(box).to_be_visible(timeout=15000)
                if i==0: expect(page.locator('main')).to_contain_text('我负责设计数据去重实验并比较检索召回率')
                if video:
                    expect(page.locator('.vi-round')).to_contain_text(f'第 {i+1} / 6 轮')
                box.fill('我们用了新的方法，效果提升了很多。')
                if video: page.get_by_role('button',name='回答完毕',exact=True).click()
                else: page.locator('.interview-answer-form button[type=submit]').click()
                expect(page.locator('.interview-round')).to_have_count(min(i+2,n),timeout=18000)
            expect(page.get_by_role('heading',name='这一轮的复盘')).to_be_visible(timeout=18000)
            page.locator('a[href="#review-round-1"]').click()
            r=page.locator('#review-round-1')
            r.locator('textarea').fill('我负责设计去重规则，并用召回率比较两个方案。')
            r.get_by_text('保存并对照').click()
            expect(r.locator('.practice-compare article')).to_have_count(2)
            page.reload()
            page.locator('a[href="#review-round-1"]').click()
            expect(page.locator('#review-round-1 .practice-compare')).to_contain_text('召回率比较两个方案')
            if not video:
                page.set_viewport_size({'width':390,'height':844})
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                page.locator('#review-round-1 .practice-compare').screenshot(path=proof/'compare.jpg')
            print('PASS: pinned v1 and Beijing time, targeted first question,',n,'rounds, durable two-answer comparison',flush=True)
        browser.close()


def main():
    args=argparse.ArgumentParser()
    args.add_argument('--serve',action='store_true')
    args=args.parse_args()
    origin='http://127.0.0.1:18089'
    with TemporaryDirectory() as folder:
        root=Path(folder)
        settings=Settings(root/'data','synthetic-guided-preview-token')
        import shutil
        dist=root/'frontend'
        shutil.copytree(ROOT/'frontend/dist',dist)
        index=dist/'index.html'
        index.write_text(index.read_text().replace('<body>', '<body><div role="note" style="text-align:center;background:#edf5ef;padding:5px">本地体验 · 示例申请与简历，后续反馈为测试数据</div>'))
        app=create_web_app(settings,account_settings=AccountSettings(root/'accounts',public_origin=origin),frontend_dir=dist)
        headers={'Origin':origin,'X-Workspace-Client':'web'}
        with TestClient(app,base_url=origin,client=('127.0.0.1',10000)) as client,patch.object(test_web,'HEADERS',headers):
            test_web.signup(client,root/'accounts')
            seed(client,headers)
        queue,_=build_queue(settings)
        stop=Event()
        def consume():
            while not stop.is_set():
                task=queue.dequeue()
                if task is None: stop.wait(.05)
                else: queue.execute(task)
        execute=service.execute
        worker=Thread(target=consume)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18089,access_log=False,log_level='warning'))
        with patch.dict(os.environ,{'MODEL_API_KEY':'synthetic-only','MODEL_API_BASE':'https://synthetic.invalid/v1'}), patch.object(service,'execute',lambda ident,store:execute(ident,store,model=fixture_model)):
            worker.start()
            try:
                if args.serve:
                    print('Local synthetic preview:',origin+'/applications',flush=True)
                    server.run()
                else:
                    t=Thread(target=server.run)
                    t.start()
                    try:
                        for _ in range(100):
                            if server.started: break
                            stop.wait(.05)
                        verify(origin)
                    finally: server.should_exit=True;t.join()
            finally: stop.set();worker.join()


if __name__=='__main__': main()
