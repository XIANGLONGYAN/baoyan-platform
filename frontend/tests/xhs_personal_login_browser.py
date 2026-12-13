"""Built login UI: stalled transport, offline scheduling, recovery and owner boundaries.

All accounts and responses are fixtures. No personal browser or XHS request is used.
"""
import json
import os
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import Error, expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
DIST = Path(os.getenv('WORKFLOW_TEST_DIST', ROOT / 'frontend/dist'))
PROOF = ROOT / 'var/xhs-personal-login'
SITE = 'http://localhost:5173'
PNG = 'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+iZXsAAAAASUVORK5CYII='


def verify(browser, width):
    with browser.new_context(viewport={'width': width, 'height': 920}) as context:
        page = context.new_page()
        page.add_init_script("""(() => {
          const fetch = window.fetch;
          window.qrAbortProof = [];
          window.fetch = function(input, options) {
            const url = new URL(input instanceof Request ? input.url : input, location.href);
            if (url.pathname === '/web-api/xhs/connection/qr') {
              const signal = options?.signal;
              const record = {sequence: window.qrAbortProof.length + 1,
                owner: new Headers(options?.headers).get('X-Workspace-User'),
                signalPassed: signal instanceof AbortSignal, aborted: signal?.aborted ?? false};
              window.qrAbortProof.push(record);
              signal?.addEventListener('abort', () => { record.aborted = true; }, {once: true});
            }
            return fetch.apply(this, arguments);
          };
        })();""")
        owner = 'a'
        mode = 'parallel'
        statuses, codes, held, failures = [], [], [], []
        page.on('requestfailed', lambda r: failures.append(r.url))

        def serve(route):
            path = urlsplit(route.request.url).path
            if not path.startswith('/web-api/'):
                asset = DIST / path.lstrip('/')
                return route.fulfill(path=asset if asset.is_file() else DIST / 'index.html')
            path = path.removeprefix('/web-api')
            if path == '/auth/me':
                data = dict(id=owner, email=owner+'@example.org', is_verified=True, display_name='fixture')
            elif path == '/information-search/platform-capabilities':
                data = dict(zhihu_search_configured=False, xhs_collection_enabled=True)
            elif path == '/information-search/follows':
                data = dict(follows=[], accounts=[])
            elif path == '/xhs/connection/status':
                statuses.append(owner)
                if mode in ('parallel', 'status-stall', 'offline'):
                    held.append(route)
                    return
                data = dict(status='not_logged_in')
            elif path == '/xhs/connection/qr':
                codes.append(route.request.headers.get('x-workspace-user'))
                if mode not in ('parallel', 'ready'):
                    held.append(route)
                    return
                data = dict(qr_id='fixture-'+owner, image=PNG, expires_at=4102444800)
            else:
                return route.fulfill(status=404, json={})
            route.fulfill(json=data)

        def late_reply(route):
            try:
                route.fulfill(json=dict(qr_id='old', image=PNG, expires_at=4102444800))
            except Error:
                pass  # Chromium may already have discarded the aborted request.

        page.route(SITE+'/**', serve)
        page.goto(SITE+'/research/library')
        trigger = page.get_by_role('button', name='平台连接', exact=True)
        expect(trigger).to_be_visible()
        trigger.click()
        dialog = page.get_by_role('dialog', name='平台连接')
        expect(dialog.get_by_text('正在检查本人登录状态…', exact=True)).to_be_visible()
        dialog.get_by_role('button', name='获取小红书二维码', exact=True).click(timeout=3000)
        expect(dialog.get_by_role('img', name='小红书登录二维码')).to_be_visible(timeout=3000)
        assert statuses == ['a'] and codes == ['a']
        expect(dialog.get_by_text('正在检查本人登录状态…', exact=True)).to_be_visible()
        dialog.get_by_role('button', name='关闭', exact=True).click()
        statuses.clear()
        codes.clear()
        page.evaluate('window.qrAbortProof = []')

        mode = 'status-stall'
        trigger.click()
        error = dialog.get_by_text('暂时无法确认本人登录状态。', exact=True)
        expect(error).to_be_visible(timeout=18000)
        expect(dialog.get_by_role('button', name='重新检查小红书')).to_be_enabled()
        assert len(statuses) == 1
        mode = 'ready'
        dialog.get_by_role('button', name='重新检查小红书').click()
        expect(dialog.get_by_text('本人未登录', exact=True)).to_be_visible()
        dialog.get_by_role('button', name='关闭', exact=True).click()

        # An offline notification used to pause the query before its timeout existed.
        mode = 'offline'
        page.evaluate("window.dispatchEvent(new Event('offline'))")
        before = len(statuses)
        trigger.click()
        expect(error).to_be_visible(timeout=18000)
        assert len(statuses) == before + 1
        expect(dialog.get_by_role('button', name='重新检查小红书')).to_be_enabled()
        page.evaluate("window.dispatchEvent(new Event('online'))")
        mode = 'ready'
        dialog.get_by_role('button', name='重新检查小红书').click()
        expect(dialog.get_by_text('本人未登录', exact=True)).to_be_visible()

        mode = 'qr-stall'
        get_qr = dialog.get_by_role('button', name='获取小红书二维码', exact=True)
        get_qr.click()
        expect(get_qr).to_be_disabled()
        expect(dialog.get_by_text('取码未完成，请重试。')).to_be_visible(timeout=50000)
        expect(get_qr).to_be_enabled()
        assert codes == ['a']
        mode = 'ready'
        get_qr.click()
        expect(dialog.get_by_role('img', name='小红书登录二维码')).to_be_visible()
        dialog.get_by_role('button', name='关闭', exact=True).click()

        trigger.click()
        expect(dialog.get_by_text('本人未登录', exact=True)).to_be_visible()
        mode = 'close-late'
        get_qr.click()
        expect(get_qr).to_be_disabled()
        pending = held[-1]
        dialog.get_by_role('button', name='关闭', exact=True).click()
        late_reply(pending)
        trigger.click()
        expect(dialog.get_by_text('本人未登录', exact=True)).to_be_visible()
        expect(dialog.get_by_role('img', name='小红书登录二维码')).to_have_count(0)

        mode = 'owner-late'
        get_qr.click()
        expect(get_qr).to_be_disabled()
        pending = held[-1]
        owner = 'b'
        with page.expect_response(lambda r: r.url.endswith('/auth/me')):
            page.evaluate("window.dispatchEvent(new Event('focus'))")
        expect(dialog).not_to_be_visible()
        late_reply(pending)
        trigger.click()
        expect(dialog.get_by_text('本人未登录', exact=True)).to_be_visible()
        expect(dialog.get_by_role('img', name='小红书登录二维码')).to_have_count(0)
        mode = 'ready'
        get_qr.click()
        expect(dialog.get_by_role('img', name='小红书登录二维码')).to_be_visible()
        assert codes == ['a', 'a', 'a', 'a', 'b']
        abort_proof = page.evaluate('window.qrAbortProof')
        assert [item['owner'] for item in abort_proof] == codes
        assert [item['sequence'] for item in abort_proof] == [1, 2, 3, 4, 5]
        assert all(item['signalPassed'] for item in abort_proof)
        # Observe the real fetch signal, not platform-dependent network event counts.
        # Requests 1, 3 and 4 hung until timeout, dialog close and owner change.
        assert all(abort_proof[index - 1]['aborted'] for index in (1, 3, 4)), abort_proof
        assert dialog.evaluate('(element) => element.scrollWidth <= element.clientWidth')
        assert dialog.bounding_box()['width'] <= width
        page.screenshot(path=PROOF/f'{width}.png')
        for route in held:
            try:
                route.abort()
            except Error:
                pass
        return dict(width=width, qr_available_during_status_check=True, status_timeout=True, offline_recoverable=True, qr_timeout=True,
                    close_and_owner_late_reply_ignored=True, request_owners=codes,
                    abort_signals=abort_proof,
                    requestfailed_count=sum(url.endswith('/xhs/connection/qr') for url in failures))


if __name__ == '__main__':
    PROOF.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw, pw.chromium.launch(executable_path=os.getenv('BAOYAN_CHROMIUM_EXECUTABLE')) as browser:
        results = []
        for width in (1440, 375):
            results.append(verify(browser, width))
            print(json.dumps(results[-1]), flush=True)
    (PROOF/'report.json').write_text(json.dumps(results, indent=2), encoding='utf8')
    print(json.dumps(results), flush=True)
