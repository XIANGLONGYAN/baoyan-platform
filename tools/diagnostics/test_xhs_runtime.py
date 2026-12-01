"""The public diagnosis must never reproduce sensitive journal content."""
import importlib.util
import json
from pathlib import Path
import unittest

spec = importlib.util.spec_from_file_location('xhs_runtime', Path(__file__).with_name('xhs_runtime.py'))
runtime = importlib.util.module_from_spec(spec)
spec.loader.exec_module(runtime)


class SanitizedJournalTests(unittest.TestCase):
    def test_request_queries_owner_ids_and_exception_messages_never_leave_summary(self):
        raw = ('INFO: 127.0.0.1 - "POST /web-api/xhs/connection/qr?replace_qr=SECRET_QR HTTP/1.1" 503 Service Unavailable\n'
               'Cookie=SECRET_COOKIE owner=SECRET_OWNER\n'
               'TimeoutError: upstream token=SECRET_TOKEN\n'
               'POST /web-api/xhs/connection/status HTTP/1.1 200\n')
        result = runtime.summarize_journal(raw)
        self.assertEqual(result['qr_http_status_counts'], {'503': 1})
        self.assertEqual(result['known_error_counts'], {'TimeoutError': 1})
        self.assertFalse(result['qr_phase_markers_present'])
        self.assertNotIn('SECRET', json.dumps(result))
        self.assertNotIn('/web-api', json.dumps(result))

    def test_empty_or_unrelated_logs_do_not_invent_a_failure(self):
        self.assertEqual(runtime.summarize_journal('')['qr_http_status_counts'], {})
        self.assertEqual(runtime.summarize_journal('token=hidden')['known_error_counts'], {})
        self.assertFalse(runtime.summarize_journal('')['historical_qr_latency_available'])


if __name__ == '__main__':
    unittest.main()
