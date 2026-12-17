"""Check the built switchboard with isolated browser sessions and controlled provider responses."""
import os
import time
from email.utils import formatdate
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(os.environ.get('BAOYAN_FRONTEND_DIST', ROOT / 'frontend/dist'))
PROOF = ROOT / 'var/platform-connections'
SITE = 'http://localhost:5173'
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='


def verify(browser, width):
    context = browser.new_context(viewport={'width': width, 'height': 920})
    page = context.new_page()
    # Explicitly simulate an unbound browser. A slow bound reader is tested below.
    page.add_init_script("""window.addEventListener('message', event => {
      const {action, requestId} = event.data || {};
      if (action !== 'ping' || !event.ports.length) return;
      const port = event.ports[0];
      const ready = window.boundReader === true;
      setTimeout(() => port.postMessage({requestId, status:ready?'ready':'unpaired', zhihuStatus:ready}),ready?1200:0);
    });""")
    owner = 'a'
    personal_session = False
    logged = False
    issued = []
    qr_requests = []
    status_calls = []
    probe_failure = None
    qq_requests = []
    subscribed = True
    management_outage = False
    lookup_saved = False
    lookup_saves = []
    null_qr = False
    identity_requests = []
    name_follows = []
    name_lookups = []
    publishers = {'快速公众号': 'quick001', '第二公众号': 'second01'}

    extra = [f'批量样例{index}' for index in range(23)]
    publishers.update({name: f'account{index:02d}' for index, name in enumerate(extra)})

    def serve(route):
        nonlocal subscribed, logged, probe_failure, lookup_saved
        url = urlsplit(route.request.url)
        path = url.path.removeprefix('/web-api')
        if not url.path.startswith('/web-api/'):
            asset = DIST / path.lstrip('/')
            return route.fulfill(path=asset if asset.is_file() else DIST / 'index.html')
        if path == '/auth/me':
            data = dict(id=owner, email=owner+'@example.org', is_active=True, is_verified=True)
        elif path == '/information-search/platform-capabilities':
            data = dict(zhihu_search_configured=True, xhs_collection_enabled=True)
        elif '/qq/' in path:
            qq_requests.append(path)
            return route.fulfill(status=410,json={})
        elif path == '/information-search/wechat-account-lookup':
            payload = route.request.post_data_json
            if payload['mode'] == 'topic':
                if payload['query'] == '需验证':
                    return route.fulfill(status=422, json={'detail': {'code':'VERIFICATION_REQUIRED',
                        'verification_url':'https://mp.weixin.qq.com/s/check'}})
                assert payload['query'] == '计算机保研'
                return route.fulfill(json=[dict(publisher_id='sample01', label='普通资讯号',
                    title='招生经验分享', url='https://mp.weixin.qq.com/s/sample', official_evidence_url=None)])
            if payload['mode'] == 'account':
                name = payload['query']
                name_lookups.append(name)
                if name in ('受限公众号', 'https://mp.weixin.qq.com/s/check'):
                    return route.fulfill(status=422, json={'detail': {'code': 'VERIFICATION_REQUIRED',
                        'verification_url':'https://mp.weixin.qq.com/s/check'}})
                if name == '错误链接':
                    return route.fulfill(status=422, json={'detail': {'code': 'VERIFICATION_REQUIRED',
                        'verification_url':'https://mp.weixin.qq.com.invalid/s/check'}})
                if name == '同名公众号':
                    return route.fulfill(json=[dict(publisher_id=pid, label=name, title='不该显示的候选文章',
                        url='https://mp.weixin.qq.com/s/'+pid, official_evidence_url=None)
                        for pid in ('same001a', 'same001b')])
                publisher = publishers[name]
                data = [dict(publisher_id=publisher, label=name, title='原文',
                             url='https://mp.weixin.qq.com/s/'+publisher, official_evidence_url=None)]
            else:
                assert payload == {'query': '普通账号的具体文章标题', 'mode': 'article'}
                data = [dict(publisher_id='sample01',label='普通资讯号',title='普通账号的具体文章标题',url='https://mp.weixin.qq.com/s/sample',official_evidence_url=None)]
        elif path in ('/information-search/follows', '/information-search/wechat-accounts'):
            if management_outage and path == '/information-search/follows':
                return route.fulfill(status=503, json={'detail': {'code':'SERVICE_UNAVAILABLE'}})
            saved_wechat = [dict(id='f',label='公开来源',platform='wechat',updates_available=False,evidence=[dict(title='已入箱的测试文章',url='https://mp.weixin.qq.com/s/inbox',excerpt='入箱正文示例',found=1700000000)])] if subscribed else []
            if lookup_saved:
                saved_wechat.append(dict(id='g',label='普通资讯号',platform='wechat',enabled=True,recurring_enabled=True,updates_available=True,evidence=[]))
            saved_wechat.extend(dict(id=pid,label=name,platform='wechat',enabled=True,recurring_enabled=True,updates_available=True,evidence=[])
                               for name,pid in publishers.items() if pid in name_follows)
            if path == '/information-search/wechat-accounts':
                return route.fulfill(json=[dict(id=follow['id'],label=follow['label'],target='biz:'+follow['id']) for follow in saved_wechat])
            saved_xhs = dict(id='x',label='保留的小红书导师关注',platform='xiaohongshu',updates_available=False,evidence=[])
            data=dict(follows=[*saved_wechat, saved_xhs],accounts=[])
        elif path == '/information-search/wechat-article-follows':
            payload = route.request.post_data_json
            publisher = payload['expected_publisher_id']
            if publisher in publishers.values():
                assert payload == dict(url='https://mp.weixin.qq.com/s/'+publisher, enable_on_create=True,
                                       recurring_on_create=True, expected_publisher_id=publisher)
                name_follows.append(publisher)
                return route.fulfill(json={'id':publisher})
            assert route.request.post_data_json == dict(url='https://mp.weixin.qq.com/s/sample',enable_on_create=True,recurring_on_create=True,expected_publisher_id='sample01')
            lookup_saved = True
            lookup_saves.append(owner)
            data = dict(id='g')
        elif path == '/information-search/follows/g':
            lookup_saved = False
            return route.fulfill(status=204)
        elif path == '/information-search/follows/f':
            subscribed=False
            return route.fulfill(status=204)
        elif path.startswith('/message-identities'):
            identity_requests.append(path)
            return route.fulfill(status=404,json={})
        elif path == '/xhs/connection/status':
            assert route.request.method == 'POST'
            status_calls.append(owner)
            if not personal_session:
                return route.fulfill(status=503,json={'detail':{'code':'PERSONAL_SESSIONS_UNAVAILABLE'}})
            if probe_failure:
                status, code = probe_failure
                probe_failure = None
                return route.fulfill(status=status, headers={'Retry-After':'8'} if status == 429 else {},
                                     json={'detail':{'code':code}})
            data = {'status':'logged_in' if logged else ('unknown' if null_qr else 'not_logged_in')}
        elif path == '/xhs/connection/qr':
            assert route.request.method == 'POST'
            qr_requests.append(url.query)
            if width == 1440 and len(qr_requests) == 2:
                return route.fulfill(status=503,json={'detail':{'code':'LOGIN_QR_STALE'}})
            if null_qr:
                logged=True
                return route.fulfill(json=dict(qr_id=None,image=None,expires_at=None))
            if url.query:
                assert url.query == 'replace_qr=qr' + str(len(issued))
            issued.append(url.query)
            # Simulate a client clock ten minutes ahead of the QR provider.
            server_now = time.time() - 600
            expires = server_now + (1.5 if width == 1440 and len(issued)==1 else 120)
            data = dict(qr_id='qr'+str(len(issued)),image=PNG,expires_at=expires)
            return route.fulfill(json=data, headers={'Date':formatdate(server_now,usegmt=True)})
        elif path.endswith('/xhs/capabilities'):
            data = dict(collection_enabled=True, model_configured=True)
        elif path == '/notices/following/feed':
            data = dict(items=[],unread=0)
        else:
            return route.fulfill(status=404,json={})
        route.fulfill(json=data)

    try:
        page.route(SITE+'/**',serve)
        page.goto(SITE+'/research/unified?source=')
        trigger = page.get_by_role('button',name='平台连接',exact=True)
        guide = page.get_by_label('首次检索提示')
        expect(guide).to_be_visible()
        guide.get_by_role('button',name='知道了').click()
        page.reload()
        expect(guide).to_have_count(0)
        field=page.locator('textarea').first
        field.fill('本人的原问题')
        chooser=page.get_by_label('检索来源')
        chooser.select_option('zhihu')
        trigger.click()
        dialog=page.get_by_role('dialog',name='平台连接')
        for name in ('小红书','微信','知乎'):
            expect(dialog.get_by_role('heading',name=name,exact=True)).to_be_visible()
        zhihu = dialog.locator('section').filter(has=page.get_by_role('heading',name='知乎',exact=True))
        login = zhihu.get_by_role('link',name='登录知乎',exact=True)
        expect(login).to_have_attribute('href','https://www.zhihu.com/signin')
        expect(login).to_have_attribute('target','_blank')
        expect(zhihu.get_by_text('阅读器',exact=False)).to_have_count(0)
        expect(zhihu.get_by_role('button')).to_have_count(0)
        expect(zhihu.get_by_text('在知乎查看原文，登录状态以知乎页面为准。')).to_be_visible()
        expect(dialog.get_by_text('工作台公开检索凭据',exact=False)).to_have_count(0)
        context.route('https://www.zhihu.com/signin',lambda route:route.fulfill(body='<h1>Official login destination fixture</h1>',content_type='text/html'))
        with page.expect_popup() as popup:
            login.click()
        expect(popup.value).to_have_url('https://www.zhihu.com/signin')
        expect(dialog).to_be_visible()
        popup.value.close()
        page.evaluate("""() => {
          window.boundReader = true;
          window.addEventListener('message', event => {
            const {action, requestId} = event.data || {};
            if(action === 'zhihu-status') event.ports[0].postMessage({requestId,status:'zhihu-state',state:'logged_in'});
          });
          dispatchEvent(new Event('yanlu-reader-connected'));
        }""")
        expect(zhihu.get_by_text('可检查本人登录状态')).to_be_visible()
        login.click()
        expect(zhihu.get_by_text('本人已登录',exact=True)).to_be_visible()
        assert len(context.pages)==1
        expect(dialog.get_by_text('网站授权尚未启用。')).to_have_count(0)
        expect(dialog.locator('iframe')).to_have_count(0)
        expect(dialog.get_by_role('button',name='连接QQ',exact=True)).to_have_count(0)
        expect(dialog.get_by_role('button',name='连接微信',exact=True)).to_have_count(0)
        expect(dialog.get_by_text('个人小红书连接尚未启用，当前无法扫码。',exact=True)).to_be_visible()
        expect(dialog.get_by_text('需要授权时，请查看原采集任务的提示。',exact=False)).to_have_count(0)
        assert not issued
        expect(dialog.get_by_role('button',name='获取小红书二维码')).to_have_count(0)
        dialog.screenshot(path=PROOF/f'platform-{width}.png')
        expect(dialog.get_by_role('heading',name='QQ',exact=True)).to_have_count(0)
        assert not qq_requests
        management_outage = width == 1440
        dialog.get_by_role('button',name='管理公众号关注').click()
        if management_outage:
            retry = dialog.get_by_role('button', name='重试读取关注列表', exact=True)
            # Let all automatic attempts fail, then retry without leaving the dialog.
            expect(retry).to_be_enabled(timeout=18000)
            expect(dialog.get_by_role('button', name='搜索并关注')).to_have_count(0)
            management_outage = False
            retry.click()
            expect(retry).to_have_count(0)
            assert not lookup_saves and not name_lookups
        expect(dialog.get_by_label('公众号名称', exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading',name='已关注公众号（1）',exact=True)).to_be_visible()
        expect(dialog.get_by_text('关注名额',exact=False)).to_have_count(0)
        expect(dialog.get_by_role('heading',name='公开来源',exact=True)).to_be_visible()
        expect(dialog.get_by_text('已入箱的测试文章')).to_have_count(0)
        expect(dialog.get_by_text('入箱正文示例')).to_have_count(0)
        expect(dialog.get_by_label('查找方式')).to_have_value('account')
        dialog.get_by_label('查找方式').select_option('topic')
        dialog.get_by_label('感兴趣的类型').fill('需验证')
        dialog.get_by_role('button',name='推荐公众号',exact=True).click()
        expect(dialog.get_by_role('button',name='重试查找')).to_be_visible()
        challenge = dialog.get_by_role('dialog', name='微信原文读取说明')
        expect(challenge).to_be_visible()
        challenge.get_by_role('button', name='关闭原文读取说明').click()
        dialog.get_by_role('button', name='查看读取说明').click()
        expect(challenge).to_be_visible()
        page.keyboard.press('Escape')
        expect(challenge).not_to_be_visible()
        expect(dialog).to_be_visible()
        expect(dialog.get_by_text('关注未完成',exact=False)).to_have_count(0)
        dialog.get_by_label('感兴趣的类型').fill('计算机保研')
        dialog.get_by_role('button',name='推荐公众号',exact=True).click()
        expect(dialog.get_by_role('link',name='招生经验分享')).to_have_attribute('href','https://mp.weixin.qq.com/s/sample')
        expect(dialog.get_by_role('button',name='关注该公众号')).to_be_visible()
        assert not lookup_saves and not name_lookups
        dialog.get_by_label('查找方式').select_option('article')
        dialog.get_by_label('文章标题或原文链接').fill('普通账号的具体文章标题')
        dialog.get_by_role('button',name='搜索公众号',exact=True).click()
        expect(dialog.get_by_role('heading',name='普通资讯号',exact=True)).to_be_visible()
        original = 'https://mp.weixin.qq.com/s/sample'
        check = dialog.get_by_role('link',name='打开原文核对',exact=True)
        expect(check).to_have_attribute('href',original)
        expect(check).to_have_attribute('target','_blank')
        expect(dialog.get_by_role('link',name='普通账号的具体文章标题',exact=True)).to_have_count(0)
        expect(dialog.get_by_text('用微信扫码打开原文',exact=True)).to_have_count(0)
        context.route(original, lambda route: route.fulfill(body='Fixture original', content_type='text/plain'))
        with context.expect_page() as popup:
            check.click()
        expect(popup.value).to_have_url(original)
        expect(popup.value.get_by_text('Fixture original')).to_be_visible()
        popup.value.close()
        assert not lookup_saves
        dialog.screenshot(path=PROOF/f'wechat-title-{width}.png')
        dialog.get_by_role('button',name='关注该公众号',exact=True).click()
        expect(dialog.get_by_text('「普通资讯号」已关注，持续更新中。',exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading',name='已关注公众号（2）',exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading',name='普通资讯号',exact=True)).to_have_count(1)
        expect(dialog.get_by_role('button',name='关注该公众号',exact=True)).to_have_count(0)
        expect(check).to_have_count(0)
        page.once('dialog',lambda confirm:confirm.accept())
        dialog.get_by_role('article').filter(has=page.get_by_role('heading',name='普通资讯号',exact=True)).filter(has=page.get_by_role('button',name='移除',exact=True)).get_by_role('button',name='移除',exact=True).click()
        expect(dialog.get_by_role('button',name='关注该公众号',exact=True)).to_be_enabled()
        dialog.get_by_role('button',name='关注该公众号',exact=True).click()
        expect(dialog.get_by_text('「普通资讯号」已关注，持续更新中。',exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading',name='已关注公众号（2）',exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading',name='普通资讯号',exact=True)).to_have_count(1)
        expect(dialog.get_by_role('button',name='关注该公众号',exact=True)).to_have_count(0)
        expect(check).to_have_count(0)
        assert lookup_saves == ['a','a']
        page.once('dialog',lambda confirm:confirm.accept())
        dialog.get_by_role('article').filter(has=page.get_by_role('heading',name='普通资讯号',exact=True)).filter(has=page.get_by_role('button',name='移除',exact=True)).get_by_role('button',name='移除',exact=True).click()
        dialog.get_by_label('文章标题或原文链接').fill('另一篇文章')
        expect(dialog.get_by_role('heading',name='普通资讯号',exact=True)).to_have_count(0)
        dialog.get_by_label('查找方式').select_option('account')
        expect(dialog.get_by_label('知乎关注关键词')).to_have_count(0)
        expect(dialog.get_by_text('保留的小红书导师关注')).to_have_count(0)
        expect(dialog.get_by_role('link',name='从导师发现报告选择已确认院系的导师')).to_have_count(0)
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.once('dialog',lambda confirm:confirm.accept())
        dialog.get_by_role('button',name='移除').click()
        expect(dialog.get_by_role('heading', name='已关注公众号（0）', exact=True)).to_be_visible()
        expect(dialog.get_by_role('link',name='查看院校官网订阅')).to_have_count(0)
        dialog.get_by_role('button',name='关闭',exact=True).click()
        page.goto(SITE+'/notices')
        expect(page).to_have_url(SITE+'/notices')
        expect(dialog).to_have_count(0)
        expect(page.get_by_role('heading',name='消息速递',exact=True)).to_be_visible()
        page.go_back()
        expect(field).to_have_value('本人的原问题')
        expect(chooser).to_have_value('zhihu')
        page.reload()
        expect(field).to_have_value('本人的原问题')
        expect(chooser).to_have_value('zhihu')
        saved_url = page.url
        page.goto(SITE+'/research/unified?discovery=different&candidate=0')
        expect(field).to_have_value('查找近期招生信息和学生亲历评价')
        expect(chooser).to_have_value('')
        field.fill('导师范围草稿')
        page.reload()
        expect(field).to_have_value('导师范围草稿')
        page.goto(saved_url)
        expect(field).to_have_value('本人的原问题')
        expect(chooser).to_have_value('zhihu')
        personal_session=True
        trigger.click()
        dialog.get_by_role('button',name='获取小红书二维码').click()
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_be_visible()
        if width == 1440:
            replace = dialog.get_by_role('button',name='获取新二维码')
            expect(replace).to_be_visible(timeout=4500)
            expect(dialog.get_by_role('img',name='小红书登录二维码')).to_have_count(0)
            replace.evaluate("(button) => {button.click();button.click()}")
            expect(dialog.get_by_role('alert')).to_have_text('小红书暂未返回新的有效二维码，请稍后点击重新获取。')
            dialog.screenshot(path=PROOF/'stale-qr-retry.png')
            assert qr_requests == ['', 'replace_qr=qr1']
            replace.click()
            expect(dialog.get_by_role('alert')).to_have_count(0)
            assert qr_requests == ['', 'replace_qr=qr1', 'replace_qr=qr1']
        else:
            page.evaluate("""() => {window.falseExpiry=false;
              new MutationObserver(records => {
                for (const record of records) for (const node of record.addedNodes)
                  if(node.textContent?.includes('当前二维码已失效')) window.falseExpiry=true;
              }).observe(document, {subtree:true,childList:true})}""")
            dialog.get_by_role('button',name='更换二维码').click()
        page.wait_for_function("document.querySelector('img.platform-qr') !== null")
        if width != 1440:
            assert not page.evaluate("window.falseExpiry"), "replacement of a valid code reported expiry"
        probe_failure, message = ((429, 'LOGIN_PROBE_BUSY'), '正在等待上一轮检查完成…') if width == 1440 else (
            (503, 'LOGIN_CHECK_UNAVAILABLE'), '暂时无法确认本人登录状态。')
        expect(dialog.get_by_text(message)).to_be_visible(timeout=6000)
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_be_visible()
        limited_count=len(status_calls)
        page.wait_for_timeout(3500)
        assert len(status_calls)==limited_count
        logged=True
        expect(dialog.get_by_text('本人已登录')).to_be_visible(timeout=10000)
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_have_count(0)
        assert issued==['','replace_qr=qr1']
        confirmed_count=len(status_calls)
        page.wait_for_timeout(3500)
        assert len(status_calls)==confirmed_count
        owner='b'
        logged=False
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(dialog).to_have_count(0)
        expect(guide).to_be_visible()
        expect(field).to_have_value('')
        expect(chooser).to_have_value('zhihu')  # Explicit URL filter survives sign-in changes.
        trigger.click()
        expect(dialog.get_by_text('本人未登录')).to_be_visible()
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_have_count(0)
        null_qr=True
        dialog.get_by_role('button',name='刷新登录状态').click()
        expect(dialog.get_by_text('本人登录状态待确认')).to_be_visible()
        dialog.get_by_role('button',name='获取小红书二维码').click()
        expect(dialog.get_by_text('本人已登录')).to_be_visible()
        null_qr=False
        logged=False
        dialog.get_by_role('button',name='刷新登录状态').click()
        expect(dialog.get_by_text('本人未登录')).to_be_visible()
        dialog.get_by_role('button',name='获取小红书二维码').click()
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_be_visible()
        dialog.get_by_role('button',name='关闭',exact=True).click()
        closed_count=len(status_calls)
        page.wait_for_timeout(3500)
        assert len(status_calls)==closed_count
        assert issued==['','replace_qr=qr1','']
        assert not identity_requests
        trigger.click()
        dialog.get_by_role('button',name='管理公众号关注').click()
        dialog.get_by_placeholder('输入完整公众号名称').fill('受限公众号')
        dialog.get_by_role('button',name='搜索并关注').click()
        expect(dialog.get_by_role('alert')).to_contain_text('关注未完成')
        verify_link = dialog.get_by_role('link', name='打开微信原文', exact=True)
        expect(verify_link).to_have_attribute('href','https://mp.weixin.qq.com/s/check')
        dialog.get_by_role('button',name='重试关注').click()
        expect(verify_link).to_be_visible()
        # A verification retry must target the exact challenged article, not
        # perform another name lookup that could find a different publisher.
        assert name_lookups[-2:] == ['受限公众号', 'https://mp.weixin.qq.com/s/check']
        assert not name_follows
        dialog.get_by_placeholder('输入完整公众号名称').fill('错误链接')
        dialog.get_by_role('button',name='搜索并关注').click()
        expect(dialog.get_by_role('alert')).to_contain_text('暂未获取原文链接')
        expect(verify_link).to_have_count(0)
        expect(dialog.get_by_role('heading', name='已关注公众号（0）', exact=True)).to_be_visible()
        # A same-name result is not unique. Offer both originals without subscribing.
        dialog.get_by_placeholder('输入完整公众号名称').fill('同名公众号')
        dialog.get_by_role('button',name='搜索并关注').click()
        expect(dialog.get_by_text('请核对下面的账号',exact=False)).to_be_visible()
        expect(check).to_have_count(2)
        for i, pid in enumerate(('same001a','same001b')):
            expect(check.nth(i)).to_have_attribute('href','https://mp.weixin.qq.com/s/'+pid)
        expect(dialog.get_by_text('不该显示的候选文章')).to_have_count(0)
        expect(dialog.get_by_role('button',name='关注该公众号',exact=True)).to_have_count(2)
        assert not name_follows
        dialog.get_by_placeholder('输入完整公众号名称').fill('快速公众号')
        dialog.get_by_role('button',name='搜索并关注').click()
        expect(dialog.get_by_text('「快速公众号」已关注，持续更新中。',exact=True)).to_be_visible()
        expect(dialog.get_by_role('button',name='关注该公众号',exact=True)).to_have_count(0)
        expect(check).to_have_count(0)
        expect(dialog.get_by_role('heading',name='快速公众号',exact=True)).to_have_count(1)
        expect(dialog.get_by_role('heading', name='已关注公众号（1）', exact=True)).to_be_visible()
        assert name_follows == ['quick001']
        expect(dialog.get_by_label('公众号名称文件')).to_have_count(0)
        before = list(name_lookups)
        field = dialog.get_by_placeholder('输入完整公众号名称')
        field.fill('帮我关注第二公众号、受限公众号，第二公众号。')
        dialog.get_by_role('button', name='查看待关注名单').click()
        fill = dialog.get_by_label('公众号名称列表')
        expect(dialog.get_by_text('待核对 2 个公众号 · 第二公众号、受限公众号')).to_be_visible()
        fill.fill('小王：这是聊天内容')
        expect(dialog.get_by_role('button',name='核对公众号')).to_be_disabled()
        dialog.get_by_role('button', name='返回单个搜索').click()
        field.evaluate("""el => {
          const clipboardData = new DataTransfer();
          clipboardData.setData('text/plain', '第二公众号\\n公众号：受限公众号\\n第二公众号');
          el.dispatchEvent(new ClipboardEvent('paste', {clipboardData,bubbles:true,cancelable:true}));
        }""")
        expect(dialog.get_by_text('待核对 2 个公众号 · 第二公众号、受限公众号')).to_be_visible()
        assert list(name_lookups) == before and name_follows == ['quick001']
        dialog.get_by_role('button',name='核对公众号').click()
        expect(dialog.get_by_label('公众号导入结果')).to_contain_text('待确认')
        chosen = dialog.get_by_role('checkbox', name='关注第二公众号', exact=True)
        chosen.uncheck()
        expect(dialog.get_by_role('button',name='一键关注 1 个')).to_have_count(0)
        dialog.get_by_role('button',name='核对公众号').click()
        expect(dialog.get_by_label('公众号导入结果')).to_contain_text('待确认')
        expect(chosen).not_to_be_checked(timeout=2000)
        expect(dialog.get_by_role('button',name='一键关注 1 个')).to_have_count(0)
        chosen.check()
        assert name_follows == ['quick001']
        dialog.get_by_role('button',name='一键关注 1 个').click()
        batch = dialog.get_by_label('公众号导入结果')
        expect(batch.get_by_role('listitem').filter(has_text='第二公众号')).to_contain_text('已关注，持续更新中')
        expect(batch.get_by_role('link',name='打开微信原文')).to_have_attribute('href','https://mp.weixin.qq.com/s/check')
        assert name_lookups.count('第二公众号') == 2
        expect(dialog.get_by_role('heading', name='已关注公众号（2）', exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading',name='第二公众号',exact=True)).to_be_visible()
        assert name_follows == ['quick001','second01']
        # Existing follows on either platform do not cap the batch.
        fill = dialog.get_by_label('公众号名称列表')
        fill.fill('\n'.join(['快速公众号','第二公众号',*extra]))
        verify_names = dialog.get_by_role('button',name='核对公众号',exact=True)
        verify_names.click()
        expect(batch.get_by_role('listitem')).to_have_count(25)
        expect(batch.get_by_role('listitem').filter(has_text='已关注，持续更新中')).to_have_count(2)
        dialog.get_by_role('button',name='一键关注 23 个',exact=True).click()
        expect(dialog.get_by_role('heading',name='已关注公众号（25）',exact=True)).to_be_visible()
        for label in ['快速公众号','第二公众号',*extra]:
            expect(dialog.get_by_role('heading',name=label,exact=True)).to_have_count(1)
        assert name_follows == ['quick001','second01',*(publishers[name] for name in extra)]
        verify_names.click()
        expect(verify_names).to_be_enabled()
        expect(batch.get_by_role('listitem')).to_have_count(25)
        expect(batch.get_by_role('listitem').filter(has_text='已关注，持续更新中')).to_have_count(25)
        expect(dialog.get_by_text('关注名额',exact=False)).to_have_count(0)
        for label in ['最多新增', '一键关注']:
            expect(dialog.get_by_role('button',name=label)).to_have_count(0)
        assert all(name_lookups.count(name)==2 for name in extra)
        assert name_follows == ['quick001','second01',*(publishers[name] for name in extra)]
    finally:
        assert not qq_requests
        context.close()


if __name__ == '__main__':
    PROOF.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for viewport in (1440,375):
                verify(browser,viewport)
                print(f'Platform connections passed at {viewport}px.',flush=True)
