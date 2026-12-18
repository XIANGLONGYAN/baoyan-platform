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
from test_profile_intake import submission
from baoyan.modules.interview.schemas import Generated,Question
import test_web


MODEL_REQUESTS=[]
API_HEADERS={'X-Workspace-Client':'web'}


def saved_session(page,origin):
    identifier=page.evaluate("new URLSearchParams(location.search).get('session')")
    r=page.request.get(f'{origin}/web-api/interview/sessions/{identifier}',headers={**API_HEADERS,'Origin':origin})
    assert r.ok,r.text()
    return r.json()


def begin_unified(page,origin,*,medium,questions,mentor='',note=''):
    page.goto(origin+'/interview')
    expect(page.locator('.interview-setup')).to_be_visible()
    page.get_by_label('预计题数').select_option(str(questions))
    if mentor: page.get_by_label('准备联系的老师（可选）').fill(mentor)
    if note: page.get_by_label('补充说明（可选）').fill(note)
    page.locator(f'input[name=medium][value={medium}]').check()
    start=page.get_by_role('button',name='开始练习',exact=True)
    expect(start).to_be_enabled(timeout=15000)
    start.click()


def answer_box(page):
    box=page.locator('#practice-answer')
    expect(box).to_be_visible(timeout=15000)
    return box


def submit(page):
    page.locator('.interview-answer-form button[type=submit]').click()


