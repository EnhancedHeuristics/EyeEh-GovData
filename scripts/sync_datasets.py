#!/usr/bin/env python3
"""Mirror official Canadian datasets into staged JSON/CSV/SHA-256 artifacts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.lib.change_tracker import scoped_active_datasets
from scripts.lib.fetch_quarantine import fetch_bytes_quarantined
from scripts.lib.harvesters import harvest_dataset, records_to_csv_bytes
from scripts.lib.intelligence import generate_intelligence_artifacts
from scripts.lib.normalize import build_provenance_manifest, canonical_json_bytes, sha256_hex
from scripts.lib.r2_publish import publish_directory
from scripts.lib.shards import build_all_shards

API_ORIGIN = "https://govdata-api.eyeeh.ca"
API_HOST = "govdata-api.eyeeh.ca"
SITE_ORIGIN = "https://govdata.eyeeh.ca"
_XML_CTRL_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_HYDRATE_PACING_SECONDS = 0.22


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _xml_safe(text: str) -> str:
    return escape(_XML_CTRL_RE.sub("", str(text or "")))


def _fetch_api_bytes(remote_path: str, max_bytes: int = 8 * 1024 * 1024) -> bytes | None:
    """Fetch a live static API object with gentle pacing and one 429 retry."""
    url = f"{API_ORIGIN}{remote_path}"
    for attempt in range(2):
        try:
            res = fetch_bytes_quarantined(url, [API_HOST], max_bytes=max_bytes)
            if res.status == 200:
                return res.body
            if res.status == 429 and attempt == 0:
                wait_s = min(int(getattr(res, "retry_after_s", None) or 10), 15)
                time.sleep(max(1, wait_s))
                continue
            return None
        except Exception:  # noqa: BLE001
            return None
    return None


def _hydrate_missing_state(
    out_dir: Path,
    datasets_cfg: list[dict[str, Any]],
    selected_ids: set[str],
    *,
    is_partial: bool,
) -> tuple[dict[str, Any] | None, dict[str, Any] | None, set[str]]:
    """Hydrate prior live catalog, shards-index, and unstaged datasets on fresh CI runners.

    Returns ``(prev_catalog, prev_shards_index, hydrated_keys)``. Keys in ``hydrated_keys``
    came directly from live R2 and are excluded from re-uploading.
    """
    hydrated_keys: set[str] = set()

    prev_cat_path = out_dir / "v1" / "catalog" / "index.json"
    prev_catalog: dict[str, Any] | None = None
    if prev_cat_path.is_file():
        prev_catalog = _load_json(prev_cat_path)
    else:
        raw_cat = _fetch_api_bytes("/v1/catalog/index.json")
        if raw_cat:
            try:
                prev_catalog = json.loads(raw_cat.decode("utf-8"))
            except Exception:  # noqa: BLE001
                prev_catalog = None

    prev_shards_path = out_dir / "v1" / "catalog" / "shards-index.json"
    prev_shards_index: dict[str, Any] | None = None
    if prev_shards_path.is_file():
        prev_shards_index = _load_json(prev_shards_path)
    else:
        raw_shards = _fetch_api_bytes("/v1/catalog/shards-index.json")
        if raw_shards:
            try:
                prev_shards_index = json.loads(raw_shards.decode("utf-8"))
            except Exception:  # noqa: BLE001
                prev_shards_index = None

    live_remote_ids = {
        str(d.get("dataset_id") or "")
        for d in ((prev_catalog or {}).get("datasets") or [])
        if isinstance(d, dict) and d.get("status") == "mirrored_live"
    }

    if is_partial:
        hydrated_count = 0
        for ds in datasets_cfg:
            did = ds["dataset_id"]
            if did in selected_ids:
                continue
            if live_remote_ids and did not in live_remote_ids:
                continue
            ds_dir = out_dir / "v1" / "datasets" / did
            m_path = ds_dir / "manifest.json"
            l_path = ds_dir / "latest.json"
            if m_path.is_file() and l_path.is_file():
                continue
            ds_dir.mkdir(parents=True, exist_ok=True)
            if not m_path.is_file():
                raw_m = _fetch_api_bytes(f"/v1/datasets/{did}/manifest.json", max_bytes=2 * 1024 * 1024)
                if raw_m:
                    m_path.write_bytes(raw_m)
                    hydrated_keys.add(f"v1/datasets/{did}/manifest.json")
                time.sleep(_HYDRATE_PACING_SECONDS)
            if not l_path.is_file():
                raw_l = _fetch_api_bytes(f"/v1/datasets/{did}/latest.json", max_bytes=16 * 1024 * 1024)
                if raw_l:
                    l_path.write_bytes(raw_l)
                    hydrated_keys.add(f"v1/datasets/{did}/latest.json")
                    hydrated_count += 1
                time.sleep(_HYDRATE_PACING_SECONDS)
        if hydrated_count:
            print(f"hydrated {hydrated_count} unchanged datasets from live API for partial-cadence rollup")

    return prev_catalog, prev_shards_index, hydrated_keys


def _build_atom_feed(catalog_items: list[dict[str, Any]], updated_at: str) -> bytes:
    entries = []
    for item in catalog_items:
        if item.get("status") != "mirrored_live":
            continue
        did = item["dataset_id"]
        title = f"{item['title_en']} ({item['record_count']} records)"
        summary = (
            f"Jurisdiction: {item['jurisdiction']} | Licence: {item['license_id']} | "
            f"SHA-256 (JSON): {item['sha256_json'][:16]}... | {item['attribution_en']}"
        )
        entries.append(
            "  <entry>\n"
            f"    <id>{_xml_safe(API_ORIGIN + '/v1/datasets/' + did + '/manifest.json')}</id>\n"
            f"    <title>{_xml_safe(title)}</title>\n"
            f"    <updated>{_xml_safe(item['mirrored_at'] or updated_at)}</updated>\n"
            f'    <link href="{_xml_safe(SITE_ORIGIN + "/explore/?dataset=" + did)}"/>\n'
            f'    <summary type="text">{_xml_safe(summary)}</summary>\n'
            "  </entry>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">\n'
        f"  <id>{API_ORIGIN}/feeds/updates.xml</id>\n"
        "  <title>EyeEh GovData — Mirrored Dataset Updates</title>\n"
        f"  <updated>{_xml_safe(updated_at)}</updated>\n"
        f'  <link rel="self" href="{API_ORIGIN}/feeds/updates.xml"/>\n'
        f'  <link href="{SITE_ORIGIN}/explore/"/>\n'
        + ("\n".join(entries) + "\n" if entries else "")
        + "</feed>\n"
    )
    return xml.encode("utf-8")


def _write_catalog_and_feed(
    out_dir: Path,
    datasets: list[dict[str, Any]],
    licenses_by_id: dict[str, dict[str, Any]],
    updated_at: str,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for ds in datasets:
        did = ds["dataset_id"]
        lic = licenses_by_id[ds["license_id"]]
        data_kind = ds.get("data_kind", "catalog_index")
        manifest_file = out_dir / "v1" / "datasets" / did / "manifest.json"
        if manifest_file.is_file():
            m = _load_json(manifest_file)
            json_art = next((a for a in m.get("artifacts", []) if a.get("format") == "json"), {})
            csv_art = next((a for a in m.get("artifacts", []) if a.get("format") == "csv"), {})
            items.append(
                {
                    "dataset_id": did,
                    "domain": ds["domain"],
                    "tier": ds["tier"],
                    "jurisdiction": ds["jurisdiction"],
                    "cadence": ds["cadence"],
                    "data_kind": data_kind,
                    "status": "mirrored_live",
                    "title_en": ds["title_en"],
                    "title_fr": ds["title_fr"],
                    "record_count": int(m.get("record_count", 0)),
                    "mirrored_at": m.get("mirrored_at"),
                    "license_id": ds["license_id"],
                    "license_url": lic["url"],
                    "attribution_en": lic["attribution_en"],
                    "attribution_fr": lic["attribution_fr"],
                    "manifest_url": f"{API_ORIGIN}/v1/datasets/{did}/manifest.json",
                    "json_url": f"{API_ORIGIN}/v1/datasets/{did}/latest.json",
                    "csv_url": f"{API_ORIGIN}/v1/datasets/{did}/latest.csv",
                    "sha256_json": str(json_art.get("sha256") or ""),
                    "sha256_csv": str(csv_art.get("sha256") or ""),
                    "bytes_json": int(json_art.get("bytes") or 0),
                    "bytes_csv": int(csv_art.get("bytes") or 0),
                }
            )
        else:
            items.append(
                {
                    "dataset_id": did,
                    "domain": ds["domain"],
                    "tier": ds["tier"],
                    "jurisdiction": ds["jurisdiction"],
                    "cadence": ds["cadence"],
                    "data_kind": data_kind,
                    "status": ds.get("status", "planned_wave1"),
                    "title_en": ds["title_en"],
                    "title_fr": ds["title_fr"],
                    "record_count": 0,
                    "mirrored_at": None,
                    "license_id": ds["license_id"],
                    "license_url": lic["url"],
                    "attribution_en": lic["attribution_en"],
                    "attribution_fr": lic["attribution_fr"],
                    "manifest_url": None,
                    "json_url": None,
                    "csv_url": None,
                    "sha256_json": "",
                    "sha256_csv": "",
                    "bytes_json": 0,
                    "bytes_csv": 0,
                }
            )

    catalog = {
        "schema_version": 1,
        "api_origin": API_ORIGIN,
        "site_origin": SITE_ORIGIN,
        "generated_at": updated_at,
        "counts": {
            "total": len(items),
            "mirrored_live": sum(1 for i in items if i["status"] == "mirrored_live"),
            "total_records": sum(int(i["record_count"]) for i in items),
        },
        "datasets": items,
    }
    cat_path = out_dir / "v1" / "catalog" / "index.json"
    cat_path.parent.mkdir(parents=True, exist_ok=True)
    cat_path.write_bytes(canonical_json_bytes(catalog))

    feed_path = out_dir / "feeds" / "updates.xml"
    feed_path.parent.mkdir(parents=True, exist_ok=True)
    feed_path.write_bytes(_build_atom_feed(items, updated_at))
    return items


def _check_publish_safety(
    *,
    catalog_items: list[dict[str, Any]],
    prev_catalog: dict[str, Any] | None,
    new_total_shards: int,
    prev_shards_index: dict[str, Any] | None,
) -> str | None:
    """Return an error reason if publishing would catastrophically degrade live R2."""
    new_live = sum(1 for i in catalog_items if i.get("status") == "mirrored_live")
    prev_live = int(((prev_catalog or {}).get("counts") or {}).get("mirrored_live") or 0)
    if prev_live > 0:
        drop = prev_live - new_live
        if drop > 5 or new_live < int(prev_live * 0.8):
            return (
                f"SAFETY GUARD ABORT: mirrored_live dropped from {prev_live} to {new_live} "
                f"(drop={drop}). Pass --force-publish to override."
            )
    prev_shards = int(((prev_shards_index or {}).get("summary") or {}).get("total_shards") or 0)
    if prev_shards > 0 and new_total_shards == 0:
        return (
            f"SAFETY GUARD ABORT: total_shards dropped from {prev_shards} to 0. "
            "Pass --force-publish to override."
        )
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mirror EyeEh GovData datasets.")
    parser.add_argument("--cadence", choices=("all", "daily", "weekly", "monthly"), default="all")
    parser.add_argument("--dataset", help="Mirror a single dataset_id.")
    parser.add_argument("--out-dir", default="output/r2")
    parser.add_argument("--best-effort", action="store_true", help="Continue on per-dataset fetch errors.")
    parser.add_argument("--publish-r2", action="store_true", help="Upload staged output to R2 with SHA-256 delta gating.")
    parser.add_argument("--publish-only", action="store_true", help="Skip harvesting and publish existing --out-dir.")
    parser.add_argument("--rebuild-intelligence", action="store_true", help="Rebuild catalog/intelligence JSONs from existing staged datasets.")
    parser.add_argument("--with-historical-shards", action="store_true", help="Fetch missing closed historical shards (e.g., Alberta grant FY CSVs).")
    parser.add_argument("--no-hydrate", action="store_true", help="Disable hydrating unstaged datasets from live API (for offline tests).")
    parser.add_argument("--force-publish", action="store_true", help="Override the publish regression safety guard.")
    parser.add_argument("--dry-run", action="store_true", help="Do not perform actual R2 PUT uploads.")
    args = parser.parse_args(argv)

    out_dir = REPO_ROOT / args.out_dir
    out_dir.mkdir(parents=True, exist_ok=True)

    datasets_cfg = _load_json(REPO_ROOT / "config" / "datasets.json")["datasets"]
    licenses_by_id = {
        lic["license_id"]: lic for lic in _load_json(REPO_ROOT / "config" / "licenses.json")["licenses"]
    }
    portals_by_id = {
        p["portal_id"]: p for p in _load_json(REPO_ROOT / "config" / "portals.json")["portals"]
    }

    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    failures = 0
    succeeded = 0
    hydrated_keys: set[str] = set()
    prev_catalog: dict[str, Any] | None = None
    prev_shards_index: dict[str, Any] | None = None
    catalog_items: list[dict[str, Any]] = []
    shard_stats: dict[str, int] = {"total_shards": 0}

    is_partial = bool(args.dataset) or args.cadence != "all"

    if not args.publish_only and not args.rebuild_intelligence:
        selected = [
            ds
            for ds in datasets_cfg
            if (args.dataset and ds["dataset_id"] == args.dataset)
            or (not args.dataset and (args.cadence == "all" or ds["cadence"] == args.cadence))
        ]
        if not selected:
            print("No matching datasets selected.", file=sys.stderr)
            return 1
        selected_ids = {ds["dataset_id"] for ds in selected}
        failed_ids: set[str] = set()

        if not args.no_hydrate:
            prev_catalog, prev_shards_index, hydrated_keys = _hydrate_missing_state(
                out_dir,
                datasets_cfg,
                selected_ids,
                is_partial=is_partial,
            )
        else:
            prev_cat_path = out_dir / "v1" / "catalog" / "index.json"
            prev_catalog = _load_json(prev_cat_path) if prev_cat_path.is_file() else None
            prev_sh_path = out_dir / "v1" / "catalog" / "shards-index.json"
            prev_shards_index = _load_json(prev_sh_path) if prev_sh_path.is_file() else None

        for ds in selected:
            did = ds["dataset_id"]
            try:
                res = harvest_dataset(ds)
                if not res.records:
                    raise RuntimeError("harvester returned 0 records")
                ds_dir = out_dir / "v1" / "datasets" / did
                ds_dir.mkdir(parents=True, exist_ok=True)

                # Preserve previous mirrored_at when (fields, records) content is unchanged
                effective_mirrored_at = now_iso
                existing_latest: dict[str, Any] | None = None
                local_latest_path = ds_dir / "latest.json"
                if local_latest_path.is_file():
                    try:
                        existing_latest = _load_json(local_latest_path)
                    except Exception:  # noqa: BLE001
                        existing_latest = None
                elif not args.no_hydrate:
                    raw_prev = _fetch_api_bytes(f"/v1/datasets/{did}/latest.json", max_bytes=16 * 1024 * 1024)
                    if raw_prev:
                        try:
                            existing_latest = json.loads(raw_prev.decode("utf-8"))
                        except Exception:  # noqa: BLE001
                            existing_latest = None
                        time.sleep(_HYDRATE_PACING_SECONDS)

                if existing_latest is not None and existing_latest.get("mirrored_at"):
                    prev_content_hash = sha256_hex(
                        canonical_json_bytes(
                            {"fields": existing_latest.get("fields"), "records": existing_latest.get("records")}
                        )
                    )
                    new_content_hash = sha256_hex(
                        canonical_json_bytes({"fields": res.fields, "records": res.records})
                    )
                    if prev_content_hash == new_content_hash:
                        effective_mirrored_at = str(existing_latest["mirrored_at"])

                json_payload = {
                    "schema_version": 1,
                    "dataset_id": did,
                    "mirrored_at": effective_mirrored_at,
                    "record_count": len(res.records),
                    "fields": res.fields,
                    "records": res.records,
                }
                json_bytes = canonical_json_bytes(json_payload)
                csv_bytes = records_to_csv_bytes(res.records, res.fields)
                json_sha = sha256_hex(json_bytes)
                csv_sha = sha256_hex(csv_bytes)

                (ds_dir / "latest.json").write_bytes(json_bytes)
                (ds_dir / "latest.csv").write_bytes(csv_bytes)
                (ds_dir / "latest.sha256").write_bytes(
                    f"{json_sha}  latest.json\n{csv_sha}  latest.csv\n".encode("utf-8")
                )

                portal = portals_by_id[ds["portal_id"]]
                manifest = build_provenance_manifest(
                    dataset=ds,
                    licenses_by_id=licenses_by_id,
                    record_count=len(res.records),
                    fields=res.fields,
                    artifacts=[
                        {
                            "format": "json",
                            "path": f"/v1/datasets/{did}/latest.json",
                            "bytes": len(json_bytes),
                            "sha256": json_sha,
                        },
                        {
                            "format": "csv",
                            "path": f"/v1/datasets/{did}/latest.csv",
                            "bytes": len(csv_bytes),
                            "sha256": csv_sha,
                        },
                    ],
                    upstream_etag=res.upstream_etag,
                    upstream_last_modified=res.upstream_last_modified,
                    mirrored_at=effective_mirrored_at,
                    publisher_en=portal["authority_en"],
                    publisher_fr=portal["authority_fr"],
                    note=res.note,
                    upstream_download_url=res.upstream_url,
                )
                (ds_dir / "manifest.json").write_bytes(canonical_json_bytes(manifest))
                succeeded += 1
                print(f"OK   {did:<26} records={len(res.records):<4} json={len(json_bytes):>7}B  csv={len(csv_bytes):>7}B")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                failed_ids.add(did)
                print(f"FAIL {did:<26} {exc}", file=sys.stderr)
                if not args.best_effort:
                    return 1
                if not args.no_hydrate:
                    ds_dir = out_dir / "v1" / "datasets" / did
                    ds_dir.mkdir(parents=True, exist_ok=True)
                    m_path = ds_dir / "manifest.json"
                    l_path = ds_dir / "latest.json"
                    restored = False
                    if not m_path.is_file():
                        raw_m = _fetch_api_bytes(f"/v1/datasets/{did}/manifest.json", max_bytes=2 * 1024 * 1024)
                        if raw_m:
                            m_path.write_bytes(raw_m)
                            hydrated_keys.add(f"v1/datasets/{did}/manifest.json")
                            restored = True
                    if not l_path.is_file():
                        raw_l = _fetch_api_bytes(f"/v1/datasets/{did}/latest.json", max_bytes=16 * 1024 * 1024)
                        if raw_l:
                            l_path.write_bytes(raw_l)
                            hydrated_keys.add(f"v1/datasets/{did}/latest.json")
                            restored = True
                    if restored:
                        print(f"FALLBACK {did:<22} hydrated prior live snapshot after harvest error", file=sys.stderr)

        catalog_items = _write_catalog_and_feed(out_dir, datasets_cfg, licenses_by_id, now_iso)
        active_ids = (selected_ids - failed_ids) if (is_partial or failed_ids) else None
        with scoped_active_datasets(active_ids):
            intel_sizes = generate_intelligence_artifacts(
                out_dir,
                catalog_items,
                now_iso,
                prev_catalog=prev_catalog,
                allow_remote_seed=not args.no_hydrate,
            )
        shard_stats = build_all_shards(
            out_dir,
            now_iso,
            dataset_ids=[d["dataset_id"] for d in datasets_cfg],
            fetch_ab_history=args.with_historical_shards,
            prev_shards_index=prev_shards_index,
            active_dataset_ids=active_ids,
        )
        print(f"sync_datasets summary: succeeded={succeeded} failed={failures}")
        print("intelligence artifacts: " + ", ".join(f"{k}={v}B" for k, v in intel_sizes.items()))
        print(f"shards/openapi: total_shards={shard_stats['total_shards']} shards-index={shard_stats['shards-index.json']}B openapi={shard_stats['openapi.json']}B")
    elif args.rebuild_intelligence:
        prev_cat_path = out_dir / "v1" / "catalog" / "index.json"
        prev_catalog = _load_json(prev_cat_path) if prev_cat_path.is_file() else None
        prev_sh_path = out_dir / "v1" / "catalog" / "shards-index.json"
        prev_shards_index = _load_json(prev_sh_path) if prev_sh_path.is_file() else None

        catalog_items = _write_catalog_and_feed(out_dir, datasets_cfg, licenses_by_id, now_iso)
        intel_sizes = generate_intelligence_artifacts(
            out_dir,
            catalog_items,
            now_iso,
            prev_catalog=prev_catalog,
            allow_remote_seed=not args.no_hydrate,
        )
        shard_stats = build_all_shards(
            out_dir,
            now_iso,
            dataset_ids=[d["dataset_id"] for d in datasets_cfg],
            fetch_ab_history=args.with_historical_shards,
            prev_shards_index=prev_shards_index,
        )
        print("intelligence rebuilt: " + ", ".join(f"{k}={v}B" for k, v in intel_sizes.items()))
        print(f"shards/openapi: total_shards={shard_stats['total_shards']} shards-index={shard_stats['shards-index.json']}B openapi={shard_stats['openapi.json']}B")

    if args.publish_r2:
        if not args.publish_only and not args.force_publish:
            guard_err = _check_publish_safety(
                catalog_items=catalog_items,
                prev_catalog=prev_catalog,
                new_total_shards=int(shard_stats.get("total_shards") or 0),
                prev_shards_index=prev_shards_index,
            )
            if guard_err:
                print(guard_err, file=sys.stderr)
                return 1

        edge_cfg = _load_json(REPO_ROOT / "config" / "edge-plan.json")
        summary = publish_directory(
            out_dir,
            REPO_ROOT / "state" / "r2-manifest.json",
            cache_control=edge_cfg["cache_control_mutable"],
            immutable_cache_control=edge_cfg["cache_control_immutable_shard"],
            dry_run=args.dry_run,
            skip_keys=hydrated_keys or None,
        )
        mode = "DRY-RUN" if args.dry_run else "UPLOADED"
        print(
            f"r2_publish {mode}: uploaded={summary.uploaded} skipped={summary.skipped_unchanged} total_bytes={summary.total_bytes}"
        )

    return 0 if (args.best_effort or failures == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
