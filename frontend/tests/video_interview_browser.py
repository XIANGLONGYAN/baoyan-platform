"""Built UI + real cookie API, SQLite Huey queue, WASM ASR and fake devices.
Only the provider response and browser TTS are replaced for reproducible CI.
Set VIDEO_ASR_WAV to a Mandarin speech WAV. No secrets required.
"""
from contextlib import nullcontext
import asyncio
import os
import socket
import sys
import time
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event, Thread
from unittest.mock import patch

import uvicorn
from fastapi.testclient import TestClient
from playwright.sync_api import sync_playwright, expect

from baoyan.accounts import AccountSettings
from baoyan.jobs import build_queue
from baoyan.model_api import ModelConfig, ModelError, json_completion
from baoyan.modules.interview import video
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT/'backend/tests'))
import test_web

PROOF = ROOT/'var/video-interview-proof'
calls = []
LIVE = os.environ.get('VIDEO_PROOF_LIVE') == '1'


async def provider(config, instructions, payload, schema, **kwargs):
    calls.append(payload)
    if LIVE:
        result, usage, name = await json_completion(config,instructions,payload,schema,**kwargs)
        print(f'Live provider returned model={name} tokens={usage.get("total_tokens")} step={len(payload["turns"])}',flush=True)
        return result, usage, name
    if payload['focus'] == '故障恢复':
        if sum(c['focus']=='故障恢复' for c in calls) == 1:
            raise ModelError('MODEL_UNAVAILABLE')
        if len(payload['turns']) == 2:
            await asyncio.sleep(5)
    return schema(question='关于“'+payload['turns'][-1]['answer'][:35]+'”，你如何验证？'), {}, 'ci-fixture'


def run(browser, origin, width):
    ctx = browser.new_context(permissions=['camera','microphone'],viewport={'width':width,'height':900})
    page = ctx.new_page()
    errors = []
    page.on('pageerror',lambda exc: errors.append(str(exc)))
    page.add_init_script("""window.tracksSeen=[]; const get=navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices);
        navigator.mediaDevices.getUserMedia=async c=>{const s=await get(c);tracksSeen.push(...s.getTracks());return s};
        Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[],cancel(){},speak(u){
          setTimeout(()=>u.onstart?.(),5);setTimeout(()=>u.onend?.(),350)}}});""")
    def login(email):
        page.get_by_label('邮箱',exact=True).fill(email)
        page.get_by_label('密码',exact=True).fill(test_web.PASSWORD)
        page.get_by_role('button', name='登录工作台').click()
    def start(focus):
        page.get_by_label('想重点练什么（选填）').fill(focus)
        page.get_by_role('button',name='开始面试',exact=True).click()
    def answered(text):
        page.locator('textarea').fill(text)
        page.get_by_role('button',name='回答完毕').click()

    page.goto(origin+'/interview/video')
    login('first@example.com')
    start('中文语音验收')
    texts=[]
    for i in range(3):
        expect(page.get_by_text(f'第 {i+1} / 3 轮')).to_be_visible()
        page.wait_for_function("()=>/[\\u3400-\\u9fff]{2}/.test(document.querySelector('textarea')?.value||'')",timeout=90000)
        texts.append(page.locator('textarea').input_value())
        if not i:
            page.wait_for_function("()=>[...document.querySelectorAll('.vi-stage video')].every(v=>v.videoWidth>0)")
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            page.screenshot(path=PROOF/f'built-room-{width}.jpg')
        page.get_by_role('button',name='回答完毕').click()
        # Without a final ASR result the draft is kept for checking; the user then submits it again.
        nxt=page.get_by_role('heading',name='已完成三轮面试') if i==2 else page.get_by_text(f'第 {i+2} / 3 轮')
        note=page.get_by_text('语音转写未完成，已保留现有文字')
        expect(nxt.or_(note)).to_be_visible(timeout=15000)
        if note.is_visible():
            print(f'Round {i+1}: final ASR result not received in time; draft kept and resubmitted.',flush=True)
            page.get_by_role('button',name='回答完毕').click()
    expect(page.get_by_role('heading',name='已完成三轮面试')).to_be_visible()
    submitted=page.locator('.vi-summary li p').all_text_contents()
    assert len(submitted)==3 and all(submitted)
    assert [c['turns'][-1]['answer'] for c in calls] == submitted[:2]
    assert page.evaluate("tracksSeen.length>0 && tracksSeen.every(t=>t.readyState==='ended')")
    print(f'Production build at {width}px: actual Chinese ASR partials',texts,'final answers',submitted,'camera/mic tracks ended.',flush=True)
    if LIVE:
        ctx.close()
        print('PASS: two live provider completions, three actual ASR turns.', flush=True)
        return
    page.get_by_text('再练一次',exact=True).click()
    start('故障恢复')
    answered('第一轮回答')
    page.get_by_role('button',name='重试追问').click()
    expect(page.get_by_text('第 2 / 3 轮')).to_be_visible()
    assert calls[-2]['turns'] == calls[-1]['turns']
    answered('第二轮回答')
    page.get_by_role('button',name='用固定题继续').click()
    expect(page.get_by_text('第 3 / 3 轮')).to_be_visible()
    page.wait_for_timeout(1800)
    expect(page.locator('.vi-question')).to_contain_text('固定练习题')
    page.locator('textarea').fill('换账号前的私有回答')
    # A second tab logs in as the other verified user. The auth provider emits its normal storage signal.
    other = ctx.new_page()
    ctx.request.post(origin+'/web-api/auth/logout',headers={'Origin':origin,'X-Workspace-Client':'web'})
    other.goto(origin+'/interview/video')
    other.get_by_label('邮箱',exact=True).fill('second@example.com')
    other.get_by_label('密码',exact=True).fill(test_web.PASSWORD)
    other.get_by_role('button',name='登录工作台').click()
    expect(page.get_by_role('button',name='开始面试')).to_be_visible()
    assert '换账号前的私有回答' not in page.locator('body').inner_text()
    assert page.evaluate("tracksSeen.every(t=>t.readyState==='ended')")
    assert not errors, errors
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    print(f'PASS at {width}px: failure/retry, slow-result race, account switch, private draft and device cleanup.',flush=True)
    ctx.close()


