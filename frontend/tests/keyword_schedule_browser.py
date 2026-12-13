"""Exercise actual schedule writes, cross-channel saves and reload in a temporary account."""
from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from baoyan.modules.information_search import diandian
from baoyan.modules.message_sources import scheduled
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import NoticeStore

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(os.getenv('WORKFLOW_TEST_DIST', ROOT / 'frontend/dist'))
SITE = 'http://localhost:5173'
API = '/web-api/information-messages/scheduled'


def verify(browser, width, tmp):
    owner = 'schedule-test'
    notices = NoticeStore(tmp / 'notices.db')
    notices.init()
    path = tmp / 'messages.db'
    app = FastAPI()
    app.include_router(scheduled.create_router(notices, path, lambda: owner))
    client = TestClient(app)
    errors, puts = [], []

    def stored(channel):
        return next(row for row in scheduled.state(path, notices, owner).channels if row.channel == channel)

    with (browser.new_context(viewport={'width': width, 'height': 800}) as context,
          ThreadPoolExecutor(max_workers=1) as pool, patch.object(diandian, 'enabled', return_value=False) as active):

        def serve(route):
            req = route.request
            if not req.url.startswith(SITE + '/'):
                return route.abort()
            key = urlsplit(req.url).path
            if not key.startswith('/web-api/'):
                file = DIST / key.lstrip('/')
                return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
            if key.endswith('/auth/me'):
                return route.fulfill(json=dict(id=owner, email=owner + '@example.org', is_active=True, is_verified=True))
            if key.endswith('/following/feed'):
                return route.fulfill(json=dict(items=[], total=0, unread=0))
            if key.endswith('/notices/following'):
                return route.fulfill(json=following.read(notices, owner))
            if key.endswith('/information-messages/latest'):
                return route.fulfill(json=dict(items=[], total=0, unread=0))
            if not key.startswith(API):
                return route.fulfill(status=404, json={})
            assert req.headers.get('x-workspace-user') == owner
            assert req.method in ('PUT', 'GET')
            response = pool.submit(client.request, req.method, key, json=req.post_data_json if req.post_data else None).result(timeout=10)
            if req.method == 'PUT':
                puts.append(response.status_code)
            return route.fulfill(status=response.status_code, content_type='application/json', body=response.content)

        context.route('**/*', serve)
        page = context.new_page()
        page.on('pageerror', lambda e: errors.append(str(e)))
        page.set_default_timeout(6000)
        panel = page.get_by_role('dialog', name='关键词定时推送')
        source = panel.get_by_role('group', name='选择来源')
        form = panel.locator('form.scheduled-source:visible')
        save = form.get_by_role('button', name='保存设置')
        fields = form.get_by_label('关键词')

        def open_xhs():
            page.goto(SITE + '/research/messages?digest=official')
            page.get_by_role('button', name='关键词定时推送').click()
            expect(source.get_by_role('button')).to_have_count(3)
            source.get_by_role('button', name='小红书').click()
            expect(form.get_by_role('heading', name='小红书')).to_be_visible()
            expect(panel).not_to_contain_text('点点')

        open_xhs()
        expect(form.get_by_label('推送时刻')).to_have_value('12:00')
        expect(form.get_by_label('推送间隔')).to_have_value('day')
        form.get_by_label('启用推送').check()
        save.click()
        expect(form.get_by_role('alert')).to_contain_text('关键词')
        assert not puts
        fields.fill('推免、夏令营，推免')
        save.click()
        expect(form.get_by_role('alert')).to_contain_text('学校')
        form.get_by_label('学校与学院').fill('示例大学，材料学院')
        form.get_by_label('推送时刻').fill('12:31')
        form.get_by_label('推送间隔').select_option('custom')
        form.get_by_label('间隔数值').fill('93')
        form.get_by_label('间隔单位').select_option('minute')
        save.click()
        expect(form.get_by_role('alert')).to_contain_text('本次设置未保存')
        assert not stored('diandian').enabled
        expect(fields).to_have_value('推免、夏令营，推免')
        active.return_value = True
        save.click()
        expect(form.get_by_text('下次执行', exact=False)).to_be_visible()
        expect(form.get_by_text('已保存', exact=False)).to_be_visible()
        assert stored('diandian').enabled and stored('diandian').keywords == ['推免', '夏令营']
        assert stored('diandian').seconds == 93 * 60
        assert not stored('xiaohongshu').enabled
        assert panel.evaluate('el => el.scrollWidth <= el.clientWidth + 1')
        source.get_by_role('button', name='知乎').click()
        expect(fields).to_have_value('')
        expect(form.get_by_text('已保存', exact=False)).to_have_count(0)
        fields.fill('复试')
        source.get_by_role('button', name='小红书').click()
        expect(fields).to_have_value('推免，夏令营')
        open_xhs()
        expect(form.get_by_label('间隔数值')).to_have_value('93')
        expect(form.get_by_label('间隔单位')).to_have_value('minute')
        expect(form.get_by_label('推送时刻')).to_have_value('12:31')
        active.return_value = False
        form.get_by_label('启用推送').uncheck()
        save.click()
        expect(form.get_by_text('已保存', exact=False)).to_be_visible()
        assert not stored('diandian').enabled and stored('diandian').due is None
        expect(form.get_by_text('下次执行', exact=False)).to_have_count(0)
        fields.fill('新的关键词')
        expect(form.get_by_text('已保存', exact=False)).to_have_count(0)
        assert puts == [422, 503, 200, 200] and errors == [], (puts, errors)
        print(f'{width}px schedule creation, outage, recovery, switching, reload and pause OK', flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for width in (1440, 375, 320):
                with TemporaryDirectory() as tmp:
                    verify(browser, width, Path(tmp))
