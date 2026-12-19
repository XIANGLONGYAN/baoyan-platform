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
import zipfile

EXPECTED='26f2b1c13549054d7994f4aea9709a252d799cd1e529797697b5dd80759cdb93'
COMMIT='3b352aa075d63cd5ebae546c9fe7d7d9b81fa7c9'
CURRENT=Path('/srv/yanluai/current')
INCOMING=Path('/srv/yanluai/incoming')
BINARY=Path('/var/lib/yanluai/xhs-mcp/bin/xiaohongshu-mcp-linux-amd64')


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
            # reviewed build. Its unit and runtime are already prepared; the next
            # deploy re-runs prepare-xhs with the new manifest.
            install=BINARY.with_name('collector.install')
            shutil.copyfile(target,install);install.chmod(0o700);os.chown(install,user.pw_uid,user.pw_gid)
            install.replace(BINARY)
            if digest(BINARY)!=EXPECTED:raise ValueError('Installed collector checksum differs')
            execute(['systemctl','restart','yanluai-xhs-sessions','yanluai-xhs-mcp'],timeout=60)
            execute(['systemctl','is-active','--quiet','yanluai-xhs-sessions','yanluai-xhs-mcp','yanluai-web','yanluai-worker'])
            env={**os.environ,'XHS_SESSION_SOCKET':'/run/yanluai-xhs-sessions/service.sock'}
            probe=subprocess.run(['runuser','-u','yanluai','--',str(release/'backend/.venv/bin/python'),'-B','-m','baoyan.modules.xiaohongshu.sessions'],
                                 env=env,capture_output=True,timeout=90)
            if probe.returncode:
                stderr=probe.stderr.decode('utf-8','replace') if isinstance(probe.stderr,bytes) else (probe.stderr or '')
                detail=stderr.strip().splitlines()
                raise RuntimeError('Installed collector browser probe failed'+((': '+detail[-1][-200:]) if detail else ''))
        except Exception as install_error:
            # Restore the known executable on failure. Application manifest remains
            # new; report rollback explicitly, never call this a successful install.
            try:
                rollback=BINARY.with_name('collector.rollback')
                shutil.copyfile(backup/'collector.before',rollback);rollback.chmod(0o700);os.chown(rollback,user.pw_uid,user.pw_gid)
                rollback.replace(BINARY)
                # prepare-xhs can start the shared service too. Always reload both
                # units after restoring, including partial restarts and timeouts.
                execute(['systemctl','restart','yanluai-xhs-sessions','yanluai-xhs-mcp'],timeout=60)
            except Exception:
                raise RuntimeError('Collector installation failed; rollback failed (raw output withheld)') from install_error
            raise
        finally:target.unlink(missing_ok=True)
        print(json.dumps({'installed':True,'binary_sha256':digest(BINARY),'previous_sha256':oldsha,'backup':str(backup),
                          'application_revision':release.name,'active_tasks':active,'services_restarted':True,'browser_probe':'passed',
                          'real_user_session_modified':False,'qr_validated':False}),flush=True)


if __name__=='__main__':main()