def main():
    wav = Path(os.environ['VIDEO_ASR_WAV']).resolve(strict=True)
    PROOF.mkdir(parents=True,exist_ok=True)
    with TemporaryDirectory() as temp, socket.socket() as sock:
        sock.bind(('127.0.0.1',0))
        origin=f'http://127.0.0.1:{sock.getsockname()[1]}'
        root=Path(temp)
        settings=Settings(root/'state','synthetic-browser-test-token', collection_enabled=False)
        app=create_web_app(settings, account_settings=AccountSettings(root/'accounts',public_origin=origin),
                           frontend_dir=ROOT/'frontend/dist',enqueue=lambda _:None)
        headers={'Origin':origin,'X-Workspace-Client':'web'}
        with TestClient(app,base_url=origin,client=('127.0.0.1',12345)) as seed, patch.object(test_web,'HEADERS',headers):
            test_web.signup(seed,root/'accounts','first@example.com')
            test_web.signup(seed,root/'accounts','second@example.com')
        queue,_=build_queue(settings)
        stop=Event()
        def consume():
            while not stop.is_set():
                task=queue.dequeue()
                if task is None: stop.wait(.05)
                else: queue.execute(task)
        server=uvicorn.Server(uvicorn.Config(app,log_level='warning',access_log=False))
        thread=Thread(target=server.run,kwargs={'sockets':[sock]})
        worker=Thread(target=consume)
        if LIVE and ModelConfig.from_env().base.rstrip('/') not in ('https://api.deepseek.com','https://api.deepseek.com/v1'):
            raise RuntimeError('Live evidence requires the official DeepSeek API')
        environment = nullcontext() if LIVE else patch.dict(os.environ,{'MODEL_API_KEY':'synthetic-only','MODEL_API_BASE':'https://synthetic.invalid/v1'})
        with environment,patch.object(video,'json_completion',provider):
            thread.start();worker.start()
            try:
                for _ in range(100):
                    if server.started: break
                    time.sleep(.05)
                with sync_playwright() as pw:
                    browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path,
                        args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream',
                              '--use-file-for-fake-audio-capture='+str(wav),'--autoplay-policy=no-user-gesture-required'])
                    for width in ((1440,) if LIVE else (1440,375)):
                        calls.clear()
                        run(browser,origin,width)
                    browser.close()
            finally:
                stop.set();server.should_exit=True;thread.join();worker.join()

if __name__=='__main__':
    main()
