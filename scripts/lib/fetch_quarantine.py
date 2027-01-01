#!/usr/bin/env python3
"""Strict HTTPS/443 fetch quarantine for EyeEh GovData (Invariant G4 / E6 parity)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import ipaddress
import re
import socket
import ssl
import time
from typing import Callable, Iterable
import urllib.error
import urllib.parse
import urllib.request

USER_AGENT = "EyeEh-GovDataMirror/1.0 (+https://govdata.eyeeh.ca)"
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
MAX_REDIRECTS = 1
MAX_TRANSIENT_RETRIES = 1
MAX_INLINE_429_WAIT_S = 5
STREAM_CHUNK_BYTES = 64 * 1024
MIN_RETRY_AFTER_S = 60
MAX_RETRY_AFTER_S = 86400
_TRANSIENT_STATUSES = frozenset({502, 503, 504})
_NAT64_WELL_KNOWN_NET = ipaddress.IPv6Network("64:ff9b::/96")
_NAT64_LOCAL_USE_NET = ipaddress.IPv6Network("64:ff9b:1::/48")

PUBLIC_FQDN_RE = re.compile(
    r"^(?=.{4,253}$)(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$"
)


class QuarantineError(ValueError):
    """Raised when a URL, redirect, or response violates fetch quarantine rules."""


@dataclass(frozen=True)
class FetchResult:
    url: str
    status: int
    body: bytes
    content_type: str | None
    etag: str | None
    last_modified: str | None
    not_modified: bool = False
    retry_after_s: int | None = None


class _NoRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # type: ignore[no-untyped-def]
        return None


def validate_public_https_url(
    url: object,
    allowed_hosts: Iterable[str] | None = None,
    label: str = "url",
) -> str:
    """Validate that url is an HTTPS port-443 public FQDN URL inside allowed_hosts."""
    if not isinstance(url, str) or not url.strip():
        raise QuarantineError(f"{label} must be a non-empty https:// URL")
    if any(ord(ch) < 0x20 or ord(ch) == 0x7F or ch.isspace() or ch == "\\" for ch in url):
        raise QuarantineError(f"{label} contains control, whitespace, or backslash characters")
    if "#" in url:
        raise QuarantineError(f"{label} must not contain a URL fragment")

    parsed = urllib.parse.urlparse(url)
    if parsed.scheme != "https":
        raise QuarantineError(f"{label} must use https:// scheme")
    if parsed.username is not None or parsed.password is not None:
        raise QuarantineError(f"{label} must not contain URL credentials")
    if parsed.netloc.endswith(":"):
        raise QuarantineError(f"{label} must not have an empty port")

    try:
        port = parsed.port
    except ValueError as exc:
        raise QuarantineError(f"{label} has an invalid port") from exc
    if port not in (None, 443):
        raise QuarantineError(f"{label} must use port 443, got {port}")

    host = (parsed.hostname or "").lower()
    if not host:
        raise QuarantineError(f"{label} is missing hostname")

    try:
        ipaddress.ip_address(host)
    except ValueError:
        pass
    else:
        raise QuarantineError(f"{label} must not use an IP literal: {host}")

    if (
        host == "localhost"
        or host.endswith(".localhost")
        or host.endswith(".local")
        or host.endswith(".internal")
        or not PUBLIC_FQDN_RE.fullmatch(host)
    ):
        raise QuarantineError(f"{label} must use a public FQDN hostname, got {host}")

    if allowed_hosts is not None:
        normalized = {h.strip().lower() for h in allowed_hosts if h and h.strip()}
        if not normalized or host not in normalized:
            raise QuarantineError(f"{label} host {host!r} is not in allowed_hosts")

    return url


def _validate_resolved_ips(host: str, port: int = 443) -> None:
    """Resolve host via DNS and reject any non-public, private, loopback, or link-local IP."""
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as exc:
        raise QuarantineError(f"DNS lookup failed for {host!r}: {exc}") from exc
    if not infos:
        raise QuarantineError(f"DNS lookup returned no addresses for {host!r}")
    for info in infos:
        raw_addr = str(info[4][0]).split("%", 1)[0]
        try:
            ip = ipaddress.ip_address(raw_addr)
        except ValueError as exc:
            raise QuarantineError(f"Invalid resolved IP {raw_addr!r} for {host!r}") from exc
        if isinstance(ip, ipaddress.IPv6Address):
            if ip in _NAT64_LOCAL_USE_NET:
                raise QuarantineError(f"DNS resolved {host!r} to local-use NAT64 IP {ip}")
            if ip in _NAT64_WELL_KNOWN_NET:
                ip = ipaddress.IPv4Address(int(ip) & 0xFFFFFFFF)
            elif ip.ipv4_mapped is not None:
                ip = ip.ipv4_mapped
        if (
            not ip.is_global
            or ip.is_private
            or ip.is_loopback
            or ip.is_link_local
            or ip.is_multicast
            or ip.is_reserved
            or ip.is_unspecified
        ):
            raise QuarantineError(f"DNS resolved {host!r} to non-public IP {ip}")


def parse_retry_after(value: str | None, default_seconds: int = 360) -> int:
    """Parse numeric seconds or HTTP-date Retry-After header clamped to [60, 86400]."""
    if not value or not value.strip():
        return max(MIN_RETRY_AFTER_S, min(MAX_RETRY_AFTER_S, default_seconds))
    raw = value.strip()
    if raw.isdigit():
        return max(MIN_RETRY_AFTER_S, min(MAX_RETRY_AFTER_S, int(raw)))
    try:
        dt = parsedate_to_datetime(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        delta = int((dt - datetime.now(timezone.utc)).total_seconds())
        return max(MIN_RETRY_AFTER_S, min(MAX_RETRY_AFTER_S, delta))
    except (TypeError, ValueError, OverflowError):
        return max(MIN_RETRY_AFTER_S, min(MAX_RETRY_AFTER_S, default_seconds))


def _read_bounded(stream: object, max_bytes: int) -> bytes:
    chunks: list[bytes] = []
    total = 0
    read = getattr(stream, "read")
    while True:
        chunk = read(STREAM_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise QuarantineError(f"Response exceeded max_bytes cap ({max_bytes})")
        chunks.append(chunk)
    return b"".join(chunks)


def _stream_bounded(stream: object, max_bytes: int, on_chunk: Callable[[bytes], None]) -> None:
    total = 0
    read = getattr(stream, "read")
    while True:
        chunk = read(STREAM_CHUNK_BYTES)
        if not chunk:
            break
        total += len(chunk)
        if total > max_bytes:
            raise QuarantineError(f"Response exceeded max_bytes cap ({max_bytes})")
        on_chunk(chunk)


def _fetch_quarantined_impl(
    url: str,
    allowed_hosts: Iterable[str],
    *,
    max_bytes: int,
    timeout_s: float,
    etag: str | None,
    last_modified: str | None,
    opener: urllib.request.OpenerDirector | None,
    check_dns: bool | None,
    sleep_fn: Callable[[float], None] | None,
    on_chunk: Callable[[bytes], None] | None,
) -> FetchResult:
    if max_bytes <= 0:
        raise QuarantineError("max_bytes must be positive")
    allowed = tuple(h.strip().lower() for h in allowed_hosts if h and h.strip())
    current_url = validate_public_https_url(url, allowed_hosts=allowed, label="fetch_url")

    headers = {
        "User-Agent": USER_AGENT,
        "Accept": "application/json, text/csv, application/xml, text/xml;q=0.9, */*;q=0.5",
        "Accept-Encoding": "identity",
    }
    if etag:
        headers["If-None-Match"] = etag
    if last_modified:
        headers["If-Modified-Since"] = last_modified

    should_check_dns = check_dns if check_dns is not None else (opener is None)
    tls_ctx = ssl.create_default_context()
    tls_ctx.minimum_version = ssl.TLSVersion.TLSv1_2
    director = opener or urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPSHandler(context=tls_ctx),
        _NoRedirectHandler(),
    )
    do_sleep = sleep_fn if sleep_fn is not None else (time.sleep if opener is None else (lambda _s: None))
    redirects_used = 0
    retries_used = 0

    while True:
        if should_check_dns:
            host = (urllib.parse.urlparse(current_url).hostname or "").lower()
            _validate_resolved_ips(host, 443)

        req = urllib.request.Request(current_url, headers=headers, method="GET")
        try:
            with director.open(req, timeout=timeout_s) as resp:
                status = getattr(resp, "status", 200)
                resp_headers = resp.headers
                if status == 304:
                    return FetchResult(
                        url=current_url,
                        status=304,
                        body=b"",
                        content_type=resp_headers.get("Content-Type"),
                        etag=resp_headers.get("ETag"),
                        last_modified=resp_headers.get("Last-Modified"),
                        not_modified=True,
                    )
                content_length = resp_headers.get("Content-Length")
                if content_length and content_length.strip().isdigit():
                    if int(content_length.strip()) > max_bytes:
                        raise QuarantineError(
                            f"Content-Length {content_length.strip()} exceeds max_bytes ({max_bytes})"
                        )
                if on_chunk is not None:
                    _stream_bounded(resp, max_bytes, on_chunk)
                    body = b""
                else:
                    body = _read_bounded(resp, max_bytes)
                return FetchResult(
                    url=current_url,
                    status=int(status),
                    body=body,
                    content_type=resp_headers.get("Content-Type"),
                    etag=resp_headers.get("ETag"),
                    last_modified=resp_headers.get("Last-Modified"),
                )
        except urllib.error.HTTPError as err:
            code = err.code
            resp_headers = err.headers or {}
            try:
                if code == 304:
                    return FetchResult(
                        url=current_url,
                        status=304,
                        body=b"",
                        content_type=resp_headers.get("Content-Type"),
                        etag=resp_headers.get("ETag"),
                        last_modified=resp_headers.get("Last-Modified"),
                        not_modified=True,
                    )
                if code in (301, 302, 303, 307, 308):
                    if redirects_used >= MAX_REDIRECTS:
                        raise QuarantineError(
                            f"Redirect count exceeded MAX_REDIRECTS ({MAX_REDIRECTS})"
                        )
                    location = resp_headers.get("Location")
                    if not location:
                        raise QuarantineError(f"HTTP {code} redirect missing Location header")
                    next_url = urllib.parse.urljoin(current_url, location)
                    current_url = validate_public_https_url(
                        next_url, allowed_hosts=allowed, label="redirect_url"
                    )
                    redirects_used += 1
                    continue
                if code in _TRANSIENT_STATUSES and retries_used < MAX_TRANSIENT_RETRIES:
                    retries_used += 1
                    do_sleep(1.0)
                    continue
                if code == 429:
                    raw_ra = (resp_headers.get("Retry-After") or "").strip()
                    if (
                        raw_ra.isdigit()
                        and 0 < int(raw_ra) <= MAX_INLINE_429_WAIT_S
                        and retries_used < MAX_TRANSIENT_RETRIES
                    ):
                        retries_used += 1
                        do_sleep(float(int(raw_ra)))
                        continue
                    retry_s = parse_retry_after(raw_ra)
                    return FetchResult(
                        url=current_url,
                        status=429,
                        body=b"",
                        content_type=resp_headers.get("Content-Type"),
                        etag=None,
                        last_modified=None,
                        retry_after_s=retry_s,
                    )
                return FetchResult(
                    url=current_url,
                    status=code,
                    body=b"",
                    content_type=resp_headers.get("Content-Type"),
                    etag=None,
                    last_modified=None,
                )
            finally:
                err.close()


def fetch_bytes_quarantined(
    url: str,
    allowed_hosts: Iterable[str],
    max_bytes: int = DEFAULT_MAX_BYTES,
    timeout_s: float = 15.0,
    etag: str | None = None,
    last_modified: str | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    *,
    check_dns: bool | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> FetchResult:
    """Fetch HTTPS bytes with strict host allowlisting, DNS IP validation, 1 redirect hop, and byte cap."""
    return _fetch_quarantined_impl(
        url,
        allowed_hosts,
        max_bytes=max_bytes,
        timeout_s=timeout_s,
        etag=etag,
        last_modified=last_modified,
        opener=opener,
        check_dns=check_dns,
        sleep_fn=sleep_fn,
        on_chunk=None,
    )


def fetch_stream_quarantined(
    url: str,
    allowed_hosts: Iterable[str],
    on_chunk: Callable[[bytes], None],
    *,
    max_bytes: int = DEFAULT_MAX_BYTES,
    timeout_s: float = 30.0,
    etag: str | None = None,
    last_modified: str | None = None,
    opener: urllib.request.OpenerDirector | None = None,
    check_dns: bool | None = None,
    sleep_fn: Callable[[float], None] | None = None,
) -> FetchResult:
    """Stream HTTPS response chunks through on_chunk with strict quarantine and bounded byte cap."""
    return _fetch_quarantined_impl(
        url,
        allowed_hosts,
        max_bytes=max_bytes,
        timeout_s=timeout_s,
        etag=etag,
        last_modified=last_modified,
        opener=opener,
        check_dns=check_dns,
        sleep_fn=sleep_fn,
        on_chunk=on_chunk,
    )
