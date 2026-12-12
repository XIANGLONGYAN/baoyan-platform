"""Public module demos, private routes and the pixel mascot, using isolated API fixtures."""
import json
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from reading_outreach_browser import DIST, fixture, SITE

# CI sets the proof root; the TMPDIR fallback is for local runs.
PROOF = Path(os.environ.get('BAOYAN_UI_PROOF_ROOT') or os.environ.get('TMPDIR') or 'var/brand-mascot-proof')


def routes(method, path, query, body):
    if path == '/profile-intake':
        return {'draft': None, 'latest': None, 'revisions': [], 'questionnaire_started': False}
    if path == '/materials/documents':
        return []
    if path in ('/applications/projects', '/applications/tasks'):
        return {'items': [], 'total': 0}
    if path == '/applications/reminders':
        return {'items': [], 'total': 0}
    if path == '/daily-checkin/today':
        return {'date': '2026-12-12', 'next_reset_at': '2099-12-12T16:00:00Z',
                'checked_in': False, 'card': None, 'streak_days': 0, 'total_days': 0}
    if path == '/mentor-library/mentors':
        return {'items': [], 'total': 0}
    if path == '/xhs/tasks':
        return []
    return None


def pixel_svg(page, selector, expected_box):
    """The mark and the pet are pixel art: one path per colour, no text, a 40-unit grid."""
    svg = page.locator(selector)
    expect(svg).to_have_count(1)
    assert svg.get_attribute('viewBox') == '0 0 40 40'
    assert svg.get_attribute('aria-hidden') == 'true'
    assert svg.locator('text').count() == 0
    assert svg.locator('path').count() >= 5, svg.locator('path').count()
    # The pet sits inside an animated wrapper, so assert its own layout size
    # rather than a bounding box that carries ancestor transforms.
    expect(svg).to_have_css('width', f'{expected_box}px')
    expect(svg).to_have_css('height', f'{expected_box}px')


def favicon(page):
    """The icon is a static asset: the page must link it, and the build must ship it."""
    assert page.locator('link[rel="icon"]').get_attribute('href') == '/favicon.svg'
    body = (DIST / 'favicon.svg').read_text()
    assert 'viewBox="0 0 40 40"' in body, body[:200]
    assert '<text' not in body
    assert body.count('<path') >= 5, body.count('<path')
    touch = (DIST / 'apple-touch-icon.png').read_bytes()
    assert touch[:8] == b'\x89PNG\r\n\x1a\n', touch[:8]


def verify(browser, width, height, reduced):
    page = browser.new_page(viewport={'width': width, 'height': height}, reduced_motion=reduced, locale='zh-CN')
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    seen = fixture(page, routes)
    session = {'signed_in': False}
    def identity(route):
        if session['signed_in']:
            route.fallback()
        else:
            route.fulfill(status=401, json={'detail': 'UNAUTHENTICATED'})
    page.route('**/web-api/auth/me', identity)
    page.goto(SITE + '/')
    expect(page.locator('h1')).to_have_text('保研有问题，来问问研路 AI')
    expect(page.locator('.campus-promise')).to_have_text([
        '一份个人画像，帮你准备不同学校的申请材料。',
        '从检索导师到匹配研究兴趣，让研路AI帮你了解一位导师，可以更简单',
        '从信息检索到消息速递，研路AI帮你打破保研信息差',
        '从文字练习到视频模拟，提前练一遍面试现场。',
        '把每所学校的截止日期、材料和待办放在一起。'])
    pixel_svg(page, '.campus-header .brand-mark svg', 28 if width < 560 else 32)
    favicon(page)
    assert not seen['gets'], seen['gets']
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=PROOF / f'public-home-{width}-{reduced}.png')

    # The profile demo follows the same chapter clock as the other four demos.
    profile = page.locator('#profile')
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
    page.mouse.wheel(0, 6)
    page.mouse.wheel(0, 80)
    page.wait_for_function("Math.abs(document.getElementById('mentor').getBoundingClientRect().top) < 3")
    page.mouse.wheel(0, -6)
    page.wait_for_function("Math.abs(document.getElementById('profile').getBoundingClientRect().top) < 3")
    section.locator('.campus-demo').scroll_into_view_if_needed()
    steps = section.locator('.campus-step')
    if reduced == 'reduce':
        expect(section.locator('.campus-static')).to_be_visible()
        expect(section.locator('.campus-play')).to_have_count(0)
    else:
        toggle = section.locator('.campus-play')
        expect(toggle).to_have_text('暂停演示')
        toggle.click()
        expect(toggle).to_have_text('继续演示')
        toggle.click()
        expect(steps.last).to_have_attribute('aria-pressed', 'true', timeout=10000)
        expect(toggle).to_have_text('重播演示')
        toggle.click()
        expect(steps.first).to_have_attribute('aria-pressed', 'true')
    for module in page.locator('.campus-feature').all():
        module.locator('.campus-step').last.click()
        expect(module.locator('.campus-step').last).to_have_attribute('aria-pressed', 'true')

    page.locator('#mentor a[href="/mentor-library"]').click()
    expect(page).to_have_url(SITE + '/login?next=%2Fmentor-library')
    session['signed_in'] = True
    page.reload()
    expect(page).to_have_url(SITE + '/mentor-library')
    page.goto(SITE + '/login')
    expect(page).to_have_url(SITE + '/workspace')
    expect(page.locator('h1')).to_have_text('今天，把眼前的一件事做好。')
    expect(page.locator('.bumilu')).to_be_visible()
    pixel_svg(page, '.bumilu-character svg', 74)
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
        browser.close()
    (PROOF / 'brand-mascot-report.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
    print(json.dumps(results, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
