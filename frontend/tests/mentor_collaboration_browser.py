"""Check identity-pending collaboration network guidance in desktop and narrow Chromium."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.environ.get('BAOYAN_FRONTEND_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
NOW = '2026-12-23T08:00:00Z'
INTENT = '11111111-1111-4111-8111-111111111111'
JOB1 = '22222222-2222-4222-8222-222222222222'
JOB2 = '33333333-3333-4333-8333-333333333333'
A = 'https://openalex.org/A1'
B = 'https://openalex.org/A2'


def candidate(author_id, name, orcid=None):
    return dict(id=author_id, name=name, url=author_id, orcid=orcid,
                institutions=['合成大学 化学系'],
                works=[dict(id='https://openalex.org/W1', title='Synthetic membrane study', year=2024,
                            doi='10.1234/test', url='https://doi.org/10.1234/test',
                            authors=[name, 'Same Name'], institutions=['合成大学'],
                            authorships=[dict(name=name, id=author_id, institutions=['合成大学'])])],
                match_points=['官网代表论文在索引中列有该作者'],
                concerns=['存在多个候选，请核对代表论文与机构'])


def job(identifier, outcome, *, candidates=True, user_decision=None, warning='作者身份复核尚未通过；已保存检索过程，可补充官方资料后重新核查。'):
    result = dict(identity=None, identity_candidates=[candidate(A, 'Laoshi Zhang'), candidate(B, 'Same Name')] if candidates else [],
                  outcome=outcome, identity_reason='review_rejected' if outcome == 'identity_conflict' else 'no_candidates',
                  user_decision=user_decision, user_author_id=None, papers=[], collaborators=[], collaborators_total=0,
                  indexed_works=0, sampled_works=0, has_more=False, warnings=[warning])
    return dict(id=identifier, intent_id=INTENT, intent_revision=1,
                request=dict(request_id='44444444-4444-4444-8444-444444444444', expected_revision=1,
                             year_start=2018, year_end=2026, max_works=50),
                target=dict(name='张老师', school='合成大学', department='化学系',
                            homepage='https://synthetic.edu.cn/teacher', orcid='', representative_doi=''),
                status='partial', stage='complete', created_at=NOW, updated_at=NOW, result=result,
                sources=[dict(id='N1', url='https://synthetic.edu.cn/teacher', title='合成大学 张老师',
                              fetched_at=NOW, sha256='a' * 64, text_truncated=False)],
                usage=dict(search_requests=1, fetch_requests=1, metadata_requests=1, model_requests=1),
                error=None, cancel_requested=False, can_resume=False)


def verify(browser, width):
    intent = dict(id=INTENT, revision=1, origin='manual', target=dict(
        name='张老师', school='合成大学', department='化学系', title='', email=None,
        fit_reason='', preparation='', identity_evidence=[], research_evidence=[], profile_fact_ids=[], unknowns=[],
        homepage='https://synthetic.edu.cn/teacher', orcid='', representative_doi=''),
        created_at=NOW, updated_at=NOW, homepage='https://synthetic.edu.cn/teacher', sources=[], profile_facts=[],
        preferences=dict(archived=False, position=0, note='', tags=[], personal_info=dict(
            name='', school='', department='', title='', email='', phone='', homepage='', orcid='', representative_doi='',
            research='', match_explanation='', contact_status='', research_notes=[], custom_fields={},
            mentor_role='', related_senior_names=[], related_junior_names=[])))
    jobs = [job(JOB1, 'identity_conflict'), job(JOB2, 'source_incomplete', candidates=False,
                                                warning='有官网页面暂时无法读取，已保留其他证据。')]
    confirm_bodies = []
    create_bodies = []
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if not request.url.startswith(SITE + '/'):
            return route.abort()
        if not url.path.startswith('/web-api/'):
            file = DIST / url.path.lstrip('/')
            return route.fulfill(path=file if file.is_file() else DIST / 'index.html')
        path = url.path.removeprefix('/web-api')
        if path == '/auth/me':
            data = dict(id='fixture', email='user@example.org', display_name='林同学', is_verified=True, is_active=True)
        elif path in ('/notices/following/feed', '/notices/platform', '/information-search/follows'):
            data = dict(items=[], total=0, unread=0, follows=[], accounts=[])
        elif path == '/xhs/capabilities':
            data = dict(collection_enabled=False, model_configured=False, default_model=None, model_options=[])
        elif path == '/mentor-intents':
            data = dict(items=[intent], total=1, active=1, archived=0)
        elif path == '/mentor-intents/coverage':
            data = dict(schools=[], source_pages=0)
        elif path == '/mentor-intents/' + INTENT:
            data = intent
        elif path == '/mentor-intents/' + INTENT + '/related':
            data = dict(preparations=[], materials=[], applications=[])
        elif path == '/mentor-intents/' + INTENT + '/versions':
            data = [intent]
        elif path == '/mentor-intents/' + INTENT + '/collaboration-network':
            if request.method == 'POST':
                body = request.post_data_json
                create_bodies.append(body)
                data = job(JOB2, 'source_incomplete', candidates=False,
                           warning='有官网页面暂时无法读取，已保留其他证据。')
            else:
                data = jobs
        elif path.endswith('/confirm'):
            body = request.post_data_json
            confirm_bodies.append(body)
            data = job(JOB1, 'identity_conflict', user_decision='confirmed')
            data['result']['user_author_id'] = body.get('author_id')
        elif path.endswith('/sources/N1'):
            data = intent['sources'][0] if intent['sources'] else dict(
                id='N1', url='https://synthetic.edu.cn/teacher', title='合成大学 张老师',
                fetched_at=NOW, sha256='a' * 64, text_truncated=False, text='合成大学 张老师。')
        else:
            data = []
        return route.fulfill(json=data)

    page.route('**/*', serve)
    page.goto(SITE + '/mentor-intents?id=' + INTENT)
    expect(page.get_by_text('还不能确定哪位学术作者是这位导师，暂未统计论文。请核对作者信息。')).to_be_visible()
    expect(page.get_by_role('heading', name='确认导师身份', exact=True)).to_be_visible()
    radios = page.locator('.collaboration-candidate input[type=radio]')
    expect(radios).to_have_count(2)
    assert all(not radios.nth(i).is_checked() for i in range(2))
    expect(page.get_by_text('本次核对 0 篇去重论文')).to_have_count(0)
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.locator('.collaboration-candidate').first.locator('input[type=radio]').check()
    with page.expect_response(lambda response: response.url.endswith('/confirm')) as confirm_response:
        page.get_by_role('button', name='确认是这位导师并继续', exact=True).click()
    assert confirm_response.value.ok
    assert confirm_response.value.request.post_data_json == {'decision': 'confirm', 'author_id': A}
    expect(page.get_by_text('已确认导师身份，正在重新核查。')).to_be_visible()
    expect(page.get_by_text('本次核对 0 篇去重论文')).to_have_count(0)

    # A source-incomplete snapshot has no candidates and offers the two next steps.
    page.get_by_label('历史核查').select_option(JOB2)
    expect(page.get_by_role('heading', name='确认导师身份', exact=True)).to_have_count(0)
    expect(page.get_by_text('当前导师：张老师 · 合成大学 · 化学系')).to_be_visible()
    expect(page.get_by_role('button', name='重试读取', exact=True)).to_be_visible()
    page.get_by_role('button', name='核对并补充资料', exact=True).click()
    expect(page.get_by_label('ORCID', exact=True)).to_be_visible()
    expect(page.get_by_label('代表论文 DOI', exact=True)).to_be_visible()
    with page.expect_request(lambda request: request.method == 'POST' and request.url.endswith('/collaboration-network')) as create_request:
        page.get_by_role('button', name='重试读取', exact=True).click()
    body = create_request.value.post_data_json
    assert body['year_start'] == 2018 and body['year_end'] == 2026 and body['max_works'] == 50
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    page.context.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440, 390):
            verify(browser, width)
        browser.close()
    print('mentor collaboration identity-pending browser checks PASS')