def unified_text(page,origin):
    """Confirmed profile → /interview text practice: transcription, pause and manual edits."""
    begin_unified(page,origin,medium='text',questions=5,mentor='林老师 · 出行行为',note='回答简洁')
    box=answer_box(page)
    request=MODEL_REQUESTS[-1]
    assert request['medium']=='text' and request['mentor_context']=='林老师 · 出行行为' and request['context_note']=='回答简洁'
    voice=page.get_by_role('button',name='语音输入',exact=True)
    # Submitting while listening waits for the delayed final words and saves the full sentence.
    voice.click()
    page.evaluate("window.__speech.emit('我负责设计数据去重实验')")
    expect(box).to_have_value('我负责设计数据去重实验')
    submit(page)
    expect(page.locator('.interview-submit')).to_contain_text('正在完成语音转写…')
    expect(voice).to_be_disabled()
    full='我负责设计数据去重实验，并比较了检索召回率。'
    page.evaluate(f"window.__speech.finish('{full}')")
    expect(page.locator('.interview-round')).to_have_count(2,timeout=18000)
    assert saved_session(page,origin)['rounds'][0]['answer']==full

    # A transcription error or an end without a final result never submits the partial text.
    box=answer_box(page)
    for failure in ("window.__speech.error('decoder')","window.__speech.rec.onend()"):
        box.fill('')
        voice.click()
        page.evaluate("window.__speech.emit('只说了半句')")
        expect(box).to_have_value('只说了半句')
        submit(page)
        page.evaluate(failure)
        expect(page.get_by_text('语音转写未完成，已保留现有文字，请核对后再提交。')).to_be_visible()
        expect(voice).to_be_enabled()
        expect(box).to_have_value('只说了半句')
        page.wait_for_timeout(600)
        expect(page.locator('.interview-round')).to_have_count(2)
        assert saved_session(page,origin)['rounds'][1]['answer'] is None

    # Submitting just under 8000 characters and flushing final words past 8000 keeps the whole
    # draft and sends no answer request.
    answer_posts=[]
    session_id=page.evaluate("new URLSearchParams(location.search).get('session')")
    page.on('request',lambda r: answer_posts.append(r.post_data_json) if r.method=='POST' and r.url.endswith(f'/sessions/{session_id}/answers') else None)
    box.fill('字'*7995)
    expect(page.get_by_text('回答超过 8000 字，已保留完整草稿，请精简到 8000 字以内再提交。')).to_have_count(0)
    voice.click()
    page.evaluate("window.__speech.emit('实验')")
    expect(box).to_have_value('字'*7995 + ' 实验')
    assert len(box.input_value())==7998
    expect(page.locator('.interview-answer-form button[type=submit]')).to_be_enabled()
    submit(page)
    expect(page.locator('.interview-submit')).to_contain_text('正在完成语音转写…')
    page.evaluate("window.__speech.finish('实验成功率')")
    expect(box).to_have_value('字'*7995 + ' 实验成功率')
    expect(page.get_by_text('回答超过 8000 字，已保留完整草稿，请精简到 8000 字以内再提交。')).to_be_visible()
    expect(page.locator('.interview-answer-form button[type=submit]')).to_be_disabled()
    page.wait_for_timeout(600)
    expect(page.locator('.interview-round')).to_have_count(2)
    assert answer_posts==[]
    assert saved_session(page,origin)['rounds'][1]['answer'] is None
    expect(box).to_have_value('字'*7995 + ' 实验成功率')
    # Exactly 8000 characters after the flush submits once and is saved whole.
    box.fill('字'*7995)
    voice.click()
    page.evaluate("window.__speech.emit('实验')")
    submit(page)
    expect(page.locator('.interview-submit')).to_contain_text('正在完成语音转写…')
    page.evaluate("window.__speech.finish('实验成功')")
    full_answer='字'*7995 + ' 实验成功'
    assert len(full_answer)==8000
    expect(page.locator('.interview-round')).to_have_count(3,timeout=18000)
    assert len(answer_posts)==1 and answer_posts[0]['text']==full_answer
    assert saved_session(page,origin)['rounds'][1]['answer']==full_answer
    expect(page.get_by_text('回答超过 8000 字，已保留完整草稿，请精简到 8000 字以内再提交。')).to_have_count(0)

    # Stopping voice input flushes the final words before the control is usable again.
    box.fill('')
    voice.click()
    page.evaluate("window.__speech.emit('旧的部分')")
    page.get_by_role('button',name='停止语音输入').click()
    expect(page.locator('.interview-submit')).to_contain_text('正在完成语音转写…')
    page.evaluate("window.__speech.finish('旧的部分，补充了核对')")
    expect(box).to_have_value('旧的部分，补充了核对')
    expect(voice).to_be_enabled()
    # Manual edits abort the recognizer and ignore any late callbacks.
    voice.click()
    page.evaluate("window.__speech.emit('旧的语音内容')")
    expect(box).to_have_value('旧的部分，补充了核对 旧的语音内容')
    edited='我改为手动输入，并核对了旧回调不再写入。'
    box.fill(edited)
    assert page.evaluate('window.__speech.aborted')
    page.evaluate("window.__speech.emit('旧识别器不应覆盖');window.__speech.finish('旧识别器不应覆盖')")
    expect(box).to_have_value(edited)
    submit(page)
    expect(page.locator('.interview-round')).to_have_count(4,timeout=18000)
    assert saved_session(page,origin)['rounds'][2]['answer']==edited

    # Pausing stops the microphone; late words are not written and resuming does not reopen it.
    box=answer_box(page)
    voice.click()
    page.evaluate("window.__speech.emit('暂停前的内容')")
    expect(box).to_have_value('暂停前的内容')
    actions=page.locator('.interview-actions').first
    actions.get_by_role('button',name='暂停练习').click()
    expect(page.locator('.interview-status strong')).to_have_text('已暂停')
    assert page.evaluate('window.__speech.aborted')
    starts=page.evaluate('window.__speechStarts')
    page.evaluate("window.__speech.emit('暂停后的谈话');window.__speech.finish('暂停后的谈话')")
    expect(box).to_have_value('暂停前的内容')
    expect(voice).to_be_disabled()
    assert not page.evaluate("Object.values(sessionStorage).some(v=>v.includes('暂停后的谈话'))")
    actions.get_by_role('button',name='继续练习').click()
    expect(page.locator('.interview-status strong')).to_have_text('等你回答')
    expect(voice).to_be_enabled()
    expect(box).to_have_value('暂停前的内容')
    assert page.evaluate('window.__speechStarts')==starts
    box.fill('暂停前的内容，继续补充了核对方法。')
    submit(page)
    expect(page.locator('.interview-round')).to_have_count(5,timeout=18000)
    assert saved_session(page,origin)['rounds'][3]['answer']=='暂停前的内容，继续补充了核对方法。'
    # The fifth and final question completes the practice and produces the report.
    box=answer_box(page)
    final='第五题的回答，补充了实验结果。'
    box.fill(final)
    submit(page)
    expect(page.get_by_role('heading',name='这一轮的复盘')).to_be_visible(timeout=18000)
    assert saved_session(page,origin)['rounds'][4]['answer']==final
    page.reload()
    expect(page.locator('.interview-report-score strong')).to_have_text('4.5 / 5',timeout=15000)
    selection=page.locator('.interview-selection')
    expect(selection).to_contain_text('文字面试')
    expect(selection).to_contain_text('老师上下文：林老师 · 出行行为')
    expect(selection).to_contain_text('本次备注：回答简洁')
    print('PASS: /interview text practice keeps full final words, never submits failed transcription, pause stops listening',flush=True)


def unified_voice(page,origin):
    """Confirmed profile → /interview voice practice routes to the guided video room."""
    begin_unified(page,origin,medium='voice',questions=2)
    for i in range(2):
        box=page.get_by_label('我的回答',exact=True)
        expect(box).to_be_visible(timeout=15000)
        expect(page.locator('.vi-round')).to_contain_text(f'第 {i+1} / 2 轮')
        box.fill(f'第{i+1}轮语音面试回答，说明了本人分工。')
        page.get_by_role('button',name='回答完毕',exact=True).click()
        expect(page.locator('.interview-round')).to_have_count(min(i+2,2),timeout=18000)
    assert MODEL_REQUESTS[-1]['medium']=='voice'
    expect(page.get_by_role('heading',name='这一轮的复盘')).to_be_visible(timeout=18000)
    page.reload()
    expect(page.locator('.interview-report-score strong')).to_have_text('4.5 / 5',timeout=15000)
    expect(page.locator('.interview-selection')).to_contain_text('语音面试')
    print('PASS: /interview voice practice saved both answers and the report score',flush=True)


