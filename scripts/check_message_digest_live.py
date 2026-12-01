"""Check the persistent local workspace against its real configured source API.

Does not mock upstream, create subscriptions, or change external account state.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

import httpx
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]
PRIVATE = ROOT / 'var/message-digest-local'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--origin', default='http://127.0.0.1:18180')
    parser.add_argument('--query', action='append')
    args = parser.parse_args()
    login = json.loads((PRIVATE / 'login.json').read_text(encoding='utf-8'))
    output = PRIVATE / 'live-proof'
    output.mkdir(exist_ok=True)
    report = {'checked_at': datetime.now(timezone.utc).isoformat(), 'upstream': 'real', 'queries': []}
    headers = {'Origin': args.origin, 'X-Workspace-Client': 'web'}
    with httpx.Client(base_url=args.origin, headers=headers, timeout=90, trust_env=False) as client:
        response = client.post('/web-api/auth/login', data={
            'username': login['email'], 'password': login['password']})
        response.raise_for_status()
        status = client.get('/web-api/information-search/wechat-provider/status')
        status.raise_for_status()
        report['provider_status'] = status.json()
        for query in args.query or ['天津大学研究生招生']:
            response = client.post('/web-api/information-search/wechat-provider/discover', json={'query': query})
            body = response.json()
            report['queries'].append({'query': query, 'status': response.status_code,
                'candidates': len(body.get('candidates', [])), 'code': body.get('detail', {}).get('code'),
                'warning': body.get('warning')})
        cookies = [{'name': c.name, 'value': c.value, 'domain': '127.0.0.1', 'path': c.path}
                   for c in client.cookies.jar]
        with sync_playwright() as p:
            browser = p.chromium.launch(channel='chrome', headless=True)
            for width in (1440, 375):
                context = browser.new_context(viewport={'width': width, 'height': 1000})
                context.add_cookies(cookies)
                page = context.new_page()
                page.goto(args.origin + '/research/messages')
                page.get_by_role('heading', name='消息速递', exact=True).wait_for()
                page.wait_for_load_state('networkidle')
                page.screenshot(path=str(output / f'{width}-main.png'), full_page=True)
                report[f'{width}_overflow'] = page.evaluate('document.documentElement.scrollWidth > innerWidth')
                context.close()
            browser.close()
    report['result'] = ('layout_failed' if any(report[f'{w}_overflow'] for w in (1440, 375)) else
        'source_authorization_required' if any(
        q['code'] == 'WERSS_AUTH_REQUIRED' for q in report['queries']) else
        'source_error' if any(q['status'] != 200 for q in report['queries']) else
        'search_partial' if any(q['warning'] for q in report['queries']) else
        'search_returned_no_candidates' if any(q['candidates'] == 0 for q in report['queries']) else 'search_verified')
    (output / 'report.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['result'] == 'search_verified' else 2


if __name__ == '__main__':
    sys.exit(main())
