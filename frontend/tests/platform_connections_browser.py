"""Check the built switchboard with isolated browser sessions and controlled provider responses."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST = ROOT / 'frontend/dist'
PROOF = ROOT / 'var/platform-connections'
SITE = 'http://localhost:5173'
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='


def verify(browser, width):
    context = browser.new_context(viewport={'width': width, 'height': 920})
    page = context.new_page()
    owner = 'a'
    optional = False
    logged = False
    issued = []
    group_state = 'active'
    subscribed = True
    null_qr = False

    def serve(route):
        nonlocal group_state, subscribed, logged
        url = urlsplit(route.request.url)
        path = url.path.removeprefix('/web-api')
        if not url.path.startswith('/web-api/'):
            asset = DIST / path.lstrip('/')
            return route.fulfill(path=asset if asset.is_file() else DIST / 'index.html')
        if path == '/auth/me':
            data = dict(id=owner, email=owner+'@example.org', is_active=True, is_verified=True)
        elif path == '/information-search/platform-capabilities':
            data = dict(zhihu_search_configured=True, xhs_collection_enabled=True)
        elif path == '/information-messages/qq/connections':
            data = dict(enabled=True, groups=[dict(code='group',state=group_state,label='试点群',last_test_at=None,pending=None)], card_url=None)
        elif path == '/information-messages/qq/connections/group':
            group_state=route.request.post_data_json['state']
            data={}
        elif path == '/information-search/follows':
            data=dict(follows=[dict(id='f',label='公开来源',platform='wechat',updates_available=False,evidence=[])] if subscribed else [],accounts=[])
        elif path == '/information-search/follows/f':
            subscribed=False
            return route.fulfill(status=204)
        elif path == '/message-identities':
            if not optional:
                return route.fulfill(status=404,json={})
            data = [dict(provider=p,configured=True,linked=owner=='a') for p in ['qq','wechat']]
        elif path == '/message-identities/qq/start':
            assert route.request.method == 'POST'
            data = {'url':'https://graph.qq.com/oauth2.0/authorize?state=fixture'}
        elif path == '/message-identities/wechat/start':
            data = {'url':'https://open.weixin.qq.com/connect/qrconnect?state=fixture',
                    'embedded_url':'https://open.weixin.qq.com/connect/qrconnect?state=embed'}
        elif path == '/xhs/connection/status':
            assert route.request.method == 'POST'
            if not optional:
                return route.fulfill(status=503,json={'detail':{'code':'PERSONAL_SESSIONS_UNAVAILABLE'}})
            data = {'status':'logged_in' if logged else ('unknown' if null_qr else 'not_logged_in')}
        elif path == '/xhs/connection/qr':
            assert route.request.method == 'POST'
            if null_qr:
                logged=True
                return route.fulfill(json=dict(qr_id=None,image=None,expires_at=None))
            assert url.query == ('replace_qr=qr1' if issued else '')
            issued.append(url.query)
            data = dict(qr_id='qr'+str(len(issued)),image=PNG,expires_at=4102444800)
        elif path.endswith('/xhs/capabilities'):
            data = dict(collection_enabled=True, model_configured=True)
        else:
            data = []
        route.fulfill(json=data)

    try:
        page.route('https://open.weixin.qq.com/**', lambda route: route.fulfill(body='官方授权测试页面'))
        page.route(SITE+'/**',serve)
        page.goto(SITE+'/research/unified')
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
        for name in ('小红书','微信','QQ','知乎'):
            expect(dialog.get_by_role('heading',name=name,exact=True)).to_be_visible()
        expect(dialog.get_by_text('工作台公开检索凭据已配置')).to_be_visible()
        expect(dialog.get_by_text('网站授权尚未启用。')).to_have_count(2)
        expect(dialog.get_by_role('button',name='获取小红书二维码')).to_have_count(0)
        dialog.screenshot(path=PROOF/f'platform-{width}.png')
        dialog.get_by_role('button',name='管理 QQ 群连接').click()
        expect(dialog.get_by_role('heading',name='QQ 群连接')).to_be_visible()
        dialog.get_by_role('button',name='暂停',exact=True).click()
        expect(dialog.get_by_text('已绑定并启用的群 0 个')).to_be_visible()
        dialog.get_by_role('button',name='管理来源关注').click()
        expect(dialog.get_by_label('高校或院系公众号')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.once('dialog',lambda confirm:confirm.accept())
        dialog.get_by_role('button',name='移除').click()
        expect(dialog.get_by_text('已关注公众号来源 0 个')).to_be_visible()
        dialog.get_by_role('button',name='关闭',exact=True).click()
        expect(field).to_have_value('本人的原问题')
        expect(chooser).to_have_value('zhihu')
        page.reload()
        expect(field).to_have_value('本人的原问题')
        expect(chooser).to_have_value('zhihu')
        page.goto(SITE+'/research/unified?discovery=different&candidate=0')
        expect(field).to_have_value('查找近期招生信息和学生亲历评价')
        expect(chooser).to_have_value('')
        page.goto(SITE+'/research/unified')
        expect(field).to_have_value('本人的原问题')
        expect(chooser).to_have_value('zhihu')
        optional=True
        trigger.click()
        expect(dialog.get_by_text('已绑定身份')).to_have_count(2)
        dialog.get_by_role('button',name='获取小红书二维码').click()
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_be_visible()
        dialog.get_by_role('button',name='更换二维码').click()
        page.wait_for_function("document.querySelector('img.platform-qr') !== null")
        logged=True
        dialog.get_by_role('button',name='已扫码，确认登录').click()
        expect(dialog.get_by_text('本人已登录')).to_be_visible()
        assert len(issued)==2
        owner='b'
        logged=False
        page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(dialog).to_have_count(0)
        expect(guide).to_be_visible()
        expect(field).to_have_value('')
        expect(chooser).to_have_value('')
        trigger.click()
        expect(dialog.get_by_text('未绑定',exact=True)).to_have_count(2)
        expect(dialog.get_by_text('本人未登录')).to_be_visible()
        expect(dialog.get_by_role('img',name='小红书登录二维码')).to_have_count(0)
        dialog.get_by_role('button',name='连接QQ',exact=True).click()
        expect(dialog.get_by_role('link',name='打开QQ官方授权页')).to_have_attribute('target','_blank')
        assert len(context.pages)==1
        dialog.get_by_role('button',name='返回身份连接').click()
        dialog.get_by_role('button',name='连接微信',exact=True).click()
        expect(dialog.locator('iframe[title="微信官方扫码授权"]')).to_be_visible()
        null_qr=True
        dialog.get_by_role('button',name='刷新登录状态').click()
        expect(dialog.get_by_text('本人登录状态待确认')).to_be_visible()
        dialog.get_by_role('button',name='获取小红书二维码').click()
        expect(dialog.get_by_text('本人已登录')).to_be_visible()
        optional=False
        expect(dialog.get_by_text('网站授权尚未启用。')).to_have_count(2, timeout=12000)
        expect(dialog.get_by_role('link',name='打开微信官方授权页')).to_have_count(0)
        expect(dialog.locator('iframe')).to_have_count(0)
        expect(dialog.get_by_role('button',name='连接QQ',exact=True)).to_have_count(0)
    finally:
        context.close()


if __name__ == '__main__':
    PROOF.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for viewport in (1440,375):
                verify(browser,viewport)
                print(f'Platform connections passed at {viewport}px.',flush=True)
