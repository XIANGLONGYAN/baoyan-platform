"""Release extraction must not overwrite arbitrary files; SQLite backup includes WAL."""
from contextlib import nullcontext
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import pwd
import shutil
import sqlite3
import stat
import subprocess
import sys
import tarfile

import pytest

spec = importlib.util.spec_from_file_location('yanluai_deploy', Path(__file__).resolve().parents[2] / 'scripts/deploy.py')
deploy = importlib.util.module_from_spec(spec)
spec.loader.exec_module(deploy)
ci_spec = importlib.util.spec_from_file_location('yanluai_ci', Path(__file__).resolve().parents[2] / 'scripts/configure_ci.py')
ci = importlib.util.module_from_spec(ci_spec)
ci_spec.loader.exec_module(ci)
REVISION = 'a' * 40


def test_failed_service_import_leaves_the_current_release_untouched(tmp_path, monkeypatch):
    previous = tmp_path / 'releases' / ('b' * 40)
    previous.mkdir(parents=True)
    (tmp_path / 'current').symlink_to(previous)
    monkeypatch.setattr(deploy, 'ROOT', tmp_path)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())
    monkeypatch.setattr(deploy, 'ensure_office', lambda: [])
    monkeypatch.setattr(deploy, 'ensure_office_release', lambda: {'ok': True})
    monkeypatch.setattr(deploy, 'free_space', lambda revision: ([], {}))
    def extract(archive, target, revision):
        (target / 'backend').mkdir()
        return {'wheel': 'artifacts/synthetic.whl'}
    monkeypatch.setattr(deploy, 'extract_verified', extract)
    calls = []
    def command(args, *, env=None):
        calls.append(args)
        if str(args[0]).endswith('/uv'):
            assert env['UV_LINK_MODE'] == 'copy'
            assert env['UV_PROJECT_ENVIRONMENT'] == str(tmp_path / 'releases' / REVISION / 'backend/.venv')
            assert 'VIRTUAL_ENV' not in env
        if args[0] == 'runuser':
            assert args[1:4] == ['-u', 'yanluai', '--']
            assert args[-2:] == [deploy.WEB_STARTUP, deploy.STATE]
            raise RuntimeError('synthetic service import failure')
    monkeypatch.setattr(deploy, 'run', command)
    with pytest.raises(RuntimeError, match='service import failure'):
        deploy.install(tmp_path / 'release.tar.gz', REVISION)
    assert (tmp_path / 'current').resolve() == previous
    assert not (tmp_path / '.next').exists()
    assert not any(args[0] == 'systemctl' for args in calls)


def test_release_startup_assembles_routes_without_development_httpx(tmp_path):
    guard = """import sys
sys.modules["httpx"] = None
"""
    work = tmp_path / 'startup'
    work.mkdir()
    result = subprocess.run([sys.executable, '-B', '-c', guard + deploy.WEB_STARTUP, str(work)],
                            text=True, capture_output=True, timeout=60)
    assert result.returncode == 0, result.stderr
    assert 'web startup passed' in result.stdout
    assert not list(work.iterdir())


def test_rollback_resets_start_limit_and_checks_previous_version(tmp_path, monkeypatch):
    previous, candidate = tmp_path / ('b' * 40), tmp_path / REVISION
    previous.mkdir()
    candidate.mkdir()
    current = tmp_path / 'current'
    current.symlink_to(candidate)
    events = []
    def record(args):
        assert current.resolve() == previous
        events.append(args)
    monkeypatch.setattr(deploy, 'run', record)
    monkeypatch.setattr(deploy, 'check_health', lambda sha: events.append(['health', sha]))
    deploy.restore_release(current, previous)
    services = ['yanluai-mentor', 'yanluai-web', 'yanluai-worker']
    assert events == [['systemctl', 'reset-failed', *services], ['systemctl', 'restart', *services],
                      ['health', previous.name], ['systemctl', 'is-active', '--quiet', *services]]


@pytest.fixture
def browser_install_root(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'ROOT', tmp_path)
    initial_mask = os.umask(0o027)
    monkeypatch.setattr(deploy, 'root_only', lambda: os.umask(0o077))
    try:
        python = tmp_path / 'current/backend/.venv/bin/python'
        python.parent.mkdir(parents=True)
        python.touch()
        yield tmp_path / 'tools/official-browser', python
    finally:
        os.umask(initial_mask)


@pytest.mark.parametrize('existing_cache', [False, True])
def test_prepare_official_browser_gives_service_read_and_execute_access(
    browser_install_root, monkeypatch, capsys, existing_cache,
):
    cache, python = browser_install_root
    browser = cache / 'chromium-test/chrome-linux64/chrome'
    legacy = cache / 'chromium-old/chrome-linux64/chrome'
    if existing_cache:
        cache.mkdir(parents=True, mode=0o700)
        legacy.parent.mkdir(parents=True, mode=0o700)
        legacy.parent.parent.chmod(0o700)
        legacy.touch(mode=0o700)
    commands = []

    def run(arguments, *, env=None):
        commands.append(arguments[0])
        if arguments[0] == python:
            assert arguments == [python, '-m', 'playwright', 'install', '--with-deps', '--no-shell', 'chromium']
            assert env['PLAYWRIGHT_BROWSERS_PATH'] == str(cache) and env['DEBIAN_FRONTEND'] == 'noninteractive'
            assert os.umask(0o022) == 0o022
            browser.parent.mkdir(parents=True)
            browser.touch(mode=0o755)
            (browser.parent / 'data.pak').touch(mode=0o666)
        elif arguments[0] == 'chmod':
            subprocess.run(arguments, check=True)
        else:
            assert arguments[:7] == ['runuser', '-u', 'yanluai', '--', 'env',
                                    f'PLAYWRIGHT_BROWSERS_PATH={cache}', python]
            assert arguments[7] == '-c' and 'chromium_sandbox=True' in arguments[8]
            assert os.umask(0o077) == 0o077

    monkeypatch.setattr(deploy, 'run', run)
    deploy.prepare_official_browser()
    assert commands == [python, 'chmod', 'runuser']
    for path in [cache, browser.parent.parent, browser.parent, browser]:
        assert path.stat().st_uid == os.getuid()
        assert stat.S_IMODE(path.stat().st_mode) == 0o755
    assert stat.S_IMODE(browser.with_name('data.pak').stat().st_mode) == 0o644
    if existing_cache:
        for path in [legacy.parent.parent, legacy.parent, legacy]:
            assert path.stat().st_uid == os.getuid()
            assert stat.S_IMODE(path.stat().st_mode) == 0o755
    assert json.loads(capsys.readouterr().out) == {'official_browser': 'ready'}


