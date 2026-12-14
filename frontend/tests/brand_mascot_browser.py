"""Public module demos, private routes and the jade deer, using isolated API fixtures."""
import json
import os
from pathlib import Path
from urllib.parse import urlencode
from playwright.sync_api import expect, sync_playwright
from reading_outreach_browser import DIST, fixture, SITE

# CI sets the proof root; the TMPDIR fallback is for local runs.
PROOF = Path(os.environ.get('BAOYAN_UI_PROOF_ROOT') or os.environ.get('TMPDIR') or 'var/brand-mascot-proof')


def routes(method, path, query, body):
    if path == '/information-messages/latest':
        return {'day': '2026-12-12', 'version': 'empty', 'items': []}
    if path == '/applications/calendar':
        return {'events': [], 'marks': [], 'tasks': [], 'timezone': 'Asia/Shanghai'}
    if path == '/profile-intake':
        return {'draft': None, 'latest': None, 'revisions': [], 'questionnaire_started': False}
    if path == '/materials/documents':
        return []
    if path in ('/applications/projects', '/applications/tasks'):
        return {'items': [], 'total': 0, 'limit': int(query['limit'][0]), 'offset': int(query['offset'][0])}
    if path == '/applications/reminders':
        return {'items': [], 'total': 0}
    if path == '/daily-checkin/today':
        return {'date': '2026-12-12', 'next_reset_at': '2099-12-12T16:00:00Z',
                'checked_in': False, 'card': None, 'streak_days': 0, 'total_days': 0}
    if path == '/mentor-library/mentors':
        return {'items': [], 'total': 0}
    if path == '/mentor-intents':
        return {'items': [], 'total': 0, 'active': 0, 'archived': 0}
    if path in ('/mentor-outreach/capabilities', '/mentor-discovery/capabilities'):
        return {'ready': False, 'note': '', 'can_view_snapshots': False}
    if path in ('/information-library/items', '/information-library/sources'):
        return {'items': [], 'tags': [], 'total': 0, 'offset': 0, 'limit': 20}
    if path == '/information-library/capabilities':
        return {'model_configured': False}
    if path in ('/information-library/folders', '/information-library/summaries', '/mentor-outreach/jobs'):
        return []
    if path == '/xhs/tasks':
        return []
    return None


def favicon(page):
    """The icon is a static asset: the page must link it, and the build must ship it."""
    assert page.locator('link[rel="icon"]').get_attribute('href') == '/favicon.svg'
    body = (DIST / 'favicon.svg').read_text()
    assert 'viewBox="0 0 112 112"' in body, body[:200]
    assert '<text' not in body
    assert body.count('<path') >= 2, body.count('<path')
    touch = (DIST / 'apple-touch-icon.png').read_bytes()
    assert touch[:8] == b'\x89PNG\r\n\x1a\n', touch[:8]


def verify_feature_links(browser):
    """Use the built router and a fresh visitor session for each landing-page link."""
    destinations = {
        '入门问卷': '/application-profile', '个人画像': '/profile', '我的材料': '/materials',
        '发现导师': '/mentor-library', '匹配比较': '/mentor-discovery',
        '经验搜集': '/research', '收藏夹': '/research/library', '联系准备': '/mentor-outreach', '消息速递': '/research/messages',
        '文字面试': '/interview', '视频面试': '/interview/video',
        '申请管理': '/applications', '申请日历': '/calendar',
    }
    page = browser.new_page(viewport={'width': 390, 'height': 844}, reduced_motion='reduce')
    fixture(page, routes)
    for label, path in destinations.items():
        page.route('**/web-api/auth/me', guest)
        page.goto(SITE + '/')
        page.locator('.campus-entries').get_by_role('link', name=label, exact=True).click()
        expect(page).to_have_url(SITE + '/login?' + urlencode({'next': path}))
        page.unroute('**/web-api/auth/me', guest)
        page.reload()
        expect(page).to_have_url(SITE + path)
        expect(page.locator('.app-header')).to_be_visible()
    page.close()


