#!/usr/bin/env python3
"""Persistent record-level change detection and deleted-records archive."""

from __future__ import annotations

from contextlib import contextmanager
import hashlib
import json
from pathlib import Path
from typing import Any, Iterator

from scripts.lib.fetch_quarantine import fetch_bytes_quarantined
from scripts.lib.normalize import canonical_json_bytes

API_ORIGIN = "https://govdata-api.eyeeh.ca"
API_HOST = "govdata-api.eyeeh.ca"

# Full-population rosters where missing keys represent genuine upstream removals.
# Rolling top-N / recent-window feeds track additions and modifications only (zero false deletion noise).
FULL_POPULATION_DATASETS: frozenset[str] = frozenset(
    {
        "ca-hoc-members",
        "ca-parl-bills",
        "qc-amp-rena",
        "ca-osfi-frfi",
    }
)

MONITORED_KEYS: dict[str, tuple[str, ...]] = {
    "ca-hoc-members": ("person_id",),
    "ca-hoc-votes": ("parliament", "session", "vote_number"),
    "ca-parl-bills": ("session", "bill_number"),
    "ca-recalls-safety": ("url", "title"),
    "ca-esdc-lmia-positive": ("province", "program_stream", "employer", "occupation"),
    "ca-proactive-contracts": ("vendor_name", "owner_org_title", "contract_date", "contract_value", "description_en"),
    "ca-proactive-grants": ("recipient_legal_name", "owner_org_title", "agreement_start_date", "agreement_value", "prog_name_en"),
    "ca-contracts-department-agg": ("year", "department"),
    "ab-grant-payments": ("ministry", "recipient", "program", "payment_date", "amount_cad"),
    "qc-seao-contracts": ("ocid",),
    "qc-amp-rena": ("NEQ",),
    "ca-osfi-frfi": ("Company Name", "Canadian Trade Company Name", "FI Type Name", "FI Group Name", "FI Industry Name"),
}

_ACTIVE_DATASET_IDS: set[str] | None = None


@contextmanager
def scoped_active_datasets(dataset_ids: set[str] | None) -> Iterator[None]:
    """Temporarily scope update_change_artifacts() to harvested dataset IDs on partial runs."""
    global _ACTIVE_DATASET_IDS
    prev = _ACTIVE_DATASET_IDS
    _ACTIVE_DATASET_IDS = set(dataset_ids) if dataset_ids is not None else None
    try:
        yield
    finally:
        _ACTIVE_DATASET_IDS = prev