@pytest.mark.parametrize('failure', ['installer', 'chmod'])
def test_prepare_official_browser_restores_private_umask_on_failure(
    browser_install_root, monkeypatch, capsys, failure,
):
    cache, python = browser_install_root

    def run(arguments, *, env=None):
        assert arguments[0] in [python, 'chmod']
        assert os.umask(0o022) == 0o022
        if arguments[0] == python:
            assert env['PLAYWRIGHT_BROWSERS_PATH'] == str(cache)
            if failure == 'installer':
                raise RuntimeError('simulated install failure')
        else:
            assert env is None
            raise RuntimeError('simulated install failure')

    monkeypatch.setattr(deploy, 'run', run)
    with pytest.raises(RuntimeError, match='simulated install failure'):
        deploy.prepare_official_browser()
    assert os.umask(0o077) == 0o077
    assert capsys.readouterr().out == ''


def test_profile_secret_install_preserves_other_settings_and_never_logs_secret(tmp_path, monkeypatch, capsys):
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    config = tmp_path / 'workbench.env'
    config.write_text('ACCOUNT_REGISTRATION_MODE=closed\nXHS_COLLECTION_ENABLED=0\nDEEPSEEK_MODEL=old\n')
    incoming = tmp_path / 'incoming.json'
    synthetic_key = 'synthetic-profile-secret-12345678'
    incoming.write_text(json.dumps({'DEEPSEEK_API_KEY': synthetic_key, 'DEEPSEEK_MODEL': 'synthetic-model'}))
    deploy.configure_profile_ai(incoming, config)
    saved = config.read_text()
    assert 'ACCOUNT_REGISTRATION_MODE=closed' in saved and 'XHS_COLLECTION_ENABLED=0' in saved
    assert saved.count('DEEPSEEK_MODEL=') == 1 and synthetic_key in saved
    assert stat.S_IMODE(config.stat().st_mode) == 0o600 and not incoming.exists()
    assert synthetic_key not in capsys.readouterr().out


