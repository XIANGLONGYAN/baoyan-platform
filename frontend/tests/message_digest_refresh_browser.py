"""Exercise both message channels in a built frontend without live identities or network traffic."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch
from urllib.parse import urlsplit

from fastapi import FastAPI
from fastapi.testclient import TestClient
from playwright.sync_api import expect, sync_playwright

from baoyan.modules.information_search import follow_api
from baoyan.modules.information_search.follows import Store
from baoyan.modules.message_sources import digest_model, latest, wechat_search as ws
from baoyan.modules.official_notices import following
from baoyan.modules.official_notices.store import NoticeStore

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(os.getenv('WORKFLOW_TEST_DIST', ROOT / 'frontend/dist'))
SITE = 'http://localhost:5173'
WECHAT = 'https://mp.weixin.qq.com/s/fixture'
SCHOOL = 'https://school.example.edu.cn/notices/'


def verify(browser, width, tmp):
    owner = 'alice'
    notices = NoticeStore(tmp / 'notices.db')
    notices.init()
    subscriptions = Store(tmp / 'follows.db')
    app = FastAPI()
    app.include_router(follow_api.create_router(subscriptions, None, lambda: owner),
                       prefix='/web-api/information-search')
    app.include_router(following.create_router(notices, lambda: owner, lambda _: None), prefix='/web-api/notices')
    app.include_router(latest.create_router(notices, subscriptions.path, tmp / 'messages.db', lambda: owner))
    client = TestClient(app)
    state = following.save(notices, owner, following.FollowWrite(
        expected_revision=0, entry_year=2028, enabled=True, periodic=True, schedule=following.NoticeSchedule(),
        targets=[following.FollowTarget(school='示例大学', department=department)
                 for department in ('化工学院', '材料学院', '能源学院')]))
    state['running'] = True
    with notices.db() as db:
        following.save_db(db, owner, state)

    def publish(index):
        url = SCHOOL + str(index)
        body = json.dumps({'data': {'title': f'学院公告{index}'}, 'source': {'url': url}})
        with notices.db() as db:
            db.execute('INSERT INTO notices VALUES(?,?,?,?,?,?)', (str(index), owner, url, 1, 0, body))
            db.execute('INSERT INTO notice_follow_news VALUES(?,?,?,?,?,?,?,?)',
                       (str(index), owner, str(index), 1, '示例大学', '化工学院', 'new',
                        datetime.now(latest.SHANGHAI).isoformat()))

    summary_calls = []
    follow_posts = []

    async def summarize(items):
        titles = sorted(item['title'] for item in items)
        summary_calls.append(titles)
        if titles == ['学院公告1']:
            publish(2)  # A new official item races the first model response.
        elif width == 375 and titles == ['学院公告1', '学院公告2']:
            publish(3)  # A second change must stop the automatic retry loop.
        return '摘要：' + '、'.join(titles)

    async def index(_self, query):
        if query.startswith('第六个公众号'):
            return [dict(url=WECHAT+'6', title='第六篇原文')]
        return [dict(url=WECHAT, title='示例原文')] if query.startswith('保研人 ') else []

    async def no_refs(_query):
        return {}

    def read(url, **kwargs):
        if url == WECHAT+'6':
            return dict(title='第六篇原文', text='示例', publisher='第六个公众号', publisher_alias='',
                        publisher_id='fixture06', article_key=('fixture06', '1', '1'), published_at=int(time.time())-60)
        assert url == WECHAT
        return dict(title='关注用原文', text='公开内容', publisher='保研人', publisher_alias='',
                    publisher_id='fixture01', article_key=('fixture01', '1', '1'), published_at=int(time.time())-60)

    with (browser.new_context(viewport={'width': width, 'height': 960}) as context,
          ThreadPoolExecutor(max_workers=1) as pool,
          patch.dict(os.environ, BAOYAN_WECHAT_SELECTED_IDS='[]', BAOYAN_WECHAT_UNIVERSITY_ACCOUNTS='{}'),
          patch.object(ws.NativeSettings, 'from_env', lambda: ws.NativeSettings('test', 'test')),
          patch.object(ws.NativeWeb, 'search', index), patch.object(ws.wechat, 'read_article', read),
          patch.object(follow_api, 'university_article_links', no_refs),
          patch.object(follow_api, 'read_article', side_effect=AssertionError('lost receipt')),
          patch.object(digest_model, 'summarize', summarize)):

        def serve(route):
            req = route.request
            if not req.url.startswith(SITE + '/'):
                return route.abort()
            path = urlsplit(req.url).path
            if not path.startswith('/web-api/'):
                file = DIST / path.lstrip('/')
                return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
            if path.endswith('/auth/me'):
                return route.fulfill(json=dict(id=owner, email=owner+'@example.org', is_active=True, is_verified=True))
            if path.endswith('/following/feed'):
                return route.fulfill(json=dict(items=[], total=0, unread=0))
            if not path.startswith(('/web-api/information-search/', '/web-api/information-messages/latest',
                                    '/web-api/notices/following')):
                return route.fulfill(status=404, json={})
            if req.headers.get('x-workspace-user') != owner:
                return route.fulfill(status=409, json={'detail': {'code': 'SESSION_CHANGED'}})
            if path.endswith('/wechat-article-follows'):
                follow_posts.append(req.post_data_json['expected_publisher_id'])
            response = pool.submit(client.request, req.method, req.url.removeprefix(SITE),
                                   json=req.post_data_json if req.post_data else None).result(timeout=15)
            return route.fulfill(status=response.status_code, content_type='application/json', body=response.content)

        context.route('**/*', serve)
        page = context.new_page()
        page.set_default_timeout(6000)
        page.goto(SITE + '/research/messages?digest=official')
        feed = page.locator('.digest-latest')
        expect(feed.get_by_text('正在检查院校公告…')).to_be_visible()
        expect(feed.get_by_text('今天暂无入箱公告。')).to_be_visible()
        publish(1)
        state.update(running=False, checked=3, last_attempt_at=datetime.now(latest.SHANGHAI).isoformat())
        with notices.db() as db:
            following.save_db(db, owner, state)
        expect(feed.get_by_text('上次检查', exact=False)).to_be_visible(timeout=12000)
        expect(feed.get_by_role('link', name='学院公告1')).to_be_visible(timeout=3000)
        if width == 375:
            expect(feed.get_by_role('link', name='学院公告2')).to_be_visible()
            retry = feed.get_by_role('button', name='重试')
            expect(retry).to_be_visible()
            assert len(summary_calls) == 2
            retry.click()
        expected_titles = ['学院公告1', '学院公告2'] + (['学院公告3'] if width == 375 else [])
        expect(feed.get_by_text('摘要：' + '、'.join(expected_titles), exact=True)).to_be_visible(timeout=5000)
        for index in (1, 2):
            link = feed.get_by_role('link', name=f'学院公告{index}')
            expect(link).to_have_attribute('href', SCHOOL + str(index))
            expect(link).to_have_attribute('target', '_blank')
        assert summary_calls == [expected_titles[:end] for end in range(1, len(expected_titles)+1)]
        print(f'{width}px official notices + versioned summary OK', flush=True)

        school = page.get_by_role('region', name='关注高校与学院')
        manage = page.get_by_role('button', name='＋ 管理关注')
        feed.get_by_role('button', name='调整检查时间').click()
        expect(page.get_by_role('dialog', name='院校公告推送')).to_be_visible()
        expect(page.get_by_placeholder('输入完整公众号名称')).to_have_count(0)
        school.get_by_label('检查时间（北京时间）').fill('14:23')
        page.get_by_role('dialog', name='院校公告推送').get_by_role('button', name='关闭').click()
        assert following.read(notices, owner)['schedule']['time_of_day'] == '12:00'
        manage.click()
        school.get_by_label('检查时间（北京时间）').fill('13:22')
        school.get_by_label('检查间隔').select_option('custom')
        school.get_by_label('自定义间隔（分钟）').fill('91')
        page.get_by_role('button', name='完成选择').click()
        expect(school).to_have_count(0)
        page.reload()
        manage.click()
        expect(school.get_by_label('检查时间（北京时间）')).to_have_value('13:22')
        expect(school.get_by_label('自定义间隔（分钟）')).to_have_value('91')
        page.get_by_role('button', name='暂时跳过').click()
        assert following.read(notices, owner)['schedule'] == {'time_of_day': '13:22', 'interval_minutes': 91}

        page.get_by_role('button', name='公众号与消息').click()
        expect(feed.get_by_role('button', name='调整检查时间')).to_have_count(0)
        add = page.get_by_role('button', name='添加公众号', exact=True)
        add.click()
        dialog = page.get_by_role('dialog', name='添加公众号', exact=True)
        field = dialog.get_by_placeholder('输入完整公众号名称')
        submit = dialog.get_by_role('button', name='搜索并关注')
        field.fill('未知示例号')
        submit.click()
        expect(dialog.get_by_text('未添加关注', exact=False)).to_be_visible()
        assert not subscriptions.list(owner)
        field.fill('保研人')
        submit.click()
        expect(dialog.get_by_text('「保研人」已关注，持续更新中。', exact=True)).to_be_visible()
        expect(dialog.get_by_role('heading', name='已关注公众号（1）', exact=True)).to_be_visible()
        assert follow_posts == ['fixture01']
        assert subscriptions.list(owner)[0]['recurring_enabled']
        expect(dialog.get_by_role('heading', name='保研人', exact=True)).to_have_count(1)
        expect(dialog.get_by_text('公开内容')).to_have_count(0)
        schedule = dialog.get_by_text('设置此公众号的推送时间')
        schedule.click()
        at = dialog.get_by_label('此公众号的时刻（北京时间）')
        expect(at).to_have_value('12:00')
        at.fill('09:45')
        dialog.get_by_label('检查间隔').select_option('custom')
        interval = dialog.get_by_label('自定义间隔（分钟）')
        interval.fill('75')
        dialog.get_by_role('button', name='保存此公众号设置').click()
        expect(dialog.get_by_text('已保存此公众号设置。')).to_be_visible()
        assert subscriptions.list(owner)[0]['schedule'] == {'time_of_day':'09:45', 'interval_minutes':75}
        with subscriptions.database() as db:
            db.execute('INSERT INTO wechat_inbox(owner,source_key,label,title,url,excerpt,found) VALUES(?,?,?,?,?,?,?)',
                       (owner, json.dumps(['fixture01','2','1']), '保研人', '公众号新文', WECHAT+'2', '示例', int(time.time())))
        page.reload()
        expect(feed.get_by_role('link', name='公众号新文')).to_have_attribute('href', WECHAT+'2')
        expect(feed.locator('.digest-overview')).to_contain_text('公众号新文')
        expect(feed).not_to_contain_text('学院公告1')
        add.click()
        schedule.click()
        expect(at).to_have_value('09:45')
        expect(interval).to_have_value('75')
        print(f'{width}px failed + confirmed follow, both schedules, refresh and article URL OK', flush=True)
        # Check the actual follow limit and the complete list after a reload.
        for n in range(2, 6):
            publisher = f'fixture0{n}'
            subscriptions.add(owner, 'wechat', 'biz:'+publisher, f'测试订阅{n}',
                              {'name': f'测试订阅{n}', 'publisher_id': publisher, 'unlisted_publisher': True})
        page.reload()
        add.click()
        expect(dialog.get_by_text('设置此公众号的推送时间')).to_have_count(5)
        expect(dialog.get_by_role('heading', name='已关注公众号（5）', exact=True)).to_be_visible()
        expect(dialog.get_by_text('共用 5/5 个关注名额', exact=False)).to_be_visible()
        for label in ['保研人', *(f'测试订阅{n}' for n in range(2, 6))]:
            expect(dialog.get_by_role('heading', name=label, exact=True)).to_have_count(1)
        expect(dialog.get_by_text('公众号新文', exact=True)).to_have_count(0)
        field.fill('第六个公众号')
        submit.click()
        expect(dialog.get_by_role('alert')).to_contain_text('关注未成功。关注名额已满')
        assert follow_posts == ['fixture01', 'fixture06']
        assert len(subscriptions.list(owner)) == 5
        assert not any(row['label'] == '第六个公众号' for row in subscriptions.list(owner))
        expect(dialog.get_by_text('「第六个公众号」已关注', exact=False)).to_have_count(0)
        expect(dialog.get_by_role('heading', name='已关注公众号（5）', exact=True)).to_be_visible()
        # The digest may show the original to help identify a suggestion. The
        # connection panel instead links directly without embedding a QR code.
        expect(dialog.get_by_role('link', name='第六篇原文', exact=True)).to_have_attribute('href', WECHAT+'6')
        dialog.get_by_text('用微信扫码打开原文', exact=True).click()
        expect(dialog.locator('svg[role="img"]')).to_be_visible()
        print(f'{width}px 5 accounts, server rejection for sixth verified', flush=True)
        owner = 'bob'
        page.evaluate("window.dispatchEvent(new StorageEvent('storage', {key: 'baoyan.auth-change'}))")
        expect(dialog).to_have_count(0)
        expect(feed.get_by_text('还没有收到公众号或关键词推送。')).to_be_visible()
        expect(page.get_by_text('0 个关注来源')).to_be_visible()
        add.click()
        expect(dialog.get_by_text('还没有关注的公众号。')).to_be_visible()
        expect(dialog).not_to_contain_text('保研人')
        expect(dialog.get_by_role('heading', name='已关注公众号（0）', exact=True)).to_be_visible()
        expect(dialog.get_by_text('共用 0/5 个关注名额', exact=False)).to_be_visible()
        dialog.get_by_role('button', name='关闭').click()
        page.get_by_role('button', name='学校与学院公告').click()
        expect(feed.get_by_text('今天暂无入箱公告。')).to_be_visible()
        feed.get_by_role('button', name='添加院校关注').click()
        expect(school.get_by_label('检查时间（北京时间）')).to_have_value('12:00')
        expect(school.get_by_role('checkbox', name='定时检查官网')).to_be_checked()
        expect(school.get_by_label('高校', exact=True).first).to_have_value('')
        page.get_by_role('dialog', name='院校公告推送').get_by_role('button', name='关闭').click()
        assert not subscriptions.list(owner) and not following.read(notices, owner)['targets']
        print(f'{width}px owner isolation OK', flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        with pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
            for width in (1440, 375):
                with TemporaryDirectory() as tmp:
                    verify(browser, width, Path(tmp))
