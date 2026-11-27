"""Exercise the redesigned reading and mentor-outreach pages with controlled API responses and no external traffic.

Worker and model results (recognition, summaries, paper evidence, drafts) are synthetic and switched by the test,
so the pages must pick them up by polling. Every record is marked 【示例】.
"""
import copy
import os
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(__file__).resolve().parents[1] / 'dist'
PROOF = DIST.parents[1] / 'var' / 'reading-outreach-proof'
SITE = 'http://127.0.0.1:5173'
NOW, EARLIER = '2026-06-01T08:00:00Z', '2026-05-20T08:00:00Z'
expect.set_options(timeout=15_000)
SHELL = {'/notices/following/feed': {'items': [], 'total': 0, 'unread': 0}, '/notices/following/check': {'checked': 0, 'enabled': False},
         '/xhs/capabilities': {'collection_enabled': False, 'model_configured': False, 'default_model': None, 'model_options': []},
         '/xhs/tasks': []}

FILE, NEW_JOB, OLD_JOB = 'f0000000-0000-4000-8000-000000000001', 'b0000000-0000-4000-8000-000000000002', 'b0000000-0000-4000-8000-000000000001'
U1, U2, U_OLD = 'c0000000-0000-4000-8000-000000000001', 'c0000000-0000-4000-8000-000000000002', 'c0000000-0000-4000-8000-000000000009'
# The scanned page says 6月20日; the transcription misreads the zero as the letter O and nobody has reviewed it.
SCAN = '<h1>【示例】某大学新闻学院夏令营通知</h1><p>报名截止：2026年6月20日</p><p>申请条件：专业排名前15%</p>'
MISREAD = '【示例】某大学新闻学院夏令营通知\n报名截止：2026年6月2O日\n申请条件：专业排名前15%'
SUMMARY = {'body': '【示例】报名截止日期为 2026年6月2O日 [第1页]；材料需要个人简历、成绩单和两封推荐信 [第2页]。',
           'citations': [{'unit_id': U1, 'quote': '报名截止：2026年6月2O日'}, {'unit_id': U2, 'quote': '两封推荐信'}],
           'caveats': ['第1页尚未人工核对，日期可能误识别。']}


def overflow_free(page, label):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'horizontal overflow: {label}'


def shot(page, width, name):
    overflow_free(page, name)
    # Full-page captures paint fixed/sticky elements at the current scroll position; capture from the top, unfocused.
    page.evaluate('document.activeElement?.blur(); window.scrollTo(0, 0)')
    page.screenshot(path=PROOF / f'{width}-{name}.png', full_page=True)


def unit(uid, index, **over):
    return {'id': uid, 'index': index, 'label': f'第{index}页', 'revision': 1, 'status': 'pending', 'attempts': 0, 'text': '',
            'corrected_text': None, 'reviewed': False, 'uncertainties': [], 'layout_description': '', 'error': None,
            'image_ready': False, 'width': None, 'height': None, 'tiles': 0, 'image_sha256': None, **over}


def reading_job(jid, title, units, created, **over):
    return {'id': jid, 'title': title, 'source_url': None, 'total_units': 2, 'revision': 1, 'status': 'queued', 'stage': 'queued',
            'operation': 'ocr', 'created_at': created, 'updated_at': created, 'units': units, 'summary': None,
            'usage': {'model_requests': 0}, 'error': None, 'cancel_requested': False, 'can_resume': False,
            'request': {'source_kind': 'file', 'file_id': FILE, 'task_id': None, 'note_id': None, 'indices': [u['index'] for u in units],
                        'request_id': 'd0000000-0000-4000-8000-000000000000'}, **over}


