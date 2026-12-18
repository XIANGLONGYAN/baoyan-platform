"""Public module demos, private routes and the pixel companion, using isolated API fixtures."""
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


def verify_companion(page, width, reduced):
    pet = page.locator('.bumilu-character')
    sprite = pet.locator('.bumilu-pixel')
    expect(sprite).to_be_visible()
    expect(sprite).to_have_css('width', '64px' if width <= 720 else '74px')
    # Detect missing artwork even if the button and the empty sprite box are visible.
    assert sprite.evaluate("""async el => {
      const image = new Image();
      image.src = getComputedStyle(el).backgroundImage.slice(5, -2);
      await image.decode();
      return image.naturalWidth === 29 * 37 && image.naturalHeight === 37;
    }""")
    box = pet.bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    page.mouse.move(x - 70, y - 58)
    if width > 720 and reduced == 'no-preference':
        expect(sprite).to_have_attribute('data-pose', 'up')
        expect(sprite).to_have_css('background-position-x', '-444px')
        page.mouse.move(x - 70, y - 20)
        expect(sprite).to_have_attribute('data-pose', 'up')
        page.mouse.move(x + 34, y + 15)
        expect(sprite).to_have_attribute('data-facing', 'right')
        expect(sprite).to_have_attribute('data-pose', 'down')
        expect(sprite).to_have_css('background-position-x', '-740px')
        page.emulate_media(reduced_motion='reduce')
        expect(sprite).to_have_attribute('data-pose', 'idle')
        expect(sprite).to_have_css('animation-name', 'none')
        page.emulate_media(reduced_motion='no-preference')
    else:
        expect(sprite).to_have_attribute('data-pose', 'idle')
    page.mouse.move(12, 12)
    expect(sprite).to_have_attribute('data-pose', 'idle')
    expect(sprite).to_have_attribute('data-facing', 'left')
    if reduced == 'reduce':
        expect(sprite).to_have_css('animation-name', 'none')
    page.screenshot(path=PROOF / f'companion-{width}-{reduced}.png')

    sprite.evaluate("""el => el.addEventListener('animationstart', event => {
        if (event.animationName === 'bumilu-jump') el.dataset.jumped = 'true';
    })""")
    pet.press('Enter')
    expect(pet).to_have_attribute('aria-expanded', 'true')
    if reduced == 'no-preference':
        expect(sprite).to_have_attribute('data-jumped', 'true')
    else:
        expect(sprite).to_have_css('animation-name', 'none')
    pet.press('Enter')
    expect(pet).to_have_attribute('aria-expanded', 'false')
    pet.click()
    dialog = page.get_by_role('dialog', name='不迷鹿的帮助')
    expect(dialog).to_be_visible()
    dialog.get_by_role('button', name='调研进度').click()
    expect(dialog.get_by_text('最近的调研')).to_be_visible()
    dialog.press('Escape')
    expect(pet).to_be_focused()
    pet.press('ArrowLeft')
    expect(page.locator('.bumilu')).to_have_css('left', f"{int(box['x']) - 16}px")
    page.mouse.move(x - 16, y)
    page.mouse.down()
    page.mouse.move(x - 80, y - 60, steps=4)
    page.mouse.up()
    expect(pet).to_have_attribute('aria-expanded', 'false')
    expect(page.locator('.bumilu')).to_have_css('top', f"{int(box['y']) - 60}px")
    pet.click()
    expect(dialog).to_be_visible()
    dialog.get_by_role('button', name='隐藏', exact=True).click()
    expect(pet).to_have_count(0)
    page.reload()
    page.get_by_role('button', name='唤回不迷鹿').click()
    expect(pet).to_be_visible()
    expect(pet).to_have_attribute('aria-expanded', 'false')
    expect(page.locator('.bumilu')).to_have_css('top', f"{int(box['y']) - 60}px")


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
    expect(desk).to_have_attribute('alt', '申请书桌示例，简历旁放着意向导师便签和夏令营截止日历')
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
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=PROOF / f'workspace-{width}-{reduced}.png', full_page=True)
    verify_companion(page, width, reduced)
    assert not errors, errors
    page.close()
    return {'width': width, 'reduced_motion': reduced, 'status': 'passed'}

