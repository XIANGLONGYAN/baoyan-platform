"""Use intercepted APIs and synthetic reader ports, never a personal account."""
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import expect, sync_playwright

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
LOGIN = 'https://www.zhihu.com/signin'


def check(browser, width, scenario):
    owner = 'alice'
    online = scenario not in ('private-only', 'public-links')
    with browser.new_context(viewport={'width':width,'height':900},service_workers='block') as context:
        page = context.new_page()
        page.set_default_timeout(3500)
        page.add_init_script("""(() => {
          window.logins = [];
          window.cancelled = [];
          window.pings = [];
          window.pending = [];
          window.opened = [];
          window.open = (url, target, options) => {
            window.opened.push([url, target, options]);
            return null;
          };
          window.bound = true;
          window.hold = false;
          window.addEventListener('message', e => {
            const {action, requestId, channel, userId} = e.data || {};
            if (channel !== 'yanlu-local-reader-v2' || !e.ports[0]) return;
            const port = e.ports[0];
            if (action === 'ping') {
              const reply = () => port.postMessage({requestId,status:bound?'ready':'unpaired',zhihuStatus:bound});
              pings.push(userId);
              if (hold) pending.push(reply); else reply();
            } else if (action === 'zhihu-status') {
              port.onmessage = evt => { if(evt.data.action==='cancel') cancelled.push(userId); };
              logins.push({port,userId,requestId});
            }
          });
          window.reply = (state, index = logins.length - 1) => {
            const {port,requestId} = logins[index];
            port.postMessage({requestId,status:state==='done'?'zhihu-done':'zhihu-state',state});
          };
        })()""")

        def serve(route):
            if route.request.url == LOGIN:
                return route.fulfill(content_type='text/html',body='<p>Zhihu login fixture</p>')
            url = urlsplit(route.request.url)
            if url.netloc != 'localhost:5173':
                return route.abort()
            path = url.path.removeprefix('/web-api')
            if not url.path.startswith('/web-api/'):
                file=DIST/path.lstrip('/')
                return route.fulfill(path=file if file.is_file() else DIST/'index.html')
            if path=='/auth/me':
                if not owner:
                    return route.fulfill(status=401,json={'detail':{'code':'SESSION_EXPIRED'}})
                data=dict(id=owner,email=owner+'@example.test',is_verified=True)
            elif path=='/information-search/platform-capabilities':
                data=dict(zhihu_search_configured=online,xhs_collection_enabled=True,
                          zhihu_public_links=scenario=='public-links')
            elif path=='/xhs/connection/status':
                data=dict(status='not_logged_in')
            elif path=='/information-search/follows':
                data=dict(follows=[],accounts=[])
            elif path=='/information-search/workflow/tasks/one/turns/initial':
                data=dict(task_id='one',turn_id='initial',scope_version=1,state='completed',questions=[],
                          cards=[],answer_blocks=[],platform_status={},has_more=False,recovery_tasks=[])
            else:
                data=[]
            route.fulfill(json=data)

        context.route('**/*',serve)
        page.goto(SITE+'/research?task=one&turn=initial')
        if scenario.startswith('pending'):
            page.evaluate("hold=true;bound=false")
        if scenario=='expiry':
            # Only accelerate the five-minute reader deadline.
            page.evaluate('''() => {
              const schedule = window.setTimeout.bind(window);
              window.setTimeout=(f,ms,...rest) => schedule(f,ms===301000?800:ms,...rest);
            }''')
        trigger=page.get_by_role('button',name='平台连接',exact=True)
        trigger.click()
        dialog=page.get_by_role('dialog',name='平台连接')
        close=dialog.get_by_role('button',name='关闭',exact=True)
        section=dialog.locator('section').filter(has=page.get_by_role('heading',name='知乎',exact=True))
        login=section.get_by_role('link',name='登录知乎',exact=True)
        logged=section.get_by_text('本人已登录', exact=True)
        page.wait_for_function('pings.includes("alice")')
        capability = '可搜索公开链接' if scenario=='public-links' else '公开检索已配置' if online else '公开检索未配置'
        expect(section.get_by_text(capability)).to_be_visible()
        expect(logged).to_have_count(0)
        expect(login).to_have_attribute('href',LOGIN)
        assert page.evaluate('logins.length')==0
        if scenario.startswith('pending'):
            with page.expect_popup(timeout=1800) as opened:
                login.click()
            expect(opened.value).to_have_url(LOGIN)
            opened.value.close()
            if scenario=='pending-close':
                close.click()
            page.evaluate("hold=false;pending.splice(0).forEach(fn=>fn())")
            if scenario=='pending-close':
                page.wait_for_timeout(100)
                assert not page.evaluate('opened.length || logins.length')
                trigger.click()
                expect(section.get_by_text('正在检查知乎登录状态…')).to_have_count(0)
                return
            page.wait_for_timeout(120)
            assert not page.evaluate('opened.length || logins.length')
            assert len(context.pages)==1
            expect(logged).to_have_count(0)
            expect(section.get_by_text('阅读器',exact=False)).to_have_count(0)
            return
        expect(section.get_by_text('可检查本人登录状态')).to_be_visible()
        login.click()
        page.wait_for_function('logins.length===1')
        assert page.evaluate('logins[0].userId')=='alice'
        if scenario=='wrong-reply':
            page.evaluate('''() => logins[0].port.postMessage({
              requestId:"prior", status:"zhihu-state", state:"logged_in"
            })''')
            page.wait_for_timeout(100)
            expect(logged).to_have_count(0)
        if scenario!='already-bound':
            page.evaluate("reply('not_logged_in')")
            expect(section.get_by_text('本人未登录',exact=False)).to_be_visible()
        if scenario=='reopen':
            close.click()
            page.evaluate("reply('logged_in')")
            trigger.click()
            expect(logged).to_be_visible(timeout=1200)
        else:
            page.evaluate("reply('logged_in')")
            expect(logged).to_be_visible()
        if scenario=='expiry':
            expect(logged).to_have_count(0,timeout=2000)
            page.wait_for_function('cancelled.includes("alice")')
            page.evaluate("reply('logged_in')")
            expect(logged).to_have_count(0)
        elif scenario=='done':
            page.evaluate("reply('done')")
            expect(logged).to_have_count(0,timeout=1300)
            expect(section.get_by_text('上次检查 · ', exact=False)).to_be_visible()
            expect(section.get_by_text('确认已登录', exact=False)).to_be_visible()
            section.get_by_role('link', name='重新检查知乎').click()
            page.wait_for_function('logins.length===2')
            expect(section.get_by_text('上次检查 · ', exact=False)).to_have_count(0)
        elif scenario=='unbind':
            page.evaluate("bound=false;dispatchEvent(new Event('yanlu-reader-connected'))")
            expect(logged).to_have_count(0,timeout=1300)
        elif scenario in ('switch','logout'):
            owner='bob' if scenario=='switch' else None
            with page.expect_response(lambda r:r.url.endswith('/auth/me')):
                page.evaluate("dispatchEvent(new Event('focus'))")
            expect(dialog).not_to_be_visible()
            page.wait_for_function('cancelled.includes("alice")')
            page.evaluate("reply('logged_in',0)")
            if owner:
                trigger.click()
                page.wait_for_function('pings.includes("bob")')
                expect(logged).to_have_count(0)
                assert page.evaluate('logins.length')==1
        elif scenario=='reload':
            page.reload()
            trigger.click()
            page.wait_for_function('pings.includes("alice")')
            expect(logged).to_have_count(0)
            assert page.evaluate('logins.length')==0
        else:
            page.evaluate("reply('not_logged_in')")
            expect(logged).to_have_count(0)
            expect(section.get_by_text('本人未登录',exact=False)).to_be_visible()
            assert page.evaluate('logins.length')==1


if __name__=='__main__':
    import traceback
    failures=[]
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'),headless=True) as browser:
            for width in (1366,375):
                for case in os.getenv('ZH_TESTS','reopen done unbind switch logout reload pending pending-close private-only public-links expiry already-bound wrong-reply').split():
                    try:
                        check(browser,width,case)
                        print('PASS',width,case,flush=True)
                    except Exception as exc:
                        failures.append((width,case,traceback.extract_tb(exc.__traceback__)[1].lineno,str(exc).splitlines()[0][:100]))
                        print('FAIL',*failures[-1],flush=True)
    assert not failures,failures