_LABEL_CANDIDATES = (
    "title",
    "name",
    "vendor_name",
    "recipient_legal_name",
    "recipient",
    "employer",
    "supplier",
    "department",
    "Nom_entreprise",
    "Company Name",
    "Canadian Trade Company Name",
    "subject",
    "bill_number",
    "ocid",
)
_DETAIL_CANDIDATES = (
    "owner_org_title",
    "ministry",
    "buyer",
    "constituency",
    "province",
    "status",
    "vote_result",
    "published",
    "date",
    "amount_cad",
    "contract_value",
    "agreement_value",
    "approved_positions",
)


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _load_local_or_remote_json(
    local_path: Path,
    remote_path: str,
    *,
    allow_remote_seed: bool,
) -> dict[str, Any] | None:
    if local_path.is_file():
        try:
            data = json.loads(local_path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            return None
    if allow_remote_seed:
        try:
            res = fetch_bytes_quarantined(
                f"{API_ORIGIN}{remote_path}",
                [API_HOST],
                max_bytes=5 * 1024 * 1024,
            )
            if res.status == 200:
                data = json.loads(res.body.decode("utf-8"))
                return data if isinstance(data, dict) else None
        except Exception:  # noqa: BLE001
            return None
    return None


def _summarize_record(rec: dict[str, Any]) -> tuple[str, str]:
    label = ""
    for k in _LABEL_CANDIDATES:
        v = rec.get(k)
        if v not in (None, ""):
            label = str(v).strip()[:140]
            break
    if not label:
        for v in rec.values():
            if v not in (None, ""):
                label = str(v).strip()[:140]
                break

    parts: list[str] = []
    for k in _DETAIL_CANDIDATES:
        v = rec.get(k)
        if v not in (None, ""):
            s = str(v).strip()
            if s and s != label:
                parts.append(f"{k}={s[:60]}")
            if len(parts) >= 3:
                break
    return label, " · ".join(parts)[:200]


def _row_key(rec: dict[str, Any], key_cols: tuple[str, ...]) -> str:
    vals = [str(rec.get(c) or "").strip() for c in key_cols]
    if not any(vals):
        vals = [str(v or "").strip() for v in list(rec.values())[:3]]
    joined = "|".join(vals)
    return _short_hash(joined)


def update_change_artifacts(
    out_dir: Path,
    generated_at: str,
    *,
    allow_remote_seed: bool = False,
    active_dataset_ids: set[str] | None = None,
) -> dict[str, int]:
    """Diff monitored datasets against prior baseline and persist change/deleted archives."""
    effective_active = active_dataset_ids if active_dataset_ids is not None else _ACTIVE_DATASET_IDS
    cat_dir = out_dir / "v1" / "catalog"
    cat_dir.mkdir(parents=True, exist_ok=True)

    baseline_path = cat_dir / "change-baseline.json"
    deleted_path = cat_dir / "deleted-records.json"
    history_path = cat_dir / "change-history.json"

    prev_baseline = _load_local_or_remote_json(
        baseline_path, "/v1/catalog/change-baseline.json", allow_remote_seed=allow_remote_seed
    ) or {"datasets": {}}
    prev_deleted = _load_local_or_remote_json(
        deleted_path, "/v1/catalog/deleted-records.json", allow_remote_seed=allow_remote_seed
    ) or {"records": []}
    prev_history = _load_local_or_remote_json(
        history_path, "/v1/catalog/change-history.json", allow_remote_seed=allow_remote_seed
    ) or {"runs": [], "monitored": []}

    prev_ds_map: dict[str, dict[str, Any]] = dict(prev_baseline.get("datasets") or {})
    # Preserve prior baselines for datasets not staged in this partial-cadence run!
    new_ds_map: dict[str, dict[str, Any]] = dict(prev_ds_map)
    prev_monitored_by_id: dict[str, dict[str, Any]] = {
        str(m.get("dataset_id") or ""): dict(m)
        for m in (prev_history.get("monitored") or [])
        if isinstance(m, dict) and m.get("dataset_id")
    }

    deleted_records: list[dict[str, Any]] = list(prev_deleted.get("records") or [])
    seen_deleted = {
        (str(r.get("dataset_id") or ""), str(r.get("key_hash") or ""))
        for r in deleted_records
    }

    monitored_summary: list[dict[str, Any]] = []
    total_added = 0
    total_modified = 0
    total_removed = 0

    def _preserve_monitored(did: str, key_cols: tuple[str, ...]) -> None:
        if did in prev_monitored_by_id:
            preserved = dict(prev_monitored_by_id[did])
            preserved["added"] = 0
            preserved["modified"] = 0
            preserved["removed"] = 0
            preserved.setdefault("deletion_tracking", did in FULL_POPULATION_DATASETS)
            monitored_summary.append(preserved)
        elif did in prev_ds_map:
            pinfo = prev_ds_map[did] if isinstance(prev_ds_map[did], dict) else {}
            monitored_summary.append(
                {
                    "dataset_id": did,
                    "key_fields": list(pinfo.get("key_fields") or key_cols),
                    "deletion_tracking": did in FULL_POPULATION_DATASETS,
                    "rows": len(pinfo.get("entries") or {}),
                    "added": 0,
                    "modified": 0,
                    "removed": 0,
                    "baseline_initialized": True,
                    "checked_at": str(pinfo.get("checked_at") or generated_at),
                }
            )

    for did, key_cols in MONITORED_KEYS.items():
        ds_file = out_dir / "v1" / "datasets" / did / "latest.json"
        if (effective_active is not None and did not in effective_active) or not ds_file.is_file():
            # Preserve prior baseline & summary entry for datasets outside this cadence slice
            _preserve_monitored(did, key_cols)
            continue
        payload = json.loads(ds_file.read_text(encoding="utf-8"))
        rows = payload.get("records") or []
        if not isinstance(rows, list) or not rows:
            _preserve_monitored(did, key_cols)
            continue

        cur_entries: dict[str, dict[str, str]] = {}
        occ_counts: dict[str, int] = {}
        for rec in rows:
            if not isinstance(rec, dict):
                continue
            base_kh = _row_key(rec, key_cols)
            occ = occ_counts.get(base_kh, 0)
            occ_counts[base_kh] = occ + 1
            kh = base_kh if occ == 0 else _short_hash(f"{base_kh}#{occ}")
            rh = _short_hash(canonical_json_bytes(rec).decode("utf-8"))
            label, detail = _summarize_record(rec)
            cur_entries[kh] = {"h": rh, "l": label, "d": detail}

        prev_info = prev_ds_map.get(did) or {}
        prev_entries: dict[str, dict[str, str]] = dict(prev_info.get("entries") or {})
        prev_key_fields = prev_info.get("key_fields")
        prev_ts = str(prev_info.get("checked_at") or generated_at)
        track_deletions = did in FULL_POPULATION_DATASETS
        key_schema_migrated = bool(prev_entries) and prev_key_fields != list(key_cols)

        added = 0
        modified = 0
        removed = 0
        if prev_entries and not key_schema_migrated:
            for kh, cur_e in cur_entries.items():
                if kh not in prev_entries:
                    added += 1
                elif prev_entries[kh].get("h") != cur_e.get("h"):
                    modified += 1
            if track_deletions:
                for kh, old_e in prev_entries.items():
                    if kh not in cur_entries:
                        removed += 1
                        pair = (did, kh)
                        if pair not in seen_deleted:
                            seen_deleted.add(pair)
                            deleted_records.append(
                                {
                                    "dataset_id": did,
                                    "key_hash": kh,
                                    "record_hash": str(old_e.get("h") or ""),
                                    "label": str(old_e.get("l") or ""),
                                    "detail": str(old_e.get("d") or ""),
                                    "last_seen_at": prev_ts,
                                    "detected_at": generated_at,
                                }
                            )

        new_ds_map[did] = {
            "checked_at": generated_at,
            "key_fields": list(key_cols),
            "entries": cur_entries,
        }
        total_added += added
        total_modified += modified
        total_removed += removed
        monitored_summary.append(
            {
                "dataset_id": did,
                "key_fields": list(key_cols),
                "deletion_tracking": track_deletions,
                "rows": len(cur_entries),
                "added": added,
                "modified": modified,
                "removed": removed,
                "baseline_initialized": bool(prev_entries) and not key_schema_migrated,
                "checked_at": generated_at,
            }
        )

    total_rows = sum(len((v or {}).get("entries") or {}) for v in new_ds_map.values() if isinstance(v, dict))

    # Sort newest detected deletions first, cap at 1000 entries
    deleted_records.sort(key=lambda r: str(r.get("detected_at") or ""), reverse=True)
    deleted_records = deleted_records[:1000]

    runs = list(prev_history.get("runs") or [])
    runs.insert(
        0,
        {
            "run_at": generated_at,
            "monitored_datasets": len(monitored_summary),
            "fingerprinted_rows": total_rows,
            "added": total_added,
            "modified": total_modified,
            "removed": total_removed,
        },
    )
    runs = runs[:50]

    baseline_obj = {
        "schema_version": 1,
        "generated_at": generated_at,
        "datasets": new_ds_map,
    }
    deleted_obj = {
        "schema_version": 1,
        "generated_at": generated_at,
        "summary": {
            "total_archived": len(deleted_records),
            "removed_this_run": total_removed,
        },
        "records": deleted_records,
    }
    history_obj = {
        "schema_version": 1,
        "generated_at": generated_at,
        "summary": {
            "monitored_datasets": len(monitored_summary),
            "fingerprinted_rows": total_rows,
            "added_this_run": total_added,
            "modified_this_run": total_modified,
            "removed_this_run": total_removed,
            "total_archived_deleted": len(deleted_records),
        },
        "monitored": monitored_summary,
        "runs": runs,
    }

    sizes: dict[str, int] = {}
    for filename, obj in (
        ("change-baseline.json", baseline_obj),
        ("deleted-records.json", deleted_obj),
        ("change-history.json", history_obj),
    ):
        raw = canonical_json_bytes(obj)
        (cat_dir / filename).write_bytes(raw)
        sizes[filename] = len(raw)
    return sizes
