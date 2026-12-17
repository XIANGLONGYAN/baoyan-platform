"""Mentor UI regressions with isolated synthetic accounts and delayed API responses."""
import os
import re
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright, expect

DIST = Path(__file__).resolve().parents[1] / 'dist'
SITE = 'http://127.0.0.1:5173'

def job(identifier, state='queued'):
    return dict(id=identifier, status=state, stage=state, cancel_requested=False,
                request={'question': '查找 '+identifier, 'profile_revision': 1 if identifier=='A' else 2},
                created_at='2026-11-23T00:00:00Z', can_resume=state=='interrupted')

def verify(browser, width, operation):
    context = browser.new_context(viewport={'width':width, 'height':900})
    page = context.new_page()
    history = [job('A', 'interrupted' if operation=='resume' else 'queued'), job('B')] + [job(f'H{i}') for i in range(3,22)]
    states = {j['id']:j for j in history}
    pending, actions, reviews = [], [], []
    department_queries = []
    owner = ['first']
    def serve(route):
        url = urlsplit(route.request.url); path=url.path; query=parse_qs(url.query)
        if not route.request.url.startswith(SITE+'/'): return route.abort()
        if not path.startswith('/web-api/'):
            return route.fulfill(path=DIST/path.lstrip('/') if path.startswith('/assets/') else DIST/'index.html')
        if path.endswith('/auth/me'): data=dict(id=owner[0], email=owner[0]+'@example.com', is_verified=True, is_active=True)
        elif path == '/web-api/mentor-intents': data={'items':[], 'total':0, 'active':0, 'archived':0}
        elif path.endswith('/profile-intake'): data={'revisions':[]}
        elif path == '/web-api/mentor-discovery/capabilities':
            data={'ready': True}
        elif path == '/web-api/mentor-library/mentors' and query.get('department') == ['化工学院']:
            department_queries.append(query)
            data = {'dataset_version': 'v1', 'total': 2, 'items': [
                {'id': 'M1', 'name': '合成化工导师', 'institution': '天津大学', 'department': '化工学院'},
                {'id': 'M2', 'name': '其他院系导师', 'institution': '天津大学', 'department': '机械学院'},
            ]}
        elif path == '/web-api/mentor-discovery/jobs':
            data=history if owner[0]=='first' else [job('OTHER')]
        elif path.startswith('/web-api/mentor-discovery/jobs/'):
            identifier=path.split('/jobs/')[1].split('/')[0]
            if route.request.method=='POST':
                actions.append((identifier,path.rsplit('/',1)[-1])); pending.append(route); return
            data=states.get(identifier,job(identifier))
        elif path.endswith('/reviews'):
            assert query.get('dataset_version')==['v1']
            number=int(query.get('page',['1'])[0]); reviews.append(number)
            data={'dataset_version':'v1','total':21,'items':[{'id':f'R{i}','data':{'source':f'出处{i}', 'text':f'评价正文{i}', 'display_permission':'withheld' if i == 1 else 'authenticated_display'}} for i in range((number-1)*20+1,min(number*20,21)+1)]}
        elif '/mentors/M1' in path:
            data=dict(id='M1', name='合成导师', institution='合成大学', department='',dataset_version='v1',profile={},warnings=[],sources=[],review_count=21)
        else: data=[]
        route.fulfill(json=data)
    page.route('**/*',serve)
    page.goto(SITE+'/mentor-library')
    header = page.locator('.app-header')
    for title in ('发现导师', '匹配比较', '意向导师', '联系准备'):
        expect(header.get_by_role('link', name=title, exact=True)).to_have_count(1)
    matching = header.get_by_role('link', name='匹配比较', exact=True)
    expect(matching).to_have_attribute('href', '/mentor-discovery')
    matching.click()
    expect(page).to_have_url(SITE+'/mentor-discovery')
    expect(page.get_by_text('这次想找谁', exact=True)).to_have_count(0)
    assert page.locator('.discovery-goal').bounding_box()['y'] < page.locator('.discovery-mode').bounding_box()['y']
    history_toggle = page.locator('.discovery-history summary')
    expect(history_toggle).to_contain_text('查找记录')
    assert not page.locator('.discovery-history').evaluate('node=>node.open')
    for path in ('/mentor-matching', '/mentor-library/matching', '/mentor-library/matching?job=OLD'):
        page.goto(SITE+path)
        expect(page).to_have_url(SITE+'/mentor-discovery')
    history_toggle.click()
    links = page.get_by_role('link', name=re.compile(r'^查找 '))
    expect(links).to_have_count(21)
    links.last.click()
    expect(page).to_have_url(SITE+'/mentor-discovery?job=H21')
    links.first.click()
    result = page.get_by_role('region', name='导师查找结果')
    expect(result.get_by_role('heading', name='查找 A')).to_be_visible()
    button = '继续这次查找' if operation=='resume' else '取消查找'
    result.get_by_role('button', name=button, exact=True).click()
    links.nth(1).click()
    expect(page).to_have_url(SITE+'/mentor-discovery?job=B')
    expect(result.get_by_role('heading', name='查找 B')).to_be_visible()
    expect(result.locator('.discovery-run')).to_be_visible()
    expect(result.locator('.discovery-run [data-pose="run"]')).to_be_visible()
    page.wait_for_function("""() => {
        const box = document.querySelector('.discovery-progress').getBoundingClientRect();
        const header = document.querySelector('.app-header').getBoundingClientRect();
        return Math.abs(box.top + box.height / 2 - (innerHeight + header.height) / 2) < 3;
    }""")
    assert page.locator('.discovery-form').bounding_box()['y'] < result.bounding_box()['y'] < history_toggle.bounding_box()['y']
    assert actions == [('A', operation)]
    states['A'] = job('A', 'cancelled' if operation=='cancel' else 'queued')
    with page.expect_response(lambda response: response.url.endswith('/jobs/A/'+operation)):
        pending.pop(0).fulfill(json=states['A'])
    expect(result.get_by_role('heading', name='查找 B')).to_be_visible()
    links.first.click()
    expect(result.get_by_role('heading', name='查找 A')).to_be_visible()
    expect(result.get_by_role('button', name=button, exact=True)).to_have_count(0)
    states['DEPT'] = job('DEPT', 'failed')
    states['DEPT'].update(request={'question': '天津大学化工学院', 'profile_revision': None},
                          stage='stopped', error='MODEL_RATE_LIMITED', can_resume=True,
                          official_college_homepage='https://scet.tju.edu.cn/')
    page.goto(SITE+'/mentor-discovery?job=DEPT')
    expect(result.get_by_role('alert')).to_contain_text('暂时限流')
    expect(result.get_by_role('link', name='打开学院官网')).to_have_attribute('href', 'https://scet.tju.edu.cn/')
    expect(result.get_by_role('link', name='合成化工导师')).to_have_count(0)
    assert not department_queries
    expect(result.get_by_role('button', name='继续这次查找')).to_be_visible()
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    profile = {'id': 'S1', 'url': 'https://www.chem.pku.edu.cn/szll/zzjs/index.htm',
               'title': '在职教师', 'fetched_at': '2026-12-13T00:00:00Z', 'sha256': 'a' * 64}
    college = {'school': '北京大学', 'department': '化学与分子工程学院', 'topic': '',
               'directory_source_ids': ['S1'], 'discovered_profiles': 60, 'profiles_read': 0,
               'profiles_checked': 0, 'unreadable_profiles': 0, 'remaining_pages': 60,
               'minimum_page_limit': 61, 'read_limit_reached': False, 'directory_incomplete': False,
               'faculty': [{'name': f'测试教师{i}', 'url': f'https://www.chem.pku.edu.cn/szll/zzjs/{i}.htm'}
                           for i in range(1, 61)]}
    states['DIR'] = job('DIR', 'succeeded')
    states['DIR'].update(request={'question': '北大化学院', 'profile_revision': None, 'max_pages': 6}, stage='complete',
                         result={'sources': [profile], 'college': college})
    page.goto(SITE+'/mentor-discovery?job=DIR')
    expect(result.get_by_role('link', name='在职教师', exact=True)).to_have_attribute('href', profile['url'])
    expect(result.get_by_text('至少还需要 60 次网页读取', exact=False)).to_be_visible()
    roster = result.get_by_role('region', name='官网导师名单')
    expect(roster.get_by_role('link')).to_have_count(60)
    expect(roster.get_by_role('link', name='测试教师60', exact=True)).to_have_attribute(
        'href', 'https://www.chem.pku.edu.cn/szll/zzjs/60.htm')
    result.get_by_role('button', name='按研究方向筛选').click()
    expect(page.locator('textarea[name="research-goal"]')).to_have_value('北京大学化学与分子工程学院研究')
    states['TOPIC'] = job('TOPIC', 'partial')
    states['TOPIC'].update(request={'question': '北大化学院研究催化的老师', 'profile_revision': None, 'max_pages': 6},
                          can_resume=True, resume_requires_increase=True, stage='complete', result={'sources': [profile], 'college': {
                              **college, 'topic': '催化', 'minimum_page_limit': 60, 'remaining_pages': 54,
                              'profiles_read': 6, 'profiles_checked': 6, 'read_limit_reached': True}})
    page.goto(SITE+'/mentor-discovery?job=TOPIC')
    expect(result.get_by_role('heading', name='已达到基础网页读取上限')).to_be_visible()
    notice = result.get_by_text('当前上限 6 次', exact=False)
    expect(notice).to_be_visible()
    expect(notice).to_contain_text('还有 54 页待读')
    expect(notice).to_contain_text('至少需要 60 次')
    limit = result.get_by_label('提高本次基础网页读取上限')
    expect(limit).to_have_attribute('min', '7')
    limit.fill('60')
    result.get_by_role('button', name='提高上限并继续').click()
    page.wait_for_function("document.querySelector('.discovery-workspace button[disabled]') !== null")
    assert pending[-1].request.post_data_json == {'max_pages': 60}
    pending.pop().fulfill(json=states['TOPIC'])
    owner[0]='second'
    page.goto(SITE+'/mentor-discovery')
    history_toggle.click()
    expect(links).to_have_count(1)
    expect(links).to_have_attribute('href', '/mentor-discovery?job=OTHER')
    page.goto(SITE+'/mentor-library/mentors/M1?dataset_version=v1')
    page.get_by_role('button',name='查看评价',exact=True).click()
    expect(page.get_by_text('评价正文20',exact=True)).to_be_visible()
    expect(page.get_by_text('出处20',exact=True)).to_have_count(0)
    expect(page.get_by_text('评价正文1',exact=True)).to_have_count(0)
    page.get_by_role('button',name='加载更多评价',exact=True).click()
    expect(page.get_by_text('评价正文21',exact=True)).to_be_visible()
    expect(page.locator('article')).to_have_count(20)
    assert reviews==[1,2]
    expect(page.get_by_role('button',name='加载更多评价',exact=True)).to_have_count(0)
    assert not page.evaluate('document.documentElement.scrollWidth > innerWidth')
    context.close()
    print(f'{width}px {operation}: delayed discovery actions, 21 histories, 20 visible reviews, account isolation PASS',flush=True)

if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440,375):
            for operation in ('cancel','resume'): verify(browser,width,operation)
        browser.close()
