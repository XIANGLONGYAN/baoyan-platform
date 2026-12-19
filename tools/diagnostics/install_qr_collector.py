"""Install the fixed reviewed #174 collector; no session data is read or removed."""
from datetime import datetime, timezone
import fcntl
import hashlib
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import subprocess
import sys
import zipfile

EXPECTED='c6b90f7fc984a069f1c4fcc1d66c9937989f213a29edc3db3cee848845478d47'
COMMIT='3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9'
CURRENT=Path('/srv/yanluai/current')
INCOMING=Path('/srv/yanluai/incoming')
BINARY=Path('/var/lib/yanluai/xhs-mcp/bin/xiaohongshu-mcp-linux-amd64')


# This installer is transferred independently of the active release. During a
# failed rollout the service's Python package can predate the collector. Keep
# the wire vocabulary finite at both ends, including the parent running as root.
LOGIN_STAGES = (
    "login_dom_inspection_failed",
    "login_domestic_document_timeout",
    "login_domestic_dom_timeout",
    "login_domestic_navigation_failed",
    "login_initial_document_timeout",
    "login_initial_dom_timeout",
    "login_initial_navigation_failed",
    "login_qr_hidden",
    "login_qr_source_missing",
    "login_regional_redirect_repeated",
    "login_signal_unstable",
    "login_signals_conflict",
    "login_unexpected_origin",
    "login_browser_start_failed",
    "login_page_open_failed",
)
CONNECTOR_STAGES = {
    "TASK_LIMIT_REACHED": "probe_busy",
    "CONNECTION_FAILED": "probe_connection_failed",
    "INCOMPATIBLE_SERVER": "probe_incompatible_server",
    "UPSTREAM_FAILURE": "probe_transport_failed",
    "UPSTREAM_TIMEOUT": "probe_upstream_timeout",
    "VERIFICATION_REQUIRED": "probe_verification_required",
    "UPSTREAM_ERROR": "probe_upstream_error",
    "LOGIN_REQUIRED": "probe_login_required",
    "UPSTREAM_RATE_LIMITED": "probe_rate_limited",
}
# Neither a no-op interpreter (exit 0) nor runuser/timeout failures can pass.
PROBE_SUCCESS = 40
PROBE_EXIT = {stage: i for i, stage in enumerate(
    (*LOGIN_STAGES, *CONNECTOR_STAGES.values(), "probe_inconclusive"), start=41)}
SERVICES = ('yanluai-xhs-sessions', 'yanluai-xhs-mcp', 'yanluai-web', 'yanluai-worker')


def _legacy_stage(result):
    if getattr(result, 'is_error', None) is not True or len(result.content) != 1:
        return None
    block = result.content[0]
    if block.type != 'text':
        return None
    for stage in LOGIN_STAGES:
        if block.text == '检查登录状态失败: ' + stage:
            return stage
    return None


def _service_probe():
    """Run only inside the disposable service-UID process, with one real lease."""
    import asyncio
    from baoyan.modules.xiaohongshu import sessions
    from baoyan.modules.xiaohongshu.connector import client

    if hasattr(sessions, 'deployment_failure_stage'):
        try:
            asyncio.run(sessions.probe_deployment())
        except Exception as error:
            return PROBE_EXIT.get(sessions.deployment_failure_stage(error), PROBE_EXIT['probe_inconclusive'])
        return PROBE_SUCCESS

    original = client.ClientSession
    observed = []
    # 664b40d439 discards this detail before raising ConnectorError. Observe
    # the single SDK result, without changing it or replacing the login check.
    class ObservedSession(original):
        async def call_tool(self, name, *args, **kwargs):
            result = await super().call_tool(name, *args, **kwargs)
            if name == 'check_login_status':
                observed.append(_legacy_stage(result))
            return result

    try:
        client.ClientSession = ObservedSession
        asyncio.run(sessions.probe_deployment())
    except Exception as error:
        stage = 'probe_inconclusive'
        if isinstance(error, client.ConnectorError):
            stage = CONNECTOR_STAGES.get(error.code, stage)
            if error.code == 'UPSTREAM_ERROR' and len(observed) == 1 and observed[0]:
                stage = observed[0]
        return PROBE_EXIT.get(stage, PROBE_EXIT['probe_inconclusive'])
    finally:
        client.ClientSession = original
    return PROBE_SUCCESS


