from __future__ import annotations

from datetime import datetime, timedelta, timezone
from email.message import Message
from email.utils import format_datetime
import io
import socket
import unittest
from unittest import mock
import urllib.error

from scripts.lib.fetch_quarantine import (
    QuarantineError,
    _validate_resolved_ips,
    fetch_bytes_quarantined,
    fetch_stream_quarantined,
    parse_retry_after,
    validate_public_https_url,
)


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self._buf = io.BytesIO(body)
        self.status = status
        msg = Message()
        for k, v in (headers or {}).items():
            msg[k] = v
        self.headers = msg

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.requests: list[object] = []

    def open(self, req: object, timeout: float = 15.0) -> object:
        self.requests.append(req)
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


class FetchQuarantineTests(unittest.TestCase):
    def test_valid_public_https_url(self) -> None:
        url = "https://open.canada.ca/data/api/3/action/package_search?q=test"
        self.assertEqual(validate_public_https_url(url, allowed_hosts=["open.canada.ca"]), url)

    def test_rejects_bad_urls(self) -> None:
        bad = [
            "http://open.canada.ca/data",
            "https://open.canada.ca:8443/data",
            "https://user:pass@open.canada.ca/data",
            "https://127.0.0.1/data",
            "https://10.0.0.5/data",
            "https://localhost/data",
            "https://service.local/data",
            "https://open.canada.ca/foo\nbar",
            "https://open.canada.ca\\evil",
            "https://evil.example.org/data",
        ]
        for candidate in bad:
            with self.subTest(url=candidate):
                with self.assertRaises(QuarantineError):
                    validate_public_https_url(candidate, allowed_hosts=["open.canada.ca"])

    def test_parse_retry_after_clamps(self) -> None:
        self.assertEqual(parse_retry_after("5"), 60)
        self.assertEqual(parse_retry_after("300"), 300)
        self.assertEqual(parse_retry_after("999999"), 86400)
        self.assertEqual(parse_retry_after(None, default_seconds=420), 420)
        self.assertEqual(parse_retry_after("not-a-date", default_seconds=360), 360)

    def test_allows_single_allowlisted_redirect(self) -> None:
        hdrs = Message()
        hdrs["Location"] = "https://open.canada.ca/final.json"
        redirect = urllib.error.HTTPError("https://open.canada.ca/start", 302, "Found", hdrs, None)
        opener = _FakeOpener([redirect, _FakeResponse(b'{"ok":true}', headers={"Content-Type": "application/json"})])
        res = fetch_bytes_quarantined("https://open.canada.ca/start", ["open.canada.ca"], opener=opener)  # type: ignore[arg-type]
        self.assertEqual(res.status, 200)
        self.assertEqual(res.body, b'{"ok":true}')

    def test_blocks_disallowed_redirect_host(self) -> None:
        hdrs = Message()
        hdrs["Location"] = "https://evil.example.org/steal"
        redirect = urllib.error.HTTPError("https://open.canada.ca/start", 302, "Found", hdrs, None)
        opener = _FakeOpener([redirect])
        with self.assertRaises(QuarantineError):
            fetch_bytes_quarantined("https://open.canada.ca/start", ["open.canada.ca"], opener=opener)  # type: ignore[arg-type]

    def test_blocks_second_redirect_hop(self) -> None:
        h1 = Message()
        h1["Location"] = "https://open.canada.ca/hop1"
        h2 = Message()
        h2["Location"] = "https://open.canada.ca/hop2"
        opener = _FakeOpener([
            urllib.error.HTTPError("https://open.canada.ca/start", 301, "Moved", h1, None),
            urllib.error.HTTPError("https://open.canada.ca/hop1", 301, "Moved", h2, None),
        ])
        with self.assertRaises(QuarantineError):
            fetch_bytes_quarantined("https://open.canada.ca/start", ["open.canada.ca"], opener=opener)  # type: ignore[arg-type]

    def test_enforces_streaming_byte_cap(self) -> None:
        opener = _FakeOpener([_FakeResponse(b"A" * 1025)])
        with self.assertRaises(QuarantineError):
            fetch_bytes_quarantined("https://open.canada.ca/big", ["open.canada.ca"], max_bytes=1024, opener=opener)  # type: ignore[arg-type]

    def test_handles_304_and_429(self) -> None:
        opener304 = _FakeOpener([urllib.error.HTTPError("https://open.canada.ca/a", 304, "Not Modified", Message(), None)])
        res304 = fetch_bytes_quarantined("https://open.canada.ca/a", ["open.canada.ca"], opener=opener304)  # type: ignore[arg-type]
        self.assertTrue(res304.not_modified)
        self.assertEqual(res304.body, b"")

        h429 = Message()
        h429["Retry-After"] = "180"
        opener429 = _FakeOpener([urllib.error.HTTPError("https://open.canada.ca/b", 429, "Too Many", h429, None)])
        res429 = fetch_bytes_quarantined("https://open.canada.ca/b", ["open.canada.ca"], opener=opener429)  # type: ignore[arg-type]
        self.assertEqual(res429.status, 429)
        self.assertEqual(res429.retry_after_s, 180)

    def test_rejects_empty_port_and_fragments(self) -> None:
        bad = [
            "https://open.canada.ca:/path",
            "https://open.canada.ca/path#frag",
            "https://open.canada.ca/path#",
        ]
        for candidate in bad:
            with self.subTest(url=candidate):
                with self.assertRaises(QuarantineError):
                    validate_public_https_url(candidate, allowed_hosts=["open.canada.ca"])

    def test_validate_resolved_ips_blocks_private_and_allows_global(self) -> None:
        blocked_ips = [
            "10.0.0.1",
            "172.16.0.5",
            "192.168.1.10",
            "127.0.0.1",
            "::1",
            "169.254.169.254",
            "fe80::1",
            "::ffff:127.0.0.1",
            "::ffff:10.0.0.5",
            "::ffff:169.254.169.254",
            "64:ff9b::127.0.0.1",
            "64:ff9b::169.254.169.254",
            "64:ff9b::10.0.0.5",
            "64:ff9b:1::10.0.0.1",
        ]
        for ip_str in blocked_ips:
            with self.subTest(ip=ip_str):
                sockaddr = (ip_str, 443, 0, 0) if ":" in ip_str else (ip_str, 443)
                with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", sockaddr)]):
                    with self.assertRaises(QuarantineError):
                        _validate_resolved_ips("open.canada.ca", 443)

        with mock.patch("socket.getaddrinfo", return_value=[]):
            with self.assertRaises(QuarantineError):
                _validate_resolved_ips("open.canada.ca", 443)

        with mock.patch("socket.getaddrinfo", side_effect=socket.gaierror("NXDOMAIN")):
            with self.assertRaises(QuarantineError):
                _validate_resolved_ips("open.canada.ca", 443)

        for ok_ip in ("93.184.216.34", "2606:2800:220:1:248:1893:25c8:1946", "64:ff9b::93.184.216.34"):
            with self.subTest(ok_ip=ok_ip):
                sockaddr = (ok_ip, 443, 0, 0) if ":" in ok_ip else (ok_ip, 443)
                with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", sockaddr)]):
                    _validate_resolved_ips("open.canada.ca", 443)

        # Ensure fetch_bytes_quarantined enforces DNS check when check_dns=True
        opener = _FakeOpener([_FakeResponse(b"ok")])
        with mock.patch("socket.getaddrinfo", return_value=[(2, 1, 6, "", ("127.0.0.1", 443))]):
            with self.assertRaises(QuarantineError):
                fetch_bytes_quarantined(
                    "https://open.canada.ca/data",
                    ["open.canada.ca"],
                    opener=opener,  # type: ignore[arg-type]
                    check_dns=True,
                )

    def test_bounded_retry_on_transient_5xx_and_inline_429(self) -> None:
        sleeps: list[float] = []
        opener_502 = _FakeOpener([
            urllib.error.HTTPError("https://open.canada.ca/x", 502, "Bad Gateway", Message(), None),
            _FakeResponse(b'{"recovered":true}'),
        ])
        res = fetch_bytes_quarantined(
            "https://open.canada.ca/x",
            ["open.canada.ca"],
            opener=opener_502,  # type: ignore[arg-type]
            sleep_fn=sleeps.append,
        )
        self.assertEqual(res.status, 200)
        self.assertEqual(res.body, b'{"recovered":true}')
        self.assertEqual(sleeps, [1.0])
        self.assertEqual(len(opener_502.requests), 2)

        # Exhausts single retry on persistent 503/504
        sleeps.clear()
        opener_503 = _FakeOpener([
            urllib.error.HTTPError("https://open.canada.ca/x", 503, "Unavailable", Message(), None),
            urllib.error.HTTPError("https://open.canada.ca/x", 504, "Timeout", Message(), None),
        ])
        res2 = fetch_bytes_quarantined(
            "https://open.canada.ca/x",
            ["open.canada.ca"],
            opener=opener_503,  # type: ignore[arg-type]
            sleep_fn=sleeps.append,
        )
        self.assertEqual(res2.status, 504)
        self.assertEqual(sleeps, [1.0])

        # Inline wait on 429 when Retry-After <= 5s
        sleeps.clear()
        h_short = Message()
        h_short["Retry-After"] = "3"
        opener_429_short = _FakeOpener([
            urllib.error.HTTPError("https://open.canada.ca/y", 429, "Too Many", h_short, None),
            _FakeResponse(b"ok"),
        ])
        res3 = fetch_bytes_quarantined(
            "https://open.canada.ca/y",
            ["open.canada.ca"],
            opener=opener_429_short,  # type: ignore[arg-type]
            sleep_fn=sleeps.append,
        )
        self.assertEqual(res3.status, 200)
        self.assertEqual(sleeps, [3.0])

        # Long Retry-After returns structured FetchResult without sleeping
        sleeps.clear()
        h_long = Message()
        h_long["Retry-After"] = "120"
        opener_429_long = _FakeOpener([
            urllib.error.HTTPError("https://open.canada.ca/y", 429, "Too Many", h_long, None),
        ])
        res4 = fetch_bytes_quarantined(
            "https://open.canada.ca/y",
            ["open.canada.ca"],
            opener=opener_429_long,  # type: ignore[arg-type]
            sleep_fn=sleeps.append,
        )
        self.assertEqual(res4.status, 429)
        self.assertEqual(res4.retry_after_s, 120)
        self.assertEqual(sleeps, [])

    def test_fetch_stream_quarantined_and_byte_cap(self) -> None:
        chunks: list[bytes] = []
        opener_ok = _FakeOpener([_FakeResponse(b"line1\nline2\n")])
        res = fetch_stream_quarantined(
            "https://open.canada.ca/stream.csv",
            ["open.canada.ca"],
            chunks.append,
            max_bytes=1024,
            opener=opener_ok,  # type: ignore[arg-type]
        )
        self.assertEqual(res.status, 200)
        self.assertEqual(res.body, b"")
        self.assertEqual(b"".join(chunks), b"line1\nline2\n")

        opener_big = _FakeOpener([_FakeResponse(b"X" * 2048)])
        with self.assertRaises(QuarantineError):
            fetch_stream_quarantined(
                "https://open.canada.ca/big.csv",
                ["open.canada.ca"],
                lambda _c: None,
                max_bytes=1024,
                opener=opener_big,  # type: ignore[arg-type]
            )

    def test_http_date_retry_after_content_length_and_missing_redirect_location(self) -> None:
        future_mid = format_datetime(datetime.now(timezone.utc) + timedelta(seconds=600), usegmt=True)
        parsed_mid = parse_retry_after(future_mid)
        self.assertGreaterEqual(parsed_mid, 550)
        self.assertLessEqual(parsed_mid, 610)

        past_dt = format_datetime(datetime.now(timezone.utc) - timedelta(seconds=120), usegmt=True)
        self.assertEqual(parse_retry_after(past_dt), 60)

        far_dt = format_datetime(datetime.now(timezone.utc) + timedelta(days=5), usegmt=True)
        self.assertEqual(parse_retry_after(far_dt), 86400)

        # Early Content-Length rejection before reading body
        opener_cl = _FakeOpener([_FakeResponse(b"small", headers={"Content-Length": "999999"})])
        with self.assertRaises(QuarantineError):
            fetch_bytes_quarantined(
                "https://open.canada.ca/cl",
                ["open.canada.ca"],
                max_bytes=1024,
                opener=opener_cl,  # type: ignore[arg-type]
            )

        # Redirect without Location header raises QuarantineError
        opener_noloc = _FakeOpener([
            urllib.error.HTTPError("https://open.canada.ca/r", 302, "Found", Message(), None)
        ])
        with self.assertRaises(QuarantineError):
            fetch_bytes_quarantined(
                "https://open.canada.ca/r",
                ["open.canada.ca"],
                opener=opener_noloc,  # type: ignore[arg-type]
            )


if __name__ == "__main__":
    unittest.main()
