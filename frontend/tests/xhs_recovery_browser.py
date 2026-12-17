"""Mock every request. Never open a real platform or use a signed-in profile."""
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright

dist = Path(os.environ.get('WORKFLOW_TEST_DIST', Path(__file__).resolve().parents[1]/'dist'))
origin = 'http://localhost:5173'
url = origin+'/research?task=task&turn=turn'
login_path = '/web-api/local-preview/diandian/authorize'
path = '/web-api/information-search/workflow/tasks/task/turns/turn'


def run(browser, width):
    context = browser.new_context(viewport=dict(width=width,height=950), service_workers='block')
    page = context.new_page()
    errors, opened, retried, probes = [], [], [], []
    page.on('pageerror', lambda error:errors.append(str(error)))
    report = dict(goal_id='g1', question='本轮', status='unavailable', authorization_url=login_path,
                  reason='DIANDIAN_LOGIN_REQUIRED', answer='', references=[])
    view = dict(state='completed', initial_question='示例大学', scope_version=1, task_id='task', turn_id='turn',
                cards=[], questions=[], platform_status={'xiaohongshu':'unavailable'}, xhs_search_mode='diandian',
                answer_blocks=[dict(text='其他来源仍保留', citations=[])], diandian_reports=[report])
    connection = dict(xhs_local_login=True, xhs_window_open=False, xhs_window_confirmed=False)

    def serve(route):
        req = route.request
        assert req.url.startswith(origin+'/')
        p = urlsplit(req.url).path
        if p.endswith('/auth/me'):
            data = dict(id='alice', email='alice@example.org', is_verified=True, is_active=True)
        elif p.endswith('/xhs/capabilities'):
            data = dict(collection_enabled=True, model_configured=True,
                        default_model='deepseek-flash', model_options=['deepseek-flash'])
        elif p.endswith('/xhs/connection/status'):
            data = dict(status='not_logged_in')
        elif p == path:
            data = view
        elif p == path+'/diandian/retry':
            assert req.method == 'POST' and req.headers['x-workspace-user'] == 'alice'
            retried.append(req.url)
            report.update(status='ready', reason='', answer='原始回答不应展开',
                          references=[dict(url='https://example.org/source', title='点点：原文标题')])
            view.update(answer_blocks=[dict(text='参考点点给出的信息，本轮综合意见。', citations=[])],
                        platform_status=dict(xiaohongshu='completed'))
            data = view
        elif p == login_path:
            assert req.method=='POST' and req.headers['x-workspace-user']=='alice'
            opened.append(p)
            data = dict(status='opened')
        elif p.endswith('/platform-capabilities'):
            probes.append(p)
            data = connection
        elif p.startswith('/web-api/'):
            data = []
        else:
            return route.fulfill(path=dist/(p.lstrip('/') if p.startswith('/assets/') else 'index.html'))
        route.fulfill(json=data)

    context.route('**/*', serve)
    page.goto(url)
    button = page.get_by_role('button', name='登录小红书', exact=True)
    expect(button).to_be_visible()
    assert not opened
    button.click()
    expect(page.get_by_text('窗口已关闭，尚未确认登录。', exact=True)).to_be_visible(timeout=4000)
    expect(button).to_be_enabled()
    assert not retried and len(opened) == 1
    connection.update(xhs_window_open=True, xhs_window_confirmed=True)
    button.click()
    expect(page.get_by_text('本轮综合意见。', exact=False)).to_be_visible(timeout=5000)
    expect(page.get_by_role('link', name='小红书：原文标题')).to_be_visible()
    assert '点点' not in page.locator('body').inner_text()
    assert len(retried)==1 and len(opened)==2
    page.get_by_role('button', name='平台连接', exact=True).click()
    dialog=page.get_by_role('dialog')
    expect(dialog.get_by_text('本人已登录', exact=True)).to_be_visible()
    connection.update(xhs_window_confirmed=False)
    expect(dialog.get_by_text('本人未登录', exact=True)).to_be_visible(timeout=8500)
    report.update(status='unavailable', reason='DIANDIAN_REFERENCES_MISSING', references=[], answer='')
    view.update(platform_status=dict(xiaohongshu='unavailable'),
                answer_blocks=[dict(text='其他来源仍保留', citations=[])])
    page.reload()
    expect(page.get_by_text('其他来源仍保留', exact=True)).to_be_visible()
    expect(page.get_by_text('小红书结果缺少可核对的原文链接。', exact=True)).to_be_visible()
    expect(page.get_by_role('button', name='重试本轮', exact=True)).to_be_enabled()
    assert len(retried)==1 and len(opened)==2 and not errors, errors
    report.update(reason='DIANDIAN_NETWORK_RESTRICTED')
    page.reload()
    expect(page.get_by_text('其他来源仍保留', exact=True)).to_be_visible()
    recovery = page.get_by_role('region', name='小红书连接')
    expect(recovery.get_by_text('小红书限制了当前网络，请稍后重试。', exact=True)).to_be_visible()
    expect(recovery.get_by_role('button', name='登录小红书')).to_have_count(0)
    assert len(retried)==1 and len(opened)==2
    recovery.get_by_role('button', name='重试本轮', exact=True).click()
    expect(page.get_by_text('本轮综合意见。', exact=False)).to_be_visible()
    assert len(retried)==2 and len(opened)==2 and not errors, errors
    assert '点点' not in page.locator('body').inner_text()
    print(width, 'passed', len(opened), 'opens', len(retried), 'retries', len(probes), 'probes')
    context.close()


if __name__ == '__main__':
    with sync_playwright() as pw:
        browser=pw.chromium.launch(executable_path=os.environ.get('BAOYAN_CHROMIUM_EXECUTABLE'),headless=True)
        for width in (1366, 375):
            run(browser, width)
        browser.close()
