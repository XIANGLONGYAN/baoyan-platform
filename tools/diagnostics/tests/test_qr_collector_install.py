import hashlib
import io
import importlib.util
import json
from pathlib import Path
import tempfile
import sqlite3
import subprocess
import zipfile
from contextlib import ExitStack, redirect_stdout
import unittest
from unittest.mock import patch

spec=importlib.util.spec_from_file_location('install_qr',Path(__file__).parents[1]/'install_qr_collector.py')
module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)

class ArtifactTests(unittest.TestCase):
    def test_selected_archive_uses_reviewed_identity_before_writing_handoff(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);archive=root/'artifact.zip'
            binary=b'reviewed';expected=hashlib.sha256(binary).hexdigest()
            good={'binary_sha256':expected,'upstream_commit':module.COMMIT,'platform':'linux-amd64'}
            cases=[(b'other',good), (binary,good|{'binary_sha256':'other'}),
                   (binary,good|{'upstream_commit':'other'}), (binary,good|{'platform':'windows-amd64'})]
            with patch.object(module,'EXPECTED',expected):
                for payload,receipt in cases:
                    with self.subTest(receipt=receipt,payload=payload):
                        with zipfile.ZipFile(archive,'w') as z:
                            z.writestr('xiaohongshu-mcp-linux-amd64',payload)
                            z.writestr('receipt.json',json.dumps(receipt))
                        with self.assertRaises(ValueError):module.unpack_artifact(archive,root)
                        self.assertFalse((root/'collector-qr174').exists())
                with zipfile.ZipFile(archive,'w') as z:
                    z.writestr('xiaohongshu-mcp-linux-amd64',binary)
                    z.writestr('receipt.json',json.dumps(good|{'patch_note':'auxiliary metadata accepted'}))
                module.unpack_artifact(archive,root)
                manifest={'assets':{'linux-amd64':{'sha256':expected}}}
                module.require_artifact(root/'collector-qr174',root/'collector-qr174-receipt.json',manifest)
                self.assertEqual((root/'collector-qr174').read_bytes(),binary)

    def test_selected_archive_rejects_extra_or_duplicate_members(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);archive=root/'artifact.zip'
            for members in [('xiaohongshu-mcp-linux-amd64','receipt.json','../unexpected'),
                            ('xiaohongshu-mcp-linux-amd64','receipt.json','receipt.json')]:
                with self.subTest(members=members):
                    with zipfile.ZipFile(archive,'w') as z:
                        for name in members:z.writestr(name,b'not read')
                    with self.assertRaises(ValueError):module.unpack_artifact(archive,root)
                    self.assertFalse((root/'collector-qr174').exists())

    def test_corruption_manifest_drift_and_receipt_drift_block_install(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);binary=root/'binary';receipt=root/'receipt';binary.write_bytes(b'reviewed')
            expected=hashlib.sha256(b'reviewed').hexdigest();data={'binary_sha256':expected,'upstream_commit':module.COMMIT,'platform':'linux-amd64'}
            manifest={'assets':{'linux-amd64':{'sha256':expected}}}
            with patch.object(module,'EXPECTED',expected):
                receipt.write_text(json.dumps(data));module.require_artifact(binary,receipt,manifest)
                binary.write_bytes(b'corrupt')
                with self.assertRaises(ValueError):module.require_artifact(binary,receipt,manifest)
                binary.write_bytes(b'reviewed');receipt.write_text(json.dumps(data|{'upstream_commit':'unreviewed'}))
                with self.assertRaises(ValueError):module.require_artifact(binary,receipt,manifest)
                receipt.write_text(json.dumps(data));manifest['assets']['linux-amd64']['sha256']='old'
                with self.assertRaises(ValueError):module.require_artifact(binary,receipt,manifest)
    def test_symlink_artifact_is_rejected_before_reading(self):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder);binary=root/'binary';binary.symlink_to(root/'private')
            with self.assertRaises(ValueError):module.require_artifact(binary,root/'receipt',{})


