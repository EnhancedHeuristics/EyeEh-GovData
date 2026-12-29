#!/usr/bin/env python3
"""Multi-year historical JSON/CSV shard generator and OpenAPI catalog publisher."""

from __future__ import annotations

import csv
from datetime import date, datetime, timezone
import io
import json
from pathlib import Path
import re
from typing import Any
import urllib.parse

from scripts.lib.fetch_quarantine import fetch_bytes_quarantined, validate_public_https_url
from scripts.lib.harvesters import _apply_row_transforms, records_to_csv_bytes
from scripts.lib.normalize import canonical_json_bytes, sha256_hex
from scripts.lib.openapi_spec import build_openapi_31
from scripts.lib.r2_publish import is_partition_immutable

API_ORIGIN = "https://govdata-api.eyeeh.ca"

PARTITION_SPECS: dict[str, tuple[str, str]] = {
    # dataset_id: (field_name, mode: "year" | "year_prefix" | "fiscal_year")
    "ca-contracts-department-agg": ("year", "year"),
    "ca-ircc-pr-province": ("year", "year"),
    "ca-ircc-pr-citizenship": ("year", "year"),
    "ca-ircc-study-permits": ("year", "year"),
    "ca-ircc-work-permits": ("year", "year"),
    "ca-ircc-asylum-claims": ("year", "year"),
    "ca-statcan-population": ("ref_date", "year_prefix"),
    "ca-statcan-csi": ("ref_date", "year_prefix"),
    "ca-statcan-housing-starts": ("ref_date", "year_prefix"),
    "ab-grant-payments": ("fiscal_year", "fiscal_year"),
}

_AB_HIST_YEARS = ("2025-2026", "2024-2025", "2023-2024")


def _ref_date_from_iso(generated_at: str) -> date:
    try:
        return date.fromisoformat(str(generated_at or "")[:10])
    except ValueError:
        return datetime.now(timezone.utc).date()


def _norm_partition(raw_val: Any, mode: str) -> str:
    text = str(raw_val or "").strip()
    if not text or text == "0":
        return ""
    if mode == "fiscal_year":
        m = re.search(r"(20\d{2})\s*[-/]\s*(20\d{2})", text)
        return f"{m.group(1)}-{m.group(2)}" if m else ""
    if mode == "year_prefix":
        m = re.match(r"^(20\d{2})", text)
        return m.group(1) if m else ""
    m = re.match(r"^(20\d{2})$", text)
    return m.group(1) if m else ""


def _write_shard(
    out_dir: Path,
    dataset_id: str,
    partition: str,
    fields: list[dict[str, str]],
    records: list[dict[str, Any]],
    generated_at: str,
) -> tuple[int, str]:
    shard_dir = out_dir / "v1" / "datasets" / dataset_id / "shards"
    shard_dir.mkdir(parents=True, exist_ok=True)
    jp = shard_dir / f"{partition}.json"
    cp = shard_dir / f"{partition}.csv"
    # Preserve existing mirrored_at and SHA-256 when shard content is unchanged (saves Class A PUTs)
    if jp.is_file() and cp.is_file():
        try:
            existing = json.loads(jp.read_text(encoding="utf-8"))
            if existing.get("fields") == fields and existing.get("records") == records:
                raw_existing = jp.read_bytes()
                return len(raw_existing), sha256_hex(raw_existing)
        except Exception:  # noqa: BLE001
            pass
    payload = {
        "schema_version": 1,
        "dataset_id": dataset_id,
        "partition": partition,
        "mirrored_at": generated_at,
        "record_count": len(records),
        "fields": fields,
        "records": records,
    }
    jb = canonical_json_bytes(payload)
    cb = records_to_csv_bytes(records, fields)
    jp.write_bytes(jb)
    cp.write_bytes(cb)
    return len(jb), sha256_hex(jb)