def test_profile_secret_install_rejects_other_env_names(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    config = tmp_path / 'workbench.env'
    config.write_text('ACCOUNT_REGISTRATION_MODE=closed\n')
    incoming = tmp_path / 'incoming.json'
    incoming.write_text(json.dumps({'ACCOUNT_REGISTRATION_MODE': 'open'}))
    with pytest.raises(ValueError):
        deploy.configure_profile_ai(incoming, config)
    assert config.read_text() == 'ACCOUNT_REGISTRATION_MODE=closed\n' and not incoming.exists()


def test_oidc_uses_repository_and_owner_ids_for_new_github_subjects():
    repository = {'full_name': 'owner/project', 'name': 'project', 'id': 22,
                  'owner': {'login': 'owner', 'id': 11}}
    assert ci.oidc_subject_prefix(repository, {'use_default': True, 'use_immutable_subject': True,
        'sub_claim_prefix': 'repo:owner@11/project@22'}) == 'repo:owner@11/project@22'
    assert ci.oidc_subject_prefix(repository, {'use_default': True}) == 'repo:owner/project'
    with pytest.raises(ValueError):
        ci.oidc_subject_prefix(repository, {'use_default': False})
    with pytest.raises(ValueError):
        ci.oidc_subject_prefix(repository, {'use_default': True, 'use_immutable_subject': True,
                                          'sub_claim_prefix': 'repo:other@11/project@22'})


def test_connector_setup_preserves_credentials_and_rejects_conflicting_environment(tmp_path):
    state, config_dir = tmp_path / 'state', tmp_path / 'config'
    state.mkdir()
    config_dir.mkdir()
    token, env = deploy.configure_xhs_credentials(state, config_dir)
    original = token.read_text()
    deploy.configure_xhs_credentials(state, config_dir)
    assert token.read_text() == original
    assert stat.S_IMODE(token.stat().st_mode) == stat.S_IMODE(env.stat().st_mode) == 0o600
    env.write_text('AUTH_TOKEN=conflicting-existing-credential\n')
    with pytest.raises(ValueError, match='differs'):
        deploy.configure_xhs_credentials(state, config_dir)
    assert token.read_text() == original
    assert env.read_text() == 'AUTH_TOKEN=conflicting-existing-credential\n'


def test_connector_setup_never_follows_credential_symlink(tmp_path):
    state, config_dir = tmp_path / 'state', tmp_path / 'config'
    state.mkdir()
    config_dir.mkdir()
    outside = tmp_path / 'outside'
    outside.write_text('untouched')
    (state / 'auth_token').symlink_to(outside)
    with pytest.raises(ValueError, match='symbolic'):
        deploy.configure_xhs_credentials(state, config_dir)
    assert outside.read_text() == 'untouched'


@pytest.mark.parametrize('kind', [tarfile.SYMTYPE, tarfile.REGTYPE])
def test_codex_extraction_rejects_links_and_non_linux_payloads(tmp_path, kind):
    archive = tmp_path / 'codex.tgz'
    with tarfile.open(archive, 'w:gz') as bundle:
        entry = tarfile.TarInfo('package/vendor/x86_64-unknown-linux-musl/bin/codex')
        entry.type = kind
        entry.linkname = '/outside'
        if kind == tarfile.REGTYPE:
            entry.size = 4
            bundle.addfile(entry, io.BytesIO(b'fake'))
        else:
            bundle.addfile(entry)
    with pytest.raises(ValueError):
        deploy.extract_codex_runtime(archive, tmp_path / 'runtime')


@pytest.mark.parametrize('name,kind', [('../outside', tarfile.REGTYPE), ('/outside', tarfile.REGTYPE),
                                     ('backend/link', tarfile.SYMTYPE), ('backend/device', tarfile.CHRTYPE)])
def test_unsafe_archive_rejected(tmp_path, name, kind):
    archive = tmp_path / 'bad.tar.gz'
    with tarfile.open(archive, 'w:gz') as bundle:
        member = tarfile.TarInfo(name)
        member.type = kind
        member.linkname = '/etc/passwd' if kind == tarfile.SYMTYPE else ''
        bundle.addfile(member)
    stage = tmp_path / 'stage'
    stage.mkdir()
    with pytest.raises(ValueError, match='Unsafe'):
        deploy.extract_verified(archive, stage, REVISION)
    assert not (tmp_path / 'outside').exists()


def test_manifest_hash_and_readable_code_permissions(tmp_path):
    name = 'artifacts/app-0.1-py3-none-any.whl'
    content = b'synthetic wheel placeholder'
    manifest = {'revision': REVISION, 'wheel': name, 'files': {name: hashlib.sha256(content).hexdigest()}}
    archive = tmp_path / 'good.tar.gz'
    with tarfile.open(archive, 'w:gz') as bundle:
        for path, data in [(name, content), ('release.json', json.dumps(manifest).encode())]:
            member = tarfile.TarInfo(path)
            member.size = len(data)
            bundle.addfile(member, io.BytesIO(data))
    stage = tmp_path / 'stage'
    stage.mkdir()
    stage.chmod(0o700)
    assert deploy.extract_verified(archive, stage, REVISION)['revision'] == REVISION
    assert stat.S_IMODE(stage.stat().st_mode) == 0o755
    assert stat.S_IMODE((stage / 'artifacts').stat().st_mode) == 0o755
    assert stat.S_IMODE((stage / name).stat().st_mode) == 0o644


def test_sqlite_backup_contains_committed_wal_and_preserves_live_data(tmp_path, monkeypatch):
    state, backups = tmp_path / 'state', tmp_path / 'backups'
    state.mkdir()
    db = state / 'accounts.sqlite3'
    monkeypatch.setattr(deploy, 'STATE', state)
    monkeypatch.setattr(deploy, 'BACKUPS', backups)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())
    with sqlite3.connect(db) as live:
        live.execute('PRAGMA journal_mode=WAL')
        live.execute('CREATE TABLE sample(value TEXT)')
        live.execute("INSERT INTO sample VALUES ('before update')")
        live.commit()
        snapshot = deploy.backup()
        live.execute("UPDATE sample SET value='after update'")
        live.commit()
        with sqlite3.connect(snapshot / 'accounts.sqlite3') as restored:
            assert restored.execute('SELECT value FROM sample').fetchone()[0] == 'before update'
            assert restored.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
        assert live.execute('SELECT value FROM sample').fetchone()[0] == 'after update'
    assert stat.S_IMODE((snapshot / 'accounts.sqlite3').stat().st_mode) == 0o600
    assert stat.S_IMODE((snapshot / 'backup.json').stat().st_mode) == 0o600


def test_backup_includes_private_material_and_reading_artifacts(tmp_path, monkeypatch):
    state, backups = tmp_path / 'state', tmp_path / 'backups'
    material = state / 'xhs-app/materials/files/source-1'
    artifact = state / 'xhs-app/reading/job-1/page-1.jpg'
    mentor_run = state / 'mentor/runs.jsonl'
    material.parent.mkdir(parents=True)
    artifact.parent.mkdir(parents=True)
    mentor_run.parent.mkdir(parents=True)
    material.write_bytes(b'private material')
    artifact.write_bytes(b'private reading artifact')
    mentor_run.write_bytes(b'{"values":{},"indexes":{}}\n')
    reading_db = state / 'xhs-app/reading/reading.sqlite3'
    with sqlite3.connect(reading_db) as database:
        database.execute('CREATE TABLE sample(value TEXT)')
        database.execute('CREATE TABLE reading_units(job_id TEXT, body TEXT)')
        database.execute('INSERT INTO reading_units VALUES(?,?)', ('job-1', json.dumps({'id': 'page-1', 'image_ready': True, 'image_sha256': hashlib.sha256(b'original source bytes').hexdigest(), 'preview_sha256': hashlib.sha256(b'private reading artifact').hexdigest()})))
    materials_db = state / 'xhs-app/materials/materials.sqlite3'
    materials_db.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(materials_db) as database:
        database.execute('CREATE TABLE files(id TEXT, body TEXT)')
        database.execute('INSERT INTO files VALUES(?,?)', ('source-1', json.dumps({'sha256': hashlib.sha256(b'private material').hexdigest()})))
    monkeypatch.setattr(deploy, 'STATE', state)
    monkeypatch.setattr(deploy, 'BACKUPS', backups)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())

    snapshot = deploy.backup()

    for relative, content in [
        ('xhs-app/materials/files/source-1', b'private material'),
        ('xhs-app/reading/job-1/page-1.jpg', b'private reading artifact'),
        ('mentor/runs.jsonl', b'{"values":{},"indexes":{}}\n'),
    ]:
        restored = snapshot / relative
        assert restored.read_bytes() == content
        assert stat.S_IMODE(restored.stat().st_mode) == 0o600
    manifest = json.loads((snapshot / 'backup.json').read_text())
    assert set(manifest['files']) >= {
        'xhs-app/materials/files/source-1',
        'xhs-app/reading/job-1/page-1.jpg',
        'mentor/runs.jsonl',
    }
    assert 'xhs-app/reading/reading.sqlite3' in manifest['files']
    for relative in manifest['files']:
        assert manifest['files'][relative] == hashlib.sha256((snapshot / relative).read_bytes()).hexdigest()