class ProbeTests(unittest.TestCase):
    def test_exit_codes_only_no_output_and_no_implicit_success(self):
        cases = [
            (0, 'probe_process_failed'), (1, 'probe_process_failed'),
            (124, 'probe_process_timeout'), (-9, 'probe_process_failed'),
            (126, 'probe_process_failed'), (127, 'probe_process_failed'),
            (module.PROBE_SUCCESS, None),
            *((code, name) for name, code in module.PROBE_EXIT.items()),
        ]
        self.assertNotIn(module.PROBE_SUCCESS, module.PROBE_EXIT.values())
        self.assertEqual(len(set(module.PROBE_EXIT.values())), len(module.PROBE_EXIT))
        for code, stage in cases:
            with self.subTest(exit=code):
                fake = subprocess.CompletedProcess([], code, b'private-marker', b'private-marker')
                with patch.object(module.subprocess, 'run', return_value=fake) as run:
                    if stage is None:
                        module._check_browser(Path('/fixture'))
                    else:
                        with self.assertRaises(RuntimeError) as raised:
                            module._check_browser(Path('/fixture'))
                        self.assertEqual(str(raised.exception), 'Installed collector browser probe failed [' + stage + ']')
                    run.assert_called_once()
                    args, kwargs = run.call_args
                    self.assertEqual(args[0][-5:], ['/fixture/backend/.venv/bin/python', '-I', '-B', '-', '--browser-probe'])
                    self.assertEqual(args[0][3:7], ['runuser', '-u', 'yanluai', '--'])
                    self.assertEqual(kwargs['input'], Path(module.__file__).read_bytes())
                    self.assertEqual(kwargs['stdout'], subprocess.DEVNULL)
                    self.assertEqual(kwargs['stderr'], subprocess.DEVNULL)
                    self.assertEqual(kwargs['env']['XHS_SESSION_SOCKET'], '/run/yanluai-xhs-sessions/service.sock')

    def test_process_timeout_never_exposes_output(self):
        problem = subprocess.TimeoutExpired('fixture', 90, output=b'private-marker', stderr=b'private-marker')
        with patch.object(module.subprocess, 'run', side_effect=problem):
            with self.assertRaises(RuntimeError) as raised:
                module._check_browser(Path('/fixture'))
        self.assertEqual(str(raised.exception), 'Installed collector browser probe failed [probe_process_timeout]')

    def test_one_active_service_cannot_mask_a_failed_sibling(self):
        for unit in module.SERVICES:
            def check(args, timeout=60):
                if args[:2] == ['systemctl', 'is-active']:
                    self.assertEqual(len(args), 4)
                    if args[-1] == unit:
                        raise RuntimeError('inactive')
            with self.subTest(unit=unit), patch.object(module, 'execute', side_effect=check):
                with self.assertRaisesRegex(RuntimeError, 'inactive'):
                    module._restart_services()