def sync_alberta_historical_shards(out_dir: Path, generated_at: str) -> list[str]:
    """Fetch closed Alberta grant fiscal-year CSVs once and save top-250 shards."""
    shard_dir = out_dir / "v1" / "datasets" / "ab-grant-payments" / "shards"
    missing = [fy for fy in _AB_HIST_YEARS if not (shard_dir / f"{fy}.json").is_file()]
    if not missing:
        return []

    search_url = "https://open.alberta.ca/api/3/action/package_search?q=grant+disclosure&rows=3"
    allowed = ["open.alberta.ca", "grants.dataservices.alberta.ca"]
    res = fetch_bytes_quarantined(search_url, allowed, max_bytes=5 * 1024 * 1024)
    if res.status != 200:
        return []
    pkgs = ((json.loads(res.body.decode("utf-8")).get("result") or {}).get("results") or [])
    target_pkg = next(
        (p for p in pkgs if isinstance(p, dict) and "grant payments disclosure" in str(p.get("title") or "").lower()),
        None,
    )
    if not target_pkg:
        return []

    written: list[str] = []
    ab_spec = {
        "rename_fields": {
            "Ministry": "ministry",
            "Recipient": "recipient",
            "Program": "program",
            "Amount": "amount_cad",
            "PaymentDate": "payment_date",
            "DisplayFiscalYear": "fiscal_year",
        },
        "numeric_fields": ["amount_cad"],
        "sort_by": "amount_cad",
        "sort_desc": True,
        "max_records": 250,
    }
    for fy in missing:
        res_obj = None
        for r in target_pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            if str(r.get("format") or "").strip().upper() != "CSV":
                continue
            if fy in str(r.get("name") or ""):
                res_obj = r
                break
        if not res_obj or not res_obj.get("url"):
            continue
        csv_url = urllib.parse.urljoin(search_url, str(res_obj["url"]))
        try:
            validate_public_https_url(csv_url, allowed_hosts=allowed, label="ab_hist_csv")
            csv_res = fetch_bytes_quarantined(csv_url, allowed, max_bytes=26214400)
            if csv_res.status != 200:
                continue
            text = csv_res.body.decode("utf-8-sig", errors="replace")
            raw_rows = [row for row in csv.DictReader(io.StringIO(text)) if isinstance(row, dict)]
            records, fields = _apply_row_transforms(raw_rows, ab_spec)
            if records:
                _write_shard(out_dir, "ab-grant-payments", fy, fields, records, generated_at)
                written.append(fy)
        except Exception:  # noqa: BLE001
            continue
    return written


