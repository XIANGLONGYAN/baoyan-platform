import importlib.util
from pathlib import Path
import sqlite3
import hashlib
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import tempfile
import uuid

spec = importlib.util.spec_from_file_location('incident', Path(__file__).parents[1] / 'xhs_owner_incident.py')
incident = importlib.util.module_from_spec(spec)
spec.loader.exec_module(incident)


class OwnerIncidentTests(unittest.TestCase):
    def test_scan_events_require_unique_live_instance_and_use_strict_runtime_schema(self):
        from baoyan.modules.xiaohongshu import session_service
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            with patch.object(session_service, 'read_scan_events') as read:
                self.assertFalse(incident.current_scan_events(state, [])['inspected'])
                self.assertFalse(incident.current_scan_events(state, [{'instance_id': 'PRIVATE'}])['inspected'])
                read.assert_not_called()
                read.return_value = [{'stage': 'checked', 'code': 'not_logged_in'}]
                result = incident.current_scan_events(state, [{'instance_id': 'a' * 32}])
                self.assertTrue(result['inspected'])
                self.assertTrue(result['owner_correlated'])
                read.assert_called_once_with(state, 'a' * 32)
                read.side_effect = ValueError('PRIVATE_COOKIE')
                result = incident.current_scan_events(state, [{'instance_id': 'a' * 32}])
                self.assertFalse(result['inspected'])
                self.assertNotIn('PRIVATE', str(result))

    def test_fixed_window_filters_private_fields_and_does_not_claim_owner_correlation(self):
        event = {'event': 'xhs_session', 'request_id': 'a' * 16, 'phase': 'qr_fetch',
                 'outcome': 'failed', 'elapsed_ms': 25000, 'error_type': 'TimeoutError',
                 'cookie': 'PRIVATE', 'owner': 'PRIVATE'}
        raw = '\n'.join(json.dumps({'MESSAGE': json.dumps(value), '__REALTIME_TIMESTAMP': '1796276700000000'})
                        for value in [event, event | {'request_id': 'PRIVATE'}, event | {'phase': 'PRIVATE'}])
        with patch.object(incident.subprocess, 'run', return_value=SimpleNamespace(stdout=raw, returncode=0)) as run:
            result = incident.incident_window()
        self.assertTrue(result['inspected'])
        self.assertFalse(result['owner_correlated'])
        self.assertEqual(len(result['events']), 1)
        self.assertNotIn('PRIVATE', str(result))
        self.assertIn('2026-12-03 05:30:00 UTC', run.call_args.args[0])
        self.assertIn('2026-12-03 06:00:00 UTC', run.call_args.args[0])

    def test_duplicate_exact_identity_stops_before_cookie_or_process_inspection(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            config = root / 'env'
            config.write_text('ACCOUNT_DATA_DIR=' + str(root))
            with sqlite3.connect(root / 'accounts.sqlite3') as db:
                db.execute('CREATE TABLE user (id TEXT, display_name TEXT, email TEXT)')
                db.executemany('INSERT INTO user VALUES (?,?,?)', [
                    (str(uuid.uuid4()), 'Guo', 'private@example.invalid'),
                    (str(uuid.uuid4()), 'Stephen Guo', 'PRIVATE@example.invalid')])
            with patch.object(incident, 'TARGET_EMAIL_SHA256', hashlib.sha256(b'private@example.invalid').hexdigest()), \
                    patch.object(incident, 'CONFIG', config), patch.object(incident.os, 'geteuid', return_value=0), \
                    patch.object(incident, 'emit') as emit, \
                    patch.object(incident, 'cookie_metadata', side_effect=AssertionError('must not inspect')), \
                    patch.object(incident.subprocess, 'run', side_effect=AssertionError('must not probe')):
                incident.main()
            self.assertEqual(emit.call_args.kwargs['matching_accounts'], 2)
            self.assertFalse(emit.call_args.kwargs['unique_owner'])

    def test_identity_lookup_projects_only_identity_fields_and_normalizes_uuid(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / 'accounts.sqlite3'
            identifier = uuid.uuid4()
            with sqlite3.connect(database) as db:
                db.execute('CREATE TABLE user (id TEXT, display_name TEXT, email TEXT, hashed_password TEXT)')
                db.executemany('INSERT INTO user VALUES (?,?,?,?)', [
                    (identifier.hex, 'Stephen', 'stephenguo30@example.invalid', 'never-fetch'),
                    (uuid.uuid4().hex, 'Someone', 'someone@example.invalid', 'never-fetch')])
            with patch.object(incident, 'TARGET_EMAIL_SHA256', hashlib.sha256(b'stephenguo30@example.invalid').hexdigest()):
                self.assertEqual(incident.resolve_owner(database), (str(identifier), 1))
            with patch.object(incident, 'TARGET_EMAIL_SHA256', hashlib.sha256(b'other@example.invalid').hexdigest()):
                self.assertEqual(incident.resolve_owner(database), (None, 0))
            with incident.readonly(database) as db:
                with self.assertRaises(sqlite3.OperationalError):
                    db.execute('DELETE FROM user')

    def test_cookie_metadata_never_reads_cookie_or_follows_symlink(self):
        with tempfile.TemporaryDirectory() as folder:
            state = Path(folder)
            cookie = state / 'cookies.json'
            cookie.write_text('PRIVATE_COOKIE_CONTENT')
            with patch.object(Path, 'read_text', side_effect=AssertionError('content forbidden')), \
                    patch.object(Path, 'read_bytes', side_effect=AssertionError('content forbidden')):
                result = incident.cookie_metadata(state)
                self.assertEqual(result['cookie']['bytes'], 22)
                self.assertFalse(result['confirmed_login']['exists'])
                cookie.unlink()
                cookie.symlink_to(state / 'absent')
                result = incident.cookie_metadata(state)
                self.assertFalse(result['cookie']['regular'])
                self.assertIsNone(result['cookie']['bytes'])

    def test_task_results_exclude_prompts_and_arbitrary_error_or_status_text(self):
        with tempfile.TemporaryDirectory() as folder:
            database = Path(folder) / 'tasks.sqlite3'
            owner = str(uuid.uuid4())
            with sqlite3.connect(database) as db:
                db.execute('CREATE TABLE research_tasks (owner_id TEXT, status TEXT, updated_at TEXT, error_json TEXT, request_json TEXT)')
                db.executemany('INSERT INTO research_tasks VALUES (?,?,?,?,?)', [
                    (owner, 'failed', '2026-12-03T01:00:00Z', '{"code":"LOGIN_REQUIRED","message":"PRIVATE"}', 'PRIVATE'),
                    (owner, 'PRIVATE', 'PRIVATE', '{"code":"PRIVATE"}', 'PRIVATE'),
                    (str(uuid.uuid4()), 'failed', '2026-12-03', '{"code":"PRIVATE_OTHER_OWNER"}', 'PRIVATE')])
            result = incident.task_metadata(database, owner)
            self.assertNotIn('PRIVATE', str(result))
            self.assertEqual(len(result['recent']), 2)
            self.assertEqual(result['recent'][1]['error_code'], 'LOGIN_REQUIRED')


if __name__ == '__main__':
    unittest.main()