class RollbackTests(unittest.TestCase):
    def exercise_install(self, failure=None, rollback_fails=False, probe_fails=False, probe_code=1,
                         inactive_after_restore=False, bad_restore=False, inactive_after_probe=False):
        with tempfile.TemporaryDirectory() as folder:
            root=Path(folder)
            def mapped(value):
                value=str(value)
                if value.startswith(('/srv/', '/var/', '/etc/', '/run/')):
                    return root/value.lstrip('/')
                return Path(value)
            release=mapped('/srv/yanluai/releases/reviewed');release.mkdir(parents=True)
            incoming=mapped('/srv/yanluai/incoming');incoming.mkdir(parents=True)
            binary=mapped('/var/lib/yanluai/xhs-mcp/bin/collector');binary.parent.mkdir(parents=True);binary.write_bytes(b'old')
            expected=hashlib.sha256(b'new').hexdigest()
            artifact=incoming/'collector-qr174';artifact.write_bytes(b'new')
            (incoming/'collector-qr174-receipt.json').write_text(json.dumps({'binary_sha256':expected,'upstream_commit':module.COMMIT,'platform':'linux-amd64'}))
            manifest=release/'backend/src/baoyan/modules/xiaohongshu/connector/upstream.json';manifest.parent.mkdir(parents=True)
            old_manifest=json.dumps({'assets':{'linux-amd64':{'sha256':hashlib.sha256(b'old').hexdigest()}}})
            manifest.write_text(old_manifest)
            (incoming/'collector-qr174-manifest.json').write_text(json.dumps({'assets':{'linux-amd64':{'sha256':expected}}}))
            env=mapped('/etc/yanluai/workbench.env');env.parent.mkdir(parents=True)
            data=mapped('/var/lib/yanluai/xhs-app');data.mkdir(parents=True);env.write_text('XHS_APP_DATA_DIR='+str(data))
            db=sqlite3.connect(data/'tasks.sqlite3');db.execute('CREATE TABLE research_tasks(status TEXT)');db.close()
            lock=mapped('/run/lock/yanluai-deploy.lock');lock.parent.mkdir(parents=True)
            original_open=open
            def mapped_open(path,*args,**kwargs):
                return original_open(mapped(path) if str(path).startswith('/run/') else path,*args,**kwargs)
            current=unittest.mock.Mock();current.resolve.return_value=release
            restarts=[]
            verified=[]
            def execute(args,timeout=60):
                if args[:2]==['systemctl','restart']:
                    restarts.append((list(args),binary.read_bytes()))
                    if len(restarts)==1 and failure is not None and not probe_fails and not inactive_after_probe:raise failure
                    if rollback_fails:raise RuntimeError('second restart failed')
                    return ''
                if args[:2]==['systemctl','is-active']:
                    verified.append((binary.read_bytes(), args[-1]))
                    if inactive_after_probe and len(restarts)==1 and len(verified)>len(module.SERVICES) and args[-1]=='yanluai-xhs-mcp':
                        raise failure
                    if inactive_after_restore and len(restarts)==2 and args[-1]=='yanluai-worker':
                        raise RuntimeError('inactive after restore')
                    return ''
                raise AssertionError('Unexpected external command')
            def run(args,**kwargs):
                return unittest.mock.Mock(returncode=probe_code if probe_fails else module.PROBE_SUCCESS,stderr='private-marker')
            original_digest=module.digest
            def digest(path):
                if bad_restore and path==binary and len(restarts)==1 and path.read_bytes()==b'old':
                    return 'mismatch'
                return original_digest(path)
            with ExitStack() as stack:
                for name,value in {'Path':mapped,'CURRENT':current,'INCOMING':incoming,'BINARY':binary,'EXPECTED':expected,'execute':execute}.items():
                    stack.enter_context(patch.object(module,name,value))
                stack.enter_context(patch('builtins.open',mapped_open))
                stack.enter_context(patch.object(module.os,'geteuid',return_value=0))
                stack.enter_context(patch.object(module.os,'chown'))
                stack.enter_context(patch.object(module.os,'umask'))
                stack.enter_context(patch.object(module,'digest',digest))
                stack.enter_context(patch.object(module.pwd,'getpwnam',return_value=unittest.mock.Mock(pw_uid=1,pw_gid=1)))
                probe=stack.enter_context(patch.object(module.subprocess,'run',side_effect=run))
                if failure is None and not probe_fails:
                    stream=io.StringIO()
                    with redirect_stdout(stream):
                        module.main()
                    record=json.loads(stream.getvalue())
                    self.assertTrue(record['installed'])
                    self.assertEqual(record['browser_probe'],'passed')
                    self.assertEqual(record['binary_sha256'],expected)
                    self.assertFalse(record['real_user_session_modified'])
                    self.assertEqual(binary.read_bytes(),b'new')
                    self.assertEqual(manifest.read_text(),old_manifest)
                    self.assertEqual(len(restarts),1)
                    self.assertEqual(verified,[(b'new', unit) for unit in module.SERVICES]*2)
                    probe.assert_called_once()
                    return
                with self.assertRaises(Exception) as raised:module.main()
                if inactive_after_probe:probe.assert_called_once()
            self.assertEqual(binary.read_bytes(),b'old')
            self.assertEqual(manifest.read_text(),old_manifest)
            self.assertNotIn('private-marker',str(raised.exception))
            if bad_restore:
                self.assertIn('rollback failed', str(raised.exception))
                return
            self.assertEqual(len(restarts),2)
            self.assertEqual(restarts[0][1],b'new')
            self.assertEqual(restarts[-1][1],b'old')
            self.assertEqual(restarts[-1][0],['systemctl','restart','yanluai-xhs-sessions','yanluai-xhs-mcp'])
            if rollback_fails or inactive_after_restore:
                self.assertIn('rollback failed',str(raised.exception))
                return
            self.assertIn('rollback verified',raised.exception.__notes__[0])
            self.assertEqual([unit for body,unit in verified if body==b'old'],list(module.SERVICES))
            if probe_fails:
                self.assertIn('browser probe failed',str(raised.exception))
                self.assertEqual([unit for body,unit in verified if body==b'new'],list(module.SERVICES))
            else:self.assertIs(raised.exception,failure)

    def test_reviewed_manifest_can_install_before_the_application_update(self):
        self.exercise_install()

    def test_probe_failure_after_install_restores_binary_and_reloads_both_units(self):
        self.exercise_install(probe_fails=True)

    def test_shared_service_exiting_during_browser_probe_rolls_back_without_a_second_probe(self):
        self.exercise_install(RuntimeError('shared unit stopped'),inactive_after_probe=True)

    def test_exact_probe_stage_and_timeout_each_trigger_restore(self):
        for code in [module.PROBE_EXIT['login_domestic_dom_timeout'], 124, 0]:
            with self.subTest(code=code):
                self.exercise_install(probe_fails=True,probe_code=code)

    def test_wrong_digest_or_partly_active_restore_never_counts_as_recovered(self):
        self.exercise_install(RuntimeError('restart failed'),bad_restore=True)
        self.exercise_install(RuntimeError('restart failed'),inactive_after_restore=True)

    def test_partial_restart_failure_reloads_both_units_after_restore(self):
        self.exercise_install(RuntimeError('partial restart failure'))

    def test_partial_restart_timeout_reloads_both_units_after_restore(self):
        self.exercise_install(subprocess.TimeoutExpired('systemctl',60))

    def test_rollback_restart_failure_is_explicit(self):
        self.exercise_install(RuntimeError('partial restart failure'),rollback_fails=True)

if __name__=='__main__':unittest.main()