def fixture(page, routes):
    """Serve dist and answer /web-api/* from `routes(method, path, query, body)`; anything off-site is aborted."""
    seen = {'unexpected': [], 'gets': {}}

    def serve(route):
        request = route.request
        url = urlsplit(request.url)
        if not request.url.startswith(SITE + '/'):
            return route.abort()
        if not url.path.startswith('/web-api/'):
            file = DIST / url.path.lstrip('/') if url.path.startswith('/assets/') else DIST / 'index.html'
            return route.fulfill(path=file)
        path = url.path.removeprefix('/web-api')
        if request.method == 'GET':
            seen['gets'][path] = seen['gets'].get(path, 0) + 1
        if path == '/auth/me':
            return route.fulfill(json={'id': 'fixture', 'email': 'user@example.org', 'display_name': '林同学', 'is_verified': True, 'is_active': True})
        if path in SHELL:  # requests from the app shell (header, assistant), not from the pages under test
            return route.fulfill(json=SHELL[path])
        body = request.post_data_json if request.method in ('POST', 'PATCH') and request.post_data else None
        answer = routes(request.method, path, parse_qs(url.query), body)
        if answer is None:
            seen['unexpected'].append(f'{request.method} {path}')
            return route.fulfill(json=[])
        if isinstance(answer, bytes):
            return route.fulfill(body=answer, content_type='image/png')
        return route.fulfill(json=answer)

    page.route('**/*', serve)
    return seen


