"""Exercise the built workbench with synthetic API responses and no external traffic."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / 'dist'
PROOF = DIST.parents[1] / 'var' / 'research-form-proof'
SITE = 'http://127.0.0.1:5173'


def verify(browser, width, scenario):
    page = browser.new_page(viewport={'width': width, 'height': 900})
    tasks = []
    ready = scenario != 'legacy'

    def serve(route):
        path = urlsplit(route.request.url).path
        if not route.request.url.startswith(SITE + '/'):
            return route.abort()
        if not path.startswith('/web-api/'):
            file = DIST / path.lstrip('/') if path.startswith('/assets/') else DIST / 'index.html'
            return route.fulfill(path=file)
        if path.endswith('/auth/me'):
            data = {'id':'fixture', 'email':'user@example.org', 'is_verified':True, 'is_active':True}
        elif path.endswith('/xhs/capabilities'):
            data = {'collection_enabled':True, 'model_configured':ready, 'default_model':'deepseek-flash',
                    'model_options':['deepseek-flash','gpt-6.2-sol'] if ready else []}
        elif path.endswith('/xhs/tasks') and route.request.method == 'POST':
            data = {'id':'fixture-task', 'request':route.request.post_data_json, 'status':'succeeded',
                    'created_at':'2026-01-01T00:00:00Z'}
            tasks.append(data)
        elif path.endswith('/fixture-task'):
            data = tasks[0]
        else:
            data = []
        route.fulfill(json=data)

    page.route('**/*', serve)
    query = '?mode=research&q=旧链接面经' if not ready else ('?mode=research' if scenario == 'default' else '')
    page.goto(SITE + '/research' + query)
    manual = page.get_by_label('自己指定关键词')
    field = page.locator('#research-input')
    if scenario == 'default':
        expect(manual).not_to_be_checked()
        field.fill('导师面试如何准备')
        notes, model = 5, 'deepseek-flash'
    elif scenario == 'keywords':
        # Keyword mode is URL-backed. The router can commit after the click returns.
        expect(page.locator('#research-model')).to_have_value('deepseek-flash')
        manual.click()
        expect(page).to_have_url(SITE + '/research?mode=collect&source=xiaohongshu')
        expect(manual).to_be_checked()
        expect(field).to_have_attribute('name', 'keywords')
        field.fill('夏令营\n预推免\n面试\n第四组')
        page.locator('button[type=submit]').click()
        expect(page.get_by_text('最多填写 3 组关键词，每行一组。', exact=True)).to_be_visible()
        assert not tasks
        page.screenshot(path=PROOF / f'{width}-fourth-blocked.png')
        field.fill('夏令营\n预推免')
        summary = page.get_by_label('采集后生成总结')
        summary.check()
        summary.uncheck()
        expect(page.locator('#research-model')).to_have_count(0)
        summary.check()
        page.locator('#research-model').select_option('gpt-6.2-sol')
        notes, model = 10, 'gpt-6.2-sol'
    else:
        expect(manual).to_be_checked()
        expect(manual).to_be_disabled()
        expect(field).to_have_value('旧链接面经')
        expect(page.get_by_label('采集后生成总结')).to_be_disabled()
        notes, model = 3, None
    if scenario != 'default':
        page.get_by_label('最多读取').select_option(str(notes))
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.screenshot(path=PROOF / f'{width}-{scenario}.png', full_page=True)
    page.locator('button[type=submit]').click()
    page.wait_for_url('**/research/fixture-task')
    task, = tasks
    body = task['request']
    assert body['mode'] == ('research' if scenario=='default' else 'collect')
    assert body['summarize'] is (scenario=='keywords')
    assert body.get('model_choice') == model
    assert body['limits']['max_notes'] == notes
    if scenario=='default':
        assert body['question']=='导师面试如何准备' and 'keywords' not in body
    else:
        assert body['keywords']==(['夏令营','预推免'] if ready else ['旧链接面经']) and 'question' not in body
    page.context.close()
    print(f'{width}px {scenario}: PASS', flush=True)


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440, 375):
            for scenario in ('default', 'keywords', 'legacy'):
                verify(browser, width, scenario)
        browser.close()