def verify_drag_restores_idle(browser):
    """A drag that outlives the idle timer still schedules the next idle action after release."""
    page = browser.new_page(viewport={'width': 1440, 'height': 900}, reduced_motion='no-preference', locale='zh-CN')
    fixture(page, routes)
    page.route('**/web-api/auth/me', guest)
    page.goto(SITE + '/')
    page.unroute('**/web-api/auth/me', guest)
    page.goto(SITE + '/login')
    expect(page).to_have_url(SITE + '/workspace')
    page.clock.install()
    page.reload()
    pet = page.locator('.bumilu-character')
    sprite = pet.locator('.bumilu-pixel')
    expect(sprite).to_be_visible()
    sprite.evaluate("""el => {
      el.dataset.poses = el.dataset.pose || '';
      new MutationObserver(() => { el.dataset.poses += ',' + el.dataset.pose; })
        .observe(el, {attributes: true, attributeFilter: ['data-pose']});
    }""")
    box = pet.bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 80, y - 60, steps=4)
    # The idle timer expires while the pointer is still held down.
    page.clock.fast_forward(26_000)
    expect(sprite).to_have_attribute('data-pose', 'idle')
    page.mouse.up()
    expect(pet).to_have_attribute('aria-expanded', 'false')
    page.clock.fast_forward(26_000)
    poses = sprite.evaluate('el => el.dataset.poses').split(',')
    assert any(pose in ('map', 'walk') for pose in poses), poses
    expect(pet).to_have_attribute('aria-expanded', 'false')
    page.close()


def verify_hidden_during_drag_restores_idle(browser):
    """Hiding the sprite mid-drag clears drag state so follow and idle resume on recall."""
    page = browser.new_page(viewport={'width': 1440, 'height': 900}, reduced_motion='no-preference', locale='zh-CN')
    fixture(page, routes)
    page.route('**/web-api/auth/me', guest)
    page.goto(SITE + '/')
    page.unroute('**/web-api/auth/me', guest)
    page.goto(SITE + '/login')
    expect(page).to_have_url(SITE + '/workspace')
    page.clock.install()
    page.reload()
    pet = page.locator('.bumilu-character')
    sprite = pet.locator('.bumilu-pixel')
    expect(sprite).to_be_visible()
    box = pet.bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x - 80, y - 60, steps=4)
    page.get_by_role('button', name='隐藏不迷鹿').focus()
    page.keyboard.press('Enter')
    expect(pet).to_have_count(0)
    page.mouse.up()
    page.get_by_role('button', name='唤回不迷鹿').click()
    expect(sprite).to_be_visible()
    box = pet.bounding_box()
    x, y = box['x'] + box['width'] / 2, box['y'] + box['height'] / 2
    page.mouse.move(x - 70, y - 58)
    expect(sprite).to_have_attribute('data-pose', 'up')
    page.mouse.move(12, 12)
    expect(sprite).to_have_attribute('data-pose', 'idle')
    sprite.evaluate("""el => {
      el.dataset.poses = el.dataset.pose || '';
      new MutationObserver(() => { el.dataset.poses += ',' + el.dataset.pose; })
        .observe(el, {attributes: true, attributeFilter: ['data-pose']});
    }""")
    page.clock.fast_forward(26_000)
    poses = sprite.evaluate('el => el.dataset.poses').split(',')
    assert any(pose in ('map', 'walk') for pose in poses), poses
    page.close()


def main():
    PROOF.mkdir(parents=True, exist_ok=True)
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or p.chromium.executable_path, args=['--no-sandbox'])
        for reduced in ('no-preference', 'reduce'):
            for width, height in ((1440, 900), (390, 844)):
                results.append(verify(browser, width, height, reduced))
        verify_feature_links(browser)
        verify_drag_restores_idle(browser)
        verify_hidden_during_drag_restores_idle(browser)
        browser.close()
    (PROOF / 'brand-mascot-report.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