def verify_reading(browser, width, scan_png):
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')
    jobs = {OLD_JOB: reading_job(OLD_JOB, '【示例】招生简章截图.png', [unit(U_OLD, 1, status='succeeded', text='【示例】招生简章', image_ready=True)],
                                 EARLIER, status='succeeded', stage='complete', total_units=1)}
    posts = []

    def routes(method, path, query, body):
        if path == '/profile-intake':  # the header reads it to choose where 我的资料 leads
            return {'draft': None, 'latest': None, 'revisions': [], 'questionnaire_started': True}
        if path == '/reading/capabilities':
            return {'ready': True, 'note': '', 'max_units': 8, 'max_source_pixels': 40_000_000}
        if path == '/materials/files':
            return [{'id': FILE, 'filename': '【示例】夏令营通知扫描件.pdf', 'media_type': 'application/pdf', 'bytes': 2048,
                     'sha256': '0' * 64, 'text': '', 'created_at': EARLIER}]
        if path == f'/reading/files/{FILE}/info':
            return {'id': FILE, 'title': '【示例】夏令营通知扫描件.pdf', 'media_type': 'application/pdf', 'supported': True, 'total_units': 2, 'unit_name': '页'}
        if path == '/reading/xhs/T1/N1':
            return {'title': '【示例】夏令营经验笔记', 'source_url': 'https://www.xiaohongshu.com/explore/N1', 'total_units': 3, 'unit_name': '笔记图片'}
        if path == '/reading/jobs' and method == 'GET':
            return sorted(jobs.values(), key=lambda j: j['created_at'], reverse=True)
        if path == '/reading/jobs' and method == 'POST':
            posts.append(('create', body))
            jobs[NEW_JOB] = reading_job(NEW_JOB, '【示例】夏令营通知扫描件.pdf', [unit(U1, 1), unit(U2, 2)], NOW)
            return jobs[NEW_JOB]
        for jid, job in jobs.items():
            if path == f'/reading/jobs/{jid}':
                return job
            if path == f'/reading/jobs/{jid}/cancel':
                posts.append(('cancel', None)); job['cancel_requested'] = True; return job
            if path == f'/reading/jobs/{jid}/resume':
                posts.append(('resume', None)); job.update(status='queued', stage='queued', can_resume=False, cancel_requested=False); return job
            if path == f'/reading/jobs/{jid}/summary':
                posts.append(('summary', body)); job.update(status='queued', stage='queued', operation='summary', revision=job['revision'] + 1); return job
        if path.startswith('/reading/units/') and path.endswith('/image'):
            return scan_png
        return None

    seen = fixture(page, routes)
    status = page.locator('.reading-status')

    # Direct record URL, then the research and materials hand-offs.
    page.goto(f'{SITE}/reading?job={OLD_JOB}')
    expect(page.get_by_role('heading', name='【示例】招生简章截图.png')).to_be_visible()
    expect(status).to_contain_text('本次处理完成')
    page.goto(f'{SITE}/reading?task=T1&note=N1')
    expect(page.locator('select[name=source-kind]')).to_have_value('xhs')
    expect(page.locator('input[name=task]')).to_have_value('T1')
    expect(page.locator('input[name=note]')).to_have_value('N1')
    expect(page.get_by_text('【示例】夏令营经验笔记 · 共3笔记图片')).to_be_visible()
    shot(page, width, 'reading-xhs-handoff')
    page.goto(f'{SITE}/reading?file={FILE}')
    expect(page.locator('select[name=file]')).to_have_value(FILE)
    expect(page.get_by_text('【示例】夏令营通知扫描件.pdf · 共2页')).to_be_visible()
    expect(page.locator('.reading-history .row-list li')).to_have_count(1)
    page.locator('input[name=indices]').fill('1-2')
    shot(page, width, 'reading-setup')

    # Start, then follow the queued job through polling, cancel and resume.
    page.get_by_role('button', name='开始读取').click()
    expect(page).to_have_url(f'{SITE}/reading?job={NEW_JOB}')
    (kind, body), = posts
    assert kind == 'create' and {k: v for k, v in body.items() if k != 'request_id'} == {
        'source_kind': 'file', 'file_id': FILE, 'task_id': None, 'note_id': None, 'indices': [1, 2]}, body
    expect(status).to_contain_text('排队中')
    polled = seen['gets'].get(f'/reading/jobs/{NEW_JOB}', 0)
    jobs[NEW_JOB].update(status='running', stage='reading', units=[unit(U1, 1, status='reading', attempts=1), unit(U2, 2)])
    expect(status).to_contain_text('正在读取')
    assert seen['gets'][f'/reading/jobs/{NEW_JOB}'] > polled, 'the running state must arrive by polling'
    page.get_by_role('button', name='取消本次处理').click()
    expect(status).to_contain_text('正在取消…')
    expect(page.get_by_role('button', name='取消本次处理')).to_be_disabled()
    jobs[NEW_JOB].update(status='cancelled', stage='stopped', error=None, can_resume=True)
    expect(status).to_contain_text('已取消')
    shot(page, width, 'reading-cancelled')
    page.get_by_role('button', name='继续未完成识别').click()
    expect(status).to_contain_text('排队中')
    image = {'image_ready': True, 'width': 900, 'height': 1200, 'tiles': 1, 'image_sha256': '1' * 64, 'attempts': 1}
    jobs[NEW_JOB].update(status='succeeded', stage='complete', units=[
        unit(U1, 1, status='succeeded', text=MISREAD, **image),
        unit(U2, 2, status='succeeded', text='申请材料：个人简历、成绩单', corrected_text='申请材料：个人简历、成绩单、两封推荐信', reviewed=True, **image)])
    expect(status).to_contain_text('本次处理完成')
    expect(status).to_contain_text('已识别2项')
    assert [k for k, _ in posts] == ['create', 'cancel', 'resume'], posts

    # Recognition result: page image beside the unreviewed transcription.
    first = page.locator('details.reading-unit').nth(0)
    expect(first.locator('summary')).to_have_text('第1页 · 模型已识别')
    expect(page.locator('details.reading-unit').nth(1).locator('summary')).to_have_text('第2页 · 模型已识别 · 已核对')
    first.locator('summary').click()
    expect(first.locator('pre')).to_contain_text('报名截止：2026年6月2O日')
    preview = first.locator('.reading-preview img')
    expect(preview).to_be_visible()
    page.wait_for_function('img => img.complete && img.naturalWidth > 0', arg=preview.element_handle())

    # A successful 整理 that quotes the unreviewed misread must name it as unreviewed recognised text, not 原文.
    page.get_by_role('button', name='整理已读文字').click()
    expect(status).to_contain_text('排队中')
    expect(page.get_by_role('button', name='整理已读文字')).to_be_disabled()
    kind, body = posts[-1]
    assert kind == 'summary' and body['expected_revision'] == 1 and body['question'], body
    jobs[NEW_JOB].update(status='succeeded', stage='complete', summary=SUMMARY)
    summary = page.locator('.reading-summary')
    expect(summary.get_by_role('heading', name='整理结果')).to_be_visible()
    expect(summary.get_by_role('heading', name='引用的文字线索')).to_be_visible()
    citations = summary.locator('.reading-citations li')
    expect(citations).to_have_count(2)
    expect(citations.nth(0)).to_have_text('第1页 · 识别稿（未核对）：报名截止：2026年6月2O日')
    expect(citations.nth(1)).to_have_text('第2页 · 修订稿：两封推荐信')
    expect(summary).not_to_contain_text('原文')
    expect(summary).to_contain_text('第1页尚未人工核对，日期可能误识别。')
    shot(page, width, 'reading-summary')

    # Record -> list -> another record -> list.
    page.get_by_role('link', name='← 全部读取记录').click()
    expect(page).to_have_url(f'{SITE}/reading')
    rows = page.locator('.reading-history .row-list li')
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text('【示例】夏令营通知扫描件.pdf')
    expect(rows.nth(0)).to_contain_text('本次处理完成')
    shot(page, width, 'reading-list')
    rows.nth(1).get_by_role('link').click()
    expect(page).to_have_url(f'{SITE}/reading?job={OLD_JOB}')
    expect(page.get_by_role('heading', name='【示例】招生简章截图.png')).to_be_visible()
    page.get_by_role('link', name='← 全部读取记录').click()
    expect(page.locator('select[name=source-kind]')).to_be_visible()
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'{width}px reading: PASS', flush=True)


