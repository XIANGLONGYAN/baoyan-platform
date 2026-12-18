"""Verify retired reading routes and mentor outreach with controlled API responses and no external traffic.

Worker and model results (paper evidence and drafts) are synthetic and switched by the test,
so the pages must pick them up by polling. Every record is marked 【示例】.
"""
import copy
import json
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

FILE = 'f0000000-0000-4000-8000-000000000001'
OLD_JOB = 'b0000000-0000-4000-8000-000000000001'


def overflow_free(page, label):
    assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), f'horizontal overflow: {label}'


def shot(page, width, name):
    overflow_free(page, name)
    # Full-page captures paint fixed/sticky elements at the current scroll position; capture from the top, unfocused.
    page.evaluate('document.activeElement?.blur(); window.scrollTo(0, 0)')
    page.screenshot(path=PROOF / f'{width}-{name}.png', full_page=True)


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
        body = request.post_data_json if request.method in ('POST', 'PATCH', 'PUT') and request.post_data else None
        answer = routes(request.method, path, parse_qs(url.query), body)
        if answer is None:
            seen['unexpected'].append(f'{request.method} {path}')
            return route.fulfill(json=[])
        if isinstance(answer, bytes):
            return route.fulfill(body=answer, content_type='image/png')
        return route.fulfill(json=answer)

    page.route('**/*', serve)
    return seen


