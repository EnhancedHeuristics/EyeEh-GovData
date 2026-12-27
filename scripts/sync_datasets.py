#!/usr/bin/env python3
"""Mirror Wave 1 official Canadian datasets into staged JSON/CSV/SHA-256 artifacts."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from html import escape
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.lib.harvesters import harvest_dataset, records_to_csv_bytes
from scripts.lib.intelligence import generate_intelligence_artifacts
from scripts.lib.normalize import build_provenance_manifest, canonical_json_bytes, sha256_hex
from scripts.lib.r2_publish import publish_directory
from scripts.lib.shards import build_all_shards

API_ORIGIN = "https://govdata-api.eyeeh.ca"
SITE_ORIGIN = "https://govdata.eyeeh.ca"


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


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
            f"    <id>{escape(API_ORIGIN + '/v1/datasets/' + did + '/manifest.json')}</id>\n"
            f"    <title>{escape(title)}</title>\n"
            f"    <updated>{escape(item['mirrored_at'] or updated_at)}</updated>\n"
            f'    <link href="{escape(SITE_ORIGIN + "/explore/?dataset=" + did)}"/>\n'
            f'    <summary type="text">{escape(summary)}</summary>\n'
            "  </entry>"
        )
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<feed xmlns="http://www.w3.org/2005/Atom">\n'
        f"  <id>{API_ORIGIN}/feeds/updates.xml</id>\n"
        "  <title>EyeEh GovData — Mirrored Dataset Updates</title>\n"
        f"  <updated>{escape(updated_at)}</updated>\n"
        f'  <link rel="self" href="{API_ORIGIN}/feeds/updates.xml"/>\n'
        f'  <link href="{SITE_ORIGIN}/explore/"/>\n'
        + ("\n".join(entries) + "\n" if entries else "")
        + "</feed>\n"
    )
    return xml.encode("utf-8")


def _write_catalog_and_feed(out_dir: Path, datasets: list[dict[str, Any]], licenses_by_id: dict[str, dict[str, Any]], updated_at: str) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for ds in datasets:
        did = ds["dataset_id"]
        lic = licenses_by_id[ds["license_id"]]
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
                    "data_kind": ds.get("data_kind", "catalog_index"),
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


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Mirror EyeEh GovData Tier-1 datasets.")
    parser.add_argument("--cadence", choices=("all", "daily", "weekly", "monthly"), default="all")
    parser.add_argument("--dataset", help="Mirror a single dataset_id.")
    parser.add_argument("--out-dir", default="output/r2")
    parser.add_argument("--best-effort", action="store_true", help="Continue on per-dataset fetch errors.")
    parser.add_argument("--publish-r2", action="store_true", help="Upload staged output to R2 with SHA-256 delta gating.")
    parser.add_argument("--publish-only", action="store_true", help="Skip harvesting and publish existing --out-dir.")
    parser.add_argument("--rebuild-intelligence", action="store_true", help="Rebuild catalog/intelligence JSONs from existing staged datasets.")
    parser.add_argument("--with-historical-shards", action="store_true", help="Fetch missing closed historical shards (e.g., Alberta grant FY CSVs).")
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

    prev_catalog_path = out_dir / "v1" / "catalog" / "index.json"
    prev_catalog = _load_json(prev_catalog_path) if prev_catalog_path.is_file() else None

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

        for ds in selected:
            did = ds["dataset_id"]
            try:
                res = harvest_dataset(ds)
                if not res.records:
                    raise RuntimeError("harvester returned 0 records")
                ds_dir = out_dir / "v1" / "datasets" / did
                ds_dir.mkdir(parents=True, exist_ok=True)

                json_payload = {
                    "schema_version": 1,
                    "dataset_id": did,
                    "mirrored_at": now_iso,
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
                    mirrored_at=now_iso,
                    publisher_en=portal["authority_en"],
                    publisher_fr=portal["authority_fr"],
                )
                (ds_dir / "manifest.json").write_bytes(canonical_json_bytes(manifest))
                succeeded += 1
                print(f"OK   {did:<26} records={len(res.records):<4} json={len(json_bytes):>7}B  csv={len(csv_bytes):>7}B")
            except Exception as exc:  # noqa: BLE001
                failures += 1
                print(f"FAIL {did:<26} {exc}", file=sys.stderr)
                if not args.best_effort:
                    return 1

        catalog_items = _write_catalog_and_feed(out_dir, datasets_cfg, licenses_by_id, now_iso)
        intel_sizes = generate_intelligence_artifacts(out_dir, catalog_items, now_iso, prev_catalog=prev_catalog, allow_remote_seed=True)
        shard_stats = build_all_shards(
            out_dir,
            now_iso,
            dataset_ids=[d["dataset_id"] for d in datasets_cfg],
            fetch_ab_history=args.with_historical_shards,
        )
        print(f"sync_datasets summary: succeeded={succeeded} failed={failures}")
        print("intelligence artifacts: " + ", ".join(f"{k}={v}B" for k, v in intel_sizes.items()))
        print(f"shards/openapi: total_shards={shard_stats['total_shards']} shards-index={shard_stats['shards-index.json']}B openapi={shard_stats['openapi.json']}B")
    elif args.rebuild_intelligence:
        catalog_items = _write_catalog_and_feed(out_dir, datasets_cfg, licenses_by_id, now_iso)
        intel_sizes = generate_intelligence_artifacts(out_dir, catalog_items, now_iso, prev_catalog=prev_catalog, allow_remote_seed=True)
        shard_stats = build_all_shards(
            out_dir,
            now_iso,
            dataset_ids=[d["dataset_id"] for d in datasets_cfg],
            fetch_ab_history=args.with_historical_shards,
        )
        print("intelligence rebuilt: " + ", ".join(f"{k}={v}B" for k, v in intel_sizes.items()))
        print(f"shards/openapi: total_shards={shard_stats['total_shards']} shards-index={shard_stats['shards-index.json']}B openapi={shard_stats['openapi.json']}B")

    if args.publish_r2:
        edge_cfg = _load_json(REPO_ROOT / "config" / "edge-plan.json")
        summary = publish_directory(
            out_dir,
            REPO_ROOT / "state" / "r2-manifest.json",
            cache_control=edge_cfg["cache_control_mutable"],
            immutable_cache_control=edge_cfg["cache_control_immutable_shard"],
            dry_run=args.dry_run,
        )
        mode = "DRY-RUN" if args.dry_run else "UPLOADED"
        print(
            f"r2_publish {mode}: uploaded={summary.uploaded} skipped={summary.skipped_unchanged} total_bytes={summary.total_bytes}"
        )

    return 0 if (args.best_effort or failures == 0) else 1


if __name__ == "__main__":
    raise SystemExit(main())
