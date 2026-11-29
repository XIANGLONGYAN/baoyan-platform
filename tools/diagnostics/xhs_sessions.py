"""Read-only personal-session routing metadata. Emit booleans, never credentials."""
import json
import os
from pathlib import Path
import stat
import subprocess


SOCKET = Path('/run/yanluai-xhs-sessions/service.sock')
PERSONAL_ENV = Path('/etc/yanluai/xhs-personal.env')


def service(unit):
    try:
        result = subprocess.run(['systemctl', 'show', unit, '--property=MainPID,User,ActiveState,UnitFileState'],
                                capture_output=True, text=True, timeout=5, check=False)
        if result.returncode:
            return {}, False
        return dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line), True
    except (OSError, subprocess.SubprocessError):
        return {}, False


def loaded_socket(pid):
    try:
        # Select this non-secret setting only; never decode, return or log other
        # environment fields. Do not open token, Cookie or application env files.
        raw = Path(f'/proc/{int(pid)}/environ').read_bytes()
        values = [entry[len(b'XHS_SESSION_SOCKET='):].decode()
                  for entry in raw.split(b'\0') if entry.startswith(b'XHS_SESSION_SOCKET=')]
        return (values[0] if len(values) == 1 else ''), True
    except (OSError, ValueError, UnicodeError):
        return '', False


def socket_access(user):
    if not user:
        return False, False
    try:
        result = subprocess.run(['runuser', '-u', user, '--', 'test', '-w', str(SOCKET)],
                                capture_output=True, text=True, timeout=5, check=False)
        return result.returncode == 0, result.returncode in (0, 1) and not result.stderr
    except (OSError, subprocess.SubprocessError):
        return False, False


def collect():
    result = {'read_only': True}
    try:
        result['personal_config_file_present'] = PERSONAL_ENV.is_file()
        result['personal_config_metadata_inspected'] = True
    except OSError:
        result.update(personal_config_file_present=False, personal_config_metadata_inspected=False)
    values = {}
    for label, unit in (('web', 'yanluai-web'), ('worker', 'yanluai-worker'),
                        ('personal', 'yanluai-xhs-sessions')):
        properties, inspected = service(unit)
        pid = properties.get('MainPID', '0')
        running = properties.get('ActiveState') == 'active' and pid.isdecimal() and int(pid) > 0
        result[label + '_service_inspected'] = inspected
        result[label + '_running'] = running
        if label == 'personal':
            result['personal_enabled_on_boot'] = properties.get('UnitFileState') == 'enabled'
            continue
        value, readable = loaded_socket(pid) if running else ('', False)
        values[label] = value
        result[label + '_environment_inspected'] = readable
        result[label + '_personal_socket_loaded'] = bool(value)
        result[label + '_expected_socket_loaded'] = value == str(SOCKET)
        allowed, inspected_access = socket_access(properties.get('User', '')) if running else (False, False)
        result[label + '_socket_permission'] = allowed
        result[label + '_socket_permission_inspected'] = inspected_access
    result['web_worker_same_nonempty_socket'] = bool(values['web']) and values['web'] == values['worker']
    try:
        result['socket_present'] = stat.S_ISSOCK(SOCKET.lstat().st_mode)
        result['socket_metadata_inspected'] = True
    except FileNotFoundError:
        result.update(socket_present=False, socket_metadata_inspected=True)
    except OSError:
        result.update(socket_present=False, socket_metadata_inspected=False)
    return result


def main():
    if getattr(os, 'geteuid', lambda: -1)() != 0:
        print(json.dumps({'read_only': True, 'authorized_operator': False}))
        return 1
    print(json.dumps(collect(), sort_keys=True))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