DISCOVERY, OUT_JOB, OUT_OLD, DRAFT, PROJECT = 'disc-1', 'e0000000-0000-4000-8000-000000000002', 'e0000000-0000-4000-8000-000000000001', 'doc-1', 'proj-1'
INTENT = 'a0000000-0000-4000-8000-000000000001'
SCHOOL = '【示例】复旦大学'
CANDIDATES = [{'name': '【示例】王老师', 'school': SCHOOL, 'department': '新闻学院', 'email': None},
              {'name': '【示例】李老师', 'school': SCHOOL, 'department': '新闻学院', 'email': 'li@example.edu.cn'}]
SOURCE = {'id': 'W1', 'url': 'https://example.org/paper/1', 'title': '【示例】论文页', 'fetched_at': NOW, 'text_truncated': False, 'sha256': '0' * 64}
q = lambda text: {'source_id': 'W1', 'quote': text}
# P1: the excerpt really is in the source, but it is a bibliographic line the model labelled as body text.
PAPERS = [
    {'id': 'P1', 'title': '【示例】社交媒体中的健康谣言传播', 'published_year': 2025, 'content_level': 'excerpt',
     'title_evidence': q('【示例】社交媒体中的健康谣言传播'), 'author_evidence': q('作者：李某某（复旦大学新闻学院）'), 'date_evidence': q('2025年第3期'),
     'content_evidence': [q('收录于：【示例】新闻与传播研究，2025年第3期，第45-60页')], 'fit_note': '与本人的舆情分析项目方向接近。',
     'profile_fact_ids': ['F1'], 'unknowns': ['论文作者与目标导师是否为同一人需要本人对照机构、合作者或学术身份核对。']},
    {'id': 'P2', 'title': '【示例】算法推荐与新闻消费', 'published_year': 2024, 'content_level': 'abstract',
     'title_evidence': q('【示例】算法推荐与新闻消费'), 'author_evidence': q('李某某，王某某'), 'date_evidence': q('2024'),
     'content_evidence': [q('摘要：本文考察算法推荐对新闻消费多样性的影响。')], 'fit_note': '可联系本人的推荐系统课程作业。', 'profile_fact_ids': [], 'unknowns': []},
    {'id': 'P3', 'title': '【示例】短视频平台的公共讨论', 'published_year': None, 'content_level': 'metadata',
     'title_evidence': q('【示例】短视频平台的公共讨论'), 'author_evidence': None, 'date_evidence': None, 'content_evidence': [],
     'fit_note': '与本人经历的关联尚未取得可用事实编号，请自行核对。', 'profile_fact_ids': [], 'unknowns': ['未取得作者摘录，不能确认属于该导师。']},
]