def verify_reading_redirect(browser, width):
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')
    original = '【示例】个人扫描件.pdf'
    other = 'f0000000-0000-4000-8000-0000000000f0'
    folders = [{'id': other, 'name': '其他', 'kind': 'system', 'system_key': 'other', 'sort_order': 0, 'created_at': EARLIER, 'file_count': 1}]
    files = [{'id': FILE, 'filename': original, 'media_type': 'application/pdf', 'category': 'other', 'folder_id': other, 'current_resume': False,
              'bytes': 2048, 'sha256': '0' * 64, 'text': '保留的附件文字', 'created_at': EARLIER}]

    def routes(method, path, query, body):
        if path == '/profile-intake':
            return {'draft': None, 'latest': None, 'revisions': [], 'questionnaire_started': True}
        # 我的材料 reads the unified folder API; both a document and its uploaded file live in 其他.
        if path == '/materials/folders':
            return [{**folders[0], 'item_count': len(files)}]
        if path == f'/materials/folders/{other}/items':
            return [dict(kind='file', id=FILE, title=original, filename=original, media_type='application/pdf',
                         bytes=2048, updated_at=EARLIER) for _ in files]
        if path == '/materials/files':
            return files
        if path in ('/materials/documents', '/materials/packages'):
            return []
        if path == f'/materials/files/{FILE}/download':
            return b'%PDF-1.4 example'
        if path == f'/materials/files/{FILE}' and method == 'DELETE':
            files.clear()
            return {}
        return None

    seen = fixture(page, routes)
    for tail in ('', f'?job={OLD_JOB}', f'?file={FILE}', '?task=T1&note=N1'):
        page.goto(SITE + '/reading' + tail)
        expect(page).to_have_url(SITE + '/research')
        expect(page.get_by_role('heading', name='经验搜集')).to_be_visible()
        expect(page.get_by_role('link', name='图文读取')).to_have_count(0)
    assert not any('/reading/' in path for path in seen['gets'])
    shot(page, width, 'retired-reading-redirect')
    # Uploaded originals now live in 文件夹; they stay downloadable and deletable with no page-image reading entry.
    page.goto(SITE + '/files?folder=other')
    # The redirect drops the old query; the folder is addressed from within 我的材料.
    expect(page).to_have_url(SITE + '/materials')
    originals = page.get_by_role('region', name='其他文件夹', exact=True)
    card = originals.get_by_role('button', name=original, exact=False)
    expect(card).to_be_visible()
    expect(page.get_by_role('link', name='按页图读取')).to_have_count(0)
    card.click()
    dialog = page.get_by_role('dialog')
    expect(dialog).to_contain_text(original)
    with page.expect_download(): dialog.get_by_role('link', name='下载文件').click()
    dialog.get_by_role('button', name='关闭').click()
    page.context.close()
    print(f'{width}px retired reading redirects: PASS', flush=True)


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
    notes = {}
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
            item = {'id': INTENT, 'revision': 1, 'origin': 'manual', 'homepage': '', 'match_question': '', 'created_at': EARLIER, 'updated_at': EARLIER,
                    'target': CANDIDATES[1], 'preferences': {'archived': False, 'personal_info': {'name': '私有姓名', 'school': '私有学校', 'department': '私有院系'}}}
            return {'items': [item], 'total': 1, 'active': 1, 'archived': 0}
        if path == f'/mentor-intents/{INTENT}/versions':
            return [{'id': INTENT, 'revision': 1, 'origin': 'manual', 'homepage': '', 'match_question': '', 'created_at': EARLIER, 'updated_at': EARLIER,
                     'target': CANDIDATES[1], 'preferences': {'archived': False, 'personal_info': {'name': '私有姓名', 'school': '私有学校', 'department': '私有院系'}}}]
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
            for paper in job['papers']:
                paper_id = paper['id']
                if path != f'/mentor-outreach/jobs/{jid}/papers/{paper_id}/reading':
                    continue
                note = notes.setdefault((jid, paper_id), {
                    'paper_id': paper_id, 'revision': 0, 'reflection': '', 'model_summary': '',
                    'file_id': None, 'text_truncated': False})
                if method == 'PUT':
                    assert body['expected_revision'] == note['revision']
                    note.update(reflection=body['reflection'], revision=note['revision'] + 1)
                if method in ('GET', 'PUT'):
                    return note
            if path == f'/mentor-outreach/jobs/{jid}/drafts' and method == 'GET':
                return drafts if jid == OUT_JOB else []
            if path == f'/mentor-outreach/jobs/{jid}/drafts':
                posts.append(('draft', body))
                drafts[:] = [{k: document[k] for k in ('id', 'kind', 'title', 'revision', 'reviewed')} | {'updated_at': NOW}]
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
    expect(page.locator('.outreach-clues > summary')).to_be_visible()
    expect(page.locator('.outreach-clues')).to_have_js_property('open', False)
    page.locator('.outreach-clues > summary').click()
    expect(page.locator('.outreach-clues')).to_have_js_property('open', True)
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
    page.get_by_role('button', name='核对论文和项目').click()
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
    picker = page.get_by_label('选择阅读的论文')
    paper = page.locator('.outreach-paper:visible')
    expect(picker.locator('option')).to_have_count(3)
    expect(picker).to_have_value('P1')
    expect(paper.locator('.outreach-meta')).to_have_text('2025年 · 模型标为正文节选，待核对')
    expect(paper.locator('blockquote').nth(1)).to_have_text('收录于：【示例】新闻与传播研究，2025年第3期，第45-60页')
    picker.select_option('P2')
    expect(paper.locator('.outreach-meta')).to_have_text('2024年 · 模型标为摘要，待核对')
    picker.select_option('P3')
    expect(paper.locator('.outreach-meta')).to_have_text('发表时间未知 · 公开元数据')
    expect(paper).to_contain_text('请核对作者归属')
    expect(page.get_by_text('正文节选', exact=True)).to_have_count(0)
    expect(page.get_by_text('摘要', exact=True)).to_have_count(0)
    shot(page, width, 'outreach-papers')

    # A paper without author evidence requires an explicitly selected saved note.
    generate = page.get_by_role('button', name='生成联系草稿')
    expect(page.get_by_label('使用个人画像生成草稿', exact=True)).not_to_be_checked()
    draft_note = page.get_by_label('使用哪篇论文的阅读体会')
    expect(draft_note.locator('option[value=P3]')).to_be_disabled()
    confirm_author = page.get_by_label('已核对所选论文的作者归属与内容层级')
    page.get_by_label('已核对导师姓名、院校和公开身份').check()
    confirm_author.check()
    expect(generate).to_be_disabled()
    paper.get_by_label('我的阅读体会').fill('【示例】希望进一步了解研究方法。')
    paper.get_by_role('button', name='保存阅读体会').click()
    expect(paper.get_by_role('status')).to_have_text('阅读体会已保存')
    expect(draft_note.locator('option[value=P3]')).to_be_enabled()
    expect(generate).to_be_disabled()
    draft_note.select_option('P3')
    expect(confirm_author).not_to_be_checked()
    confirm_author.check()
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/drafts')):
        generate.click()
    kind, saved_note_draft = posts[-1]
    assert kind == 'draft' and saved_note_draft['paper_ids'] == saved_note_draft['reading_paper_ids'] == ['P3']
    draft_note.select_option('')
    picker.select_option('P1')
    expect(generate).to_be_disabled()
    page.get_by_label('已核对所选论文的作者归属与内容层级').check()
    expect(generate).to_be_enabled()
    page.locator('textarea[name=outreach-requirements]').fill('【示例】重点介绍舆情分析项目中本人负责的数据清洗。')
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/drafts')):
        generate.click()
    expect(page.locator('.outreach-preview')).to_contain_text('我在阅读您的《社交媒体中的健康谣言传播》时留意到')
    kind, body = posts[-1]
    assert kind == 'draft' and {k: v for k, v in body.items() if k != 'request_id'} == {
        'match_index': None, 'use_my_reason': False, 'use_research': False, 'note_ids': [], 'project_ids': [], 'project_signatures': [],
        'paper_ids': ['P1'], 'reading_paper_ids': [], 'requirements': '【示例】重点介绍舆情分析项目中本人负责的数据清洗。', 'language': 'zh', 'attachment_ids': [],
        'target_confirmed': True, 'paper_author_confirmed': True, 'use_profile': False}, body
    expect(page.locator('select[name=saved-outreach]')).to_have_value(DRAFT)
    expect(page.get_by_role('link', name='在材料库编辑')).to_have_attribute('href', f'/materials?document={DRAFT}')
    # Opting into personal facts is explicit and uses the latest confirmed revision.
    page.get_by_label('使用个人画像生成草稿', exact=True).check()
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith(f'/mentor-outreach/jobs/{OUT_JOB}/drafts')):
        generate.click()
    kind, with_profile = posts[-1]
    assert kind == 'draft' and with_profile['use_profile'] is True and with_profile['profile_revision'] == 2
    assert {k: v for k, v in with_profile.items() if k not in ('request_id', 'use_profile', 'profile_revision')} == {
        k: v for k, v in body.items() if k not in ('request_id', 'use_profile', 'profile_revision')}

    page.get_by_label('不使用论文依据', exact=True).check()
    expect(confirm_author).to_have_count(0)
    expect(generate).to_be_enabled()
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/drafts')):
        generate.click()
    kind, without_paper = posts[-1]
    assert kind == 'draft' and without_paper['paper_ids'] == without_paper['reading_paper_ids'] == []
    assert not without_paper['paper_author_confirmed']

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
    jobs[OUT_OLD].update(status='partial', papers=[])
    page.goto(f'{SITE}/mentor-outreach?job={OUT_OLD}')
    expect(page.get_by_text('没有找到论文依据。')).to_be_visible()
    expect(generate).to_be_disabled()
    page.get_by_label('已核对导师姓名、院校和公开身份').check()
    expect(confirm_author).to_have_count(0)
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith('/drafts')):
        generate.click()
    kind, empty_record_draft = posts[-1]
    assert kind == 'draft' and empty_record_draft['paper_ids'] == empty_record_draft['reading_paper_ids'] == []
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'{width}px outreach: PASS', flush=True)


