"""Fixed incident owner inspection; never emit account identifiers or session data."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import pwd
import re
import sqlite3
import stat
import subprocess
import uuid

CURRENT = Path('/srv/yanluai/current')
CONFIG = Path('/etc/yanluai/workbench.env')
# Exact account confirmed privately by the project owner; no plaintext identity.
TARGET_EMAIL_SHA256 = '38fc7fad76c90ee84a0bd503de3d8d54ea660af364c4a79b9b40c745a73052bd'
STATUS = {'queued', 'running', 'succeeded', 'partial', 'failed', 'cancelled', 'interrupted'}
ERRORS = {'LOGIN_REQUIRED', 'VERIFICATION_REQUIRED', 'CONNECTION_FAILED', 'TASK_LIMIT_REACHED',
          'INVALID_UPSTREAM_RESPONSE', 'UPSTREAM_ERROR', 'TIMEOUT'}


def emit(**fields):
    print(json.dumps(fields, sort_keys=True), flush=True)


def readonly(path):
    if path.is_symlink() or not path.is_file():
        raise ValueError('Database unavailable')
    connection = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True, timeout=5)
    connection.execute('PRAGMA query_only=ON')
    return connection


def resolve_owner(database):
    # Only the exact privately confirmed email fingerprint can match. Identity fields
    # consulted; no password, access token, student profile or Cookie is read.
    with closing(readonly(database)) as db:
        candidates = []
        for identifier, email in db.execute('SELECT id, email FROM "user"'):
            if hashlib.sha256(str(email).strip().casefold().encode()).hexdigest() == TARGET_EMAIL_SHA256:
                candidates.append(str(uuid.UUID(str(identifier))))
    return candidates[0] if len(candidates) == 1 else None, len(candidates)


def cookie_metadata(state):
    result = {}
    for filename, label in [('cookies.json', 'cookie'), ('confirmed-login', 'confirmed_login')]:
        path = state / filename
        try:
            info = path.lstat()
        except FileNotFoundError:
            result[label] = {'exists': False}
            continue
        regular = stat.S_ISREG(info.st_mode)
        result[label] = {'exists': True, 'regular': regular,
                         'bytes': info.st_size if regular else None,
                         'modified_at': datetime.fromtimestamp(info.st_mtime, timezone.utc).isoformat()}
    return result


def task_metadata(database, owner):
    if not database.is_file():
        return {'inspected': False}
    with closing(readonly(database)) as db:
        # Project only status/time/error code; never fetch request/result text.
        rows = db.execute('''SELECT status, updated_at,
            CASE WHEN json_valid(error_json) THEN json_extract(error_json, '$.code') END
            FROM research_tasks WHERE owner_id IN (?, ?) ORDER BY updated_at DESC LIMIT 12''',
            (owner, uuid.UUID(owner).hex)).fetchall()
    return {'inspected': True, 'recent': [
        {'status': status if status in STATUS else 'other',
         'updated_at': timestamp if re.fullmatch(r'[0-9TZ:+. -]{10,40}', str(timestamp)) else 'unknown',
         'error_code': code if code in ERRORS else ('other' if code else None)}
        for status, timestamp, code in rows]}


def collector_metadata(state, binary):
    matches = []
    for directory in Path('/proc').iterdir():
        if not directory.name.isdigit():
            continue
        try:
            if (directory / 'cwd').resolve(strict=True) != state:
                continue
            # Only processes already proven to use the target's directory.
            if (directory / 'exe').resolve(strict=True) != binary:
                continue
            started = subprocess.run(['ps', '-p', directory.name, '-o', 'lstart='],
                                     capture_output=True, text=True, timeout=5, check=True).stdout.strip()
            row = {'pid': int(directory.name), 'started': started}
            environment = dict(value.split(b'=', 1) for value in
                (directory / 'environ').read_bytes().split(b'\0') if b'=' in value)
            instance_id = environment.get(b'XHS_SCAN_INSTANCE_ID', b'').decode('ascii', errors='ignore')
            if re.fullmatch('[a-f0-9]{32}', instance_id):
                row['instance_id'] = instance_id
            matches.append(row)
        except (OSError, RuntimeError, subprocess.SubprocessError):
            continue
    return matches


def current_scan_events(state, collectors):
    """Read only validated diagnostics for this owner's single live instance."""
    if len(collectors) != 1 or not re.fullmatch('[a-f0-9]{32}', collectors[0].get('instance_id', '')):
        return {'inspected': False, 'reason': 'unique_live_instance_unavailable'}
    from baoyan.modules.xiaohongshu.session_service import read_scan_events
    try:
        rows = read_scan_events(state, collectors[0]['instance_id'])
    except FileNotFoundError:
        return {'inspected': False, 'reason': 'no_event_file'}
    except (OSError, ValueError, TypeError):
        return {'inspected': False, 'reason': 'diagnostics_unavailable'}
    return {'inspected': True, 'events': rows, 'owner_correlated': True}


