#!/usr/bin/env python3
"""SHA-256 delta-gated R2 uploader with Free-tier storage and Class A caps (G2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timezone
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any, Callable

from scripts.lib.normalize import sha256_hex

DEFAULT_DAILY_PUT_CAP = 5000
DEFAULT_SOFT_LIMIT_BYTES = 8_000_000_000  # 8.0 GB decimal soft ceiling (G2)
DEFAULT_HARD_LIMIT_BYTES = 8_500_000_000  # 8.5 GB decimal hard ceiling (G2)
DEFAULT_MUTABLE_CC = "public, max-age=300, stale-while-revalidate=3600, stale-if-error=86400"
DEFAULT_IMMUTABLE_CC = "public, max-age=31536000, immutable"
WRANGLER_VERSION = "4.173.1"
UPLOAD_TIMEOUT_SECONDS = 60

_FY_PARTITION_RE = re.compile(r"^(\d{4})-(\d{4})$")
_YEAR_PARTITION_RE = re.compile(r"^(\d{4})$")

CONTENT_TYPES = {
    ".json": "application/json; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
    ".xml": "application/atom+xml; charset=utf-8",
    ".sha256": "text/plain; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
}


class PublishLimitError(RuntimeError):
    """Raised when an upload batch would breach R2 storage or Class A caps."""


@dataclass(frozen=True)
class PublishSummary:
    uploaded: int
    skipped_unchanged: int
    total_bytes: int
    keys_uploaded: tuple[str, ...]


def _content_type_for(path: Path) -> str:
    return CONTENT_TYPES.get(path.suffix.lower(), "application/octet-stream")


def _validate_cache_control(cc: str) -> None:
    if "s-maxage" in cc.lower():
        raise ValueError(f"Forbidden s-maxage directive in Cache-Control (G7): {cc!r}")


def _wrangler_cmd_prefix() -> list[str]:
    pkg = f"wrangler@{WRANGLER_VERSION}"
    npx_path = shutil.which("npx")
    if npx_path:
        return [npx_path, "--yes", pkg]
    bun_path = shutil.which("bun")
    if bun_path:
        return [bun_path, "x", pkg]
    raise RuntimeError("Neither npx nor bun found on PATH to invoke wrangler")


def _default_uploader(bucket: str, key: str, file_path: Path, content_type: str, cache_control: str) -> None:
    _validate_cache_control(cache_control)
    cmd = _wrangler_cmd_prefix() + [
        "r2",
        "object",
        "put",
        f"{bucket}/{key}",
        "--file",
        str(file_path),
        "--content-type",
        content_type,
        "--cache-control",
        cache_control,
        "--remote",
    ]
    env = os.environ.copy()
    env["WRANGLER_HIDE_BANNER"] = "true"
    proc = subprocess.run(
        cmd,
        env=env,
        capture_output=True,
        text=True,
        check=False,
        timeout=UPLOAD_TIMEOUT_SECONDS,
    )
    if proc.returncode != 0:
        raise RuntimeError(f"wrangler r2 object put failed for {key}: {proc.stderr.strip() or proc.stdout.strip()}")


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(path: Path, manifest: dict[str, Any]) -> None:
    """Atomically write manifest JSON as BOM-free UTF-8 with LF newlines."""
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    data = text.encode("utf-8")
    tmp_path: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(
            mode="wb",
            dir=path.parent,
            prefix=f".{path.name}.",
            suffix=".tmp",
            delete=False,
        ) as fh:
            tmp_path = Path(fh.name)
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp_path, path)
        tmp_path = None
    finally:
        if tmp_path is not None and tmp_path.exists():
            try:
                tmp_path.unlink()
            except OSError:
                pass


def is_partition_immutable(partition: str, today: date | None = None) -> bool:
    """Return True only once a calendar year or fiscal year shard is safely closed.

    - Fiscal year ``YYYY-ZZZZ`` stays mutable through ``ZZZZ-06-30`` (immutable only when ``today > date(ZZZZ, 6, 30)``).
    - Calendar year ``YYYY`` is immutable when ``YYYY <= today.year - 2`` or
      (``YYYY == today.year - 1`` and ``today > date(today.year, 6, 30)``).
    """
    ref = today if today is not None else datetime.now(timezone.utc).date()
    stem = str(partition or "").strip()
    m_fy = _FY_PARTITION_RE.fullmatch(stem)
    if m_fy:
        end_year = int(m_fy.group(2))
        return ref > date(end_year, 6, 30)
    m_yr = _YEAR_PARTITION_RE.fullmatch(stem)
    if m_yr:
        yr = int(m_yr.group(1))
        if yr <= ref.year - 2:
            return True
        if yr == ref.year - 1:
            return ref > date(ref.year, 6, 30)
        return False
    return False


def _cache_control_for_key(
    key: str,
    mutable_cc: str,
    immutable_cc: str | None,
    current_year: int | None = None,
    today: date | None = None,
) -> str:
    """Use immutable long-lived Cache-Control for closed historical shards (zero s-maxage)."""
    _validate_cache_control(mutable_cc)
    if immutable_cc:
        _validate_cache_control(immutable_cc)
    if not immutable_cc or "/shards/" not in key:
        return mutable_cc
    ref = today
    if ref is None:
        if current_year is not None:
            now_d = datetime.now(timezone.utc).date()
            ref = date(current_year, now_d.month, min(now_d.day, 28))
        else:
            ref = datetime.now(timezone.utc).date()
    name = key.rsplit("/", 1)[-1]
    stem = name.split(".", 1)[0]
    return immutable_cc if is_partition_immutable(stem, today=ref) else mutable_cc


def publish_directory(
    stage_dir: Path,
    manifest_path: Path,
    *,
    cache_control: str = DEFAULT_MUTABLE_CC,
    immutable_cache_control: str | None = None,
    daily_put_cap: int = DEFAULT_DAILY_PUT_CAP,
    dry_run: bool = False,
    uploader: Callable[[str, str, Path, str, str], None] | None = None,
    only_keys: set[str] | None = None,
    skip_keys: set[str] | None = None,
) -> PublishSummary:
    """Delta-upload files under stage_dir to R2 without calling R2.list()."""
    if not stage_dir.is_dir():
        raise FileNotFoundError(f"Stage directory does not exist: {stage_dir}")

    _validate_cache_control(cache_control)
    if immutable_cache_control:
        _validate_cache_control(immutable_cache_control)

    manifest = load_manifest(manifest_path)
    bucket = str(manifest["bucket"])
    raw_hard = int(manifest.get("hard_limit_bytes") or DEFAULT_HARD_LIMIT_BYTES)
    raw_soft = int(manifest.get("soft_limit_bytes") or DEFAULT_SOFT_LIMIT_BYTES)
    hard_limit = min(raw_hard, DEFAULT_HARD_LIMIT_BYTES)
    soft_limit = min(raw_soft, DEFAULT_SOFT_LIMIT_BYTES, hard_limit)
    objects: dict[str, dict[str, Any]] = dict(manifest.get("objects") or {})

    now_utc = datetime.now(timezone.utc)
    today_str = now_utc.strftime("%Y-%m-%d")
    now_iso = now_utc.strftime("%Y-%m-%dT%H:%M:%SZ")

    dp = manifest.get("daily_puts")
    prior_puts_today = (
        int(dp.get("count") or 0)
        if isinstance(dp, dict) and str(dp.get("date") or "") == today_str
        else 0
    )

    staged: list[tuple[str, Path, bytes, str, str, str]] = []
    projected = dict(objects)
    considered_files = 0
    for file_path in sorted(stage_dir.rglob("*")):
        if not file_path.is_file():
            continue
        key = file_path.relative_to(stage_dir).as_posix()
        if only_keys is not None and key not in only_keys:
            continue
        considered_files += 1
        if skip_keys is not None and key in skip_keys:
            continue
        data = file_path.read_bytes()
        digest = sha256_hex(data)
        ct = _content_type_for(file_path)
        cc = _cache_control_for_key(
            key,
            cache_control,
            immutable_cache_control,
            today=now_utc.date(),
        )
        _validate_cache_control(cc)
        prev = objects.get(key)
        projected[key] = {"bytes": len(data), "content_type": ct, "sha256": digest, "cache_control": cc}
        same_content = bool(
            prev and prev.get("sha256") == digest and int(prev.get("bytes", -1)) == len(data)
        )
        prev_cc = prev.get("cache_control") if isinstance(prev, dict) else None
        if prev_cc is not None:
            cc_needs_update = str(prev_cc) != cc
        else:
            # Backwards compatible with legacy manifest entries lacking cache_control:
            # only force re-upload when upgrading a closed shard to immutable_cache_control.
            cc_needs_update = bool(immutable_cache_control and cc == immutable_cache_control and "/shards/" in key)
        if same_content and not cc_needs_update:
            continue
        staged.append((key, file_path, data, ct, digest, cc))

    projected_total = sum(int(entry["bytes"]) for entry in projected.values())
    if projected_total > hard_limit:
        raise PublishLimitError(
            f"Projected R2 usage {projected_total} bytes exceeds hard cap {hard_limit} bytes (G2)"
        )
    if projected_total > soft_limit:
        print(
            f"::warning::Projected R2 usage {projected_total} bytes exceeds soft cap {soft_limit} bytes (G2)",
            file=sys.stderr,
        )
    if prior_puts_today + len(staged) > daily_put_cap:
        raise PublishLimitError(
            f"Cumulative daily Class A PUT count {prior_puts_today + len(staged)} "
            f"(prior={prior_puts_today}, batch={len(staged)}) exceeds cap {daily_put_cap} (G2)"
        )

    put_fn = uploader or _default_uploader
    uploaded_keys: list[str] = []
    puts_today = prior_puts_today

    if not dry_run and staged:
        try:
            for key, file_path, data, ct, digest, cc in staged:
                put_fn(bucket, key, file_path, ct, cc)
                objects[key] = {
                    "bytes": len(data),
                    "content_type": ct,
                    "sha256": digest,
                    "cache_control": cc,
                    "updated_at": now_iso,
                }
                uploaded_keys.append(key)
                puts_today += 1
        finally:
            if uploaded_keys:
                manifest["objects"] = objects
                manifest["total_bytes"] = sum(int(entry["bytes"]) for entry in objects.values())
                manifest["updated_at"] = now_iso
                manifest["daily_puts"] = {"date": today_str, "count": puts_today}
                save_manifest(manifest_path, manifest)

    skipped = considered_files - len(staged)
    final_total = projected_total if dry_run else int(manifest.get("total_bytes") or projected_total)
    return PublishSummary(
        uploaded=len(staged) if dry_run else len(uploaded_keys),
        skipped_unchanged=skipped,
        total_bytes=final_total,
        keys_uploaded=tuple(k for k, *_ in staged) if dry_run else tuple(uploaded_keys),
    )