def verify_saved_links_ownership(browser, width):
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')
    target = CANDIDATES[1]
    identity = {'name': target['name'], 'school': target['school'], 'department': target['department']}
    other_identity = {'name': '【示例】改名后', 'school': target['school'], 'department': target['department']}
    url_a, url_b = 'https://synthetic.edu.cn/paper/a', 'https://synthetic.edu.cn/project/b'
    note_a = {'id': 'n1', 'kind': 'paper', 'text': '【示例】当前身份记录的论文', 'source': url_a, 'period': '2024'}
    note_b = {'id': 'n2', 'kind': 'project', 'text': '【示例】另一身份记录的项目', 'source': url_b, 'period': '2025'}

    def intent(revision, who, notes):
        return {'id': INTENT, 'revision': revision, 'origin': 'manual', 'homepage': '', 'match_question': '',
                'created_at': EARLIER, 'updated_at': EARLIER, 'target': target,
                'preferences': {'archived': False, 'personal_info': {**who, 'research_notes': notes}}}

    versions = [intent(1, identity, [note_a]), intent(2, other_identity, [note_b]), intent(3, identity, [note_a, note_b])]
    current = versions[-1]
    mode = {'versions': 'ready'}

    def routes(method, path, query, body):
        if path == '/mentor-outreach/capabilities':
            return {'ready': True, 'note': ''}
        if path == '/mentor-intents':
            return {'items': [current], 'total': 1, 'active': 1, 'archived': 0}
        if path == '/profile-intake':
            return {'draft': None, 'latest': {'profile_revision': 2}, 'revisions': []}
        if path == '/mentor-outreach/jobs':
            return []
        if path == '/materials/files':
            return []
        return None

    seen = fixture(page, routes)

    def versions_route(route):
        if route.request.method != 'GET':
            return route.fallback()
        if mode['versions'] == 'error':
            return route.fulfill(status=503, json={'detail': '暂时不可用'})
        return route.fulfill(json=versions)

    page.route(f'**/web-api/mentor-intents/{INTENT}/versions', versions_route)
    page.goto(f'{SITE}/mentor-outreach?intent={INTENT}')
    urls = page.locator('textarea[name=paper-urls]')
    expect(page.get_by_role('button', name='核对论文链接')).to_be_visible()
    expect(page.get_by_role('button', name='核对项目链接')).to_have_count(0)
    page.get_by_role('button', name='核对论文链接').click()
    expect(urls).to_have_value(url_a)
    expect(page.get_by_role('button', name='已选论文链接')).to_be_visible()
    # A stale link selected under another identity is removed once history confirms ownership.
    urls.fill(url_b)
    expect(urls).to_have_value('')
    urls.fill(f'{url_a}\n{url_b}')
    expect(urls).to_have_value(url_a)

    mode['versions'] = 'error'
    page.goto(f'{SITE}/mentor-outreach?intent={INTENT}')
    research = page.locator('.outreach-research')
    expect(research.get_by_role('status')).to_contain_text('暂时无法读取历史版本，已隐藏自存资料链接。')
    expect(research.get_by_role('button', name='核对论文链接')).to_have_count(0)
    expect(research.get_by_role('button', name='核对项目链接')).to_have_count(0)
    mode['versions'] = 'ready'
    research.get_by_role('button', name='重试').click()
    expect(research.get_by_role('button', name='核对论文链接')).to_be_visible()
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'{width}px saved links ownership: PASS', flush=True)


