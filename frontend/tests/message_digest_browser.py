"""Built UI + real cookie APIs/SQLite; WeRSS HTTP responses are explicit fixtures."""
from concurrent.futures import ThreadPoolExecutor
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
        dialog.get_by_role('button', name='关注公众号', exact=True).click()
        expect(dialog).not_to_be_visible()
        page.reload()
        expect(page.get_by_text('已启用 · 每15分钟检查', exact=True)).to_be_visible()
        expect(page.get_by_role('heading', name='示例招生办 · 0 篇未读')).to_be_visible()
        expect(page.get_by_text('添加公众号与来源推荐', exact=True)).to_have_count(0)
        expect(page.get_by_text('查找公众号文章', exact=True)).to_have_count(0)
        expect(page.get_by_role('button', name='查找公众号', exact=True)).to_have_count(0)
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(run_due, store, task_store=None, xhs_enabled=False, owner_active=lambda _: True).result(timeout=30)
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
        expect(dialog.get_by_role('button', name='关注公众号', exact=True)).to_have_count(0)
        STATE['fail'] = False
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        page.screenshot(path=PROOF/f'{width}-management.png', full_page=True)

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
                        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE', 'C:/Program Files/Google/Chrome/Application/chrome.exe'))
                        for width in (1280, 375):
                            with httpx.Client(base_url=origin, trust_env=False) as client:
                                test_web.signup(client, account_dir, email=f'digest-{width}@example.com')
                                check(browser, origin, client, width, Store(settings.data_dir/'information-follows.sqlite3'))
                                report['viewports'].append(width)
                        browser.close()
                    report['status'] = 'passed'
                finally:
                    server.should_exit = True; thread.join(timeout=10)
    finally:
        upstream.shutdown()
        (PROOF/'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')

if __name__ == '__main__': main()
