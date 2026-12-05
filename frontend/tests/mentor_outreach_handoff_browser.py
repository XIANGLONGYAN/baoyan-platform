"""Discovery-to-outreach handoff: active, archived, missing and retry; no external calls."""
from reading_outreach_browser import fixture, SITE, CANDIDATES
from playwright.sync_api import sync_playwright, expect
import os


def verify(browser, state):
    page = browser.new_page(viewport={'width': 390, 'height': 844})
    rows, posts = [], []
    item = dict(id='intent-handoff', revision=1, discovery_id='discovery-example', candidate_index=0,
                target=CANDIDATES[0], preferences={'archived': state == 'archived'})
    if state != 'missing':
        rows.append(item)

    def routes(method, path, query, body):
        if path == '/mentor-intents':
            if method == 'POST':
                posts.append(body)
                assert body['discovery_id'] == 'discovery-example' and body['candidate_index'] == 0
                rows.append(item)
                return item
            assert query['state'] == ['all'] and query['limit'] == ['1000']
            return dict(items=rows, total=len(rows), active=len(rows), archived=0)
        if path == '/mentor-intents/intent-handoff':
            assert method == 'PATCH' and body['expected_revision'] == 1
            assert body['preferences']['archived'] is False
            item.update(preferences=body['preferences'], revision=2)
            return item
        if path == '/mentor-outreach/capabilities':
            return {'ready': True}
        if path == '/mentor-outreach/jobs':
            return []
        if path == '/profile-intake':
            return {'revisions': []}
        if path == '/mentor-discovery/capabilities':
            return {'ready': True}
        if path == '/mentor-discovery/jobs':
            return []
        if path == '/mentor-library/mentors':
            return dict(items=[], total=0, dataset_version='example')
        if path == '/mentor-discovery/jobs/discovery-example':
            candidate = CANDIDATES[0] | dict(fit_reason='【示例】方向契合', preparation='【示例】阅读近期论文', identity_evidence=[], research_evidence=[], profile_fact_ids=[])
            return dict(id='discovery-example', status='succeeded', stage='complete', request={'question':'【示例】查找导师'}, result={'candidates':[candidate]})
        return None

    seen = fixture(page, routes)
    page.goto(SITE+'/mentor-discovery?job=discovery-example')
    page.get_by_text('查看官网依据与后续准备', exact=True).click()
    page.get_by_role('link', name='核对论文并准备联系草稿', exact=True).click()
    picker = page.get_by_role('combobox', name='意向导师', exact=True)
    start = page.get_by_role('button', name='查找论文并准备依据', exact=True)
    if state == 'missing':
        expect(page.get_by_text('这位导师还没有加入意向导师', exact=True)).to_be_visible()
        assert not posts
        expect(start).to_be_disabled()
        page.get_by_role('button', name='加入意向导师并选中', exact=True).click()
        assert len(posts) == 1
    expect(picker).to_have_value(' · '.join(CANDIDATES[0][k] for k in ('name','school','department')))
    expect(page).to_have_url(SITE+'/mentor-outreach?intent=intent-handoff')
    if state == 'archived':
        expect(page.get_by_text('这位导师已归档，请先恢复到意向名单。')).to_be_visible()
        expect(start).to_be_disabled()
        page.get_by_role('button', name='恢复到意向名单', exact=True).click()
    expect(start).to_be_enabled()
    page.reload()
    expect(picker).to_have_value(' · '.join(CANDIDATES[0][k] for k in ('name','school','department')))
    expect(start).to_be_enabled()
    assert len(posts) == (1 if state == 'missing' else 0)
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'handoff {state}: preselected, explicit create/restore, reload without duplicate PASS', flush=True)


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for state in ('active', 'archived', 'missing'):
            verify(browser, state)
        browser.close()
