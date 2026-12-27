from __future__ import annotations

from email.message import Message
import io
import unittest
import urllib.error

from scripts.lib.fetch_quarantine import (
    QuarantineError,
    fetch_bytes_quarantined,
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


if __name__ == "__main__":
    unittest.main()
