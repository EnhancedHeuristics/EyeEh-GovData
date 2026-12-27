#!/usr/bin/env python3
"""SHA-256 delta-gated R2 uploader with Free-tier storage and Class A caps (G2)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import shutil
import subprocess
from typing import Any, Callable

from scripts.lib.normalize import sha256_hex

DEFAULT_DAILY_PUT_CAP = 5000
DEFAULT_MUTABLE_CC = "public, max-age=300, stale-while-revalidate=3600, stale-if-error=86400"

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


def _wrangler_cmd_prefix() -> list[str]:
    npx_path = shutil.which("npx")
    if npx_path:
        return [npx_path, "--yes", "wrangler"]
    bun_path = shutil.which("bun")
    if bun_path:
        return [bun_path, "x", "wrangler"]
    raise RuntimeError("Neither npx nor bun found on PATH to invoke wrangler")


def _default_uploader(bucket: str, key: str, file_path: Path, content_type: str, cache_control: str) -> None:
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
    proc = subprocess.run(cmd, env=env, capture_output=True, text=True, check=False)
    if proc.returncode != 0:
        raise RuntimeError(f"wrangler r2 object put failed for {key}: {proc.stderr.strip() or proc.stdout.strip()}")


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def save_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    text = json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    path.write_bytes(text.encode("utf-8"))


def _cache_control_for_key(
    key: str,
    mutable_cc: str,
    immutable_cc: str | None,
    current_year: int | None = None,
) -> str:
    """Use immutable long-lived Cache-Control for closed historical shards (zero s-maxage)."""
    if not immutable_cc or "/shards/" not in key:
        return mutable_cc
    yr = current_year if current_year is not None else datetime.now(timezone.utc).year
    name = key.rsplit("/", 1)[-1]
    stem = name.split(".", 1)[0]
    # Active/open year or FY (e.g., "2026" or "2026-2027") stays mutable; closed years are immutable
    if stem.startswith(str(yr)):
        return mutable_cc
    return immutable_cc


def publish_directory(
    stage_dir: Path,
    manifest_path: Path,
    *,
    cache_control: str = DEFAULT_MUTABLE_CC,
    immutable_cache_control: str | None = None,
    daily_put_cap: int = DEFAULT_DAILY_PUT_CAP,
    dry_run: bool = False,
    uploader: Callable[[str, str, Path, str, str], None] | None = None,
) -> PublishSummary:
    """Delta-upload files under stage_dir to R2 without calling R2.list()."""
    if not stage_dir.is_dir():
        raise FileNotFoundError(f"Stage directory does not exist: {stage_dir}")

    manifest = load_manifest(manifest_path)
    bucket = str(manifest["bucket"])
    hard_limit = int(manifest["hard_limit_bytes"])
    objects: dict[str, dict[str, Any]] = dict(manifest.get("objects") or {})

    staged: list[tuple[str, Path, bytes, str, str]] = []
    projected = dict(objects)
    for file_path in sorted(stage_dir.rglob("*")):
        if not file_path.is_file():
            continue
        key = file_path.relative_to(stage_dir).as_posix()
        data = file_path.read_bytes()
        digest = sha256_hex(data)
        ct = _content_type_for(file_path)
        prev = objects.get(key)
        projected[key] = {"bytes": len(data), "content_type": ct, "sha256": digest}
        if prev and prev.get("sha256") == digest and int(prev.get("bytes", -1)) == len(data):
            continue
        staged.append((key, file_path, data, ct, digest))

    projected_total = sum(int(entry["bytes"]) for entry in projected.values())
    if projected_total > hard_limit:
        raise PublishLimitError(
            f"Projected R2 usage {projected_total} bytes exceeds hard cap {hard_limit} bytes (G2)"
        )
    if len(staged) > daily_put_cap:
        raise PublishLimitError(
            f"Planned upload count {len(staged)} exceeds daily Class A PUT cap {daily_put_cap} (G2)"
        )

    put_fn = uploader or _default_uploader
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    uploaded_keys: list[str] = []

    if not dry_run:
        for key, file_path, data, ct, digest in staged:
            cc = _cache_control_for_key(key, cache_control, immutable_cache_control)
            put_fn(bucket, key, file_path, ct, cc)
            objects[key] = {
                "bytes": len(data),
                "content_type": ct,
                "sha256": digest,
                "updated_at": now_iso,
            }
            uploaded_keys.append(key)

        manifest["objects"] = objects
        manifest["total_bytes"] = sum(int(entry["bytes"]) for entry in objects.values())
        manifest["updated_at"] = now_iso
        save_manifest(manifest_path, manifest)

    total_files = sum(1 for p in stage_dir.rglob("*") if p.is_file())
    skipped = total_files - len(staged)
    final_total = projected_total if dry_run else int(manifest["total_bytes"])
    return PublishSummary(
        uploaded=len(staged) if dry_run else len(uploaded_keys),
        skipped_unchanged=skipped,
        total_bytes=final_total,
        keys_uploaded=tuple(k for k, *_ in staged) if dry_run else tuple(uploaded_keys),
    )