def incident_window():
    """Fixed reported interval, service-wide; no owner correlation is implied."""
    output = subprocess.run(['journalctl', '-u', 'yanluai-xhs-sessions',
        '--since', '2026-12-03 05:30:00 UTC', '--until', '2026-12-03 06:00:00 UTC',
        '--no-pager', '-o', 'json', '-n', '2000'], capture_output=True, text=True, timeout=15)
    events = []
    phases = {'request', 'acquire', 'collector_ready', 'qr_lock', 'qr_cache', 'mcp_connect',
              'qr_fetch', 'qr_encode', 'lease_binding', 'response', 'lease_release'}
    outcomes = {'started', 'succeeded', 'failed', 'busy', 'collector_exited'}
    errors = {'ConnectorError', 'TimeoutError', 'OSError', 'KeyError', 'ValueError', 'TypeError', 'OtherError'}
    for line in output.stdout.splitlines():
        try:
            journal = json.loads(line)
            event = json.loads(journal['MESSAGE'])
            timestamp = datetime.fromtimestamp(int(journal['__REALTIME_TIMESTAMP']) / 1_000_000, timezone.utc).isoformat()
            if (event.get('event') != 'xhs_session'
                    or not re.fullmatch('[a-f0-9]{16}', str(event.get('request_id', '')))
                    or event.get('phase') not in phases or event.get('outcome') not in outcomes
                    or type(event.get('elapsed_ms')) is not int or not 0 <= event['elapsed_ms'] <= 86400000):
                continue
            safe = {key: event[key] for key in ('request_id', 'phase', 'outcome', 'elapsed_ms')}
            safe['at'] = timestamp
            if event.get('error_type') in errors:
                safe['error_type'] = event['error_type']
            events.append(safe)
        except (ValueError, TypeError, KeyError, AttributeError, OverflowError, OSError):
            continue
    return {'inspected': output.returncode == 0, 'owner_correlated': False,
            'since': '2026-12-03T05:30:00Z', 'until': '2026-12-03T06:00:00Z', 'events': events}


async def login_status(owner):
    from baoyan.modules.xiaohongshu.sessions import owner_client
    try:
        async with asyncio.timeout(35):
            async with owner_client(owner, probe=True) as client:
                value = await client.check_login()
                status_value = value.get('status')
                return {'status': status_value if status_value in {'logged_in', 'not_logged_in', 'unknown'} else 'unknown'}
    except Exception as error:
        return {'status': 'error', 'error_type': type(error).__name__
                if isinstance(error, (TimeoutError, OSError)) else 'ConnectorOrOtherError'}


def main():
    if os.geteuid() != 0:
        raise RuntimeError('Operator required')
    values = dict(line.split('=', 1) for line in CONFIG.read_text().splitlines()
                  if '=' in line and not line.lstrip().startswith('#'))
    database = Path(values.get('ACCOUNT_DATA_DIR', '/var/lib/yanluai/accounts')) / 'accounts.sqlite3'
    owner, count = resolve_owner(database)
    emit(at=datetime.now(timezone.utc).isoformat(), revision=CURRENT.resolve().name,
         unique_owner=count == 1, matching_accounts=count, account_details_exported=False)
    if owner is None:
        return
    # Use the running service's selected paths; never print its environment.
    pid = subprocess.run(['systemctl', 'show', 'yanluai-xhs-sessions', '--property=MainPID', '--value'],
                         capture_output=True, text=True, timeout=10, check=True).stdout.strip()
    if not pid.isdigit() or pid == '0':
        emit(personal_service_running=False)
        return
    process_env = dict(entry.split(b'=', 1) for entry in Path(f'/proc/{pid}/environ').read_bytes().split(b'\0') if b'=' in entry)
    root = Path(process_env[b'XHS_SESSION_ROOT'].decode()).resolve(strict=True)
    binary = Path(process_env[b'XHS_SESSION_BINARY'].decode()).resolve(strict=True)
    state = root / hashlib.sha256(owner.encode()).hexdigest()
    if state.is_symlink():
        raise ValueError('Owner directory symlink forbidden')
    before = cookie_metadata(state)
    emit(before=before, collectors=collector_metadata(state, binary),
         binary_sha256=hashlib.sha256(binary.read_bytes()).hexdigest(),
         tasks=task_metadata(Path(values.get('XHS_APP_DATA_DIR', '/var/lib/yanluai/xhs-app')) / 'tasks.sqlite3', owner),
         historical_scan_confirmation='unknown', historical_state_checks='unknown',
         historical_search_http_request='unknown', child_logs_available=False)
    emit(service_incident_window=incident_window())
    # Status-only lease; never issue a QR, recover a task, or touch confirmed-login.
    os.environ['XHS_SESSION_SOCKET'] = process_env[b'XHS_SESSION_SOCKET'].decode()
    user = pwd.getpwnam('yanluai')
    os.initgroups(user.pw_name, user.pw_gid)
    os.setgid(user.pw_gid)
    os.setuid(user.pw_uid)
    check = asyncio.run(login_status(owner))
    collectors = collector_metadata(state, binary)
    emit(check=check, after=cookie_metadata(state), collectors_after=collectors,
         current_scan_events=current_scan_events(state, collectors),
         qr_requested=False, session_reset=False, search_requested=False)


if __name__ == '__main__':
    try:
        main()
    except Exception:
        emit(inspection_failed=True, raw_error_exported=False)
        raise SystemExit(1) from None