def guest(route):
    route.fulfill(status=401, json={'detail': 'UNAUTHENTICATED'})


def verify(browser, width, height, reduced):
    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion=reduced, locale='zh-CN')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    seen = fixture(page, routes)
    page.route('**/web-api/auth/me', guest)
    page.goto(SITE + '/')
    expect(page.get_by_role('heading', level=1)).to_have_accessible_name('研路 AI')
    expect(page.locator('.campus-slogan')).to_have_text('你的全程保研搭子')
    expect(page.locator('.campus-promise')).to_have_text([
        '一份个人画像，帮你准备不同学校的申请材料。',
        '从检索导师到匹配研究兴趣，让研路AI帮你了解一位导师，可以更简单',
        '从信息检索到消息速递，研路AI帮你打破保研信息差',
        '从文字练习到视频模拟，提前练一遍面试现场。',
        '把每所学校的截止日期、材料和待办放在一起。'])
    logo = page.locator('.campus-header .yanlu-lockup')
    expect(logo).to_have_attribute('alt', '研路 AI')
    expect(logo).to_have_css('width', '86px' if width < 560 else '110px')
    page.locator('.campus-cover img, .campus-header img').evaluate_all('images => Promise.all(images.map(img => img.decode()))')
    expect(page.locator('.campus-cover picture')).to_have_count(1)
    desk = page.locator('.campus-cover picture img')
    expect(desk).to_have_attribute('alt', '研路工作台示例，消息中心列出给林老师发简历、上传盖章成绩单、6 月 18 日夏令营申请截止和面试练习')
    expect(page.locator('.campus-cover h1 img')).to_have_attribute('src', logo.get_attribute('src'))
    compact = width <= 760 or (width <= 990 and height >= width)
    portrait_art = width <= 600 or (width <= 990 and width / height <= .8)
    assert desk.evaluate('img => img.naturalWidth') == (1080 if portrait_art else 2400)
    if reduced == 'reduce':
        expect(page.locator('.campus-cover picture')).to_have_css('animation-name', 'none')
    links = page.locator('.campus-module-nav a')
    names = ['我的资料', '导师推荐', '信息搜集', '面试准备', '申请进度']
    expect(links.locator('strong')).to_have_text(names)
    expect(page.locator('.campus-chapter-heading h2')).to_have_text(names)
    targets = ['#profile', '#mentor', '#research', '#interview', '#application']
    if compact:
        page.get_by_role('button', name='导航', exact=True).click()
    top = page.locator('#home-navigation a')
    expect(top).to_have_text(['工作台', *names])
    assert top.evaluate_all('els => els.map(a => a.pathname)') == [
        '/workspace', '/application-profile', '/mentor-library', '/research', '/interview', '/applications']
    if compact:
        page.keyboard.press('Escape')
        expect(page.locator('#home-navigation')).to_be_hidden()
    assert links.evaluate_all('links => links.map(a => a.hash)') == targets
    for link in links.all():
        expect(link).to_be_in_viewport(ratio=1)
    expect(page.locator('.campus-primary')).to_have_attribute('href', '/workspace')
    favicon(page)
    assert not seen['gets'], seen['gets']
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=PROOF / f'public-home-{width}-{reduced}.png')

    # The profile demo follows the same chapter clock as the other four demos.
    profile = page.locator('#profile')
    entries = profile.locator('.campus-entries a')
    expect(entries).to_have_text(['入门问卷', '个人画像', '我的材料'])
    assert entries.evaluate_all("""links => links.every(link =>
      link.offsetTop === links[0].offsetTop && link.scrollWidth <= link.clientWidth + 1)""")
    page.get_by_role('link', name='看模块演示').click()
    expect(page).to_have_url(SITE + '/#profile')
    page.wait_for_function("Math.abs(document.getElementById('profile').getBoundingClientRect().top) < 3")
    profile_steps = profile.locator('.campus-step')
    profile.evaluate("section => section.scrollIntoView({block: 'center', behavior: 'instant'})")
    if reduced != 'reduce':
        expect(profile_steps.last).to_have_attribute('aria-pressed', 'true', timeout=11000)
    profile_steps.last.click()
    expect(profile.get_by_role('textbox')).to_be_visible()
    profile_steps.first.click()
    expect(profile_steps.first).to_have_attribute('aria-pressed', 'true')

    section = page.locator('#mentor')
    # One small wheel gesture and its momentum should land on the adjacent page only.
    profile.evaluate("el => el.scrollIntoView({block:'start', behavior:'instant'})")
    page.mouse.move(12, height // 2)
    # Deliver the pair in one frame. Slow CI browser round trips can exceed the gesture interval.
    profile.evaluate("""el => {
      for (const deltaY of [6, 80]) {
        el.dispatchEvent(new WheelEvent('wheel', {bubbles:true, cancelable:true, deltaY}));
      }
    }""")
    page.wait_for_function("Math.abs(document.getElementById('mentor').getBoundingClientRect().top) < 3")
    page.mouse.wheel(0, -6)
    page.wait_for_function("Math.abs(document.getElementById('profile').getBoundingClientRect().top) < 3")
    page.mouse.wheel(0, 6)
    page.wait_for_function("Math.abs(document.getElementById('mentor').getBoundingClientRect().top) < 3")
    section.locator('.campus-demo').scroll_into_view_if_needed()
    steps = section.locator('.campus-step')
    if reduced == 'reduce':
        expect(section.locator('.campus-step')).to_have_count(3)
        expect(section.locator('.campus-play')).to_have_count(0)
    else:
        toggle = section.locator('.campus-play')
        expect(toggle).to_have_attribute('title', '暂停演示')
        toggle.click()
        expect(toggle).to_have_attribute('title', '继续演示')
        toggle.click()
        expect(steps.last).to_have_attribute('aria-pressed', 'true', timeout=10000)
        expect(section.locator('.example-mail')).to_contain_text('326')
        expect(steps.first).to_have_attribute('aria-pressed', 'true', timeout=7500)
        expect(toggle).to_have_attribute('title', '暂停演示')
    for module in page.locator('.campus-feature').all():
        module.locator('.campus-step').last.click()
        expect(module.locator('.campus-step').last).to_have_attribute('aria-pressed', 'true')

    page.locator('#mentor a[href="/mentor-library"]').click()
    expect(page).to_have_url(SITE + '/login?next=%2Fmentor-library')
    page.unroute('**/web-api/auth/me', guest)
    page.reload()
    expect(page).to_have_url(SITE + '/mentor-library')
    page.goto(SITE + '/login')
    expect(page).to_have_url(SITE + '/workspace')
    expect(page.locator('h1')).to_have_text('今天，把眼前的一件事做好。')
    expect(page.locator('.bumilu')).to_be_visible()
    pet = page.locator('.bumilu-character')
    expect(pet.locator('svg')).to_have_css('width', '74px')
    expect(pet.locator('image.qinglan')).to_be_visible()
    pet.focus()
    pet.press('Enter')
    expect(pet).to_have_attribute('aria-expanded', 'true')
    pet.press('Enter')
    expect(pet).to_have_attribute('aria-expanded', 'false')
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=PROOF / f'workspace-{width}-{reduced}.png', full_page=True)
    assert not errors, errors
    page.close()
    return {'width': width, 'reduced_motion': reduced, 'status': 'passed'}

def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or p.chromium.executable_path, args=['--no-sandbox'])
        for reduced in ('no-preference', 'reduce'):
            for width, height in ((1440, 900), (390, 844)):
                results.append(verify(browser, width, height, reduced))
        verify_feature_links(browser)
        browser.close()
    (PROOF / 'brand-mascot-report.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
