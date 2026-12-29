#!/usr/bin/env python3
"""Harvest federated sample metadata across official Canadian open-data portals."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import re
import sys
import time
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from scripts.lib.harvesters import harvest_dataset
from scripts.lib.normalize import canonical_json_bytes
from scripts.lib.r2_publish import publish_directory

PROTOCOL_TO_HARVESTER = {
    "ckan_v3": ("ckan_search", "/package_search?rows=15"),
    "socrata_soda": ("socrata_catalog", "?limit=15&only=datasets"),
    "opendatasoft": ("opendatasoft_catalog", "/catalog/datasets?limit=15"),
    "arcgis_hub": ("dcat_catalog", ""),
}

_TRANSIENT_5XX_RE = re.compile(r"\bHTTP\s+50[0234]\b")


def _harvest_with_5xx_retry(spec: dict[str, Any]) -> Any:
    """Harvest a portal catalog with one retry on transient 5xx responses."""
    try:
        return harvest_dataset(spec)
    except Exception as exc:  # noqa: BLE001
        if _TRANSIENT_5XX_RE.search(str(exc)):
            time.sleep(2.0)
            return harvest_dataset(spec)
        raise


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Harvest federated Canadian open-data portal metadata.")
    parser.add_argument("--out-dir", default="output/r2")
    parser.add_argument("--best-effort", action="store_true")
    parser.add_argument("--publish-r2", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args(argv)

    portals = json.loads((REPO_ROOT / "config" / "portals.json").read_text(encoding="utf-8"))["portals"]
    now_iso = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    entries: list[dict[str, Any]] = []
    ok_count = 0

    for p in portals:
        proto = p["protocol"]
        api_base = str(p["api_base_url"]).rstrip("/")
        entry: dict[str, Any] = {
            "portal_id": p["portal_id"],
            "tier": p["tier"],
            "jurisdiction": p["jurisdiction"],
            "name_en": p["name_en"],
            "name_fr": p.get("name_fr", p["name_en"]),
            "protocol": proto,
            "portal_url": p["portal_url"],
            "status": "directory_only",
            "sampled_count": 0,
            "samples": [],
        }
        mapping = PROTOCOL_TO_HARVESTER.get(proto)
        can_sample = bool(
            mapping
            and (proto != "ckan_v3" or "/api/3/action" in api_base)
            and (proto != "arcgis_hub" or api_base.endswith(".json"))
        )
        if mapping and can_sample:
            harvester, suffix = mapping
            spec = {
                "dataset_id": f"portal-{p['portal_id']}",
                "harvester": harvester,
                "upstream_url": api_base + suffix,
                "allowed_hosts": p["allowed_hosts"],
                "max_bytes": 5 * 1024 * 1024,
                "max_records": 15,
            }
            try:
                res = _harvest_with_5xx_retry(spec)
                entry["status"] = "ok"
                entry["sampled_count"] = len(res.records)
                entry["samples"] = res.records[:10]
                ok_count += 1
                print(f"OK   {p['portal_id']:<20} sampled={len(res.records)}")
            except Exception as exc:  # noqa: BLE001
                entry["status"] = "unreachable"
                entry["error"] = str(exc)[:180]
                print(f"WARN {p['portal_id']:<20} {exc}", file=sys.stderr)
                if not args.best_effort:
                    return 1
        entries.append(entry)

    out_dir = REPO_ROOT / args.out_dir
    out_path = out_dir / "v1" / "catalog" / "federated-portals.json"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "schema_version": 1,
        "generated_at": now_iso,
        "counts": {"total_portals": len(entries), "sampled_ok": ok_count},
        "portals": entries,
    }
    out_path.write_bytes(canonical_json_bytes(payload))
    print(f"sync_catalog summary: total={len(entries)} sampled_ok={ok_count}")

    if args.publish_r2:
        edge_cfg = json.loads((REPO_ROOT / "config" / "edge-plan.json").read_text(encoding="utf-8"))
        summary = publish_directory(
            out_dir,
            REPO_ROOT / "state" / "r2-manifest.json",
            cache_control=edge_cfg["cache_control_mutable"],
            immutable_cache_control=edge_cfg["cache_control_immutable_shard"],
            dry_run=args.dry_run,
            only_keys={"v1/catalog/federated-portals.json"},
        )
        mode = "DRY-RUN" if args.dry_run else "UPLOADED"
        print(
            f"r2_publish {mode}: uploaded={summary.uploaded} skipped={summary.skipped_unchanged} total_bytes={summary.total_bytes}"
        )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