def test_backup_recovers_deleted_artifact_and_cleans_failed_snapshot(tmp_path, monkeypatch):
    state, backups = tmp_path / 'state', tmp_path / 'backups'
    trash = state / 'xhs-app/materials/files/.deleted'
    trash.mkdir(parents=True)
    content = b'recovered material'
    identifier = 'source-2'
    (trash / f'{identifier}-old').write_bytes(content)
    database_path = state / 'xhs-app/materials/materials.sqlite3'
    with sqlite3.connect(database_path) as database:
        database.execute('CREATE TABLE files(id TEXT, body TEXT)')
        database.execute('INSERT INTO files VALUES(?,?)', (identifier, json.dumps({'sha256': hashlib.sha256(content).hexdigest()})))
    monkeypatch.setattr(deploy, 'STATE', state)
    monkeypatch.setattr(deploy, 'BACKUPS', backups)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())

    snapshot = deploy.backup()
    assert (snapshot / 'xhs-app/materials/files/source-2').read_bytes() == content

    broken_state, broken_backups = tmp_path / 'broken-state', tmp_path / 'broken-backups'
    broken_db = broken_state / 'xhs-app/materials/materials.sqlite3'
    broken_db.parent.mkdir(parents=True)
    with sqlite3.connect(broken_db) as database:
        database.execute('CREATE TABLE files(id TEXT, body TEXT)')
        database.execute('INSERT INTO files VALUES(?,?)', ('missing', json.dumps({'sha256': '0' * 64})))
    monkeypatch.setattr(deploy, 'STATE', broken_state)
    monkeypatch.setattr(deploy, 'BACKUPS', broken_backups)
    with pytest.raises(RuntimeError, match='missing'):
        deploy.backup()
    assert not list(broken_backups.glob('*'))


@pytest.mark.parametrize(('code', 'stderr', 'failure'), [
    (0, b'ignored', None),
    (1, b'XHS deployment probe failed [login_initial_dom_timeout]\n', 'login_initial_dom_timeout'),
    (1, b'XHS deployment probe failed [probe_connection_failed]\n', 'probe_connection_failed'),
    (1, b'private-marker\nXHS deployment probe failed [login_qr_hidden]\n', 'probe_process_failed'),
    (1, b'XHS deployment probe failed [login_private_marker]\n', 'probe_process_failed'),
    (1, b'XHS deployment probe failed [login_qr_hidden]\nprivate-marker', 'probe_process_failed'),
    (1, b'\xff\xfeprivate-marker', 'probe_process_failed'),
    (-9, b'XHS deployment probe failed [login_qr_hidden]\n', 'probe_process_failed'),
    (124, b'private-marker', 'probe_process_timeout'),
    (None, b'private-marker', 'probe_process_timeout'),
])
def test_deployment_probe_filters_the_entire_child_response(monkeypatch, code, stderr, failure):
    calls = []
    def invoke(args, **kwargs):
        calls.append(args)
        assert args[-4:] == ['-I', '-B', '-m', 'baoyan.modules.xiaohongshu.sessions']
        assert args[3:8] == ['runuser', '-u', 'yanluai', '--', 'env']
        assert f'XHS_SESSION_SOCKET={deploy.PERSONAL_SOCKET}' in args
        assert kwargs['stdout'] == subprocess.DEVNULL
        assert kwargs['stderr'] == subprocess.PIPE
        if code is None:
            raise subprocess.TimeoutExpired(args, 90, stderr=stderr)
        return subprocess.CompletedProcess(args, code, b'private-marker', stderr)
    monkeypatch.setattr(deploy.subprocess, 'run', invoke)
    if failure is None:
        deploy.probe_personal_collector()
    else:
        with pytest.raises(RuntimeError) as exc:
            deploy.probe_personal_collector()
        assert str(exc.value) == f'Personal collector browser probe failed [{failure}]'
    assert len(calls) == 1


def test_installer_and_release_filter_the_same_probe_codes():
    path = Path(__file__).resolve().parents[2] / 'tools/diagnostics/install_qr_collector.py'
    spec = importlib.util.spec_from_file_location('installer_contract', path)
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    assert set(installer.PROBE_EXIT) == deploy.PERSONAL_PROBE_STAGES


