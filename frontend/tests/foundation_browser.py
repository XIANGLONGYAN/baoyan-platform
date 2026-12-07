"""Shared primitive browser checks. Run Vite on 18131 with the test harness available."""
import json
import os
import time
from pathlib import Path
from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
PROOF = Path(os.environ.get('BAOYAN_UI_PROOF_ROOT', ROOT / 'var/design-refs/redesign/shots/foundation'))
PROOF.mkdir(parents=True, exist_ok=True)
results = []
with sync_playwright() as p:
    browser = p.chromium.launch(args=['--no-sandbox'])
    for reduced in ['no-preference', 'reduce']:
        for width, height in [(1440, 900), (390, 844)]:
            context = browser.new_context(viewport={'width': width, 'height': height}, reduced_motion=reduced)
            page = context.new_page()
            errors = []
            page.on('pageerror', lambda error: errors.append(str(error)))
            page.goto('http://127.0.0.1:18131/tests/foundation/')
            expect(page.get_by_role('heading', name='底座组件验收', exact=True)).to_be_visible()
            assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
            assert page.get_by_test_id('long-content').evaluate('(el) => el.scrollWidth <= el.clientWidth')
            page.get_by_label('原生选择').select_option('two')
            expect(page.get_by_label('原生选择')).to_have_value('two')
            trigger = page.get_by_role('button', name='操作菜单', exact=True)
            trigger.focus(); page.keyboard.press('ArrowDown')
            expect(page.get_by_role('menuitem', name='第一个操作')).to_be_focused()
            page.keyboard.press('ArrowDown')
            expect(page.get_by_role('menuitem', name='最后一个操作')).to_be_focused()
            page.keyboard.press('Escape'); expect(trigger).to_be_focused()
            expect(trigger).to_have_attribute('aria-expanded', 'false')
            trigger.click()
            panel = page.get_by_role('menu', name='操作菜单')
            expect(panel).to_be_visible()
            assert panel.evaluate('(el) => el.parentElement === document.body')
            box = panel.bounding_box(); assert box['x'] >= 0 and box['x'] + box['width'] <= width
            page.keyboard.press('End'); page.keyboard.press('Enter')
            expect(page.get_by_text('最后一个操作', exact=True)).to_be_visible()
            trigger.focus(); page.keyboard.press('Enter'); page.keyboard.press('Tab')
            expect(page.get_by_label('原生选择')).to_be_focused()
            page.evaluate('''() => {
              window.loadingTimes = [];
              let visible = false;
              new MutationObserver(() => {
                const next = Boolean(document.querySelector('.loading')?.getBoundingClientRect().height);
                if (next !== visible) { loadingTimes.push([next, performance.now()]); visible = next; }
              }).observe(document.body, {childList: true, subtree: true});
            }''')
            page.get_by_role('button', name='快加载', exact=True).click()
            expect(page.get_by_text('加载完成', exact=True)).to_be_visible()
            assert page.evaluate('loadingTimes.length') == 0
            start = page.evaluate('performance.now()')
            page.get_by_role('button', name='慢加载', exact=True).click()
            # Observe every DOM change: Playwright's coarse assertion polling can miss
            # a valid 400ms display between its 350ms and 850ms polls.
            page.wait_for_function('loadingTimes.length >= 2', timeout=5000)
            expect(page.locator('.loading')).to_have_count(0)
            times = page.evaluate('loadingTimes')
            assert len(times) == 2, times
            assert times[0][1] - start >= 380, times
            assert times[1][1] - times[0][1] >= 390, times
            expect(page.get_by_text('加载完成', exact=True)).to_be_visible()
            # Pressed controls never scale with reduced motion.
            button = page.get_by_role('button', name='快加载', exact=True)
            button.hover(); page.mouse.down()
            try:
                if reduced == 'reduce': assert button.evaluate('(el) => getComputedStyle(el).transform') == 'none'
            finally:
                page.mouse.up()
            page.screenshot(path=PROOF / f'primitives-{width}-{reduced}.png', full_page=True)
            assert not errors, errors
            results.append({'width': width, 'reduced_motion': reduced, 'loading_delay_ms': round(times[0][1] - start), 'loading_visible_ms': round(times[1][1] - times[0][1]), 'status': 'passed'})
            context.close()
    browser.close()
(PROOF / 'primitives-report.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
print(json.dumps(results, ensure_ascii=False, indent=2))
