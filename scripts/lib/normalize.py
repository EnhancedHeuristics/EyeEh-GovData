#!/usr/bin/env python3
"""HTML stripping, canonical JSON hashing, and provenance manifest helpers."""

from __future__ import annotations

from datetime import datetime, timezone
import hashlib
from html.parser import HTMLParser
import json
import re
from typing import Any

from scripts.lib.fetch_quarantine import validate_public_https_url

_WS_RE = re.compile(r"\s+")
_CTRL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class _TextExtractor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self._skip_depth = 0
        self._parts: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        lower = tag.lower()
        if lower in ("script", "style", "noscript", "template"):
            self._skip_depth += 1
        elif lower in ("br", "p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4"):
            self._parts.append(" ")

    def handle_endtag(self, tag: str) -> None:
        lower = tag.lower()
        if lower in ("script", "style", "noscript", "template") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif lower in ("p", "div", "li", "tr", "td", "th", "h1", "h2", "h3", "h4"):
            self._parts.append(" ")

    def handle_data(self, data: str) -> None:
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self) -> str:
        cleaned = _CTRL_CHAR_RE.sub("", "".join(self._parts))
        return _WS_RE.sub(" ", cleaned).strip()


def strip_html(raw: str, max_len: int | None = None) -> str:
    """Strip HTML tags, disallowed XML C0 control chars, and active blocks into plain text."""
    if not raw:
        return ""
    parser = _TextExtractor()
    parser.feed(raw)
    parser.close()
    text = parser.get_text()
    if max_len is not None and max_len > 0 and len(text) > max_len:
        if max_len == 1:
            return "\u2026"
        return text[: max_len - 1].rstrip() + "\u2026"
    return text


def canonical_json_bytes(obj: Any) -> bytes:
    """Serialize obj as deterministic compact UTF-8 JSON with trailing LF (strict RFC 8259)."""
    return (
        json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False)
        + "\n"
    ).encode("utf-8")


def sha256_hex(data: bytes) -> str:
    """Return lowercase 64-character SHA-256 hex digest."""
    return hashlib.sha256(data).hexdigest()


def build_provenance_manifest(
    *,
    dataset: dict[str, Any],
    licenses_by_id: dict[str, dict[str, Any]],
    record_count: int,
    fields: list[dict[str, str]],
    artifacts: list[dict[str, Any]],
    upstream_etag: str | None = None,
    upstream_last_modified: str | None = None,
    mirrored_at: str | None = None,
    publisher_en: str = "",
    publisher_fr: str = "",
    note: str | None = None,
    upstream_download_url: str | None = None,
) -> dict[str, Any]:
    """Build a schema_version=1 dataset provenance manifest enforcing open-licence rules."""
    license_id = dataset.get("license_id")
    if not isinstance(license_id, str) or license_id not in licenses_by_id:
        raise ValueError(f"Unknown license_id: {license_id!r}")
    lic = licenses_by_id[license_id]
    if lic.get("mirror_allowed") is not True:
        raise ValueError(f"Licence {license_id!r} does not permit direct mirroring (G3)")

    allowed_hosts = dataset.get("allowed_hosts") or []
    portal_url = validate_public_https_url(
        dataset.get("portal_page_url"), allowed_hosts=allowed_hosts, label="portal_page_url"
    )
    download_url = validate_public_https_url(
        upstream_download_url or dataset.get("upstream_url"),
        allowed_hosts=allowed_hosts,
        label="upstream_url",
    )
    ts = mirrored_at or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    normalized_artifacts: list[dict[str, Any]] = []
    for art in artifacts:
        digest = str(art.get("sha256", ""))
        if len(digest) != 64 or not all(ch in "0123456789abcdef" for ch in digest):
            raise ValueError(f"Invalid artifact sha256 digest: {digest!r}")
        normalized_artifacts.append(
            {
                "format": str(art["format"]),
                "path": str(art["path"]),
                "bytes": int(art["bytes"]),
                "sha256": digest,
            }
        )

    manifest: dict[str, Any] = {
        "schema_version": 1,
        "dataset_id": str(dataset["dataset_id"]),
        "domain": str(dataset["domain"]),
        "tier": str(dataset["tier"]),
        "jurisdiction": str(dataset["jurisdiction"]),
        "title_en": strip_html(str(dataset["title_en"]), max_len=160),
        "title_fr": strip_html(str(dataset["title_fr"]), max_len=160),
        "summary_en": strip_html(str(dataset["summary_en"]), max_len=400),
        "summary_fr": strip_html(str(dataset["summary_fr"]), max_len=400),
        "publisher_en": strip_html(publisher_en, max_len=160),
        "publisher_fr": strip_html(publisher_fr, max_len=160),
        "upstream_portal_url": portal_url,
        "upstream_download_url": download_url,
        "upstream_etag": upstream_etag,
        "upstream_last_modified": upstream_last_modified,
        "license_id": license_id,
        "license_url": str(lic["url"]),
        "attribution_en": str(lic["attribution_en"]),
        "attribution_fr": str(lic["attribution_fr"]),
        "mirrored_at": ts,
        "sync_cadence": str(dataset["cadence"]),
        "record_count": int(record_count),
        "fields": fields,
        "artifacts": normalized_artifacts,
    }
    clean_note = strip_html(str(note or ""), max_len=240)
    if clean_note:
        manifest["note"] = clean_note
    return manifest