def test_legacy_xhs_install_is_opt_in_and_missing_collector_preserves_route(tmp_path, monkeypatch):
    env = tmp_path / 'xhs-personal.env'
    monkeypatch.setattr(deploy, 'PERSONAL_ENV', env)
    monkeypatch.setattr(deploy, 'STATE', tmp_path)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())
    monkeypatch.setattr(deploy, 'run', lambda args: pytest.fail(str(args)))
    deploy.verify_personal_routing()
    with pytest.raises(ValueError, match='prepare-xhs'):
        deploy.enable_personal_sessions()
    assert not env.exists()
    for name in ('web', 'worker'):
        unit = (Path(deploy.__file__).parent / f'systemd/yanluai-{name}.service').read_text()
        assert 'EnvironmentFile=-/etc/yanluai/xhs-personal.env' in unit
        assert 'Wants=yanluai-xhs-sessions.service' not in unit


@pytest.mark.parametrize('fail_after_switch', [False, True])
def test_enable_personal_sessions_checks_lease_and_recovers_old_route(tmp_path, monkeypatch, fail_after_switch):
    env = tmp_path / 'xhs-personal.env'
    binary = tmp_path / 'xhs-mcp/bin/xiaohongshu-mcp-linux-amd64'
    binary.parent.mkdir(parents=True)
    binary.touch(mode=0o700)
    (tmp_path / 'xhs-mcp/cache').mkdir()
    monkeypatch.setattr(deploy, 'PERSONAL_ENV', env)
    monkeypatch.setattr(deploy, 'STATE', tmp_path)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())
    calls = []
    monkeypatch.setattr(deploy, 'run', calls.append)
    def probe():
        assert not env.exists()
        calls.append('first lease')
    def verify():
        assert env.read_text() == f'XHS_SESSION_SOCKET={deploy.PERSONAL_SOCKET}\n'
        calls.append('worker lease')
        if fail_after_switch:
            raise RuntimeError('lease failed')
    monkeypatch.setattr(deploy, 'probe_personal_collector', probe)
    monkeypatch.setattr(deploy, 'verify_personal_routing', verify)
    if fail_after_switch:
        with pytest.raises(RuntimeError, match='lease failed'):
            deploy.enable_personal_sessions()
        assert not env.exists()
        assert calls[-1] == ['systemctl', 'restart', 'yanluai-web', 'yanluai-worker']
    else:
        deploy.enable_personal_sessions()
        assert env.exists()
        assert calls[-1] == ['systemctl', 'enable', 'yanluai-xhs-sessions']
    assert calls.index('first lease') < calls.index('worker lease')


def test_xhs_sessions_unit_is_not_stopped_with_the_web_service():
    unit = (Path(deploy.__file__).parent / 'systemd/yanluai-xhs-sessions.service').read_text()
    assert 'PartOf=yanluai-web.service' not in unit
    assert 'BindsTo=yanluai-web.service' not in unit
    assert 'After=network.target' in unit


@pytest.fixture
def zhihu_env(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())
    config = tmp_path / 'workbench.env'
    config.write_text('ACCOUNT_REGISTRATION_MODE=closed\nDEEPSEEK_MODEL=existing\nZHIHU_ACCESS_SECRET=old\n')
    incoming = tmp_path / 'zhihu.json'
    return config, incoming


def test_zhihu_private_install_preserves_settings_and_hides_secret(zhihu_env, capsys):
    config, incoming = zhihu_env
    synthetic = 'synthetic-zhihu-secret-12345678'
    incoming.write_text(json.dumps({'ZHIHU_ACCESS_SECRET': synthetic}))
    deploy.configure_zhihu_search(incoming, config)
    assert config.read_text() == f'ACCOUNT_REGISTRATION_MODE=closed\nDEEPSEEK_MODEL=existing\nZHIHU_ACCESS_SECRET={synthetic}\n'
    assert stat.S_IMODE(config.stat().st_mode) == 0o600
    assert not incoming.exists()
    assert synthetic not in capsys.readouterr().out
    assert not list(config.parent.glob('.zhihu-search-*'))


@pytest.mark.parametrize('payload', [
    {'ACCOUNT_REGISTRATION_MODE': 'open'},
    {'ZHIHU_ACCESS_SECRET': 'short'},
    {'ZHIHU_ACCESS_SECRET': 'valid-looking-secret-123456\nACCOUNT_REGISTRATION_MODE=open'},
    {'ZHIHU_ACCESS_SECRET': 12345678901234567890},
    ['not-a-configuration'],
])
def test_zhihu_private_install_rejects_invalid_upload_without_changing_env(zhihu_env, payload):
    config, incoming = zhihu_env
    before = config.read_bytes()
    incoming.write_text(json.dumps(payload))
    with pytest.raises(ValueError):
        deploy.configure_zhihu_search(incoming, config)
    assert config.read_bytes() == before and not incoming.exists()


def test_zhihu_private_install_failed_replace_preserves_live_env(zhihu_env, monkeypatch):
    config, incoming = zhihu_env
    before = config.read_bytes()
    incoming.write_text(json.dumps({'ZHIHU_ACCESS_SECRET': 'synthetic-zhihu-secret-12345678'}))
    def fail_replace(*args):
        raise OSError('synthetic replace failure')
    monkeypatch.setattr(Path, 'replace', fail_replace)
    with pytest.raises(OSError):
        deploy.configure_zhihu_search(incoming, config)
    assert config.read_bytes() == before
    assert not incoming.exists() and not list(config.parent.glob('.zhihu-search-*'))


def test_zhihu_private_install_cannot_consume_the_live_env(zhihu_env):
    config, _ = zhihu_env
    before = config.read_bytes()
    with pytest.raises(ValueError):
        deploy.configure_zhihu_search(config, config)
    assert config.read_bytes() == before


def test_zhihu_private_install_cli_dispatch(monkeypatch, tmp_path):
    calls = []
    source = tmp_path / 'zhihu.json'
    monkeypatch.setattr('sys.argv', ['deploy.py', 'configure-zhihu-search', '--file', str(source)])
    monkeypatch.setattr(deploy, 'configure_zhihu_search', calls.append)
    deploy.main()
    assert calls == [source]


