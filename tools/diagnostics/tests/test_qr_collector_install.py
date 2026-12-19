import hashlib
import importlib.util
import json
from pathlib import Path
import tempfile
import sqlite3
import subprocess
import zipfile
from contextlib import ExitStack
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


class RollbackTests(unittest.TestCase):
    def exercise_restart_failure(self, failure, rollback_fails=False, probe_fails=False):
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
            manifest.write_text(json.dumps({'assets':{'linux-amd64':{'sha256':expected}}}))
            env=mapped('/etc/yanluai/workbench.env');env.parent.mkdir(parents=True)
            data=mapped('/var/lib/yanluai/xhs-app');data.mkdir(parents=True);env.write_text('XHS_APP_DATA_DIR='+str(data))
            db=sqlite3.connect(data/'tasks.sqlite3');db.execute('CREATE TABLE research_tasks(status TEXT)');db.close()
            lock=mapped('/run/lock/yanluai-deploy.lock');lock.parent.mkdir(parents=True)
            original_open=open
            def mapped_open(path,*args,**kwargs):
                return original_open(mapped(path) if str(path).startswith('/run/') else path,*args,**kwargs)
            current=unittest.mock.Mock();current.resolve.return_value=release
            restarts=[]
            def execute(args,timeout=60):
                if args[:2]==['systemctl','restart']:
                    restarts.append((list(args),binary.read_bytes()))
                    if len(restarts)==1 and not probe_fails:raise failure
                    if rollback_fails:raise RuntimeError('second restart failed')
                    return ''
                if args[:2]==['systemctl','is-active']:return ''
                raise AssertionError('Unexpected external command')
            def run(args,**kwargs):
                return unittest.mock.Mock(returncode=1 if probe_fails else 0,stderr='RuntimeError: probe stub failed\n' if probe_fails else '')
            with ExitStack() as stack:
                for name,value in {'Path':mapped,'CURRENT':current,'INCOMING':incoming,'BINARY':binary,'EXPECTED':expected,'execute':execute}.items():
                    stack.enter_context(patch.object(module,name,value))
                stack.enter_context(patch('builtins.open',mapped_open))
                stack.enter_context(patch.object(module.os,'geteuid',return_value=0))
                stack.enter_context(patch.object(module.os,'chown'))
                stack.enter_context(patch.object(module.os,'umask'))
                stack.enter_context(patch.object(module.pwd,'getpwnam',return_value=unittest.mock.Mock(pw_uid=1,pw_gid=1)))
                if probe_fails:stack.enter_context(patch.object(module.subprocess,'run',side_effect=run))
                with self.assertRaises(Exception) as raised:module.main()
            self.assertEqual(binary.read_bytes(),b'old')
            self.assertEqual(len(restarts),2)
            self.assertEqual(restarts[0][1],b'new')
            self.assertEqual(restarts[-1][1],b'old')
            self.assertEqual(restarts[-1][0],['systemctl','restart','yanluai-xhs-sessions','yanluai-xhs-mcp'])
            if rollback_fails:self.assertIn('rollback failed',str(raised.exception))
            elif probe_fails:self.assertIn('browser probe failed',str(raised.exception))
            else:self.assertIs(raised.exception,failure)

    def test_probe_failure_after_install_restores_binary_and_reloads_both_units(self):
        self.exercise_restart_failure(RuntimeError('unused'),probe_fails=True)

    def test_partial_restart_failure_reloads_both_units_after_restore(self):
        self.exercise_restart_failure(RuntimeError('partial restart failure'))

    def test_partial_restart_timeout_reloads_both_units_after_restore(self):
        self.exercise_restart_failure(subprocess.TimeoutExpired('systemctl',60))

    def test_rollback_restart_failure_is_explicit(self):
        self.exercise_restart_failure(RuntimeError('partial restart failure'),rollback_fails=True)

if __name__=='__main__':unittest.main()
