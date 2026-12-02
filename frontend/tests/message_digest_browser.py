"""Built UI + real cookie APIs/SQLite; WeRSS HTTP responses are explicit fixtures."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
import base64
import json
import os
from pathlib import Path
import socket
import sys
from tempfile import TemporaryDirectory
import threading
import time
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import httpx
from playwright.sync_api import expect, sync_playwright
import uvicorn
from baoyan.accounts import AccountSettings
from baoyan.modules.xiaohongshu.settings import Settings
from baoyan.modules.information_search.follow_runner import run_due
from baoyan.modules.information_search.follows import Store
from baoyan.web import create_web_app

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'backend/tests'))
import test_web

BIZ = base64.b64encode(b'12345678').decode()
MP = 'MP_WXS_12345678'
TITLE = '示例招生通知'
PROOF = ROOT / 'var/message-digest-proof'
STATE = {'fail': False, 'calls': []}

class Upstream(BaseHTTPRequestHandler):
    def log_message(self, *_): pass
    def do_POST(self): self.do_GET()
    def do_GET(self):
        STATE['calls'].append(self.path)
        if STATE['fail']:
            self.send_response(503); self.end_headers(); return
        path = self.path.split('?')[0]
        if '/mps/search/' in path:
            data = {'list': [{'fakeid': BIZ, 'nickname': '示例招生办', 'signature': '浏览器测试来源'}]}
        elif path.endswith('/articles'):
            data = {'list': [{'mp_id': MP, 'title': TITLE, 'url': 'https://mp.weixin.qq.com/s/sample', 'description': '浏览器测试文章'}]}
            if STATE.get('extra'):
                data['list'].append({'mp_id':MP,'title':'后续新文章','url':'https://mp.weixin.qq.com/s/newfixture','description':'new'})
        elif path.endswith('/mps/by_article'):
            data = {'mp_info': {'biz': BIZ, 'mp_name': '示例招生办'}}
        elif path.endswith('/mps'):
            data = {'id': MP, 'faker_id': BIZ}
        else:
            data = {'faker_id': BIZ, 'mp_name': '示例招生办'}
        body = json.dumps({'code': 0, 'data': data}).encode()
        self.send_response(200); self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body))); self.end_headers(); self.wfile.write(body)

def check(browser, origin, client, width, store):
    with browser.new_context(viewport={'width': width, 'height': 900}) as context:
        context.add_cookies([{'name': c.name, 'value': c.value, 'domain': '127.0.0.1', 'path': c.path} for c in client.cookies.jar])
        page = context.new_page()
        page.goto(origin+'/research/messages?digest=messages')
        dialog = page.get_by_role('dialog', name='选择你想关注的来源')
        expect(dialog).to_be_visible()
        field = dialog.get_by_label('公众号名称、文章标题或文章链接')
        field.fill('示例招生办')
        dialog.get_by_role('button', name='查找公众号', exact=True).click()
        expect(dialog.get_by_role('heading', name='示例招生办', exact=True)).to_be_visible()
        expect(dialog.get_by_text('本次标题查找仅覆盖服务已收录的文章，公开文章检索暂不可用。')).to_be_visible()
        for query in (TITLE, 'https://mp.weixin.qq.com/s/sample'):
            field.fill(query)
            dialog.get_by_role('button', name='查找公众号', exact=True).click()
            expect(dialog.get_by_role('heading', name='示例招生办', exact=True)).to_be_visible()
        dialog.get_by_role('button', name='关注并接收更新', exact=True).click()
        expect(dialog).not_to_be_visible()
        page.reload()
        expect(page.get_by_text('已启用 · 每日12:00开始依次检查', exact=True)).to_be_visible()
        expect(page.get_by_role('heading', name='示例招生办 · 0 篇未读')).to_be_visible()
        expect(page.get_by_text('添加公众号与来源推荐', exact=True)).to_have_count(0)
        expect(page.get_by_text('查找公众号文章', exact=True)).to_have_count(0)
        expect(page.get_by_role('button', name='查找公众号', exact=True)).to_have_count(0)
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(run_due, store, task_store=None, xhs_enabled=False, clock=lambda:daily_fixture_noon(width), owner_active=lambda _: True).result(timeout=30)
        page.reload()
        expect(page.get_by_role('link', name=TITLE, exact=True)).to_be_visible()
        page.get_by_role('button', name='暂停检查', exact=True).click()
        page.reload()
        expect(page.get_by_role('button', name='恢复', exact=True)).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=PROOF/f'{width}-stream.png', full_page=True)
        page.get_by_role('button', name='＋ 管理关注', exact=True).click()
        expect(dialog).to_be_visible()
        expect(dialog.get_by_role('button', name='恢复', exact=True)).to_be_visible()
        dialog.get_by_label('高校', exact=True).first.fill('示例大学')
        dialog.get_by_label('学院', exact=True).first.fill('化工学院')
        dialog.get_by_role('button', name='查找官网来源', exact=True).first.click()
        expect(dialog.get_by_label('学校、学院或公告关键词')).to_have_value('示例大学 化工学院 推免招生')
        dialog.get_by_label('学校、学院或公告关键词').fill('示例大学 化工学院')
        dialog.get_by_role('search').get_by_role('button', name='查找官网来源', exact=True).click()
        expect(dialog.get_by_text('官网来源暂不可用，请稍后再试。', exact=True)).to_be_visible()
        STATE['fail'] = True
        field.fill('无法连接')
        dialog.get_by_role('button', name='查找公众号', exact=True).click()
        expect(dialog.get_by_text('公众号服务暂时无法连接，请稍后重试。')).to_be_visible()
        expect(dialog.get_by_role('button', name='关注并接收更新', exact=True)).to_have_count(0)
        STATE['fail'] = False
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=PROOF/f'{width}-management.png', full_page=True)


def daily_fixture_noon(width, stage=0):
    return int((datetime(2030,1,1,4,tzinfo=timezone.utc)+timedelta(days=width*10+stage)).timestamp())


def check_legacy_recurring_consent(browser,origin,client,width,store):
    STATE['extra']=False
    owner=client.get('/web-api/auth/me',headers=test_web.HEADERS).json()['id']
    key=json.dumps([BIZ,'123','1'])
    identifier=store.add(owner,'wechat','biz:'+BIZ,'旧main一次核验',{'publisher_id':BIZ,'name':'publisher'},enabled=True)
    first=store.claim(now=int(time.time()))
    assert first['id']==identifier
    store.finish(first,[(key,TITLE,'https://mp.weixin.qq.com/s/sample','old')],None,now=int(time.time()))
    assert store.list(owner)[0]['baseline_ready'] and not store.list(owner)[0]['recurring_enabled']
    assert store.add_provider(owner,BIZ,'provider',MP)==identifier
    with browser.new_context(viewport={'width':width,'height':900}) as context:
        context.add_cookies([{'name':c.name,'value':c.value,'domain':'127.0.0.1','path':c.path} for c in client.cookies.jar])
        context.route('https://mp.weixin.qq.com/**',lambda route:route.fulfill(body='fixture article'))
        page=context.new_page();page.goto(origin+'/research/messages?digest=messages')
        personal=page.get_by_role('region',name='公众号动态')
        expect(personal.get_by_role('link',name=TITLE,exact=True)).to_be_visible()
        personal.get_by_role('button',name='很有帮助',exact=True).click()
        expect(personal.get_by_role('button',name='很有帮助',exact=True)).to_have_attribute('aria-pressed','true')
        with page.expect_popup() as popup:
            personal.get_by_role('link',name=TITLE,exact=True).click()
        popup.value.close()
        expect(personal.get_by_role('heading',name='旧main一次核验 · 0 篇未读')).to_be_visible()
        before,=client.get('/web-api/information-search/wechat-articles',headers=test_web.HEADERS).json()
        assert before['is_read']==1 and before['rating']=='helpful'
        page.get_by_role('button',name='＋ 管理关注',exact=True).click()
        dialog=page.get_by_role('dialog',name='选择你想关注的来源')
        with patch.dict(os.environ, {'BAOYAN_WERSS_URL':''}):
            page.reload()
            page.get_by_role('button',name='＋ 管理关注',exact=True).click()
            expect(dialog.get_by_label('公众号名称、文章标题或原文链接')).to_be_visible()
            expect(dialog.get_by_role('button',name='启用持续更新',exact=True)).to_have_count(1)
        page.reload()
        page.get_by_role('button',name='＋ 管理关注',exact=True).click()
        expect(dialog.get_by_label('公众号名称、文章标题或文章链接')).to_be_visible()
        dialog.get_by_role('button',name='启用持续更新',exact=True).scroll_into_view_if_needed()
        dialog.screenshot(path=PROOF/f'{width}-legacy-consent.png')
        with page.expect_response(lambda r:r.url.endswith('/follows/'+identifier) and r.request.method=='PATCH') as response:
            dialog.get_by_role('button',name='启用持续更新',exact=True).click()
        assert response.value.status==204
        assert response.value.request.post_data_json=={'enabled':True,'recurring':True}
        expect(dialog.get_by_role('button',name='启用持续更新',exact=True)).to_have_count(0)
        row=store.list(owner)[0]
        assert row['recurring_enabled'] and row['due'] is not None
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(run_due,store,task_store=None,xhs_enabled=False,clock=lambda:daily_fixture_noon(width,1),owner_active=lambda _:True).result(timeout=30)
        with store.database() as db:
            assert db.execute('SELECT COUNT(*) FROM wechat_delivery_cursors WHERE follow_id=?',(identifier,)).fetchone()[0]==1
            assert db.execute('SELECT COUNT(*) FROM wechat_inbox WHERE owner=?',(owner,)).fetchone()[0]==0
        assert store.list(owner)[0]['due'] is not None
        after,=client.get('/web-api/information-search/wechat-articles',headers=test_web.HEADERS).json()
        assert (after['id'],after['is_read'],after['rating'])==(before['id'],1,'helpful')
        STATE['extra']=True
        for _ in range(2):
            next_due=store.list(owner)[0]['due']
            with ThreadPoolExecutor(max_workers=1) as worker:
                worker.submit(run_due,store,task_store=None,xhs_enabled=False,clock=lambda:next_due,owner_active=lambda _:True).result(timeout=30)
        with store.database() as db:
            assert [r[0] for r in db.execute('SELECT url FROM wechat_inbox WHERE owner=?',(owner,))]==['https://mp.weixin.qq.com/s/newfixture']
        rows=client.get('/web-api/information-search/wechat-articles',headers=test_web.HEADERS).json()
        assert len(rows)==2
        retained=next(r for r in rows if r['id']==before['id'])
        assert retained['is_read']==1 and retained['rating']=='helpful'
        STATE['extra']=False
        dialog.screenshot(path=PROOF/f'{width}-legacy-recurring.png')

def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    upstream = ThreadingHTTPServer(('127.0.0.1', 0), Upstream)
    threading.Thread(target=upstream.serve_forever, daemon=True).start()
    report = {'status': 'failed', 'viewports': [], 'scope': 'Real built frontend, cookie APIs and SQLite; fixture WeRSS HTTP, no public model configured.'}
    try:
        with TemporaryDirectory(prefix='digest-browser-') as folder, socket.socket() as listener:
            root = Path(folder); account_dir = root/'accounts'
            listener.bind(('127.0.0.1', 0)); origin = f'http://127.0.0.1:{listener.getsockname()[1]}'
            env = {'ACCOUNT_DATA_DIR': str(account_dir), 'BAOYAN_WERSS_URL': f'http://127.0.0.1:{upstream.server_port}/api/v1/wx', 'BAOYAN_WERSS_TOKEN': 'fixture', 'MODEL_API_KEY': '', 'DEEPSEEK_API_KEY': ''}
            with patch.dict(os.environ, env), patch.object(test_web, 'HEADERS', {'Origin': origin, 'X-Workspace-Client': 'web'}):
                settings = Settings(root/'data', 'synthetic-key', collection_enabled=False)
                app = create_web_app(settings, account_settings=AccountSettings(account_dir, public_origin=origin), frontend_dir=ROOT/'frontend/dist', enqueue=lambda _: None)
                server = uvicorn.Server(uvicorn.Config(app, log_level='warning', access_log=False))
                thread = threading.Thread(target=server.run, kwargs={'sockets': [listener]}, daemon=True); thread.start()
                try:
                    for _ in range(100):
                        if server.started: break
                        time.sleep(.05)
                    with sync_playwright() as pw:
                        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE'))
                        for width in (1280, 375):
                            with httpx.Client(base_url=origin, trust_env=False) as client:
                                test_web.signup(client, account_dir, email=f'digest-{width}@example.com')
                                check(browser, origin, client, width, Store(settings.data_dir/'information-follows.sqlite3'))
                                test_web.signup(client, account_dir, email=f'legacy-recurring-{width}@example.com')
                                check_legacy_recurring_consent(browser,origin,client,width,Store(settings.data_dir/'information-follows.sqlite3'))
                                report['viewports'].append(width)
                        browser.close()
                    report['status'] = 'passed'
                finally:
                    server.should_exit = True; thread.join(timeout=10)
    finally:
        upstream.shutdown()
        (PROOF/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__': main()