def unified_null_score(page,origin):
    begin_unified(page,origin,medium='text',questions=2,note='不评分')
    for i in range(2):
        box=answer_box(page)
        box.fill('我们用了新的方法，效果提升了很多。')
        submit(page)
        expect(page.locator('.interview-round')).to_have_count(min(i+2,2),timeout=18000)
    expect(page.get_by_role('heading',name='这一轮的复盘')).to_be_visible(timeout=18000)
    page.reload()
    expect(page.locator('.interview-report-score strong')).to_have_text('暂不评分',timeout=15000)
    print('PASS: null report score renders 暂不评分 after reload',flush=True)


def verify(origin):
    proof=ROOT/'var/guided-proof'
    proof.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path,
            args=['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required'])
        page=browser.new_page(permissions=['camera','microphone'])
        page.add_init_script("""Object.defineProperty(window,'speechSynthesis',{value:{getVoices:()=>[],cancel(){},speak(u){setTimeout(()=>u.onstart?.(),4);setTimeout(()=>u.onend?.(),120)}}});
            window.SpeechRecognition=function(){throw new Error('cloud speech recognition must not be used')};
            window.webkitSpeechRecognition=window.SpeechRecognition;
            window.__speech=null;window.__speechStarts=0;
            window.__interviewLocalSpeech=()=>{
              const rec={lang:'',continuous:false,interimResults:false,onresult:null,onerror:null,onend:null,
                start(){window.__speechStarts++;window.__speech={rec,aborted:false,stopped:false,
                  emit(words,final=false){rec.onresult?.({results:[{isFinal:final,0:{transcript:words}}]})},
                  finish(words){this.emit(words,true);rec.onend?.()},
                  error(code){rec.onerror?.({error:code});rec.onend?.()}}},
                stop(){if(window.__speech)window.__speech.stopped=true},
                abort(){if(window.__speech)window.__speech.aborted=true}};
              return rec;
            };""")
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
                box=page.get_by_label('我的回答',exact=True) if video else page.locator('#practice-answer')
                expect(box).to_be_visible(timeout=15000)
                if i==0: expect(page.locator('main')).to_contain_text('我负责设计数据去重实验并比较检索召回率')
                if video: expect(page.locator('.vi-round')).to_contain_text(f'第 {i+1} / 6 轮')
                box.fill('我们用了新的方法，效果提升了很多。')
                if video: page.get_by_role('button',name='回答完毕',exact=True).click()
                else: page.locator('.interview-answer-form button[type=submit]').click()
                expect(page.locator('.interview-round')).to_have_count(min(i+2,n),timeout=18000)
            expect(page.get_by_role('heading',name='这一轮的复盘')).to_be_visible(timeout=18000)
            expect(page.locator('.interview-report-score strong')).to_have_text('4.5 / 5')
            expect(page.locator('.interview-selection')).to_contain_text('语音面试' if video else '文字面试')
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

        page.set_viewport_size({'width':1280,'height':900})
        unified_text(page,origin)
        unified_voice(page,origin)
        unified_null_score(page,origin)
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
            client.post('/web-api/profile-intake/confirm',headers=headers,json=submission()).raise_for_status()
        queue,_=build_queue(settings)
        stop=Event()
        def consume():
            while not stop.is_set():
                task=queue.dequeue()
                if task is None: stop.wait(.05)
                else: queue.execute(task)
        execute=service.execute
        async def practice_model(session, kind):
            if kind == 'start':
                MODEL_REQUESTS.append(session['request'])
                return Generated(question=Question(topic='research',prompt='第1题：请介绍一段你本人负责的研究经历。',
                    purpose='练习依据',evidence_ids=[]),feedback=None,report=None),{},'synthetic-guided-test'
            result, usage, name = await fixture_model(session, kind)
            if result.question and not session.get('_material'):
                result.question.evidence_ids=[]
            if result.report is not None and session['request'].get('context_note') == '不评分':
                result.report.score = None
            return result, usage, name
        worker=Thread(target=consume)
        server=uvicorn.Server(uvicorn.Config(app,host='127.0.0.1',port=18089,access_log=False,log_level='warning'))
        with patch.dict(os.environ,{'MODEL_API_KEY':'synthetic-only','MODEL_API_BASE':'https://synthetic.invalid/v1'}), patch.object(service,'execute',lambda ident,store:execute(ident,store,model=practice_model)):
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
