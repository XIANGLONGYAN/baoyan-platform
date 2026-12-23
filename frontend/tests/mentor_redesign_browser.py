"""Synthetic mentor layout and behavior checks. No model calls or external traffic."""
import copy
import os
from pathlib import Path
from playwright.sync_api import expect, sync_playwright
from reading_outreach_browser import fixture, SITE, NOW, PAPERS, SOURCE, outreach_job

# Both arguments are only read when a proof directory is needed; CI sets the root explicitly and has no TMPDIR.
PROOF = Path(os.environ.get('BAOYAN_UI_PROOF_ROOT') or os.environ.get('TMPDIR') or 'var/mentor-redesign-proof')
NAMES = ['【示例】陈老师', '【示例】林老师', '【示例】周老师']


def verify(browser, width):
    page = browser.new_page(viewport={'width':width, 'height':900 if width == 1440 else 844}, reduced_motion='reduce', locale='zh-CN')
    page.add_init_script("localStorage.setItem('yanlu.bumilu.hidden','true')")
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))
    mode = {'empty':False, 'error':False, 'profile':True, 'loading':False}
    loading_routes=[]
    sources = [SOURCE]
    candidates = [dict(name=name, school='【示例】研究大学', department='信息科学学院', email='mentor@example.org',
        fit_reason='【示例】关注可解释学习与科学数据分析，与已有课程项目中的方法实践相衔接。' * 6,
        preparation='【示例】阅读近期代表论文，梳理数据处理和实验设计中的问题。' * 6,
        identity_evidence=[{'source_id':'W1', 'quote':'【示例】学校官网列出姓名、院系与公开身份。'}],
        research_evidence=[{'source_id':'W1', 'quote':'【示例】研究方向为可信机器学习。'}],
        profile_fact_ids=[], unknowns=['【示例】当年招生名额待核实']) for name in NAMES]
    discovery = dict(id='example-discovery', status='succeeded', stage='complete', request={'question':'【示例】寻找可信机器学习方向导师', 'profile_revision':1},
        created_at=NOW, result=dict(candidates=candidates, sources=sources, summary='【示例】根据公开身份与研究方向整理以下候选，先比较研究契合点，再核对论文。', usage={'search_requests':4,'fetch_requests':6,'model_requests':2}))
    rows = [dict(id=f'I{i}', revision=1, origin='discovery', target=c, discovery_id=discovery['id'], candidate_index=i,
        created_at=NOW, updated_at=NOW, homepage='https://example.org/mentor', sources=sources, profile_facts=[],
        preferences={'archived':False, 'position':i, 'note':'【示例】先阅读论文，再联系。', 'tags':['【示例】重点了解'], 'personal_info':{}}) for i,c in enumerate(candidates)]
    job = outreach_job('example-outreach', 1, NOW, status='succeeded', stage='complete', papers=copy.deepcopy(PAPERS), sources=sources)
    notes = {p['id']:dict(paper_id=p['id'],revision=0,reflection='',model_summary='') for p in PAPERS}
    pending_generation = []
    reordered = []

    def routes(method, path, query, body):
        if path == '/mentor-library/status': return {'counts':{'mentors':999999999,'reviews':1234567}}
        if path == '/mentor-library/mentors':
            items=[] if mode['empty'] or query.get('page_size') == ['100'] else [dict(id=f'M{i}', name=c['name'], institution=c['school'], department=c['department'], directions=c['fit_reason'], match_method='exact_or_verified_alias') for i,c in enumerate(candidates)]
            return dict(items=items,total=len(items),dataset_version='example-v1',warnings=[])
        if path.startswith('/mentor-library/mentors/M'):
            return dict(id='M0',name=NAMES[0],institution='【示例】研究大学',department='信息科学学院',dataset_version='example-v1',
                profile={'title':'【示例】教授','domain':'【示例】计算机科学','directions':'【示例】可信机器学习、科学数据分析','admissions_status':'not_checked','official_profile':'https://example.org/mentor'},
                sources=[{'id':'W1','kind':'official','data':{'url':'https://example.org/mentor','text':'【示例】学校官网公开资料。'}}],warnings=[],review_count=0)
        if path == '/mentor-discovery/capabilities': return {'ready':True,'can_view_snapshots':mode.get('admin',False)}
        if path == '/mentor-discovery/jobs': return [] if mode['empty'] else [discovery]
        if path == '/mentor-discovery/jobs/example-discovery':
            if mode.pop('running', False):
                return {**discovery, 'status':'running', 'stage':'searching', 'result':None}
            return discovery
        if path == '/mentor-discovery/jobs/example-discovery/sources/W1':
            assert mode.get('admin')
            return {'text':'【示例】本次官网快照'}
        if path == '/profile-intake': return {'latest':{'profile_revision':1} if mode['profile'] else None,'revisions':[{'profile_revision':1}] if mode['profile'] else []}
        if path == '/mentor-intents':
            values=[] if mode['empty'] else [r for r in rows if query.get('state') == ['all'] or not r['preferences']['archived']]
            return dict(items=values, total=len(values),active=len(values),archived=0)
        if path == '/mentor-intents/coverage': return {'schools':[],'source_pages':0}
        if path == '/mentor-intents/compare': return [r for r in rows if r['id'] in query['ids']]
        if path == '/mentor-intents/reorder':
            reordered.append(body['ids'])
            rows.sort(key=lambda r:body['ids'].index(r['id']))
            return rows
        for row in rows:
            if path == '/mentor-intents/'+row['id']:
                if method == 'PATCH':
                    assert body['expected_revision'] == row['revision']
                    row.update(preferences=body['preferences'],revision=row['revision']+1)
                return row
            if path == '/mentor-intents/'+row['id']+'/versions': return [row]
            if path == '/mentor-intents/'+row['id']+'/collaboration-network': return []
            if path == '/mentor-intents/'+row['id']+'/related': return dict(preparations=[],materials=[],applications=[])
        if path == '/mentor-outreach/capabilities': return {'ready':True}
        if path == '/mentor-outreach/jobs': return [] if mode['empty'] else [dict(id=job['id'],target_name=job['target']['name'],school=job['target']['school'],status=job['status'],created_at=NOW)]
        if path == '/mentor-outreach/jobs/example-outreach': return job
        if path == '/mentor-outreach/jobs/example-outreach/drafts':
            if method == 'GET': return []
        if '/papers/' in path and path.endswith('/reading'):
            note=notes[path.split('/papers/')[1].split('/')[0]]
            if method == 'PUT': note.update(reflection=body['reflection'],revision=note['revision']+1)
            return note
        if path == '/materials/files': return []
        if path == '/applications/projects': return dict(items=[],total=0)
        return None

    seen=fixture(page,routes)
    # Explicit service errors, without weakening any route or assertion in existing scripts.
    def error_route(route):
        if mode['loading']:
            loading_routes.append(route)
        elif mode['error']:
            route.fulfill(status=503,json={'detail':{'code':'SERVICE_UNAVAILABLE'}})
        else:
            route.fallback()
    page.route('**/web-api/mentor-library/mentors?**', error_route)

    def shot(name, locator=None):
        expect(page.locator('.main-content')).to_be_visible()
        assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), name
        page.evaluate('document.activeElement?.blur(); window.scrollTo(0,0)')
        if locator: locator.scroll_into_view_if_needed()
        page.evaluate('''() => {
            const note=document.createElement('div'); note.id='mentor-proof-note';
            note.textContent='示例数据 · 受控界面验收';
            note.style.cssText='position:fixed;bottom:var(--space-3);left:var(--space-4);z-index:100;padding:var(--space-2) var(--space-3);background:var(--surface);border:1px solid var(--line);font-size:var(--font-sm);color:var(--muted);pointer-events:none';
            document.body.append(note);
        }''')
        page.screenshot(path=PROOF/f'{name}-{width}.png')
        page.locator('#mentor-proof-note').evaluate('(e)=>e.remove()')

    def keyboard_check(control):
        control.focus()
        page.keyboard.press('Tab')
        assert page.evaluate("document.activeElement.matches(':focus-visible')")
        assert page.evaluate("getComputedStyle(document.activeElement).outlineStyle !== 'none'")
        assert page.evaluate("(() => { const r=document.activeElement.getBoundingClientRect(); const h=document.querySelector('.app-header').getBoundingClientRect(); return r.top >= h.bottom && r.bottom <= innerHeight; })()")

    page.goto(SITE+'/mentor-library?name=示例')
    expect(page.get_by_text('导师库已收录 999,999,999 位导师，共 1,234,567 条评价', exact=True)).to_be_visible()
    expect(page.locator('.ml-result')).to_have_count(3)
    keyboard_check(page.get_by_label('导师姓名',exact=True))
    shot('library-search')
    page.locator('.ml-result').first.get_by_role('link', name=NAMES[0]).click()
    expect(page.get_by_role('heading',name='导师档案',exact=True)).to_be_visible()
    if width == 390:
        expect(page.locator('.ml-detail-aside')).to_be_visible()
        assert page.locator('.ml-detail-aside').bounding_box()['y'] < page.locator('.ml-detail-main').bounding_box()['y']
    keyboard_check(page.get_by_role('link',name='← 返回导师查询',exact=True))
    shot('library-detail')
    page.get_by_role('link',name='← 返回导师查询',exact=True).click()
    expect(page.get_by_label('导师姓名', exact=True)).to_have_value('示例')
    expect(page.locator('.ml-result')).to_have_count(3)
    # Cover both opening a saved report and the transition from waiting to a long report.
    mode['running'] = width == 390
    page.goto(SITE+'/mentor-discovery?job=example-discovery')
    if width == 390:
        expect(page.locator('.discovery-run')).to_be_visible()
    expect(page.locator('.discovery-candidate')).to_have_count(3)
    page.wait_for_function("""() => {
        const first = document.querySelector('.discovery-candidate header').getBoundingClientRect();
        const header = document.querySelector('.app-header').getBoundingClientRect();
        const top = document.querySelector('.discovery-workspace').getBoundingClientRect().top;
        return top >= header.bottom && Math.abs(first.top + first.height / 2 - (innerHeight + header.height) / 2) < 3;
    }""")
    expect(page.get_by_text('查看本次读取快照')).to_have_count(0)
    expect(page.locator('.discovery-sources a')).to_have_count(1)
    expect(page.locator('.discovery-sources a')).to_be_hidden()
    expect(page.get_by_text('查看搜索与阅读过程')).to_have_count(0)
    card = page.locator('.discovery-candidate').first
    for selector in ('.discovery-fit', '.discovery-preparation'):
        paragraph = card.locator(selector)
        button = card.locator('button[aria-controls="' + paragraph.get_attribute('id') + '"]')
        button.click()
        expect(button).to_have_attribute('aria-expanded', 'true')
        assert page.locator('#' + button.get_attribute('aria-controls')).evaluate('p => p.scrollHeight <= p.clientHeight + 1')
        button.click()
    assert '/mentor-discovery/jobs/example-discovery/sources/W1' not in seen['gets']
    page.get_by_role('combobox',name='查找方式').select_option('question')
    expect(page.get_by_role('combobox',name='查找方式')).to_have_value('question')
    keyboard_check(page.get_by_role('combobox',name='查找方式'))
    shot('discovery-candidates')
    checks=page.get_by_label('加入比较（最多四位）',exact=True)
    checks.nth(0).check(); checks.nth(1).check(); checks.nth(2).check()
    compare=page.get_by_role('region',name='可横向滚动的候选导师对比')
    expect(compare.get_by_role('columnheader')).to_have_count(4)
    expect(compare.get_by_role('rowheader',name='研究契合分析',exact=True)).to_be_visible()
    shot('discovery-comparison',compare)
    mode['admin'] = True
    page.reload()
    page.locator('.discovery-sources summary').click()
    page.get_by_role('button',name='查看本次读取快照').click()
    expect(page.locator('.discovery-source-text')).to_have_text('【示例】本次官网快照')
    mode['admin'] = False
    page.goto(SITE+'/mentor-intents')
    expect(page.get_by_role('region',name='意向导师名单')).to_be_visible()
    handle=page.get_by_role('button',name='拖动排序'+NAMES[0],exact=True)
    keyboard_check(handle)
    handle.focus(); page.keyboard.press('ArrowDown')
    expect(page.get_by_text('顺序已保存',exact=True)).to_be_visible()
    assert reordered[-1] == ['I1','I0','I2']
    for i in (0,1):
        check=page.get_by_role('checkbox',name=f'比较{NAMES[i]}（【示例】研究大学）',exact=True)
        check.click()
        expect(check).to_be_checked()
    expect(page.get_by_role('region',name='可横向滚动的导师比较表')).to_be_visible()
    # Clear compare to capture the first-screen list and edit a saved detail.
    page.goto(SITE+'/mentor-intents?id=I0')
    contact=page.get_by_role('link',name='核对论文与项目，准备联系',exact=True)
    expect(contact).to_have_attribute('href','/mentor-outreach?intent=I0')
    assert contact.bounding_box()['y'] < page.viewport_size['height']
    keyboard_check(contact)
    shot('intents-detail')
    page.get_by_label('私人备注',exact=True).fill('【示例】已核对研究方向。')
    page.get_by_role('button',name='保存选择',exact=True).click()
    expect(page.get_by_text('已保存意向记录 v2',exact=True)).to_be_visible()
    page.locator('summary').filter(has_text='维护导师信息').click()
    page.get_by_label('姓名',exact=True).fill('【示例】陈老师更新')
    page.get_by_role('button',name='保存导师信息',exact=True).click()
    expect(page.get_by_text('导师信息已保存',exact=True)).to_be_visible()
    page.goto(SITE+'/mentor-intents')
    shot('intents-list')
    page.goto(SITE+'/mentor-outreach?intent=I0')
    picker=page.get_by_role('combobox',name='意向导师',exact=True)
    keyboard_check(picker)
    page.keyboard.press('Escape')
    expect(page.get_by_role('button',name='核对论文和项目',exact=True)).to_be_enabled()
    shot('outreach-setup')
    page.goto(SITE+'/mentor-outreach?job=example-outreach')
    expect(page.locator('.outreach-paper')).to_have_count(3)
    reason=page.locator('.outreach-disabled-reason')
    expect(reason).to_have_text('先核对导师姓名、院校和公开身份')
    keyboard_check(page.get_by_label('选择阅读的论文',exact=True))
    shot('outreach-record')
    shot('outreach-disabled',reason)
    shot('outreach-generation',page.locator('.outreach-draft-form'))
    page.get_by_label('已核对导师姓名、院校和公开身份').check()
    expect(reason).to_have_text('先核对所选论文的作者归属与内容层级')
    page.get_by_label('已核对所选论文的作者归属与内容层级').check()
    expect(reason).to_have_count(0)
    def hold_generation(route):
        if route.request.method == 'POST': pending_generation.append(route)
        else: route.fallback()
    page.route('**/web-api/mentor-outreach/jobs/example-outreach/drafts',hold_generation)
    page.get_by_role('button',name='生成联系草稿',exact=True).click()
    expect(reason).to_have_text('正在生成并保存草稿，请等待本次操作完成')
    pending_generation.pop().fulfill(status=503,json={'detail':{'code':'MODEL_UNAVAILABLE'}})
    expect(page.locator('.outreach-draft-form [role=alert]')).to_be_visible()
    page.get_by_label('选择阅读的论文',exact=True).select_option('P3')
    page.get_by_label('已核对所选论文的作者归属与内容层级').check()
    expect(reason).to_contain_text('先为所选论文保存阅读体会或总结')
    # Reopen without a profile to exercise this condition in the actual page.
    mode['profile']=False
    page.reload()
    page.get_by_label('不使用论文依据',exact=True).check()
    page.get_by_label('已核对导师姓名、院校和公开身份').check()
    page.get_by_label('使用个人画像生成草稿',exact=True).check()
    expect(reason).to_contain_text('先完善个人画像')
    job['status']='running'; job['stage']='searching'
    page.reload()
    expect(reason).to_have_text('本次准备还在进行中，完成后可生成草稿')
    job['status']='succeeded'; job['stage']='complete'
    notes['P1']['reflection']='【示例】已保存的阅读体会'
    page.reload()
    page.get_by_label('已核对导师姓名、院校和公开身份').check()
    page.get_by_label('使用哪篇论文的阅读体会',exact=True).select_option('P1')
    page.get_by_label('已核对所选论文的作者归属与内容层级').check()
    job['papers']=copy.deepcopy(PAPERS[1:])
    page.locator('.outreach-clues summary').click()
    page.get_by_role('button',name='读取最新进度',exact=True).click()
    expect(reason).to_have_text('先重新选择当前准备记录中的论文')
    job['papers']=copy.deepcopy(PAPERS)
    # Long names, long paper titles and large counts remain within the viewport.
    candidates[0]['name']='【示例】超长导师姓名与联合培养公开身份'*10
    job['papers'][0]['title']='【示例】超长论文标题与科学数据分析方法'*15
    page.goto(SITE+'/mentor-discovery?job=example-discovery')
    expect(page.locator('.discovery-candidate')).to_have_count(3)
    shot('discovery-long-text')
    page.goto(SITE+'/mentor-outreach?job=example-outreach')
    expect(page.locator('.outreach-paper')).to_have_count(3)
    shot('outreach-long-text')
    mode['empty']=True
    for path,name in [('/mentor-library?name=无结果','library-empty'),('/mentor-discovery','discovery-empty'),('/mentor-intents','intents-empty'),('/mentor-outreach','outreach-empty')]:
        page.goto(SITE+path)
        expect(page.locator('.main-content')).to_be_visible()
        if 'library?' in path: expect(page.get_by_role('heading',name='未找到对应导师',exact=True)).to_be_visible()
        if path == '/mentor-outreach': expect(page.get_by_text('还没有准备记录。',exact=True)).to_be_visible()
        if path == '/mentor-discovery': expect(page.locator('[name=research-goal]')).to_be_visible()
        if path == '/mentor-intents': expect(page.get_by_role('heading',name='当前没有符合条件的意向导师',exact=True)).to_be_visible()
        shot(name)
    mode['error']=True
    page.goto(SITE+'/mentor-library?name=错误')
    expect(page.get_by_role('heading',name='导师查询失败',exact=True)).to_be_visible()
    shot('library-error')
    mode['error']=False; mode['loading']=True
    page.goto(SITE+'/mentor-library?name=加载示例')
    expect(page.get_by_text('正在查询…',exact=True)).to_be_visible()
    expect(page.locator('.ml-search-results .skeleton')).to_be_visible()
    shot('library-loading')
    mode['loading']=False
    for route in loading_routes: route.fulfill(json=dict(items=[],total=0,dataset_version='example-v1',warnings=[]))
    for path,name,pattern in [
        ('/mentor-library/mentors/error-example?dataset_version=example-v1','library-detail-error','**/web-api/mentor-library/mentors/error-example?**'),
        ('/mentor-discovery?job=error-example','discovery-error','**/web-api/mentor-discovery/jobs/error-example'),
        ('/mentor-intents','intents-error','**/web-api/mentor-intents?**'),
        ('/mentor-outreach?job=error-example','outreach-error','**/web-api/mentor-outreach/jobs/error-example'),
    ]:
        page.route(pattern,lambda route:route.fulfill(status=503,json={'detail':{'code':'SERVICE_UNAVAILABLE'}}))
        page.goto(SITE+path)
        expect(page.locator('.main-content [role=alert]').first).to_be_visible()
        shot(name)
        page.unroute(pattern)
    assert not errors, errors
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'{width}px mentor redesign: cards, comparisons, reorder, edits, handoff controls, draft reasons, keyboard, reduced motion, long/empty/error PASS',flush=True)


if __name__ == '__main__':
    PROOF.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440,390): verify(browser,width)
        browser.close()