def build_all_shards(
    out_dir: Path,
    generated_at: str,
    *,
    dataset_ids: list[str] | None = None,
    fetch_ab_history: bool = False,
    prev_shards_index: dict[str, Any] | None = None,
    active_dataset_ids: set[str] | None = None,
) -> dict[str, int]:
    """Partition staged multi-year datasets into shards, write shards-index.json & openapi.json."""
    ref_date = _ref_date_from_iso(generated_at)

    cat_dir = out_dir / "v1" / "catalog"
    existing_idx_path = cat_dir / "shards-index.json"
    if prev_shards_index is None and existing_idx_path.is_file():
        try:
            loaded = json.loads(existing_idx_path.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                prev_shards_index = loaded
        except Exception:  # noqa: BLE001
            prev_shards_index = None

    prev_by_ds: dict[str, dict[str, dict[str, Any]]] = {}
    for ds_entry in (prev_shards_index or {}).get("datasets") or []:
        if not isinstance(ds_entry, dict):
            continue
        ds_id = str(ds_entry.get("dataset_id") or "")
        if not ds_id:
            continue
        part_map: dict[str, dict[str, Any]] = {}
        for sh in ds_entry.get("shards") or []:
            if isinstance(sh, dict) and sh.get("partition"):
                part_map[str(sh["partition"])] = dict(sh)
        if part_map:
            prev_by_ds[ds_id] = part_map

    if fetch_ab_history:
        sync_alberta_historical_shards(out_dir, generated_at)

    for did, (col, mode) in PARTITION_SPECS.items():
        if active_dataset_ids is not None and did not in active_dataset_ids:
            continue
        latest_path = out_dir / "v1" / "datasets" / did / "latest.json"
        if not latest_path.is_file():
            continue
        data = json.loads(latest_path.read_text(encoding="utf-8"))
        fields = data.get("fields") or []
        rows = data.get("records") or []
        if not isinstance(rows, list) or not rows:
            continue
        buckets: dict[str, list[dict[str, Any]]] = {}
        for rec in rows:
            if not isinstance(rec, dict):
                continue
            part = _norm_partition(rec.get(col), mode)
            if part:
                buckets.setdefault(part, []).append(rec)
        for part, part_rows in buckets.items():
            # Preserve existing richer Alberta historical shards if fetched locally or already indexed
            shard_json = out_dir / "v1" / "datasets" / did / "shards" / f"{part}.json"
            if did == "ab-grant-payments" and part in _AB_HIST_YEARS:
                if shard_json.is_file() or part in prev_by_ds.get(did, {}):
                    continue
            _write_shard(out_dir, did, part, fields, part_rows, generated_at)

    # Build shards-index.json merging local staged shards with prior index entries
    index_datasets: list[dict[str, Any]] = []
    total_shards = 0
    immutable_shards = 0
    for did in sorted(PARTITION_SPECS.keys()):
        merged: dict[str, dict[str, Any]] = {}
        for part, prev_entry in prev_by_ds.get(did, {}).items():
            entry = dict(prev_entry)
            entry["immutable"] = is_partition_immutable(part, today=ref_date)
            merged[part] = entry

        shard_dir = out_dir / "v1" / "datasets" / did / "shards"
        if shard_dir.is_dir():
            for jf in sorted(shard_dir.glob("*.json"), reverse=True):
                part = jf.stem
                raw = jf.read_bytes()
                obj = json.loads(raw.decode("utf-8"))
                merged[part] = {
                    "partition": part,
                    "immutable": is_partition_immutable(part, today=ref_date),
                    "record_count": int(obj.get("record_count") or 0),
                    "json_url": f"{API_ORIGIN}/v1/datasets/{did}/shards/{part}.json",
                    "csv_url": f"{API_ORIGIN}/v1/datasets/{did}/shards/{part}.csv",
                    "bytes_json": len(raw),
                    "sha256_json": sha256_hex(raw),
                }

        if merged:
            entries = [merged[p] for p in sorted(merged.keys(), reverse=True)]
            total_shards += len(entries)
            immutable_shards += sum(1 for e in entries if e.get("immutable"))
            index_datasets.append({"dataset_id": did, "shards": entries})

    cat_dir.mkdir(parents=True, exist_ok=True)
    summary_obj = {
        "sharded_datasets": len(index_datasets),
        "total_shards": total_shards,
        "immutable_shards": immutable_shards,
    }
    effective_gen_at = generated_at
    if (
        isinstance(prev_shards_index, dict)
        and prev_shards_index.get("generated_at")
        and prev_shards_index.get("summary") == summary_obj
        and prev_shards_index.get("datasets") == index_datasets
    ):
        effective_gen_at = str(prev_shards_index["generated_at"])

    shards_index = {
        "schema_version": 1,
        "generated_at": effective_gen_at,
        "summary": summary_obj,
        "datasets": index_datasets,
    }
    si_bytes = canonical_json_bytes(shards_index)
    (cat_dir / "shards-index.json").write_bytes(si_bytes)

    oa_bytes = canonical_json_bytes(build_openapi_31(dataset_ids))
    (cat_dir / "openapi.json").write_bytes(oa_bytes)

    return {
        "shards-index.json": len(si_bytes),
        "openapi.json": len(oa_bytes),
        "total_shards": total_shards,
    }