def outreach_job(jid, candidate, created, **over):
    return {'id': jid, 'target': CANDIDATES[candidate], 'lookback_start': '2023-06-01', 'status': 'queued', 'stage': 'queued',
            'papers': [], 'profile_facts': [{'id': 'F1', 'source': '研究画像', 'text': '【示例】负责校级舆情分析项目的数据清洗', 'confirmed': True}],
            'sources': [], 'gaps': [], 'warnings': [], 'usage': {}, 'error': None, 'cancel_requested': False, 'can_resume': False,
            'created_at': created, 'updated_at': created, 'profile_hash': 'h',
            'request': {'intent_id': INTENT, 'discovery_id': None, 'candidate_index': None, 'profile_revision': None, 'paper_urls': [],
                        'max_searches': 2, 'max_pages': 4, 'request_id': 'd0000000-0000-4000-8000-000000000000'}, **over}


def verify_outreach(browser, width):
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')
    jobs = {OUT_OLD: outreach_job(OUT_OLD, 0, EARLIER, status='succeeded', stage='complete', papers=copy.deepcopy(PAPERS[1:2]), sources=[SOURCE])}
    drafts, posts = [], []
    document = {'id': DRAFT, 'kind': 'outreach', 'title': '【示例】致李老师的联系邮件', 'revision': 1, 'reviewed': False,
                'body': '李老师您好：\n\n【示例】我在阅读您的《社交媒体中的健康谣言传播》时留意到……', 'missing_information': ['请补充本人联系方式。'],
                'requirements': '', 'language': 'zh', 'generation_version': 'fixture', 'created_at': NOW, 'updated_at': NOW}
    project = {'id': PROJECT, 'revision': 3, 'change': '', 'created_at': EARLIER, 'updated_at': EARLIER, 'material_refs': [], 'profile_hash': None,
               'data': {'school': SCHOOL, 'department': '新闻学院', 'program': '【示例】新闻学院夏令营'}}

    def history(job):
        return {'id': job['id'], 'target_name': job['target']['name'], 'school': job['target']['school'], 'status': job['status'],
                'created_at': job['created_at'], 'profile_revision': 2}

    def routes(method, path, query, body):
        if path == '/mentor-outreach/capabilities':
            return {'ready': True, 'note': ''}
        if path == '/mentor-intents':
            return {'items': [{'id': INTENT, 'target': CANDIDATES[1], 'preferences': {'archived': False, 'personal_info': {'name': '私有姓名', 'school': '私有学校', 'department': '私有院系'}}}], 'total': 1, 'active': 1, 'archived': 0}
        if path == '/profile-intake':
            return {'draft': None, 'latest': {'profile_revision': 2}, 'revisions': [{'profile_revision': 1}, {'profile_revision': 2}]}
        if path == '/mentor-outreach/jobs' and method == 'GET':
            return [history(j) for j in sorted(jobs.values(), key=lambda j: j['created_at'], reverse=True)]
        if path == '/mentor-outreach/jobs' and method == 'POST':
            posts.append(('create', body))
            assert body['intent_id'] == INTENT
            jobs[OUT_JOB] = outreach_job(OUT_JOB, 1, NOW)
            return jobs[OUT_JOB]
        if path == '/materials/files':
            return []
        if path == f'/materials/documents/{DRAFT}':
            return document
        if path == '/applications/projects':
            assert query['scope'] == ['active'] and query['query'] == [SCHOOL], query
            return {'items': [project], 'total': 1, 'limit': 30, 'offset': 0}
        if path == f'/applications/projects/{PROJECT}':
            return project
        for jid, job in jobs.items():
            if path == f'/mentor-outreach/jobs/{jid}':
                return job
            if path == f'/mentor-outreach/jobs/{jid}/cancel':
                posts.append(('cancel', None)); job['cancel_requested'] = True; return job
            if path == f'/mentor-outreach/jobs/{jid}/resume':
                posts.append(('resume', None)); job.update(status='queued', stage='queued', can_resume=False, cancel_requested=False); return job
            if path == f'/mentor-outreach/jobs/{jid}/drafts' and method == 'GET':
                return drafts if jid == OUT_JOB else []
            if path == f'/mentor-outreach/jobs/{jid}/drafts':
                posts.append(('draft', body))
                drafts.append({k: document[k] for k in ('id', 'kind', 'title', 'revision', 'reviewed')} | {'updated_at': NOW})
                return document
            if path == f'/mentor-outreach/jobs/{jid}/application':
                posts.append(('adopt', body))
                return project | {'revision': 4}
        return None

    seen = fixture(page, routes)
    status = page.locator('.outreach-status')

    # Direct record URL (mentor-intents / materials hand-off), then back to the list.
    page.goto(f'{SITE}/mentor-outreach?job={OUT_OLD}')
    expect(page.get_by_role('heading', name='【示例】王老师')).to_be_visible()
    expect(status).to_contain_text('论文线索已保存')
    page.get_by_role('link', name='← 全部准备记录').click()
    expect(page).to_have_url(f'{SITE}/mentor-outreach')
    expect(page.locator('.outreach-history .row-list li')).to_have_count(1)

    # Saved-favorite hand-off selects the target without sending a student profile.
    page.goto(f'{SITE}/mentor-outreach?intent={INTENT}')
    picker = page.get_by_role('combobox', name='意向导师', exact=True)
    expect(picker).to_have_value('私有姓名 · 私有学校 · 私有院系')
    for query in ('私有姓名', '私有学校', '私有院系'):
        picker.fill(query)
        page.get_by_role('option', name='私有姓名 · 私有学校 · 私有院系', exact=True).click()
        expect(picker).to_have_value('私有姓名 · 私有学校 · 私有院系')
    expect(page.locator('select[name=outreach-profile]')).to_have_count(0)
    shot(page, width, 'outreach-setup')
    page.get_by_role('button', name='查找论文并准备依据').click()
    expect(page).to_have_url(f'{SITE}/mentor-outreach?job={OUT_JOB}')
    (kind, body), = posts
    assert kind == 'create' and {k: v for k, v in body.items() if k != 'request_id'} == {
        'intent_id': INTENT, 'paper_urls': [], 'max_searches': 2, 'max_pages': 4}, body
    expect(page.get_by_role('heading', name='【示例】李老师')).to_be_visible()
    expect(status).to_contain_text('排队中')

    # Polling, cancel and resume.
    polled = seen['gets'].get(f'/mentor-outreach/jobs/{OUT_JOB}', 0)
    jobs[OUT_JOB].update(status='running', stage='searching')
    expect(status).to_contain_text('检索公开论文信息')
    assert seen['gets'][f'/mentor-outreach/jobs/{OUT_JOB}'] > polled, 'the running state must arrive by polling'
    page.get_by_role('button', name='取消本次准备').click()
    expect(page.get_by_role('button', name='取消本次准备')).to_be_disabled()
    jobs[OUT_JOB].update(status='cancelled', stage='cancelled', can_resume=True)
    expect(status).to_contain_text('已取消')
    page.get_by_role('button', name='继续未完成的准备').click()
    expect(status).to_contain_text('排队中')
    jobs[OUT_JOB].update(status='succeeded', stage='complete', papers=copy.deepcopy(PAPERS), sources=[SOURCE])
    expect(status).to_contain_text('论文线索已保存')
    assert [k for k, _ in posts] == ['create', 'cancel', 'resume'], posts

    # The content level is the model's own label: show it as model-marked and pending review.
    papers = page.locator('.outreach-paper')
    expect(papers).to_have_count(3)
    expect(papers.nth(0).locator('.outreach-meta')).to_have_text('2025年 · 模型标为正文节选，待核对')
    expect(papers.nth(0).locator('blockquote').nth(1)).to_have_text('收录于：【示例】新闻与传播研究，2025年第3期，第45-60页')
    expect(papers.nth(1).locator('.outreach-meta')).to_have_text('2024年 · 模型标为摘要，待核对')
    expect(papers.nth(2).locator('.outreach-meta')).to_have_text('发表时间未知 · 公开元数据')
    expect(papers.nth(2)).to_contain_text('作者原文不足，暂不能用于生成。')
    expect(page.get_by_text('正文节选', exact=True)).to_have_count(0)
    expect(page.get_by_text('摘要', exact=True)).to_have_count(0)
    shot(page, width, 'outreach-papers')

    # Draft generation needs a paper with author evidence and both confirmations, including the content level.
    generate = page.get_by_role('button', name='生成联系草稿')
    expect(page.get_by_label('使用个人资料生成草稿', exact=True)).not_to_be_checked()
    page.get_by_label('【示例】社交媒体中的健康谣言传播').check()
    page.get_by_label('已核对导师姓名、院校和公开身份').check()
    expect(generate).to_be_disabled()
    page.get_by_label('已核对所选论文的作者归属与内容层级').check()
    expect(generate).to_be_enabled()
    page.locator('textarea[name=outreach-requirements]').fill('【示例】重点介绍舆情分析项目中本人负责的数据清洗。')
    generate.click()
    expect(page.locator('.outreach-preview')).to_contain_text('我在阅读您的《社交媒体中的健康谣言传播》时留意到')
    kind, body = posts[-1]
    assert kind == 'draft' and {k: v for k, v in body.items() if k != 'request_id'} == {
        'paper_ids': ['P1'], 'requirements': '【示例】重点介绍舆情分析项目中本人负责的数据清洗。', 'language': 'zh', 'attachment_ids': [],
        'target_confirmed': True, 'paper_author_confirmed': True, 'use_profile': False}, body
    expect(page.locator('select[name=saved-outreach]')).to_have_value(DRAFT)
    expect(page.get_by_role('link', name='在材料库编辑')).to_have_attribute('href', f'/materials?document={DRAFT}')
    # Opting into personal facts is explicit and uses the latest confirmed revision.
    page.get_by_label('使用个人资料生成草稿', exact=True).check()
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith(f'/mentor-outreach/jobs/{OUT_JOB}/drafts')):
        generate.click()
    kind, with_profile = posts[-1]
    assert kind == 'draft' and with_profile['use_profile'] is True and with_profile['profile_revision'] == 2
    assert {k: v for k, v in with_profile.items() if k not in ('request_id', 'use_profile', 'profile_revision')} == {
        k: v for k, v in body.items() if k not in ('request_id', 'use_profile', 'profile_revision')}

    # 记入申请项目 against an existing project of the same school.
    page.locator('select[name=outreach-project]').select_option(PROJECT)
    adopt = page.get_by_role('button', name='保存联系记录')
    expect(adopt).to_be_disabled()
    page.get_by_label('将当前草稿记为“准备联系”，尚未发送').check()
    expect(adopt).to_be_enabled()
    adopt.click()
    expect(page.get_by_text('已记录草稿版本与材料清单。')).to_be_visible()
    expect(page.get_by_role('link', name='查看申请项目')).to_have_attribute('href', f'/applications?project={PROJECT}')
    kind, body = posts[-1]
    assert kind == 'adopt' and {k: v for k, v in body.items() if k != 'request_id'} == {
        'material_id': DRAFT, 'material_revision': 1, 'project_id': PROJECT, 'expected_revision': 3, 'confirmed': True}, body
    shot(page, width, 'outreach-draft')

    # Record -> list -> record.
    page.get_by_role('link', name='← 全部准备记录').click()
    expect(page).to_have_url(f'{SITE}/mentor-outreach')
    rows = page.locator('.outreach-history .row-list li')
    expect(rows).to_have_count(2)
    expect(rows.nth(0)).to_contain_text('【示例】李老师 · 【示例】复旦大学')
    expect(rows.nth(0)).to_contain_text('论文线索已保存')
    shot(page, width, 'outreach-list')
    rows.nth(0).get_by_role('link').click()
    expect(page).to_have_url(f'{SITE}/mentor-outreach?job={OUT_JOB}')
    expect(page.locator('.outreach-paper')).to_have_count(3)
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'{width}px outreach: PASS', flush=True)


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        scan = browser.new_page(viewport={'width': 600, 'height': 800})
        scan.set_content(f'<body style="margin:0;padding:48px;font:20px/1.9 sans-serif;background:#fff">{SCAN}</body>')
        scan_png = scan.screenshot(type='png')
        scan.close()
        for width in (1440, 390):
            verify_reading(browser, width, scan_png)
            verify_outreach(browser, width)
        browser.close()
