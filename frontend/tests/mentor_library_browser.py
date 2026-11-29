"""Mentor UI regressions with isolated synthetic accounts and delayed API responses."""
import os
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from playwright.sync_api import sync_playwright, expect

DIST = Path(__file__).resolve().parents[1] / 'dist'
SITE = 'http://127.0.0.1:5173'

def job(identifier, state='queued'):
    return dict(id=identifier, status=state, profile_revision=1 if identifier=='A' else 2,
                dataset_version='v1', rule_version='test', created_at='2026-11-23T00:00:00Z',
                candidates=[], pending_candidates=[], warnings=[], can_resume=state=='interrupted')

def verify(browser, width, operation):
    context = browser.new_context(viewport={'width':width, 'height':900})
    page = context.new_page()
    history = [job('A', 'interrupted' if operation=='resume' else 'queued'), job('B')] + [job(f'H{i}') for i in range(3,22)]
    states = {j['id']:j for j in history}
    pending, actions, reviews = [], [], []
    owner = ['first']
    def serve(route):
        url = urlsplit(route.request.url); path=url.path; query=parse_qs(url.query)
        if not route.request.url.startswith(SITE+'/'): return route.abort()
        if not path.startswith('/web-api/'):
            return route.fulfill(path=DIST/path.lstrip('/') if path.startswith('/assets/') else DIST/'index.html')
        if path.endswith('/auth/me'): data=dict(id=owner[0], email=owner[0]+'@example.com', is_verified=True, is_active=True)
        elif path == '/web-api/mentor-intents': data={'items':[], 'total':0, 'active':0, 'archived':0}
        elif path.endswith('/profile-intake'): data={'revisions':[]}
        elif path.endswith('/mentor-library/recommendations'):
            records=history if owner[0]=='first' else [job('OTHER')]
            start=(int(query.get('page',['1'])[0])-1)*20
            assert query.get('page_size')==['20']
            data=records[start:start+20]
        elif '/recommendations/' in path:
            identifier=path.split('/recommendations/')[1].split('/')[0]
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
    page.goto(SITE+'/mentor-discovery')
    expect(page).to_have_url(SITE+'/mentor-library')
    expect(page.locator('.app-header a[href^="/mentor-"]').filter(has_text='匹配比较')).to_have_count(1)
    for title in ('发现导师', '意向导师', '联系准备'):
        expect(page.locator('.app-header').get_by_role('link', name=title, exact=True)).to_have_count(1)
    expect(page.locator('.app-header a[href="/mentor-library/matching"]')).to_have_count(1)
    expect(page.locator('.app-header a[href="/mentor-discovery"], .app-header a[href="/mentor-matching"]')).to_have_count(0)
    page.goto(SITE+'/mentor-matching')
    expect(page).to_have_url(SITE+'/mentor-library/matching')
    page.goto(SITE+'/mentor-library/matching?job=A')
    page.get_by_text('历史推荐',exact=True).click()
    page.get_by_role('button',name='加载更多历史',exact=True).click()
    links=page.locator('details a')
    expect(links).to_have_count(21)
    assert len(set(links.evaluate_all('(es)=>es.map(e=>e.href)')))==21
    links.last.click(); expect(page).to_have_url(SITE+'/mentor-library/matching?job=H21')
    links.first.click()
    button='继续解释（可能产生调用费用）' if operation=='resume' else '取消解释'
    page.get_by_role('button',name=button,exact=True).click()
    page.wait_for_timeout(100)
    assert len(pending)==1
    links.nth(1).click(); expect(page).to_have_url(SITE+'/mentor-library/matching?job=B')
    result=page.get_by_role('region',name='推荐结果')
    expect(result).to_contain_text('画像v2')
    states['A']=job('A','cancelled' if operation=='cancel' else 'queued')
    pending.pop(0).fulfill(json=states['A'])
    expect(result).to_contain_text('画像v2')
    page.get_by_role('button',name='取消解释',exact=True).click()
    page.wait_for_timeout(100)
    assert actions[-1]==('B','cancel')
    states['B']=job('B','cancelled'); pending.pop(0).fulfill(json=states['B'])
    links.first.click(); expect(result).to_contain_text('画像v1')
    expect(result.get_by_role('heading',name='已取消' if operation=='cancel' else '等待解释',exact=True)).to_be_visible()
    owner[0]='second'; page.reload(); page.get_by_text('历史推荐',exact=True).click()
    expect(page.locator('details a')).to_have_count(1)
    expect(page.locator('details a')).to_have_attribute('href','/mentor-library/matching?job=OTHER')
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
    print(f'{width}px {operation}: delayed cache, 21 histories, 20 visible reviews, account isolation PASS',flush=True)

if __name__=='__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440,375):
            for operation in ('cancel','resume'): verify(browser,width,operation)
        browser.close()
