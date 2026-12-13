"""Exercise an explicit title-only subscription in a real browser, with synthetic official pages."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from baoyan import accounts
from baoyan.modules.information_search import official_direct
from baoyan.modules.message_sources import latest
from baoyan.modules.official_notices import following, reader, service
from baoyan.modules.official_notices.store import NoticeStore


DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[2] / 'frontend/dist'))
SITE = 'http://localhost:5173'
UNITS = {('合成大学', name): f'https://synthetic.edu.cn/{i}/list.htm'
         for i, name in enumerate(('材料学院', '化工学院', '能源学院', '计算机学院'))}
FIRST = '合成大学材料学院2027年接收推荐免试研究生通知'
ARTICLE = 'https://synthetic.edu.cn/0/201.html'


def exercise(context, tmp):
    queue, posts, reads = [], [], []
    store = NoticeStore(tmp / 'notices.db')
    store.init()
    app = FastAPI()
    owner = 'synthetic-test'

    def identity():
        return owner

    app.include_router(following.create_router(store, identity, queue.append), prefix='/web-api/notices')
    app.include_router(latest.create_router(store, tmp / 'subscriptions.db', tmp / 'messages.db', identity))
    client = TestClient(app)

    def serve(route):
        req = route.request
        if not req.url.startswith(SITE + '/'):
            return route.abort()
        path = urlsplit(req.url).path
        if not path.startswith('/web-api/'):
            file = DIST / path.lstrip('/')
            return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
        if path.endswith('/auth/me'):
            return route.fulfill(json=dict(id=owner, email='test@example.org', is_active=True, is_verified=True))
        if path.endswith('/personal-wechat'):
            return route.fulfill(json=[])
        if not path.startswith(('/web-api/notices/following', '/web-api/information-messages/latest')):
            return route.fulfill(status=404, json={})
        if req.headers.get('x-workspace-user') != owner:
            return route.fulfill(status=409, json={'detail': {'code': 'SESSION_CHANGED'}})
        if req.method != 'GET':
            posts.append((req.method, path.rsplit('/', 1)[-1]))
        res = pool.submit(client.request, req.method, req.url.removeprefix(SITE),
                          json=req.post_data_json if req.post_data else None).result(timeout=10)
        return route.fulfill(status=res.status_code, content_type='application/json', body=res.content)

    new = False

    def download(url, domains, **_):
        reads.append(url)
        stamp = datetime.now(latest.SHANGHAI).date().isoformat()
        if url == ARTICLE:
            html = (f'<title>{FIRST}</title><h1>{FIRST}</h1><div class="publish">发布日期：{stamp}</div>'
                    '<p>研究生招生工作将于本月开展，申请材料和日程安排由学院统一公布。</p>')
        else:
            unit, = [''.join(u) for u, source in UNITS.items() if source == url]
            rows = f'<li><a href="200.html">{unit}2027年研究生招生报名指南</a>2025-04-03</li>'
            if new and unit == '合成大学材料学院':
                rows += f'<li><a href="{ARTICLE}">{FIRST}</a>{stamp}</li>'
            html = f'<title>研究生招生</title><h1>{unit}</h1><ul>{rows}</ul>'
        return url, 'text/html', html.encode()

    def run():
        identifier, = queue
        queue.clear()
        total = 0
        while identifier:
            service.execute(identifier, store)
            job = store.get(identifier)
            assert job['status'] == 'succeeded', (job['error'], job['warnings'])
            assert not job['usage']['model_requests'] and not job['usage']['search_requests']
            identifier = following.finish(store, job)
            total += 1
            assert total <= 3
        assert total == 3

    with (ThreadPoolExecutor(max_workers=1) as pool,
          patch.dict(os.environ, OFFICIAL_NOTICE_TITLE_ALERTS='1'),
          patch.object(official_direct, '_ADMISSIONS', UNITS),
          patch.object(accounts, 'can_run_background_job', lambda who: who == owner),
          patch.object(reader, 'download', download),
          patch.object(service.NativeSettings, 'from_env', side_effect=AssertionError('model access'))):
        context.route('**/*', serve)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.goto(SITE + '/research/messages?digest=official')
        feed = page.locator('.digest-latest')
        feed.get_by_role('button', name='添加院校关注').click()
        # The workbench checks on sign-in. Saving a baseline should not do
        # another check on top of the single batch queued by the PUT.
        assert posts and set(posts) == {('POST', 'check')}, posts
        posts.clear()
        school = page.get_by_role('region', name='关注高校与学院')
        saving = school.get_by_role('button', name='保存关注设置')
        school.get_by_label('高校', exact=True).first.fill('自由填写大学')
        mode = school.get_by_role('checkbox', name='只收官网更新')
        expect(mode).not_to_be_checked()
        mode.check()
        expect(saving).to_be_disabled()
        expect(school.get_by_text('部分院校暂无对应栏目', exact=False)).to_be_visible()
        mode.uncheck()
        expect(school.get_by_label('高校', exact=True).first).to_have_value('自由填写大学')
        mode.check()
        for i, (s, unit) in enumerate(list(UNITS)[:3]):
            selector = school.get_by_role('combobox', name=f'院校 {i+1}', exact=True)
            if i:
                expect(selector.locator('option', has_text='材料学院')).to_be_disabled()
            selector.select_option(label=f'{s} · {unit}')
        expect(saving).to_be_enabled()
        assert school.evaluate('(s) => s.scrollWidth <= s.clientWidth + 1')
        school.get_by_label('检查间隔').select_option(label='自定义')
        school.get_by_label('自定义间隔（分钟）').fill('10')
        saving.click()
        expect(feed.get_by_text('只收官网更新', exact=True)).to_be_visible()
        assert posts == [('PUT', 'following')], posts
        pool.submit(run).result(timeout=10)
        state = following.read(store, owner)
        assert state['official_only'] and state['schedule']['interval_minutes'] == 10
        assert len(reads) == 3 and not latest.latest(store, tmp / 'subscriptions.db', owner, 'official').items
        new = True
        instant = datetime.fromisoformat(state['next_check_at'])
        for offset in (0, 10):
            assert following.dispatch_due(store, queue.append, instant=instant + timedelta(minutes=offset))
            pool.submit(run).result(timeout=10)
        assert reads.count(ARTICLE) == 1
        page.reload()
        expect(feed.get_by_role('link', name=FIRST)).to_have_attribute('href', ARTICLE)
        expect(feed.locator('.digest-overview')).to_have_count(0)
        expect(feed.get_by_text('只收官网更新', exact=True)).to_be_visible()
        assert posts[0] == ('PUT', 'following') and set(posts[1:]) == {('POST', 'check')}, posts
        posts.clear()
        feed.get_by_role('button', name='调整检查时间').click()
        expect(mode).to_be_checked()
        expect(school.get_by_label('自定义间隔（分钟）')).to_have_value('10')
        school.get_by_role('checkbox', name='启用登录时自动检查').uncheck()
        saving.click()
        expect(feed.get_by_text('院校定时检查未开启')).to_be_visible()
        assert not following.read(store, owner)['enabled'] and following.read(store, owner)['official_only']
        assert posts == [('PUT', 'following')] and not queue, posts
        assert not following.read(store, 'other')['targets']
        assert not latest.latest(store, tmp / 'subscriptions.db', 'other', 'official').items
        print(page.viewport_size['width'], 'explicit choice, draft, baseline, scheduled delivery, dedup, pause, isolation OK')


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for width in (1440, 375, 320):
                with TemporaryDirectory() as tmp, browser.new_context(viewport={'width': width, 'height': 900}) as context:
                    exercise(context, Path(tmp))
