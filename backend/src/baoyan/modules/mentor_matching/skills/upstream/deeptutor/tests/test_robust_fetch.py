import socket
import ssl
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request

from scripts.robust_fetch import (
    _PinnedHTTPConnection,
    _PinnedHTTPSConnection,
    _PinnedTarget,
    _PublicRedirectHandler,
    _ResponseTooLarge,
    _read_limited_body,
    _remaining_seconds,
    _request_pinned,
    fetch,
    fetch_curl_cffi,
    fetch_playwright,
    fetch_urllib,
    validate_public_url,
)


class _FakeResponse:
    def __init__(self, body=b"", headers=None):
        self._body = body
        self._offset = 0
        self.headers = headers or {}

    def read(self, size):
        chunk = self._body[self._offset:self._offset + size]
        self._offset += len(chunk)
        return chunk


class RobustFetchSafetyTests(unittest.TestCase):
    def test_rejects_non_http_local_and_metadata_targets(self):
        blocked = [
            "file:///etc/passwd",
            "http://127.0.0.1:8000/",
            "http://[::1]/",
            "http://10.0.0.1/",
            "http://169.254.169.254/latest/meta-data/",
            "http://224.0.0.1/",
            "http://localhost/",
            "https://8.8.8.8:0/",
            "https://@example.com/",
            "https://user:secret@example.com/",
        ]
        with patch(
            "scripts.robust_fetch.socket.create_connection",
            side_effect=AssertionError("private target must never be connected"),
        ):
            for url in blocked:
                with self.subTest(url=url):
                    result = fetch(url)
                    self.assertFalse(result["success"])
                    self.assertIn("Unsafe URL rejected", result["error"])

    def test_accepts_a_globally_routable_literal(self):
        self.assertEqual(validate_public_url("https://8.8.8.8/"), "https://8.8.8.8/")

    def test_rejects_hostname_if_any_resolution_is_private(self):
        answers = [
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 443)),
            (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("127.0.0.1", 443)),
        ]
        with patch("scripts.robust_fetch.socket.getaddrinfo", return_value=answers):
            with self.assertRaisesRegex(ValueError, "Local, private"):
                validate_public_url("https://mixed-resolution.invalid/")

    def test_dns_answer_is_pinned_without_a_second_hostname_lookup(self):
        answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
        seen_targets = []

        def fake_request(target, timeout, attempt=0):
            seen_targets.append(target)
            return 200, {"Content-Type": "text/plain; charset=utf-8"}, b"ok"

        with patch(
            "scripts.robust_fetch.socket.getaddrinfo",
            side_effect=[answers, AssertionError("hostname was resolved twice")],
        ) as resolver, patch("scripts.robust_fetch._request_pinned", side_effect=fake_request):
            status, body = fetch_urllib("http://rebind.invalid/")

        self.assertEqual((status, body), (200, "ok"))
        self.assertEqual(resolver.call_count, 1)
        self.assertEqual(seen_targets[0].ips, ("93.184.216.34",))

    def test_connection_uses_the_validated_ip_not_the_hostname(self):
        fake_socket = Mock()
        connection = _PinnedHTTPConnection("rebind.invalid", 80, "93.184.216.34", 7)
        with patch("scripts.robust_fetch.socket.create_connection", return_value=fake_socket) as connect:
            connection.connect()
        connect.assert_called_once_with(("93.184.216.34", 80), 7, None)

        connection.request("GET", "/")
        request_bytes = b"".join(call.args[0] for call in fake_socket.sendall.call_args_list)
        self.assertIn(b"Host: rebind.invalid\r\n", request_bytes)

    def test_https_uses_original_hostname_for_sni(self):
        fake_socket = Mock()
        wrapped_socket = Mock()
        connection = _PinnedHTTPSConnection("example.com", 443, "93.184.216.34", 7)
        self.assertTrue(connection._context.check_hostname)
        self.assertEqual(connection._context.verify_mode, ssl.CERT_REQUIRED)
        connection._context.wrap_socket = Mock(return_value=wrapped_socket)
        with patch("scripts.robust_fetch.socket.create_connection", return_value=fake_socket) as connect:
            connection.connect()
        connect.assert_called_once_with(("93.184.216.34", 443), 7, None)
        connection._context.wrap_socket.assert_called_once_with(fake_socket, server_hostname="example.com")

    def test_each_redirect_is_resolved_once_and_re_pinned(self):
        first_answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
        second_answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.35", 80))]
        seen_ips = []

        def fake_request(target, timeout, attempt=0):
            seen_ips.append(target.ips)
            if attempt == 0:
                return 302, {"Location": "/next"}, b""
            return 200, {"Content-Type": "text/plain"}, b"done"

        with patch(
            "scripts.robust_fetch.socket.getaddrinfo",
            side_effect=[first_answers, second_answers, AssertionError("unexpected DNS lookup")],
        ) as resolver, patch("scripts.robust_fetch._request_pinned", side_effect=fake_request):
            status, body = fetch_urllib("http://redirect.invalid/")

        self.assertEqual((status, body), (200, "done"))
        self.assertEqual(resolver.call_count, 2)
        self.assertEqual(seen_ips, [("93.184.216.34",), ("93.184.216.35",)])

    def test_redirect_to_private_target_is_rejected_before_connect(self):
        answers = [(socket.AF_INET, socket.SOCK_STREAM, 6, "", ("93.184.216.34", 80))]
        request = Mock(return_value=(302, {"Location": "http://169.254.169.254/metadata"}, b""))
        with patch("scripts.robust_fetch.socket.getaddrinfo", return_value=answers), patch(
            "scripts.robust_fetch._request_pinned", request
        ):
            status, body = fetch_urllib("http://redirect.invalid/")
        self.assertEqual(status, 0)
        self.assertIn("not allowed", body)
        request.assert_called_once()

    def test_curl_layer_safely_skips_instead_of_resolving_again(self):
        with patch("scripts.robust_fetch.socket.getaddrinfo", side_effect=AssertionError("must not resolve")):
            self.assertIsNone(fetch_curl_cffi("https://example.com/"))

    def test_playwright_layer_skips_without_import_or_dns(self):
        with patch(
            "scripts.robust_fetch._resolve_public_target",
            side_effect=AssertionError("disabled browser layer must not resolve DNS"),
        ):
            self.assertIsNone(fetch_playwright("https://example.com/"))

    def test_js_mode_fails_closed_before_dns(self):
        with patch(
            "scripts.robust_fetch._resolve_public_target",
            side_effect=AssertionError("disabled JS mode must not resolve DNS"),
        ):
            result = fetch("https://example.com/", use_js=True)
        self.assertFalse(result["success"])
        self.assertIn("disabled for safety", result["error"])

    def test_multiple_ips_share_one_deadline(self):
        target = _PinnedTarget(
            "http://multi.invalid/",
            "http",
            "multi.invalid",
            80,
            ("93.184.216.34", "93.184.216.35"),
        )
        seen_timeouts = []

        class FailingConnection:
            def __init__(self, hostname, port, pinned_ip, timeout):
                seen_timeouts.append(timeout)

            def request(self, method, path, headers):
                raise OSError("connect failed")

            def close(self):
                pass

        with patch("scripts.robust_fetch.time.monotonic", side_effect=[101.0, 104.0]), patch(
            "scripts.robust_fetch._PinnedHTTPConnection", FailingConnection
        ):
            with self.assertRaisesRegex(OSError, "connect failed"):
                _request_pinned(target, deadline=110.0)
        self.assertEqual(seen_timeouts, [9.0, 6.0])

    def test_redirects_share_one_deadline(self):
        remaining = []
        deadlines = []

        def fake_request(target, deadline, attempt=0):
            deadlines.append(deadline)
            remaining.append(_remaining_seconds(deadline))
            if attempt == 0:
                return 302, {"Location": "/next"}, b""
            return 200, {"Content-Type": "text/plain"}, b"done"

        with patch("scripts.robust_fetch.time.monotonic", side_effect=[100.0, 102.0, 107.0]), patch(
            "scripts.robust_fetch._request_pinned", side_effect=fake_request
        ):
            status, body = fetch_urllib("http://8.8.8.8/", timeout=10)
        self.assertEqual((status, body), (200, "done"))
        self.assertEqual(deadlines, [110.0, 110.0])
        self.assertEqual(remaining, [8.0, 3.0])

    def test_rejects_declared_oversized_response_before_reading(self):
        response = _FakeResponse(headers={"Content-Length": "9"})
        response.read = Mock(side_effect=AssertionError("oversized response must not be read"))
        with patch("scripts.robust_fetch.MAX_WIRE_BYTES", 8):
            with self.assertRaisesRegex(_ResponseTooLarge, "compressed-body"):
                _read_limited_body(response)

    def test_streaming_limit_rejects_oversized_response_without_content_length(self):
        response = _FakeResponse(b"123456789")
        with patch("scripts.robust_fetch.MAX_WIRE_BYTES", 8), patch(
            "scripts.robust_fetch.READ_CHUNK_BYTES", 4
        ):
            with self.assertRaisesRegex(_ResponseTooLarge, "compressed-body"):
                _read_limited_body(response)

    def test_gzip_decompression_limit_stops_expansion(self):
        import gzip

        response = _FakeResponse(
            gzip.compress(b"A" * 256),
            {"Content-Encoding": "gzip"},
        )
        with patch("scripts.robust_fetch.MAX_WIRE_BYTES", 1024), patch(
            "scripts.robust_fetch.MAX_BODY_BYTES", 32
        ):
            with self.assertRaisesRegex(_ResponseTooLarge, "decompressed-body"):
                _read_limited_body(response)

    def test_policy_or_size_failure_does_not_fall_back_to_a_weaker_layer(self):
        with patch(
            "scripts.robust_fetch.fetch_urllib",
            return_value=(0, "Error: Response exceeds decompressed-body limit"),
        ), patch(
            "scripts.robust_fetch.fetch_playwright",
            side_effect=AssertionError("unsafe fallback attempted"),
        ):
            result = fetch("http://8.8.8.8/")
        self.assertFalse(result["success"])
        self.assertEqual(result["error"], "Response exceeds decompressed-body limit")

    def test_redirect_handler_rejects_private_destination(self):
        request = Request("https://8.8.8.8/")
        with self.assertRaisesRegex(ValueError, "Local, private"):
            _PublicRedirectHandler().redirect_request(
                request, None, 302, "Found", {}, "http://169.254.169.254/latest/meta-data/"
            )


if __name__ == "__main__":
    unittest.main()
