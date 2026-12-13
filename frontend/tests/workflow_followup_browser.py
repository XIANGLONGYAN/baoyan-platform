"""Deterministic request races using an isolated browser with all requests intercepted."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

dist = Path(os.environ.get('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1]/'dist'))
origin = 'http://localhost:5173'
root = '/web-api/information-search/workflow'


def run(browser, case, width):
    context = browser.new_context(viewport=dict(width=width,height=950), service_workers='block')
    page = context.new_page()
    posted, steered, held, early, errors = [], [], [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    initial = dict(state='completed', initial_question='示例大学', scope_version=1, task_id='task', turn_id='initial',
                   cards=[], questions=[], platform_status={}, recovery_tasks=[], has_more=False, can_continue=True,
                   answer_blocks=[dict(text='上轮已取得的资料', citations=[])])
    records = {'initial':initial}
    owner_switched=False

    def serve(route):
        req = route.request
        assert req.url.startswith(origin+'/')
        p = urlsplit(req.url).path
        if p.endswith('/auth/me'):
            data = dict(id='bob' if (case=='reload_owner' and steered) or (case=='ack_owner' and owner_switched) else 'alice',email='alice@example.org',is_verified=True,is_active=True)
        elif p.endswith('/xhs/capabilities'):
            data = dict(collection_enabled=True, model_configured=True,
                        default_model='deepseek-flash', model_options=['deepseek-flash'])
        elif p == root+'/turns':
            payload=req.post_data_json
            posted.append(payload)
            key=payload['turn_id']
            data=records[key]=dict(initial,task_id=payload['task_id'],turn_id=key,scope_version=len(posted)+1,
                                   answer_blocks=[dict(text='本轮已完成', citations=[])])
            if case.startswith('ack_'):
                data.update(state='searching',platform_status={'official':'searching'},answer_blocks=[])
                if case.startswith('ack_ask'):
                    data.update(state='awaiting_user',questions=[dict(field='goals.g1.direction',question='希望哪个方向？',
                                                                     options=['电催化'],can_skip=False)])
                held.append(route)
                return
            if len(posted)==1:
                if case in ('lost','rapid','cancel','late','prompt','read_lost','wrong_child','reload_steer','reload_child','reload_owner'):
                    data.update(state='searching',answer_blocks=[])
                    if case in ('late','prompt'):
                        held.append(route)
                        return
                if case=='empty':
                    data.update(answer_blocks=[])
        elif p.startswith(root+'/tasks/'):
            if p.endswith('/steer'):
                parent=p.split('/')[-2]
                payload=req.post_data_json
                steered.append((parent,payload))
                records[parent].update(state='cancelled')
                key=payload['turn_id']
                data=records[key]=dict(initial,turn_id=key,scope_version=3,answer_blocks=[
                    dict(text='已按要求补充', citations=[])])
                if case=='wrong_child':
                    return route.fulfill(json=dict(data, task_id='other', turn_id='foreign',
                                                   answer_blocks=[dict(text='其他轮回答', citations=[])]))
                if case in ('lost','read_lost'):
                    return route.abort()
                if len(steered)==1:
                    data.update(state='searching',answer_blocks=[])
                    held.append(route)
                    return
            else:
                key=p.split('/')[-1]
                if key not in records:
                    return route.fulfill(status=404,json={'detail':'SEARCH_TURN_NOT_FOUND'})
                if case=='ack_owner' and posted and owner_switched:
                    return route.fulfill(status=404,json={'detail':'SEARCH_TURN_NOT_FOUND'})
                if case=='reload_owner' and steered:
                    assert key != steered[-1][1]['turn_id']
                    return route.fulfill(status=404,json={'detail':'SEARCH_TURN_NOT_FOUND'})
                data=records[key]
                if case in ('late','prompt') and key!='initial' and not early:
                    early.append(route)
                    return
                if case=='read_lost' and steered and key==steered[0][1]['turn_id'] and not early:
                    early.append(route)
                    return route.abort()
                if case=='ack_cancel' and req.method=='DELETE':
                    data.update(state='cancelled')
                    return route.fulfill(status=204)
                if req.method=='DELETE':
                    data.update(state='completed',answer_blocks=[dict(text='取消前已完成',citations=[])])
                    held.append(route)
                    return
        elif p.startswith('/web-api/'):
            data=[]
        else:
            return route.fulfill(path=dist/(p.lstrip('/') if p.startswith('/assets/') else 'index.html'))
        route.fulfill(json=data)

    context.route('**/*',serve)
    page.goto(origin+'/research?task=task&turn=initial')
    old=page.get_by_text('上轮已取得的资料', exact=True)
    expect(old).to_be_visible()
    page.get_by_role('button',name='我想追问').click()
    draft=page.get_by_label('追问内容')
    draft.fill('其中哪些老师做电催化？')
    send=page.get_by_role('button',name='发送追问',exact=True)
    with page.expect_request('**/workflow/turns'):
        send.evaluate('button=>{button.click();button.click()}')
    page.wait_for_timeout(80)
    assert len(posted)==1 and posted[0]['displayed_turn_id']=='initial'
    turn=posted[0]['turn_id']
    if case.startswith('ack_'):
        status=page.get_by_text('院校官网 · 正在检索',exact=True)
        confirm=page.get_by_role('button',name='确认并搜索')
        expect(confirm if case.startswith('ack_ask') else status).to_be_visible()
        if case=='ack_ask_late':
            field=page.get_by_role('textbox',name='希望哪个方向？')
            field.fill('保留我的补充')
            held.pop().fulfill(json=records[turn])
        elif case=='ack_later_prompt':
            held.pop().fulfill(json=dict(records[turn],state='awaiting_user',questions=[
                dict(field='goals.g1.direction',question='还有什么要求？',options=['无'],can_skip=False)]))
            expect(confirm).to_be_visible(timeout=650)
        elif case=='ack_stale':
            held.pop().fulfill(json=dict(records[turn],state='interpreting',platform_status={}))
        elif case=='ack_cancel':
            page.get_by_role('button',name='取消本次搜索').click()
            expect(page.get_by_text('本轮搜索已取消。',exact=False)).to_be_visible()
            held.pop().fulfill(json=dict(records[turn],state='searching'))
        elif case=='ack_steer':
            page.get_by_role('textbox',name='补充搜索要求').fill('增加研究方向')
            with page.expect_request('**/steer'):
                page.get_by_role('button',name='发送引导').click()
            child=steered[0][1]['turn_id']
            held.pop().fulfill(json=dict(records[child],state='completed',
                                         answer_blocks=[dict(text='新轮已回答',citations=[])]))
            expect(page.get_by_text('新轮已回答')).to_be_visible()
            held.pop().fulfill(json=dict(records[turn],state='completed',
                                         answer_blocks=[dict(text='过时回答',citations=[])]))
        else:
            if case in ('ack_owner','ack_reload'):
                owner_switched=case=='ack_owner'
                page.reload()
            held.pop().abort()
        page.wait_for_timeout(220)
        if case in ('ack_search','ack_reload'):
            records[turn].update(state='completed',answer_blocks=[dict(text='本轮已完成', citations=[])])
            expect(page.get_by_text('本轮已完成')).to_be_visible(timeout=2800)
        elif case=='ack_stale':
            assert status.is_visible(), 'a late POST overwrote newer source progress'
        elif case=='ack_cancel':
            expect(page.get_by_text('本轮搜索已取消。',exact=False)).to_be_visible()
            expect(old).to_be_visible()
        elif case=='ack_owner':
            expect(page.locator('#workflow-question')).to_have_value('')
            assert not old.count() and not status.count()
        elif case=='ack_steer':
            expect(page.get_by_text('新轮已回答')).to_be_visible()
            assert not page.get_by_text('过时回答').count() and child in page.url
        else:
            expect(confirm).to_be_visible(timeout=700)
            if case=='ack_ask_late':
                expect(field).to_have_value('保留我的补充')
        assert len(posted)==1 and '搜索未完成' not in page.locator('body').inner_text()
    if case=='empty':
        expect(old).to_be_visible()
        expect(page.get_by_text('本轮没有新增资料，以下是上轮结果。')).to_be_visible(timeout=2500)
        draft.fill('请补充原文')
        with page.expect_request('**/workflow/turns'):
            send.click()
        expect(page.get_by_text('本轮已完成')).to_be_visible()
        assert posted[-1]['displayed_turn_id']=='initial' and posted[-1]['expected_scope_version']==2
    if case in ('late','prompt'):
        expect(page.get_by_role('progressbar')).to_be_visible()
        for _ in range(20):
            if early and held:
                break
            page.wait_for_timeout(100)
        assert early and held, 'GET and POST must both be in flight'
        records[turn].update(state='completed',answer_blocks=[dict(text='本轮已完成', citations=[])])
        held.pop().fulfill(json=records[turn])
        expect(page.get_by_text('本轮已完成')).to_be_visible()
        stale=dict(records[turn],state='searching',answer_blocks=[])
        if case=='prompt':
            stale.update(state='awaiting_user',questions=[dict(field='goals.g1.content',question='过时的确认问题',
                                                               options=['旧方向'],can_skip=False)])
        early.pop().fulfill(json=stale)
        page.wait_for_timeout(220)
        assert '过时的确认问题' not in page.locator('body').inner_text()
        assert not page.get_by_role('progressbar').count(), 'stale GET re-opened the completed turn'
        expect(page.get_by_text('本轮已完成')).to_be_visible()
    if case=='cancel':
        with page.expect_request(lambda r:r.method=='DELETE'):
            page.get_by_role('button',name='取消本次搜索').click()
        expect(page.get_by_text('取消前已完成')).to_be_visible()
        held.pop().fulfill(status=204)
        page.wait_for_timeout(250)
        assert '本轮搜索已取消' not in page.locator('body').inner_text()
    if case in ('lost','rapid','wrong_child','read_lost','reload_steer','reload_child','reload_owner'):
        guidance=page.get_by_role('textbox',name='补充搜索要求')
        guide=page.get_by_role('button',name='发送引导')
        guidance.fill('限定在上轮名单')
        with page.expect_request('**/steer'):
            guide.evaluate('button=>{button.click();button.click()}')
        page.wait_for_timeout(80)
        assert len(steered)==1 and steered[0][0]==turn
        if case=='reload_owner':
            page.reload()
            held.pop().abort()
            expect(page.locator('#workflow-question')).to_be_visible()
            expect(page.locator('#workflow-question')).to_have_value('')
            assert not page.get_by_role('button',name='找回本次引导').count()
            assert '限定在上轮名单' not in page.locator('body').inner_text()
            assert not old.count() and len(steered)==len(posted)==1 and not errors
            print('PASS',case,width,flush=True)
            context.close()
            return
        if case=='reload_steer':
            first=steered[0][1]['turn_id']
            records[first].update(state='completed',answer_blocks=[dict(text='已按要求补充',citations=[])])
            page.reload()
            held.pop().abort()
        if case in ('wrong_child','read_lost','reload_steer'):
            recover=page.get_by_role('button',name='找回本次引导',exact=True)
            expect(recover).to_be_visible(timeout=4000)
            assert '其他轮回答' not in page.locator('body').inner_text()
            with page.expect_request(lambda r:r.method=='GET' and steered[0][1]['turn_id'] in r.url):
                recover.click()
            assert len(steered)==1
        if case=='reload_child':
            first=steered[0][1]['turn_id']
            held.pop().fulfill(json=records[first])
            expect(page.get_by_text('已发送引导：限定在上轮名单')).to_be_visible()
            page.reload()
            expect(guidance).to_be_visible()
            records[first].update(state='failed')
            expect(old).to_be_visible()
            expect(draft).to_have_value('限定在上轮名单',timeout=2400)
            assert len(steered)==len(posted)==1 and not errors
            print('PASS',case,width,flush=True)
            context.close()
            return
        if case=='rapid':
            guidance.fill('补充电催化方向')
            first=steered[0][1]['turn_id']
            held.pop().fulfill(json=records[first])
            expect(guide).to_be_enabled()
            expect(guidance).to_have_value('补充电催化方向')
            with page.expect_request('**/steer'):
                guide.click()
            page.wait_for_timeout(80)
            assert len(steered)==2 and steered[1][0]==first
        expect(page.get_by_text('已按要求补充')).to_be_visible(timeout=4500)
        assert steered[-1][1]['turn_id'] in page.url and len(posted)==1
        assert '本轮搜索已取消' not in page.locator('body').inner_text()
    if case=='repeat':
        expect(page.get_by_text('本轮已完成')).to_be_visible()
        send.click()
        expect(send).to_be_enabled()
        assert len(posted)==2 and posted[1]['turn_id']!=turn and posted[1]['displayed_turn_id']==turn
        assert posted[1]['task_id']==posted[0]['task_id'] and posted[1]['expected_scope_version']==2
    assert not errors, errors
    print('PASS',case,width,flush=True)
    context.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE'),headless=True)
        failures=[]
        for width in (1366,375):
            for case in tuple(os.environ.get('FOLLOWUP_CASES','empty lost late cancel rapid repeat prompt read_lost wrong_child reload_steer reload_child reload_owner ack_search ack_ask ack_ask_late ack_cancel ack_owner ack_reload ack_steer ack_later_prompt ack_stale').split()):
                try:
                    run(browser,case,width)
                except Exception as error:
                    import traceback
                    failures.append((case,width,traceback.extract_tb(error.__traceback__)[1].lineno,str(error)[:175]))
                    print('FAIL', *failures[-1], flush=True)
        browser.close()
        assert not failures, failures
