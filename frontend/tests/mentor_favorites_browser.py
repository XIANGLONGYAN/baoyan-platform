"""Synthetic API fixtures verify the four-module UI at desktop and narrow widths."""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit
from playwright.sync_api import sync_playwright, expect

DIST = Path(__file__).resolve().parents[1] / 'dist'
SITE = 'http://127.0.0.1:5173'


def verify(browser, width):
    context = browser.new_context(viewport={'width': width, 'height': 900})
    page = context.new_page()
    saved = []
    user = {'id': 'synthetic-user', 'email': 'synthetic@example.com', 'is_verified': True, 'is_active': True}
    mentor = dict(id='M1', name='合成导师', institution='合成大学', department='化学系', directions='吸附', title='教授', scope='domestic')

    def serve(route):
        path = urlsplit(route.request.url).path
        if not route.request.url.startswith(SITE + '/'):
            return route.abort()
        if not path.startswith('/web-api/'):
            return route.fulfill(path=DIST / path.lstrip('/') if path.startswith('/assets/') else DIST / 'index.html')
        if path.endswith('/auth/me'):
            data = user
        elif path.endswith('/mentor-library/mentors'):
            data = dict(dataset_version='v1', total=1, page=1, warnings=[], items=[mentor])
        elif path.endswith('/mentor-intents'):
            if route.request.method == 'POST':
                body = route.request.post_data_json
                assert body['library_id'] == 'M1' and body['dataset_version'] == 'v1'
                saved.append(dict(id='I1', library_id='M1', dataset_version='v1', origin='library', revision=1,
                    target=dict(name=mentor['name'], school=mentor['institution'], department=mentor['department'], fit_reason='吸附'),
                    preferences=dict(archived=False, note='', tags=[], priority=0, position=0)))
                data = saved[0]
            else:
                data = dict(items=saved, total=len(saved), active=sum(not r['preferences']['archived'] for r in saved), archived=sum(r['preferences']['archived'] for r in saved))
        elif path.endswith('/mentor-intents/I1') and route.request.method == 'PATCH':
            body = route.request.post_data_json
            assert body['expected_revision'] == saved[0]['revision']
            saved[0]['revision'] += 1
            saved[0]['preferences'] = body['preferences']
            data = saved[0]
        elif path.endswith('/profile-intake'):
            data = dict(latest=None, revisions=[])
        elif path.endswith('/capabilities'):
            data = dict(ready=False)
        elif path.endswith('/mentor-discovery/jobs') or path.endswith('/mentor-outreach/jobs'):
            data = []
        else:
            data = []
        route.fulfill(json=data)

    page.route('**/*', serve)
    page.goto(SITE + '/mentor-library?name=test')
    expect(page.get_by_role('heading', name='发现导师', exact=True)).to_be_visible()
    expect(page.get_by_role('heading', name='合成导师', exact=True)).to_be_visible()
    page.get_by_role('button', name='收藏导师', exact=True).click()
    expect(page.get_by_role('button', name='取消收藏', exact=True)).to_be_visible()
    page.reload()
    expect(page.get_by_role('button', name='取消收藏', exact=True)).to_be_visible()
    page.goto(SITE + '/mentor-intents')
    expect(page.get_by_role('heading', name='合成导师', exact=True)).to_be_visible()
    page.get_by_role('button', name='取消收藏', exact=True).click()
    expect(page.get_by_text('还没有收藏导师。', exact=False)).to_be_visible()
    page.goto(SITE + '/mentor-library?name=test')
    page.get_by_role('button', name='收藏导师', exact=True).click()
    expect(page.get_by_role('button', name='取消收藏', exact=True)).to_be_visible()
    assert len(saved) == 1 and not saved[0]['preferences']['archived']
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    page.goto(SITE + '/mentor-library/matching')
    expect(page.get_by_role('heading', name='匹配比较', exact=True)).to_be_visible()
    page.goto(SITE + '/mentor-outreach')
    expect(page.get_by_role('heading', name='导师联系前准备', exact=True)).to_be_visible()
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    context.close()
    print(f'{width}px: favorite, refresh, cancel, restore, matching and outreach PASS', flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440, 375):
            verify(browser, width)
        browser.close()
