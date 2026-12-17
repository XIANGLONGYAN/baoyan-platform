"""Exercise a production bundle without calling a live API or opening external links."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

DIST = Path(os.getenv('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1] / 'dist'))
SITE = 'http://localhost:5173'
ROOT = '/web-api/information-search/workflow'


OFFICIAL_HINTS = {
    'restart_school': '本轮未开始。换学校请在新搜索中写明学校和学院。',
    'separate_person_direction': '本轮未开始。请先输入学校、学院和老师姓名，查询研究方向。',
    'separate_intake_direction': '本轮未开始。请分别查询该年招生通知和导师研究方向。',
    'official_read_incomplete': '官网资料暂时没能读完，请稍后重试。',
    'official_column_only': '通知正文暂时无法读取，可到学校招生栏目查看。',
    'no_matching_direction': '已读取的官网资料里没有找到符合这一方向的导师。可以换个关键词再试。',
}


RESTARTS = {
    'college_change': ('只看官网，南京大学计算机学院2027推免', '改成浙江大学的呢？',
                       'restart_school', '只看官网，浙江大学计算机学院2027年推免'),
    'other_year': ('只看官网，厦门大学能源学院2027年推免报名通知', '去年的报名条件是什么？',
                   'specify_intake', '只看官网，厦门大学能源学院2026年推免报名条件'),
    'two_colleges': ('南京大学计算机学院2027推免', '换成浙江大学或者复旦大学？', 'restart_school', None),
    'restricted': ('南京大学计算机学院2027推免只看博士', '去年报名条件呢？', 'specify_intake', None),
}


def run(browser, width, case):
    ctx = browser.new_context(viewport=dict(width=width, height=820), service_workers='block')
    page = ctx.new_page()
    errors, held, started = [], [], []
    page.on('pageerror', lambda e: errors.append(str(e)))
    initial = dict(task_id='task', turn_id='first', state='searching', initial_question='示例大学材料学院',
                   scope_version=1, platform_status={}, cards=[], answer_blocks=[], questions=[],
                   recovery_tasks=[], can_continue=False, has_more=False)
    if case == 'links':
        initial.update(state='completed', xhs_search_mode='diandian', diandian_reports=[
            dict(status='ready', references=[dict(url='https://www.xiaohongshu.com/explore/sample',
                                                read_status='source_link', title='小红书点点：材料研究组')])])
    if case == 'empty':
        initial.update(state='completed', xhs_search_mode='diandian', diandian_reports=[
            dict(status='ready', references=[])])
    if case == 'checked':
        initial.update(state='completed', checked_source_links=[
            dict(url='https://www.example.edu.cn/news', title='小红书点点：材料研究组')])
    if case == 'failed':
        initial.update(state='completed', answer_blocks=[dict(text='之前的结果', citations=[])])
    if case in RESTARTS:
        initial.update(state='completed', initial_question=RESTARTS[case][0],
                       answer_blocks=[dict(text='之前的结果', citations=[])])
    if case == 'xhs_links_only':
        initial.update(state='completed', platform_status={'xiaohongshu':'partial'},
                       platform_reasons={'xiaohongshu':'assessment_unavailable','model':'quota_unavailable'},
                       answer_blocks=[dict(text='此前的官网结果', citations=[])],
                       xhs_search_mode='diandian', diandian_reports=[dict(status='ready', references=[
                           dict(url='https://www.xiaohongshu.com/explore/sample', read_status='source_link', title='面试细节'),
                           dict(url='https://www.xiaohongshu.com/explore/second', read_status='source_link', title='点点所引笔记'),
                           dict(url='https://www.xiaohongshu.com/explore/third', read_status='source_link', title='点点的回答：笔试安排')])])
    if case == 'article_unassessed':
        initial.update(state='completed', platform_status={'wechat':'partial'},
                       platform_reasons={'wechat':'assessment_unavailable','model':'quota_unavailable'},
                       checked_source_links=[dict(url='https://mp.weixin.qq.com/s/abc', title='公众号文章'),
                                             *(dict(url=f'https://mp.weixin.qq.com/s/abc{n}', title=f'文章{n}')
                                               for n in range(2,7))],
                       answer_blocks=[dict(text='之前的结果', citations=[])])
    if case == 'partial_actions':
        initial.update(state='completed', platform_status={'wechat':'unavailable','xiaohongshu':'unavailable'},
                       platform_reasons={'wechat':'verification_required','xiaohongshu':'interrupted','model':'quota_unavailable'},
                       wechat_verification={'url':'https://mp.weixin.qq.com/s/abc','token':'a'*32})
    if case in ('model_down', 'originals', 'wrong_intake', 'no_checklist', 'no_more'):
        initial.update(state='failed', platform_reasons={'model': 'quota_unavailable'})
    if case in OFFICIAL_HINTS:
        initial.update(state='failed', platform_reasons={'model': 'quota_unavailable', 'official': case})
    if case == 'official_column_only':
        initial.update(checked_source_links=[dict(url='https://gs.gzu.edu.cn/sszs/list.htm', title='贵州大学招生栏目')])
    if case == 'no_more':
        initial['platform_reasons']['official'] = 'no_additional_originals'
    if case in ('wrong_intake', 'no_checklist'):
        initial['platform_reasons']['official'] = 'specify_intake' if case == 'wrong_intake' else 'no_application_checklist'
    if case == 'originals':
        initial.update(state='completed', cards=[dict(
            platform='official', doc_id='official1', title='推免工作实施细则',
            url='https://cs.example.edu.cn/notice.htm', summary='报名须提交材料清单。\n…\n1.申请表\n2.加盖公章的成绩单',
            read_text='报名须提交材料清单。', retrieval_method='official_reader')])
    if case == 'reading':
        initial.update(state='completed', cards=[dict(
            doc_id='d1', title='已核对的文章', platform='wechat', url='https://mp.weixin.qq.com/s/example',
            summary='文章要点', read_text='已经读取的正文')])
    if case in ('dialog', 'confirmed', 'confirm_poll', 'switch_task', 'switch_owner', 'close'):
        initial.update(state='awaiting_user', questions=[dict(
            field='goals.g1.focus', question='请确认方向', options=['材料'], can_skip=False)])
    views = {'first': initial, 'next': dict(initial, task_id='another', turn_id='next', state='searching', questions=[])}
    confirms, owner = [], ['alice']

    def serve(route):
        req = route.request
        p = urlsplit(req.url).path
        if not req.url.startswith(SITE+'/'):
            return route.abort()
        if p.endswith('/auth/me'):
            return route.fulfill(json=dict(id=owner[0], email=owner[0]+'@example.org', is_verified=True, is_active=True))
        if p == ROOT+'/turns':
            payload = req.post_data_json
            started.append(payload)
            turn = payload['turn_id']
            views[turn] = dict(initial, state='completed', task_id=payload['task_id'], turn_id=turn,
                               questions=[], answer_blocks=[dict(text='新搜索完成', citations=[])])
            if case == 'failed' and len(started) == 1:
                views[turn].update(state='searching', answer_blocks=[])
            if case in RESTARTS and len(started) == 1:
                views[turn].update(state='failed', answer_blocks=[], platform_reasons={
                    'model': 'quota_unavailable', 'official': RESTARTS[case][2]})
            return route.fulfill(json=views[turn])
        if p.startswith(ROOT+'/tasks/'):
            if p.endswith('/confirm'):
                initial.update(state='searching', questions=[])
                if case == 'confirmed':
                    return route.fulfill(json=initial)
                confirms.append(route)
                return
            if p.endswith('/steer'):
                key = req.post_data_json['turn_id']
                views[key] = dict(initial, turn_id=key, state='failed', answer_blocks=[])
                return route.fulfill(json=views[key])
            if req.method == 'DELETE':
                held.append(route)
                return
            if case == 'stale' and p.endswith('/first'):
                return route.fulfill(status=404, json=dict(detail=dict(code='SEARCH_TURN_NOT_FOUND')))
            return route.fulfill(json=views[p.split('/')[-1]])
        if p.startswith('/web-api/'):
            return route.fulfill(json=[])
        return route.fulfill(path=DIST / (p.lstrip('/') if p.startswith('/assets/') else 'index.html'))

    ctx.route('**/*', serve)
    page.goto(SITE+'/research?task=task&turn=first')
    page.set_default_timeout(2400)
    button = lambda name: page.get_by_role('button', name=name, exact=True)
    try:
        if case == 'xhs_links_only':
            expect(page.get_by_text('小红书 · 已找到来源链接，暂未纳入总结')).to_be_visible()
            expect(page.get_by_text('此前的官网结果')).to_be_visible()
            expect(page.get_by_role('link', name='面试细节')).to_be_visible()
            expect(page.get_by_role('link', name='小红书笔记')).to_have_attribute(
                'href', 'https://www.xiaohongshu.com/explore/second')
            expect(page.get_by_role('link', name='小红书的回答：笔试安排')).to_be_visible()
        if case == 'article_unassessed':
            expect(page.get_by_text('已读取微信原文，暂未纳入总结。')).to_be_visible()
            expect(page.get_by_role('link', name='公众号文章')).to_have_attribute('href','https://mp.weixin.qq.com/s/abc')
            expect(page.get_by_text('之前的结果')).to_be_visible()
            nav=page.get_by_role('navigation',name='已读取的原文')
            expect(nav.get_by_role('link')).to_have_count(3)
            nav.get_by_text('其余 3 条').click()
            expect(nav.get_by_role('link')).to_have_count(6)
            expect(nav.get_by_role('link', name='文章6')).to_have_attribute('href','https://mp.weixin.qq.com/s/abc6')
            expect(button('返回后，继续搜索')).to_have_count(0)
        if case == 'partial_actions':
            expect(button('返回后，继续搜索')).to_be_visible()
            expect(page.get_by_text('小红书 · 本轮检索中断')).to_be_visible()
            expect(page.get_by_text('本次没有找到符合要求的可读资料。')).to_have_count(0)
        if case in RESTARTS:
            source, follow, reason, proposal = RESTARTS[case]
            prompt = page.locator('#workflow-question')
            expect(prompt).to_have_value(source)
            button('我想追问').click()
            draft = page.get_by_label('追问内容')
            draft.fill(follow)
            button('发送追问').click()
            expect(draft).to_be_visible()
            expect(page.get_by_text('之前的结果')).to_be_visible()
            group = page.get_by_role('group', name='新搜索建议')
            if proposal:
                expect(button(proposal)).to_be_visible()
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                draft.fill(follow + '另外加一个要求')
                expect(group).to_have_count(0)
                draft.fill(follow)
                prompt.fill('新草稿')
                expect(group).to_have_count(0)
                prompt.fill(source)
                ctx.set_offline(True)
                button(proposal).click()
                expect(page.get_by_text('提交时未联网', exact=False)).to_be_visible()
                expect(prompt).to_have_value(source)
                ctx.set_offline(False)
                assert len(started) == 1
                button(proposal).click()
                expect(page.get_by_text('新搜索完成')).to_be_visible()
                expect(prompt).to_have_value(proposal)
                expect(group).to_have_count(0)
                assert len(started) == 2 and started[-1]['question'] == proposal
                assert started[-1]['task_id'] != 'task' and started[-1]['expected_scope_version'] == 0
                assert started[-1]['displayed_turn_id'] is None and not started[-1]['displayed_doc_ids']
            else:
                expect(page.get_by_role('alert')).to_contain_text(
                    OFFICIAL_HINTS.get(reason, '请在新搜索中写明招生年份。'))
                expect(group).to_have_count(0)
                assert len(started) == 1
        if case == 'wrong_intake':
            expect(page.get_by_text('请在新搜索中写明招生年份。')).to_be_visible()
        if case == 'no_more':
            expect(page.get_by_text('这次没有读到新的官网资料。')).to_be_visible()
            expect(page.get_by_text('搜索服务暂时不可用', exact=False)).to_have_count(0)
        if case in OFFICIAL_HINTS:
            expect(page.get_by_role('alert')).to_contain_text(OFFICIAL_HINTS[case])
            expect(page.get_by_text('搜索服务暂时不可用', exact=False)).to_have_count(0)
        if case == 'official_column_only':
            nav = page.get_by_role('navigation', name='学校官网')
            link = nav.get_by_role('link', name='贵州大学招生栏目')
            expect(link).to_have_attribute('href', 'https://gs.gzu.edu.cn/sszs/list.htm')
            expect(link).to_have_attribute('target', '_blank')
            expect(page.get_by_text('已核对的原文', exact=True)).to_have_count(0)
        if case == 'no_checklist':
            expect(page.get_by_text('已读资料里没找到申请材料清单。请查看同年招生简章或申请通知。')).to_be_visible()
        if case == 'model_down':
            expect(page.get_by_text('搜索服务暂时不可用，请稍后重试。')).to_be_visible()
            expect(page.get_by_text('请调整问题', exact=False)).to_have_count(0)
            expect(button('开始搜索')).to_be_enabled()
        if case == 'originals':
            expect(page.get_by_text('已找到原文，暂时无法生成总结。')).to_be_visible()
            expect(button('展开摘录')).to_have_attribute('aria-expanded', 'false')
            button('展开摘录').click()
            expect(button('收起摘录')).to_have_attribute('aria-expanded', 'true')
            expect(page.locator('.excerpt-full')).to_contain_text('加盖公章的成绩单')
            button('收起摘录').click()
            expect(button('展开摘录')).to_be_visible()
            for label in ('推免工作实施细则', '查看原文'):
                links = page.get_by_role('link', name=label, exact=True)
                expect(links.first).to_be_visible()
                for link in links.all():
                    expect(link).to_have_attribute('href', 'https://cs.example.edu.cn/notice.htm')
            assert 'quota_unavailable' not in page.locator('body').inner_text()
            assert '本次没有找到' not in page.locator('body').inner_text()
        if case == 'reading':
            button('阅读正文').click()
            expect(page.get_by_text('已经读取的正文')).to_be_visible()
            page.get_by_role('dialog').get_by_role('button', name='关闭').click()
            expect(page.get_by_role('dialog')).to_have_count(0)
            page.wait_for_timeout(180)
            assert not held, 'closing an article cancelled a search'
        if case == 'close':
            with page.expect_request(lambda r: r.method == 'DELETE'):
                page.get_by_role('dialog').get_by_role('button', name='关闭').click()
            assert len(held) == 1
            held.pop().fulfill(status=404, json=dict(detail=dict(code='SEARCH_TURN_NOT_FOUND')))
            button('返回编辑问题').click()
            expect(page.get_by_role('dialog')).to_have_count(0)
            expect(page.locator('#workflow-question')).to_be_enabled()
        if case in ('confirmed', 'confirm_poll', 'switch_task', 'switch_owner'):
            expect(page.get_by_role('dialog')).to_be_visible()
            page.wait_for_timeout(120)
            assert not held, 'showing the confirmation dialog sent DELETE'
            with page.expect_request('**/confirm'):
                button('确认并搜索').click()
            if case == 'switch_task':
                page.evaluate('''() => {
                    history.pushState({},'', '/research?task=another&turn=next');
                    dispatchEvent(new PopStateEvent('popstate'));
                }''')
            if case == 'switch_owner':
                owner[0] = 'bob'
                initial.update(state='completed', answer_blocks=[dict(text='另一账号的结果', citations=[])])
                with page.expect_request('**/auth/me'):
                    page.evaluate("window.dispatchEvent(new Event('baoyan:session-changed'))")
                expect(page.get_by_text('另一账号的结果')).to_be_visible()
            else:
                expect(page.get_by_role('progressbar')).to_be_visible()
            expect(page.get_by_role('dialog')).to_have_count(0)
            if confirms:
                confirms.pop().fulfill(json=dict(initial, state='searching', answer_blocks=[]))
            page.wait_for_timeout(240)
            assert not held, 'automatic dialog dismissal sent DELETE: '+str([r.request.url for r in held])
            if case == 'switch_task':
                assert 'task=another' in page.url
            if case == 'switch_owner':
                expect(page.get_by_text('另一账号的结果')).to_be_visible()
        if case == 'links':
            expect(page.get_by_text('已找到原文链接，点击标题查看。')).to_be_visible()
            expect(page.get_by_role('link', name='小红书：材料研究组')).to_be_visible()
        if case == 'empty':
            expect(page.get_by_text('本次没有找到符合要求的可读资料。')).to_be_visible()
        if case == 'checked':
            expect(page.get_by_role('link', name='小红书：材料研究组')).to_be_visible()
        if case in ('stale', 'cancel', 'dialog'):
            if case != 'stale':
                with page.expect_request(lambda r: r.method == 'DELETE'):
                    button('返回修改' if case == 'dialog' else '取消本次搜索').click()
                expect(button('正在取消…')).to_be_disabled()
                held.pop().fulfill(status=404, json=dict(detail=dict(code='SEARCH_TURN_NOT_FOUND')))
            button('返回编辑问题').click()
            field = page.locator('#workflow-question')
            expect(field).to_be_enabled()
            if case != 'stale':
                expect(field).to_have_value('示例大学材料学院')
            field.fill('另一所大学')
            button('开始搜索').click()
            expect(page.get_by_text('新搜索完成')).to_be_visible()
            assert started[-1]['task_id'] != 'task' and started[-1]['expected_scope_version'] == 0
        if case in ('focus', 'finish'):
            button('我想追问').click()
            guidance = page.get_by_role('textbox', name='补充搜索要求')
            expect(guidance).to_be_focused()
            guidance.fill('只看研究方向')
            if case == 'finish':
                with page.expect_request(lambda r: r.method == 'DELETE'):
                    button('取消本次搜索').click()
                initial.update(state='completed', answer_blocks=[dict(text='取消时恰好完成', citations=[])])
                held.pop().fulfill(status=204)
                expect(page.get_by_text('取消时恰好完成')).to_be_visible()
                expect(page.get_by_label('追问内容')).to_have_value('只看研究方向')
        if case == 'failed':
            button('我想追问').click()
            followup = page.get_by_label('追问内容')
            followup.fill('找电化学方向')
            button('发送追问').click()
            page.get_by_role('textbox', name='补充搜索要求').fill('只要近三年的论文')
            button('发送引导').click()
            expect(followup).to_have_value('只要近三年的论文')
            expect(page.get_by_text('之前的结果')).to_be_visible()
            button('发送追问').click()
            expect(page.get_by_text('新搜索完成')).to_be_visible()
            assert started[-1]['question'] == '只要近三年的论文'
        assert not errors, errors
        assert '点点' not in page.locator('body').inner_text()
        assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
    finally:
        ctx.close()


if __name__ == '__main__':
    expect.set_options(timeout=2800)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE'), headless=True)
        failures = []
        for width in (1366, 375):
            for case in ('empty', 'links', 'checked', 'stale', 'cancel', 'dialog', 'failed', 'focus', 'finish',
                         'reading', 'close', 'confirmed', 'confirm_poll', 'switch_task', 'switch_owner',
                         'model_down', 'originals', 'article_unassessed', 'partial_actions', 'xhs_links_only',
                         'wrong_intake', 'no_checklist', 'no_more', *OFFICIAL_HINTS, *RESTARTS):
                try:
                    run(browser, width, case)
                    print('PASS', case, width, flush=True)
                except Exception as e:
                    print('FAIL', case, width, str(e)[:160], flush=True)
                    failures.append((case, width))
        browser.close()
        assert not failures, failures
