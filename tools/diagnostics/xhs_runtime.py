"""Issue #157 diagnosis: fixed-window counts and a logged-out synthetic probe.

Never emits journal lines, exception messages, request query strings, owner IDs,
Cookie files, QR data, child environment, or private state directory names.
"""
import asyncio
from collections import Counter
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pwd
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

SINCE = '2026-12-01 13:25:00 UTC'
UNTIL = '2026-12-01 13:45:00 UTC'
ERROR_TYPES = ('TimeoutError', 'PermissionError', 'FileNotFoundError', 'ConnectorError',
               'ModuleNotFoundError', 'ConnectionRefusedError', 'Traceback')
QR_REQUEST = re.compile(r'"POST /web-api/xhs/connection/qr(?:\?[^\s"]*)? HTTP/[^\s"]+" (\d{3})\b')


def summarize_journal(text):
    # Count only known request patterns and exception classes. Raw journal data
    # can contain identifiers or upstream secrets and must never leave memory.
    return {
        'lines_inspected': len(text.splitlines()),
        'qr_http_status_counts': dict(Counter(QR_REQUEST.findall(text))),
        'known_error_counts': {name: text.count(name) for name in ERROR_TYPES if name in text},
        'qr_phase_markers_present': 'xhs_session_phase=' in text,
        'historical_qr_latency_available': False,
    }


def journals():
    result = {}
    for unit in ('yanluai-web', 'yanluai-worker', 'yanluai-xhs-sessions'):
        output = subprocess.run(['journalctl', '-u', unit, '--since', SINCE, '--until', UNTIL,
                                 '--no-pager', '-o', 'cat', '-n', '2000'],
                                capture_output=True, text=True, timeout=15)
        result[unit] = {'inspected': output.returncode == 0, **summarize_journal(output.stdout)}
    return result


def public_head(url):
    started = time.monotonic()
    try:
        # Public anonymous request only. Do not inherit cookies or proxy secrets.
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(urllib.request.Request(url, method='HEAD'), timeout=12) as response:
            return {'status': response.status, 'final_host': urlsplit(response.url).hostname,
                    'elapsed_ms': int((time.monotonic()-started)*1000)}
    except urllib.error.HTTPError as error:
        return {'status': error.code, 'elapsed_ms': int((time.monotonic()-started)*1000)}
    except Exception as error:
        return {'error_type': type(error).__name__, 'elapsed_ms': int((time.monotonic()-started)*1000)}


def service_probe():
    user = pwd.getpwnam('yanluai')
    os.initgroups(user.pw_name, user.pw_gid)
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    # Use the same socket/client/browser login check used at activation. Its fixed
    # deployment-health-check owner is released and killed by the supervisor.
    from baoyan.modules.xiaohongshu.sessions import probe_deployment
    started = time.monotonic()
    result = {'service_uid': os.geteuid(), 'probe_owner': 'deployment-health-check',
              'generated_qr': False, 'read_user_cookies': False}
    try:
        asyncio.run(asyncio.wait_for(probe_deployment(), timeout=30))
        result['collector_browser_login_check'] = 'passed'
    except Exception as error:
        result['collector_browser_login_check'] = 'failed'
        result['error_type'] = type(error).__name__
    result['collector_elapsed_ms'] = int((time.monotonic()-started)*1000)
    result['public_anonymous_heads'] = {
        'xiaohongshu': public_head('https://www.xiaohongshu.com/'),
        'ai_chat': public_head('https://www.xiaohongshu.com/ai_chat'),
    }
    result['head_probe_limit'] = 'HTTP reachability only; not authenticated browser rendering or Diandian integration'
    print(json.dumps(result, sort_keys=True), flush=True)


def main():
    if os.geteuid() != 0:
        raise SystemExit('Authorized operator required')
    if '--service-probe' in sys.argv:
        service_probe()
        return
    current = Path('/srv/yanluai/current').resolve()
    if current.parent != Path('/srv/yanluai/releases'):
        raise SystemExit('Unexpected release location')
    result = {'collected_at': datetime.now(timezone.utc).isoformat(), 'revision': current.name,
              'window_utc': [SINCE, UNTIL], 'journals': journals(),
              'raw_logs_exported': False, 'qr_requested': False}
    env = {'PATH': '/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin',
           'XHS_SESSION_SOCKET': '/run/yanluai-xhs-sessions/service.sock',
           'XDG_CACHE_HOME': '/var/lib/yanluai/xhs-mcp/cache', 'PYTHONDONTWRITEBYTECODE': '1'}
    output = subprocess.run([str(current/'backend/.venv/bin/python'), '-B', str(Path(__file__).resolve()), '--service-probe'],
                            env=env, capture_output=True, text=True, timeout=65)
    try:
        probe = json.loads(output.stdout)
    except ValueError:
        probe = {'probe_failed': True, 'exit_code': output.returncode, 'raw_output_withheld': True}
    result['runtime_probe'] = probe
    print(json.dumps(result, sort_keys=True), flush=True)


if __name__ == '__main__':
    main()