def _check_browser(release):
    # incoming/ need not be readable by the service user. Send this reviewed
    # file on stdin; never forward a traceback or payload back to the operator.
    with open(__file__, 'rb') as source:
        script = source.read()
    try:
        probe = subprocess.run(
            ['timeout', '--kill-after=5', '75', 'runuser', '-u', 'yanluai', '--',
             str(release/'backend/.venv/bin/python'), '-I', '-B', '-', '--browser-probe'],
            input=script, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=90,
            env={**os.environ, 'XHS_SESSION_SOCKET': '/run/yanluai-xhs-sessions/service.sock'})
        code = probe.returncode
    except subprocess.TimeoutExpired:
        code = 124
    if code == PROBE_SUCCESS:
        return
    stage = next((name for name, value in PROBE_EXIT.items() if value == code), 'probe_process_failed')
    if code == 124:
        stage = 'probe_process_timeout'
    raise RuntimeError(f'Installed collector browser probe failed [{stage}]')


def _restart_services():
    execute(['systemctl', 'restart', *SERVICES[:2]], timeout=60)
    _verify_services()


def _verify_services():
    # With multiple units is-active succeeds if even one is active.
    for unit in SERVICES:
        execute(['systemctl', 'is-active', '--quiet', unit], timeout=10)


def digest(path):
    with path.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()


def execute(args,timeout=60):
    result=subprocess.run([str(a) for a in args],capture_output=True,text=True,timeout=timeout)
    if result.returncode:raise RuntimeError('Operator step failed: '+Path(str(args[0])).name+' (raw output withheld)')
    return result.stdout.strip()


def require_artifact(binary,receipt,manifest):
    if binary.is_symlink() or receipt.is_symlink():raise ValueError('Artifact symlinks forbidden')
    data=json.loads(receipt.read_text())
    if (manifest['assets']['linux-amd64']['sha256']!=EXPECTED or digest(binary)!=EXPECTED
        or data.get('binary_sha256')!=EXPECTED or data.get('upstream_commit')!=COMMIT
        or data.get('platform')!='linux-amd64'):raise ValueError('Reviewed artifact identity mismatch')


def unpack_artifact(archive_path, destination):
    """Validate the selected repository artifact against the reviewed constants."""
    with zipfile.ZipFile(archive_path) as archive:
        names=archive.namelist()
        if len(names)!=2 or set(names)!={'xiaohongshu-mcp-linux-amd64','receipt.json'}:
            raise ValueError('Unexpected collector artifact members')
        binary=archive.read('xiaohongshu-mcp-linux-amd64')
        receipt=json.loads(archive.read('receipt.json'))
    if (hashlib.sha256(binary).hexdigest()!=EXPECTED or receipt.get('binary_sha256')!=EXPECTED
        or receipt.get('upstream_commit')!=COMMIT or receipt.get('platform')!='linux-amd64'):
        raise ValueError('Reviewed artifact identity mismatch')
    (destination/'collector-qr174').write_bytes(binary)
    (destination/'collector-qr174-receipt.json').write_text(json.dumps(receipt))