@pytest.fixture
def staged_install(tmp_path, monkeypatch):
    previous = tmp_path / 'releases' / ('b' * 40)
    previous.mkdir(parents=True)
    (tmp_path / 'current').symlink_to(previous)
    monkeypatch.setattr(deploy, 'ROOT', tmp_path)
    monkeypatch.setattr(deploy, 'root_only', lambda: None)
    monkeypatch.setattr(deploy, 'lock', lambda _: nullcontext())
    monkeypatch.setattr(deploy, 'free_space', lambda revision: ([], {}))
    monkeypatch.setattr(deploy, 'ensure_office_release', lambda: {'ok': True})
    def extract(archive, target, revision):
        (target / 'backend').mkdir()
        return {'wheel': 'artifacts/synthetic.whl'}
    monkeypatch.setattr(deploy, 'extract_verified', extract)
    return tmp_path, previous


def test_office_install_skips_apt_when_everything_is_present(monkeypatch):
    calls = []
    monkeypatch.setattr(deploy, 'missing_packages', lambda packages: [])
    monkeypatch.setattr(deploy.shutil, 'which', lambda name: '/usr/bin/soffice')
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: calls.append(args))
    assert deploy.ensure_office() == []
    assert calls == []


def test_office_install_adds_only_missing_packages_noninteractively(monkeypatch):
    calls, checks = [], iter([['libreoffice-impress-nogui', 'fontconfig'], []])
    monkeypatch.setattr(deploy, 'missing_packages', lambda packages: next(checks))
    monkeypatch.setattr(deploy.shutil, 'which', lambda name: '/usr/bin/soffice')
    def command(args, *, env=None):
        assert env['DEBIAN_FRONTEND'] == 'noninteractive' and env['NEEDRESTART_MODE'] == 'l'
        calls.append(args)
    monkeypatch.setattr(deploy, 'run', command)
    assert deploy.ensure_office() == ['libreoffice-impress-nogui', 'fontconfig']
    assert calls[0] == ['apt-get', '-o', 'DPkg::Lock::Timeout=300', 'update', '-qq']
    assert calls[1] == ['apt-get', '-o', 'DPkg::Lock::Timeout=300', 'install', '-y', '-qq', '--no-install-recommends',
                        'libreoffice-impress-nogui', 'fontconfig']


def test_office_install_fails_loudly_when_it_did_not_work(monkeypatch):
    checks = iter([['fonts-noto-cjk'], ['fonts-noto-cjk']])
    monkeypatch.setattr(deploy, 'missing_packages', lambda packages: next(checks))
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: None)
    with pytest.raises(RuntimeError, match='still missing: fonts-noto-cjk'):
        deploy.ensure_office()


def test_office_packages_no_longer_include_the_distribution_libreoffice():
    # Ubuntu 22.04's LibreOffice 7.3 aborts on every PPTX; the pinned official build replaces it.
    assert not any(name.startswith('libreoffice') for name in deploy.OFFICE_PACKAGES)
    assert deploy.SOFFICE == Path('/opt/libreoffice26.2/program/soffice')
    for unit in ('yanluai-web.service', 'yanluai-worker.service'):
        text = (Path(deploy.__file__).parent / 'systemd' / unit).read_text()
        assert 'Environment=BAOYAN_SOFFICE=/opt/libreoffice26.2/program/soffice' in text


def fake_office_release(tmp_path, monkeypatch, names=None):
    """A small archive shaped like the official deb tarball, pinned in place of the real one."""
    version = deploy.OFFICE_RELEASE['version']
    names = deploy.OFFICE_DEBS if names is None else names
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as bundle:
        for name in [*names, 'libobasis26.2-kde-integration']:
            data = name.encode()
            info = tarfile.TarInfo(f'LibreOffice_x_deb/DEBS/{name}_{version}_amd64.deb')
            info.size = len(data)
            bundle.addfile(info, io.BytesIO(data))
        escape = tarfile.TarInfo(f'../DEBS/libreoffice26.2_{version}_amd64.deb')
        escape.size = 1
        bundle.addfile(escape, io.BytesIO(b'x'))
    raw = buffer.getvalue()
    monkeypatch.setattr(deploy, 'ROOT', tmp_path / 'srv')
    monkeypatch.setattr(deploy, 'OFFICE_RELEASE', {**deploy.OFFICE_RELEASE, 'url': 'https://example.invalid/office.tar.gz',
                                                   'sha256': hashlib.sha256(raw).hexdigest(), 'bytes': len(raw)})
    monkeypatch.setattr(deploy.urllib.request, 'urlopen', lambda url, timeout: io.BytesIO(raw))
    return raw


def test_office_release_skips_the_download_when_already_installed(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'office_release_installed', lambda: True)
    monkeypatch.setattr(deploy.urllib.request, 'urlopen', lambda *a, **k: pytest.fail('no download when installed'))
    assert deploy.ensure_office_release() == {'ok': True, 'installed': False, 'version': deploy.OFFICE_RELEASE['version']}