IDENTITY_JOB = 'e0000000-0000-4000-8000-000000000009'


def verify_identity_changed_projects(browser, width):
    page = browser.new_page(viewport={'width': width, 'height': 900}, locale='zh-CN')
    project = {'title': '【示例】新检索项目', 'period': '2025', 'fit_note': '',
               'evidence': {'source_id': 'S1', 'quote': '【示例】新项目原文'}}
    source = {'id': 'S1', 'url': 'https://synthetic.edu.cn/project/new', 'title': '【示例】项目页',
              'fetched_at': NOW, 'text_truncated': False, 'sha256': '0' * 64}
    snapshot = {'contact_email': '', 'identity_changed': True, 'matches': [],
                'my_reason': '【示例】旧判断不应显示', 'research': '【示例】旧研究方向不应显示',
                'notes': [{'id': 'old1', 'kind': 'project', 'text': '【示例】旧笔记不应显示',
                           'source': 'https://synthetic.edu.cn/old', 'period': '2024'}], 'revision': 1}
    job = outreach_job(IDENTITY_JOB, 1, NOW, status='succeeded', stage='complete', papers=[],
                       projects=[project], sources=[source], intent_snapshot=snapshot)
    posts = []
    document = {'id': DRAFT, 'kind': 'outreach', 'title': '【示例】改名后的草稿', 'revision': 1, 'reviewed': False,
                'body': '【示例】草稿正文', 'missing_information': [], 'requirements': '', 'language': 'zh',
                'generation_version': 'fixture', 'created_at': NOW, 'updated_at': NOW}

    def routes(method, path, query, body):
        if path == '/mentor-outreach/capabilities':
            return {'ready': True, 'note': ''}
        if path in ('/mentor-intents', '/mentor-outreach/jobs'):
            return [] if path.endswith('jobs') else {'items': [], 'total': 0, 'active': 0, 'archived': 0}
        if path == '/profile-intake':
            return {'draft': None, 'latest': {'profile_revision': 2}, 'revisions': []}
        if path == '/materials/files':
            return []
        if path == '/applications/projects':
            return {'items': [], 'total': 0, 'limit': 30, 'offset': 0}
        if path == f'/mentor-outreach/jobs/{IDENTITY_JOB}' and method == 'GET':
            return job
        if path == f'/mentor-outreach/jobs/{IDENTITY_JOB}/drafts' and method == 'GET':
            return []
        if path == f'/mentor-outreach/jobs/{IDENTITY_JOB}/drafts' and method == 'POST':
            posts.append(body)
            return document
        if path == f'/materials/documents/{DRAFT}':
            return document
        return None

    seen = fixture(page, routes)
    page.goto(f'{SITE}/mentor-outreach?job={IDENTITY_JOB}')
    research = page.locator('.outreach-research')
    expect(research.get_by_role('status')).to_have_text('导师身份已变更，原有的匹配记录与自存资料已隔离。')
    expect(research).not_to_contain_text('旧判断不应显示')
    expect(research).not_to_contain_text('旧研究方向不应显示')
    expect(research).not_to_contain_text('旧笔记不应显示')
    expect(research).to_contain_text('【示例】新检索项目')
    research.get_by_text('项目原文', exact=True).click()
    expect(research).to_contain_text('【示例】新项目原文')
    expect(research.get_by_role('link', name='查看公开来源')).to_be_visible()
    expect(research.get_by_role('link', name='查看公开来源')).to_have_attribute('href', source['url'])
    project_box = research.get_by_role('checkbox')
    expect(project_box).to_have_count(1)
    confirm = page.get_by_label('已核对导师姓名、院校和公开身份')
    expect(confirm).not_to_be_checked()
    confirm.check()
    project_box.check()
    expect(confirm).not_to_be_checked()
    confirm.check()
    with page.expect_response(lambda r: r.request.method == 'POST' and r.url.endswith(f'/mentor-outreach/jobs/{IDENTITY_JOB}/drafts')):
        page.get_by_role('button', name='生成联系草稿').click()
    signature = json.dumps(['【示例】新检索项目', '2025', 'S1', '【示例】新项目原文'], ensure_ascii=False, separators=(',', ':'))
    assert posts and posts[-1]['project_ids'] == [0] and posts[-1]['project_signatures'] == [signature], posts[-1:]
    # Without newly retrieved projects the isolation notice still appears.
    job['projects'] = []
    page.reload()
    research = page.locator('.outreach-research')
    expect(research.get_by_role('status')).to_have_text('导师身份已变更，原有的匹配记录与自存资料已隔离。')
    expect(research.get_by_role('checkbox')).to_have_count(0)
    assert not seen['unexpected'], seen['unexpected']
    page.context.close()
    print(f'{width}px identity changed projects: PASS', flush=True)


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE') or pw.chromium.executable_path)
        for width in (1440, 390):
            verify_reading_redirect(browser, width)
            verify_outreach(browser, width)
            verify_saved_links_ownership(browser, width)
            verify_identity_changed_projects(browser, width)
        browser.close()