def main():
    if os.geteuid()!=0:raise RuntimeError('Operator required')
    os.umask(0o077)
    with open('/run/lock/yanluai-deploy.lock','a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX)
        release=CURRENT.resolve()
        if release.parent!=Path('/srv/yanluai/releases'):raise ValueError('Unexpected active release')
        reviewed=INCOMING/'collector-qr174-manifest.json'
        if reviewed.is_symlink():
            raise ValueError('Reviewed manifest symlink forbidden')
        manifest_path=reviewed if reviewed.is_file() else release/'backend/src/baoyan/modules/xiaohongshu/connector/upstream.json'
        manifest=json.loads(manifest_path.read_text())
        artifact=INCOMING/'collector-qr174';receipt=INCOMING/'collector-qr174-receipt.json'
        require_artifact(artifact,receipt,manifest)
        values=dict(line.split('=',1) for line in Path('/etc/yanluai/workbench.env').read_text().splitlines()
                    if '=' in line and not line.lstrip().startswith('#'))
        root=Path(values.get('XHS_APP_DATA_DIR','/var/lib/yanluai/xhs-app'))
        dbpath=root/'tasks.sqlite3'
        if not dbpath.is_file():raise ValueError('Task database unavailable; cannot confirm idle')
        with sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True) as db:
            active=db.execute("SELECT count(*) FROM research_tasks WHERE status IN ('queued','running')").fetchone()[0]
        if active:raise RuntimeError('Active collector tasks exist; defer installation')
        if BINARY.is_symlink() or not BINARY.is_file():raise ValueError('Current collector is not a regular file')
        user=pwd.getpwnam('yanluai')
        stamp=datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        backup=Path('/var/backups/yanluai/collector-qr')/stamp
        backup.mkdir(mode=0o700,parents=True)
        oldsha=digest(BINARY);shutil.copy2(BINARY,backup/'collector.before');(backup/'collector.before').chmod(0o600)
        (backup/'receipt.json').write_text(json.dumps({'previous_sha256':oldsha,'installed_sha256':EXPECTED,'application_revision':release.name})+'\n')
        stage=Path('/var/lib/yanluai/collector-handoff')
        if stage.is_symlink():raise ValueError('Handoff symlink forbidden')
        stage.mkdir(mode=0o700,exist_ok=True);os.chown(stage,user.pw_uid,user.pw_gid);stage.chmod(0o700)
        target=stage/'collector-qr174';shutil.copyfile(artifact,target);target.chmod(0o700);os.chown(target,user.pw_uid,user.pw_gid)
        try:
            # Install directly: prepare-xhs in the active (older) release checks the
            # artifact against that release's manifest and would skip or reject the
            # reviewed build. Its unit and runtime are already prepared.
            install=BINARY.with_name('collector.install')
            shutil.copyfile(target,install);install.chmod(0o700);os.chown(install,user.pw_uid,user.pw_gid)
            install.replace(BINARY)
            if digest(BINARY)!=EXPECTED:raise ValueError('Installed collector checksum differs')
            _restart_services()
            _check_browser(release)
            # The shared unit can exit while the personal browser is starting.
            # Recheck units only. Never issue a second browser probe.
            _verify_services()
        except Exception as install_error:
            # Only the collector changes here. Leave the active release alone.
            try:
                rollback=BINARY.with_name('collector.rollback')
                shutil.copyfile(backup/'collector.before',rollback);rollback.chmod(0o700);os.chown(rollback,user.pw_uid,user.pw_gid)
                if digest(rollback)!=oldsha:raise ValueError('Backup collector checksum differs')
                rollback.replace(BINARY)
                if digest(BINARY)!=oldsha:raise ValueError('Restored collector checksum differs')
                # prepare-xhs can start the shared service too. Always reload both
                # units after restoring, including partial restarts and timeouts.
                _restart_services()
            except Exception:
                raise RuntimeError('Collector installation failed; rollback failed (raw output withheld)') from install_error
            install_error.add_note('Collector rollback verified: previous checksum restored and all four services active.')
            raise
        finally:target.unlink(missing_ok=True)
        print(json.dumps({'installed':True,'binary_sha256':digest(BINARY),'previous_sha256':oldsha,'backup':str(backup),
                          'application_revision':release.name,'active_tasks':active,'services_restarted':True,'browser_probe':'passed',
                          'real_user_session_modified':False,'qr_validated':False}),flush=True)


if __name__=='__main__':
    if sys.argv[1:] == ['--browser-probe']:
        if os.geteuid() != pwd.getpwnam('yanluai').pw_uid:
            raise SystemExit(1)
        raise SystemExit(_service_probe())
    if sys.argv[1:]:
        raise SystemExit(1)
    main()