def test_office_release_installs_only_the_pinned_packages(tmp_path, monkeypatch):
    fake_office_release(tmp_path, monkeypatch)
    states, calls = iter([False, True]), []
    monkeypatch.setattr(deploy, 'office_release_installed', lambda: next(states))
    def command(args, *, env=None):
        assert env['DEBIAN_FRONTEND'] == 'noninteractive'
        names = sorted(Path(path).name for path in args[7:])
        assert all(Path(path).parent == tmp_path / 'srv' / 'office-download' for path in args[7:])
        assert all((tmp_path / 'srv' / 'office-download' / name).is_file() for name in names)
        calls.append((args[:7], names))
    monkeypatch.setattr(deploy, 'run', command)
    result = deploy.ensure_office_release()
    assert result == {'ok': True, 'installed': True, 'version': deploy.OFFICE_RELEASE['version']}
    version = deploy.OFFICE_RELEASE['version']
    assert calls == [(['apt-get', '-o', 'DPkg::Lock::Timeout=300', 'install', '-y', '-qq', '--no-install-recommends'],
                      sorted(f'{name}_{version}_amd64.deb' for name in deploy.OFFICE_DEBS))]
    assert not (tmp_path / 'srv' / 'office-download').exists() and not (tmp_path / 'DEBS').exists()


def test_office_release_rejects_an_archive_that_repeats_a_package(tmp_path, monkeypatch):
    version = deploy.OFFICE_RELEASE['version']
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode='w:gz') as bundle:
        for top in ('a', 'b'):
            for name in deploy.OFFICE_DEBS:
                info = tarfile.TarInfo(f'{top}/DEBS/{name}_{version}_amd64.deb')
                info.size = 1
                bundle.addfile(info, io.BytesIO(b'x'))
    raw = buffer.getvalue()
    monkeypatch.setattr(deploy, 'ROOT', tmp_path)
    monkeypatch.setattr(deploy, 'OFFICE_RELEASE', {**deploy.OFFICE_RELEASE, 'sha256': hashlib.sha256(raw).hexdigest(),
                                                   'bytes': len(raw)})
    monkeypatch.setattr(deploy.urllib.request, 'urlopen', lambda url, timeout: io.BytesIO(raw))
    monkeypatch.setattr(deploy, 'office_release_installed', lambda: False)
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: pytest.fail('nothing may be installed'))
    result = deploy.ensure_office_release()
    assert result['ok'] is False and 'repeats' in result['error']


@pytest.mark.parametrize('problem', ['checksum', 'missing-package', 'apt'])
def test_office_release_failure_is_reported_and_cleaned_up(tmp_path, monkeypatch, problem):
    fake_office_release(tmp_path, monkeypatch, deploy.OFFICE_DEBS[:-1] if problem == 'missing-package' else None)
    if problem == 'checksum':
        monkeypatch.setattr(deploy, 'OFFICE_RELEASE', {**deploy.OFFICE_RELEASE, 'sha256': '0' * 64})
    monkeypatch.setattr(deploy, 'office_release_installed', lambda: False)
    def command(args, *, env=None):
        if problem != 'apt':
            pytest.fail('nothing may be installed from a rejected archive')
        raise RuntimeError('synthetic dpkg failure')
    monkeypatch.setattr(deploy, 'run', command)
    result = deploy.ensure_office_release()
    assert result['ok'] is False and result['installed'] is False
    assert {'checksum': 'SHA-256', 'missing-package': 'lacks some', 'apt': 'dpkg failure'}[problem] in result['error']
    assert not (tmp_path / 'srv' / 'office-download').exists()


def test_office_release_reports_a_download_that_is_too_large(tmp_path, monkeypatch):
    raw = fake_office_release(tmp_path, monkeypatch)
    monkeypatch.setattr(deploy.urllib.request, 'urlopen', lambda url, timeout: io.BytesIO(raw + b'more'))
    monkeypatch.setattr(deploy, 'office_release_installed', lambda: False)
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: pytest.fail('nothing may be installed'))
    result = deploy.ensure_office_release()
    assert result['ok'] is False and 'larger than the pinned' in result['error']
    assert not (tmp_path / 'srv' / 'office-download').exists()


def test_office_install_failure_changes_nothing(staged_install, monkeypatch):
    root, previous = staged_install
    def fail():
        raise RuntimeError('synthetic apt failure')
    monkeypatch.setattr(deploy, 'ensure_office', fail)
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: pytest.fail('nothing may run after a failed office install'))
    with pytest.raises(RuntimeError, match='apt failure'):
        deploy.install(root / 'release.tar.gz', REVISION)
    assert (root / 'current').resolve() == previous
    assert not (root / 'releases' / REVISION).exists()


def test_failed_office_conversion_is_reported_without_blocking_the_release(staged_install, monkeypatch):
    root, previous = staged_install
    monkeypatch.setattr(deploy, 'ensure_office', lambda: [])
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: '')
    checked = []
    monkeypatch.setattr(deploy, 'office_smoke', lambda python: checked.append(python) or {'ok': False, 'detail': 'crash'})
    def reached_backup():
        raise RuntimeError('sentinel: reached backup')
    monkeypatch.setattr(deploy, 'backup', reached_backup)
    with pytest.raises(RuntimeError, match='reached backup'):
        deploy.install(root / 'release.tar.gz', REVISION)
    assert checked == [root / 'releases' / REVISION / 'backend/.venv/bin/python']
    assert (root / 'current').resolve() == previous


def test_office_smoke_is_valid_python():
    compile(deploy.OFFICE_SMOKE, 'office-smoke', 'exec')


@pytest.mark.skipif(not shutil.which('soffice'), reason='LibreOffice is only installed on the server')
def test_office_smoke_converts_chinese_word_and_ppt():
    result = subprocess.run([sys.executable, '-B', '-c', deploy.OFFICE_SMOKE], capture_output=True, text=True, timeout=300)
    assert result.returncode == 0, result.stderr
    assert '"stage": "passed"' in result.stdout


@pytest.fixture
def service_user(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'STATE', tmp_path / 'state')
    me = pwd.getpwuid(os.getuid())
    monkeypatch.setattr(deploy.pwd, 'getpwnam', lambda name: me)
    return tmp_path / 'state' / 'office-smoke'


