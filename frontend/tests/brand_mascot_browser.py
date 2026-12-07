"""Pixel brand mark, desktop pet and homepage intro checks. Synthetic responses; no external traffic."""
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
    if path == '/applications/projects':
        return {'items': [], 'total': 0}
    if path == '/applications/reminders':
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
    # The home page consumes data-home-intro right after the intro finishes, so a
    # Python-side poll would race it; record every value the attribute takes.
    page.add_init_script("""
      window.__introMarks = {played: [], entry: 0};
      document.addEventListener('DOMContentLoaded', () => {
        const root = document.documentElement;
        // Setting and deleting the attribute happen in one task, so only the
        // records' oldValue shows that it was ever 'played'.
        new MutationObserver((records) => {
          for (const record of records) {
            if (record.oldValue) window.__introMarks.played.push(record.oldValue);
          }
        }).observe(root, {attributes: true, attributeFilter: ['data-home-intro'], attributeOldValue: true});
        new MutationObserver(() => {
          if (document.querySelector('.home--intro-enter')) window.__introMarks.entry += 1;
        }).observe(root, {attributes: true, attributeFilter: ['class'], childList: true, subtree: true});
      }, {once: true});
    """)
    fixture(page, routes)
    page.goto(SITE + '/')
    expect(page.locator('.home')).to_be_attached()

    # The header mark is the mascot's head, drawn from the same pixel frames.
    pixel_svg(page, '.brand-mark svg', 24)
    expect(page.locator('.brand-mark')).to_have_css('width', '32px')
    # The desktop pet is the same artwork, larger, and reports a pose.
    expect(page.locator('.bumilu')).to_be_visible()
    pet = page.locator('.bumilu-character svg')
    pixel_svg(page, '.bumilu-character svg', 74)
    assert pet.get_attribute('data-pose') in ('idle', 'walk', 'sleep', 'jump', 'map'), pet.get_attribute('data-pose')
    favicon(page)

    intro = page.locator('.home-intro')
    if reduced == 'reduce':
        # Reduced motion never mounts the overlay and never claims the intro.
        assert intro.count() == 0
        assert page.evaluate('window.__introMarks.played') == []
        assert page.evaluate('window.__introMarks.entry') == 0
    else:
        expect(intro).to_be_visible(timeout=5000)
        assert intro.get_attribute('role') == 'dialog'
        assert intro.get_attribute('aria-label') == '研路 AI 开场'
        # The wordmark is part of the sequence: it used to be queried but never animated.
        page.wait_for_function("""() => {
          const words = [...document.querySelectorAll('[data-intro-word]')];
          return words.length === 4 && words.every((el) => parseFloat(getComputedStyle(el).opacity) > .9);
        }""", timeout=5000)
        page.screenshot(path=PROOF / f'intro-wordmark-{width}.png')
        page.wait_for_function("() => !document.querySelector('.home-intro')", timeout=8000)
        assert 'played' in page.evaluate('window.__introMarks.played')
        assert page.evaluate('window.__introMarks.entry') >= 1
        assert page.evaluate("() => document.getElementById('root').inert") is False
        expect(page.locator('.home-card-shell')).to_have_count(7)
        # A second full load plays again and can be skipped.
        page.goto(SITE + '/')
        expect(intro).to_be_visible(timeout=5000)
        page.get_by_role('button', name='跳过').click()
        page.wait_for_function("() => !document.querySelector('.home-intro')", timeout=3000)
        assert 'played' in page.evaluate('window.__introMarks.played')
        assert page.evaluate('window.__introMarks.entry') >= 1
        assert page.evaluate("() => document.getElementById('root').inert") is False

    # In-app navigation does not replay it, and no state is left behind.
    page.get_by_role('link', name='研路 AI首页').click()
    page.wait_for_function("() => !document.querySelector('.home--intro-enter')", timeout=5000)
    assert page.locator('.home-intro').count() == 0
    page.screenshot(path=PROOF / f'home-{width}-{reduced}.png', full_page=True)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    assert not errors, errors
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