@pytest.mark.parametrize('fail', [False, True])
def test_office_smoke_gets_its_own_writable_temp_and_cleans_up(service_user, monkeypatch, fail):
    calls = []
    def command(args, *, env=None):
        assert service_user.is_dir() and stat.S_IMODE(service_user.stat().st_mode) == 0o700
        calls.append(args)
        if fail:
            raise RuntimeError('synthetic conversion failure')
    monkeypatch.setattr(deploy, 'run', command)
    result = deploy.office_smoke(Path('/srv/python'))
    assert result['ok'] is not fail
    if fail:
        assert 'conversion failure' in result['detail']
    args = calls[0]
    assert args[:5] == ['runuser', '-u', 'yanluai', '--', 'env']
    assert f'TMPDIR={service_user}' in args and f'HOME={service_user}' in args
    assert f'XDG_CACHE_HOME={service_user / "cache"}' in args
    assert f'BAOYAN_SOFFICE={deploy.SOFFICE}' in args
    assert args[-3:] == ['-B', '-c', deploy.OFFICE_SMOKE]
    assert not service_user.exists()


def test_office_smoke_refuses_a_symlinked_work_dir(service_user, tmp_path, monkeypatch):
    service_user.parent.mkdir(parents=True)
    (tmp_path / 'elsewhere').mkdir()
    service_user.symlink_to(tmp_path / 'elsewhere')
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: pytest.fail('must not run'))
    with pytest.raises(ValueError, match='symbolic link'):
        deploy.office_smoke(Path('/srv/python'))
    assert (tmp_path / 'elsewhere').is_dir()


def test_prune_incoming_keeps_this_revision_and_the_newest_uploads(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'ROOT', tmp_path)
    incoming = tmp_path / 'incoming'
    incoming.mkdir()
    shas = [f'{i:x}' * 40 for i in range(1, 7)]
    for age, sha in enumerate(shas):
        for name in (f'yanluai-{sha}.tar.gz', f'deploy-{sha}.py'):
            (incoming / name).write_text('x')
            os.utime(incoming / name, (1_000_000 + age, 1_000_000 + age))
    current = 'f' * 40
    (incoming / f'yanluai-{current}.tar.gz').write_text('x')
    os.utime(incoming / f'yanluai-{current}.tar.gz', (1, 1))
    (incoming / 'deepseek_smoke.py').write_text('ops tool')
    (incoming / f'deploy-{"e" * 40}.py').symlink_to(incoming / 'deepseek_smoke.py')
    removed = deploy.prune_incoming(current)
    assert sorted(removed) == sorted(f'{p}-{sha}.{ext}' for sha in shas[:3] for p, ext in (('yanluai', 'tar.gz'), ('deploy', 'py')))
    left = {path.name for path in incoming.iterdir()}
    assert f'yanluai-{current}.tar.gz' in left and 'deepseek_smoke.py' in left and f'deploy-{"e" * 40}.py' in left
    assert all(f'yanluai-{sha}.tar.gz' in left for sha in shas[3:])


def test_prune_incoming_ignores_a_missing_or_linked_directory(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, 'ROOT', tmp_path)
    assert deploy.prune_incoming('a' * 40) == []
    (tmp_path / 'elsewhere').mkdir()
    (tmp_path / 'incoming').symlink_to(tmp_path / 'elsewhere')
    assert deploy.prune_incoming('a' * 40) == []


@pytest.mark.parametrize('free, ok', [(5_000_000_000, True), (900_000_000, False)])
def test_free_space_cleans_apt_and_refuses_a_disk_the_service_cannot_write(monkeypatch, free, ok):
    calls = []
    monkeypatch.setattr(deploy, 'prune_incoming', lambda revision: ['old.tar.gz'])
    monkeypatch.setattr(deploy, 'run', lambda args, *, env=None: calls.append(args))
    monkeypatch.setattr(deploy, 'disk_free', lambda: {'service_user_free_bytes': free, 'root_free_bytes': free + 2_000_000_000,
                                                      'total_bytes': 40_000_000_000})
    if ok:
        assert deploy.free_space(REVISION)[0] == ['old.tar.gz']
    else:
        with pytest.raises(RuntimeError, match='0.90 GB is free for the service user'):
            deploy.free_space(REVISION)
    assert calls == [['apt-get', 'clean']]


def test_low_disk_stops_before_anything_changes(staged_install, monkeypatch):
    root, previous = staged_install
    def full(revision):
        raise RuntimeError('synthetic full disk')
    monkeypatch.setattr(deploy, 'free_space', full)
    monkeypatch.setattr(deploy, 'ensure_office', lambda: pytest.fail('nothing may run on a full disk'))
    monkeypatch.setattr(deploy, 'ensure_office_release', lambda: pytest.fail('nothing may run on a full disk'))
    with pytest.raises(RuntimeError, match='full disk'):
        deploy.install(root / 'release.tar.gz', REVISION)
    assert (root / 'current').resolve() == previous
    assert not (root / 'releases' / REVISION).exists()


def test_office_smoke_failure_reports_disk_space(service_user, monkeypatch):
    def fail(args, *, env=None):
        raise RuntimeError('No usable temporary directory found')
    monkeypatch.setattr(deploy, 'run', fail)
    monkeypatch.setattr(deploy, 'disk_free', lambda: {'service_user_free_bytes': 0, 'root_free_bytes': 1, 'total_bytes': 2})
    result = deploy.office_smoke(Path('/srv/python'))
    assert result['ok'] is False and result['disk']['service_user_free_bytes'] == 0
    assert 'No usable temporary directory' in result['detail']
