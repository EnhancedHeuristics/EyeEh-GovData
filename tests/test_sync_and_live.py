from __future__ import annotations

import email.message
import io
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest import mock
import urllib.error
import xml.etree.ElementTree as ET

from scripts import sync_catalog, sync_datasets, verify_live
from scripts.lib.change_tracker import FULL_POPULATION_DATASETS, MONITORED_KEYS, scoped_active_datasets, update_change_artifacts
from scripts.lib.fetch_quarantine import FetchResult
from scripts.lib.harvesters import HarvestResult
from scripts.lib.normalize import canonical_json_bytes, sha256_hex
from scripts.lib.openapi_spec import build_json_schemas, build_openapi_31
from scripts.lib.r2_publish import PublishSummary
from scripts.lib.shards import build_all_shards, sync_alberta_historical_shards


class _FakeHTTPResponse:
    def __init__(self, status: int, body: bytes, headers: dict[str, str]) -> None:
        self.status = status
        self._body = body
        self.headers = email.message.Message()
        for k, v in headers.items():
            self.headers[k] = v

    def read(self, n: int = -1) -> bytes:
        return self._body if n < 0 else self._body[:n]

    def __enter__(self) -> "_FakeHTTPResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None


def _validate_simple_schema(payload: dict[str, object], schema: dict[str, object]) -> list[str]:
    """Validate required fields, primitive types, enums, consts, and regex patterns."""
    errs: list[str] = []
    for req in schema.get("required", []):
        if req not in payload:
            errs.append(f"missing required key: {req}")
    props = schema.get("properties", {})
    for key, spec in props.items():
        if key not in payload:
            continue
        val = payload[key]
        if "const" in spec and val != spec["const"]:
            errs.append(f"{key}: expected const {spec['const']!r}, got {val!r}")
        expected_type = spec.get("type")
        type_list = expected_type if isinstance(expected_type, list) else ([expected_type] if expected_type else [])
        if type_list:
            ok = False
            for t in type_list:
                if t == "null" and val is None:
                    ok = True
                elif t == "string" and isinstance(val, str):
                    ok = True
                elif t == "integer" and isinstance(val, int) and not isinstance(val, bool):
                    ok = True
                elif t == "array" and isinstance(val, list):
                    ok = True
                elif t == "object" and isinstance(val, dict):
                    ok = True
            if not ok:
                errs.append(f"{key}: value {val!r} failed type {type_list}")
        if "enum" in spec and val not in spec["enum"]:
            errs.append(f"{key}: value {val!r} not in enum {spec['enum']}")
        if "pattern" in spec and isinstance(val, str):
            if not re.search(spec["pattern"], val):
                errs.append(f"{key}: value {val!r} failed pattern {spec['pattern']}")
        if spec.get("type") == "array" and isinstance(val, list) and isinstance(spec.get("items"), dict):
            item_schema = spec["items"]
            if "properties" in item_schema:
                for idx, item in enumerate(val):
                    if isinstance(item, dict):
                        errs.extend(f"{key}[{idx}].{e}" for e in _validate_simple_schema(item, item_schema))
    return errs


class SyncDatasetsTests(unittest.TestCase):
    def test_publish_safety_guard(self) -> None:
        # Aborts when mirrored_live drops by > 5 or > 20%
        err_drop = sync_datasets._check_publish_safety(
            catalog_items=[{"status": "mirrored_live"}] * 7,
            prev_catalog={"counts": {"mirrored_live": 71}},
            new_total_shards=86,
            prev_shards_index={"summary": {"total_shards": 86}},
        )
        self.assertIsNotNone(err_drop)
        self.assertIn("SAFETY GUARD ABORT", err_drop or "")

        # Aborts when total_shards drops to 0
        err_shards = sync_datasets._check_publish_safety(
            catalog_items=[{"status": "mirrored_live"}] * 71,
            prev_catalog={"counts": {"mirrored_live": 71}},
            new_total_shards=0,
            prev_shards_index={"summary": {"total_shards": 86}},
        )
        self.assertIsNotNone(err_shards)
        self.assertIn("total_shards", err_shards or "")

        # Passes when counts are preserved
        ok = sync_datasets._check_publish_safety(
            catalog_items=[{"status": "mirrored_live"}] * 71,
            prev_catalog={"counts": {"mirrored_live": 71}},
            new_total_shards=86,
            prev_shards_index={"summary": {"total_shards": 86}},
        )
        self.assertIsNone(ok)

    def test_fetch_api_bytes_retries_once_on_429(self) -> None:
        responses = [
            FetchResult(url="https://govdata-api.eyeeh.ca/v1/catalog/index.json", status=429, body=b"", content_type=None, etag=None, last_modified=None, retry_after_s=12),
            FetchResult(url="https://govdata-api.eyeeh.ca/v1/catalog/index.json", status=200, body=b'{"ok":true}', content_type="application/json", etag=None, last_modified=None),
        ]
        slept: list[float] = []
        with (
            mock.patch.object(sync_datasets, "fetch_bytes_quarantined", side_effect=responses),
            mock.patch.object(sync_datasets.time, "sleep", side_effect=lambda s: slept.append(s)),
        ):
            data = sync_datasets._fetch_api_bytes("/v1/catalog/index.json")
        self.assertEqual(data, b'{"ok":true}')
        self.assertEqual(slept, [12])

    def test_build_atom_feed_strips_c0_control_chars(self) -> None:
        xml_bytes = sync_datasets._build_atom_feed(
            [
                {
                    "status": "mirrored_live",
                    "dataset_id": "ca-test-feed",
                    "title_en": "Test\x00\x0b\x0c\x1f Title & Co",
                    "record_count": 42,
                    "jurisdiction": "CA",
                    "license_id": "OGL-Canada-2.0",
                    "sha256_json": "a" * 64,
                    "attribution_en": "Gov\x07Canada",
                    "mirrored_at": "2026-12-28T00:00:00Z",
                }
            ],
            "2026-12-29T00:00:00Z",
        )
        for bad in (b"\x00", b"\x07", b"\x0b", b"\x0c", b"\x1f"):
            self.assertNotIn(bad, xml_bytes)
        root = ET.fromstring(xml_bytes.decode("utf-8"))
        entries = root.findall("{http://www.w3.org/2005/Atom}entry")
        self.assertEqual(len(entries), 1)
        self.assertIn("Test Title & Co", entries[0].findtext("{http://www.w3.org/2005/Atom}title") or "")

    def test_partial_cadence_hydration_preserves_other_datasets_shards_and_mirrored_at(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage_root = Path(tmp) / "stage"
            daily_id = "ca-parl-bills"
            weekly_id = "ab-grant-payments"

            daily_fields = [{"name": "bill_number", "type": "string"}, {"name": "title", "type": "string"}]
            daily_records = [{"bill_number": "C-1", "title": "Oaths of Office"}]
            prev_daily_ts = "2026-12-20T10:00:00Z"
            remote_daily_latest = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "dataset_id": daily_id,
                    "mirrored_at": prev_daily_ts,
                    "record_count": 1,
                    "fields": daily_fields,
                    "records": daily_records,
                }
            )
            remote_weekly_latest = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "dataset_id": weekly_id,
                    "mirrored_at": "2026-12-21T12:00:00Z",
                    "record_count": 1,
                    "fields": [{"name": "recipient", "type": "string"}, {"name": "fiscal_year", "type": "string"}],
                    "records": [{"recipient": "Hospital", "fiscal_year": "2026-2027"}],
                }
            )
            remote_weekly_manifest = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "dataset_id": weekly_id,
                    "domain": "spending",
                    "tier": "provincial",
                    "jurisdiction": "AB",
                    "license_id": "OGL-Alberta-2.1",
                    "mirrored_at": "2026-12-21T12:00:00Z",
                    "record_count": 1,
                    "artifacts": [
                        {"format": "json", "path": f"/v1/datasets/{weekly_id}/latest.json", "bytes": len(remote_weekly_latest), "sha256": sha256_hex(remote_weekly_latest)},
                        {"format": "csv", "path": f"/v1/datasets/{weekly_id}/latest.csv", "bytes": 32, "sha256": "b" * 64},
                    ],
                }
            )
            remote_catalog = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "counts": {"total": 2, "mirrored_live": 2, "total_records": 2},
                    "datasets": [
                        {"dataset_id": daily_id, "status": "mirrored_live", "record_count": 1},
                        {"dataset_id": weekly_id, "status": "mirrored_live", "record_count": 1},
                    ],
                }
            )
            remote_shards = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "summary": {"sharded_datasets": 1, "total_shards": 2, "immutable_shards": 1},
                    "datasets": [
                        {
                            "dataset_id": weekly_id,
                            "shards": [
                                {"partition": "2026-2027", "immutable": False, "record_count": 1, "json_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2026-2027.json", "csv_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2026-2027.csv", "bytes_json": 100, "sha256_json": "c" * 64},
                                {"partition": "2024-2025", "immutable": True, "record_count": 250, "json_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2024-2025.json", "csv_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2024-2025.csv", "bytes_json": 500, "sha256_json": "d" * 64},
                            ],
                        }
                    ],
                }
            )
            remote_map = {
                "/v1/catalog/index.json": remote_catalog,
                "/v1/catalog/shards-index.json": remote_shards,
                f"/v1/datasets/{daily_id}/latest.json": remote_daily_latest,
                f"/v1/datasets/{weekly_id}/manifest.json": remote_weekly_manifest,
                f"/v1/datasets/{weekly_id}/latest.json": remote_weekly_latest,
            }

            mini_datasets = [
                {
                    "dataset_id": daily_id,
                    "domain": "legislation",
                    "tier": "federal",
                    "jurisdiction": "CA",
                    "cadence": "daily",
                    "data_kind": "row_level",
                    "portal_id": "ca-parl-legisinfo",
                    "license_id": "OGL-Canada-2.0",
                    "title_en": "Bills",
                    "title_fr": "Projets de loi",
                    "summary_en": "Bills summary",
                    "summary_fr": "Résumé",
                    "upstream_url": "https://www.parl.ca/legisinfo/en/bills/json",
                    "portal_page_url": "https://www.parl.ca/legisinfo/en/bills",
                    "allowed_hosts": ["www.parl.ca"],
                    "harvester": "parl_legisinfo",
                    "max_bytes": 1024 * 1024,
                },
                {
                    "dataset_id": weekly_id,
                    "domain": "spending",
                    "tier": "provincial",
                    "jurisdiction": "AB",
                    "cadence": "weekly",
                    "data_kind": "row_level",
                    "portal_id": "ab-open-gov",
                    "license_id": "OGL-Alberta-2.1",
                    "title_en": "AB Grants",
                    "title_fr": "Subventions AB",
                    "summary_en": "Grants summary",
                    "summary_fr": "Résumé",
                    "upstream_url": "https://open.alberta.ca/api/3/action/package_search?q=grant",
                    "portal_page_url": "https://open.alberta.ca/opendata",
                    "allowed_hosts": ["open.alberta.ca"],
                    "harvester": "ckan_csv",
                    "max_bytes": 1024 * 1024,
                },
            ]
            captured_pub_kwargs: dict[str, object] = {}

            def fake_load_json(path: Path) -> dict[str, object]:
                if path.name == "datasets.json":
                    return {"datasets": mini_datasets}
                return json.loads(path.read_text(encoding="utf-8"))

            def fake_publish(*args: object, **kwargs: object) -> PublishSummary:
                captured_pub_kwargs.update(kwargs)
                return PublishSummary(uploaded=1, skipped_unchanged=2, total_bytes=1024, keys_uploaded=("v1/catalog/index.json",))

            with (
                mock.patch.object(sync_datasets, "_load_json", side_effect=fake_load_json),
                mock.patch.object(sync_datasets, "_fetch_api_bytes", side_effect=lambda p, **kw: remote_map.get(p)),
                mock.patch.object(sync_datasets.time, "sleep", return_value=None),
                mock.patch.object(
                    sync_datasets,
                    "harvest_dataset",
                    return_value=HarvestResult(
                        records=daily_records,
                        fields=daily_fields,
                        note="Live <b>harvest</b> note",
                        upstream_url="https://www.parl.ca/legisinfo/en/bills/json?resolved=1",
                    ),
                ),
                mock.patch.object(sync_datasets, "publish_directory", side_effect=fake_publish),
                mock.patch("scripts.lib.change_tracker._load_local_or_remote_json", return_value=None),
            ):
                rc = sync_datasets.main(["--cadence", "daily", "--out-dir", str(stage_root), "--publish-r2", "--dry-run"])

            self.assertEqual(rc, 0)
            # Both daily and hydrated weekly datasets are preserved as mirrored_live
            idx = json.loads((stage_root / "v1" / "catalog" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["counts"]["mirrored_live"], 2)
            # Unchanged daily dataset preserved its original mirrored_at & sanitized res.note + resolved upstream_download_url
            daily_latest = json.loads((stage_root / "v1" / "datasets" / daily_id / "latest.json").read_text(encoding="utf-8"))
            self.assertEqual(daily_latest["mirrored_at"], prev_daily_ts)
            daily_manifest = json.loads((stage_root / "v1" / "datasets" / daily_id / "manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(daily_manifest["note"], "Live harvest note")
            self.assertEqual(daily_manifest["upstream_download_url"], "https://www.parl.ca/legisinfo/en/bills/json?resolved=1")
            # Prior shards preserved (including Alberta closed 2024-2025 shard)
            sh_idx = json.loads((stage_root / "v1" / "catalog" / "shards-index.json").read_text(encoding="utf-8"))
            self.assertEqual(sh_idx["summary"]["total_shards"], 2)
            # Hydrated weekly files excluded from re-upload via skip_keys
            skip_keys = captured_pub_kwargs.get("skip_keys") or set()
            self.assertIn(f"v1/datasets/{weekly_id}/manifest.json", skip_keys)
            self.assertIn(f"v1/datasets/{weekly_id}/latest.json", skip_keys)

    def test_best_effort_failure_hydrates_prior_snapshot_and_rebuild_intelligence(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stage_root = Path(tmp) / "stage"
            did = "ca-parl-bills"
            prior_latest = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "dataset_id": did,
                    "mirrored_at": "2026-12-27T00:00:00Z",
                    "record_count": 1,
                    "fields": [{"name": "bill_number", "type": "string"}],
                    "records": [{"bill_number": "C-1"}],
                }
            )
            prior_manifest = canonical_json_bytes(
                {
                    "schema_version": 1,
                    "dataset_id": did,
                    "domain": "legislation",
                    "tier": "federal",
                    "jurisdiction": "CA",
                    "license_id": "OGL-Canada-2.0",
                    "mirrored_at": "2026-12-27T00:00:00Z",
                    "record_count": 1,
                    "artifacts": [
                        {"format": "json", "path": f"/v1/datasets/{did}/latest.json", "bytes": len(prior_latest), "sha256": sha256_hex(prior_latest)},
                        {"format": "csv", "path": f"/v1/datasets/{did}/latest.csv", "bytes": 20, "sha256": "a" * 64},
                    ],
                }
            )
            remote_map = {
                "/v1/catalog/index.json": canonical_json_bytes({"schema_version": 1, "counts": {"total": 1, "mirrored_live": 1, "total_records": 1}, "datasets": [{"dataset_id": did, "status": "mirrored_live"}]}),
                f"/v1/datasets/{did}/manifest.json": prior_manifest,
                f"/v1/datasets/{did}/latest.json": prior_latest,
            }
            mini_datasets = [
                {
                    "dataset_id": did,
                    "domain": "legislation",
                    "tier": "federal",
                    "jurisdiction": "CA",
                    "cadence": "daily",
                    "data_kind": "row_level",
                    "portal_id": "ca-parl-legisinfo",
                    "license_id": "OGL-Canada-2.0",
                    "title_en": "Bills",
                    "title_fr": "Projets de loi",
                    "summary_en": "Bills",
                    "summary_fr": "Projets",
                    "upstream_url": "https://www.parl.ca/legisinfo/en/bills/json",
                    "portal_page_url": "https://www.parl.ca/legisinfo/en/bills",
                    "allowed_hosts": ["www.parl.ca"],
                    "harvester": "parl_legisinfo",
                    "max_bytes": 1024 * 1024,
                }
            ]
            captured_pub: dict[str, object] = {}

            def fake_load(path: Path) -> dict[str, object]:
                if path.name == "datasets.json":
                    return {"datasets": mini_datasets}
                return json.loads(path.read_text(encoding="utf-8"))

            with (
                mock.patch.object(sync_datasets, "_load_json", side_effect=fake_load),
                mock.patch.object(sync_datasets, "_fetch_api_bytes", side_effect=lambda p, **kw: remote_map.get(p)),
                mock.patch.object(sync_datasets, "harvest_dataset", side_effect=RuntimeError("HTTP 503 upstream")),
                mock.patch.object(
                    sync_datasets,
                    "publish_directory",
                    side_effect=lambda *a, **kw: (captured_pub.update(kw) or PublishSummary(0, 2, 500, ())),
                ),
                mock.patch("scripts.lib.change_tracker._load_local_or_remote_json", return_value=None),
            ):
                rc = sync_datasets.main(["--cadence", "daily", "--best-effort", "--out-dir", str(stage_root), "--publish-r2", "--dry-run"])

            self.assertEqual(rc, 0)
            idx = json.loads((stage_root / "v1" / "catalog" / "index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["counts"]["mirrored_live"], 1)
            skip_keys = captured_pub.get("skip_keys") or set()
            self.assertIn(f"v1/datasets/{did}/manifest.json", skip_keys)
            self.assertIn(f"v1/datasets/{did}/latest.json", skip_keys)

            # Non-best-effort failure with --no-hydrate exits 1
            with (
                mock.patch.object(sync_datasets, "_load_json", side_effect=fake_load),
                mock.patch.object(sync_datasets, "harvest_dataset", side_effect=RuntimeError("HTTP 503")),
            ):
                rc_fail = sync_datasets.main(["--cadence", "daily", "--no-hydrate", "--out-dir", str(stage_root)])
            self.assertEqual(rc_fail, 1)

            # --rebuild-intelligence succeeds on staged output
            with mock.patch.object(sync_datasets, "_load_json", side_effect=fake_load):
                rc_reb = sync_datasets.main(["--rebuild-intelligence", "--no-hydrate", "--out-dir", str(stage_root)])
            self.assertEqual(rc_reb, 0)


class ShardsAndChangeTrackerTests(unittest.TestCase):
    def test_sync_alberta_historical_shards_mocked_and_sha_preserved(self) -> None:
        search_payload = json.dumps(
            {
                "result": {
                    "results": [
                        {
                            "title": "Alberta Grant Payments Disclosure",
                            "resources": [
                                {"format": "CSV", "name": "2024-2025 Grant Payments", "url": "https://grants.dataservices.alberta.ca/2024-2025.csv"}
                            ],
                        }
                    ]
                }
            }
        ).encode("utf-8")
        csv_payload = (
            "Ministry,Recipient,Program,Amount,PaymentDate,DisplayFiscalYear\n"
            "HEALTH,Alberta Hospital,Acute Care,1500000,2024-06-01,2024-2025\n"
        ).encode("utf-8")

        def fake_fetch(url: str, allowed_hosts: list[str], max_bytes: int = 0) -> FetchResult:
            body = search_payload if "package_search" in url else csv_payload
            ct = "application/json" if "package_search" in url else "text/csv"
            return FetchResult(url=url, status=200, body=body, content_type=ct, etag=None, last_modified=None)

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            with mock.patch("scripts.lib.shards.fetch_bytes_quarantined", side_effect=fake_fetch):
                written = sync_alberta_historical_shards(out_dir, "2026-12-27T00:00:00Z")
            self.assertEqual(written, ["2024-2025"])
            jp = out_dir / "v1" / "datasets" / "ab-grant-payments" / "shards" / "2024-2025.json"
            self.assertTrue(jp.is_file())
            sha1 = sha256_hex(jp.read_bytes())

            # Partial run without --with-historical-shards preserves 2024-2025 shard & prior untouched datasets
            prev_idx = {
                "schema_version": 1,
                "datasets": [
                    {
                        "dataset_id": "ca-ircc-pr-province",
                        "shards": [
                            {"partition": "2024", "immutable": True, "record_count": 35, "json_url": "https://govdata-api.eyeeh.ca/v1/datasets/ca-ircc-pr-province/shards/2024.json", "csv_url": "https://govdata-api.eyeeh.ca/v1/datasets/ca-ircc-pr-province/shards/2024.csv", "bytes_json": 500, "sha256_json": "e" * 64}
                        ],
                    }
                ],
            }
            stats = build_all_shards(out_dir, "2026-12-29T00:00:00Z", prev_shards_index=prev_idx)
            self.assertEqual(stats["total_shards"], 2)
            self.assertEqual(sha256_hex(jp.read_bytes()), sha1)

            # Error path: non-200 search returns empty list without crashing
            with tempfile.TemporaryDirectory() as tmp2:
                err_res = FetchResult(url="https://open.alberta.ca/api/3/action/package_search", status=503, body=b"", content_type=None, etag=None, last_modified=None)
                with mock.patch("scripts.lib.shards.fetch_bytes_quarantined", return_value=err_res):
                    self.assertEqual(sync_alberta_historical_shards(Path(tmp2), "2026-12-29T00:00:00Z"), [])

    def test_change_tracker_preserves_summary_when_active_dataset_empty(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            d = out_dir / "v1" / "datasets" / "ca-hoc-members"
            d.mkdir(parents=True)
            (d / "latest.json").write_text(json.dumps({"dataset_id": "ca-hoc-members", "records": [{"person_id": "1", "name": "Alice"}]}), encoding="utf-8")
            update_change_artifacts(out_dir, "2026-12-28T00:00:00Z", allow_remote_seed=False)
            # Active dataset temporarily yields 0 records -> prior monitored summary preserved
            (d / "latest.json").write_text(json.dumps({"dataset_id": "ca-hoc-members", "records": []}), encoding="utf-8")
            update_change_artifacts(out_dir, "2026-12-29T00:00:00Z", allow_remote_seed=False)
            h = json.loads((out_dir / "v1" / "catalog" / "change-history.json").read_text(encoding="utf-8"))
            self.assertEqual([m["dataset_id"] for m in h["monitored"]], ["ca-hoc-members"])
            self.assertEqual(h["monitored"][0]["rows"], 1)

    def test_change_tracker_duplicates_rolling_feeds_and_partial_retention(self) -> None:
        self.assertEqual(
            FULL_POPULATION_DATASETS,
            frozenset({"ca-hoc-members", "ca-parl-bills", "qc-amp-rena", "ca-osfi-frfi"}),
        )
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)

            def write_ds(did: str, rows: list[dict[str, object]]) -> None:
                d = out_dir / "v1" / "datasets" / did
                d.mkdir(parents=True, exist_ok=True)
                (d / "latest.json").write_text(json.dumps({"dataset_id": did, "records": rows}), encoding="utf-8")

            # Seed both a rolling top-N feed (with exact duplicate rows) and a full-population roster
            write_ds(
                "ab-grant-payments",
                [
                    {"ministry": "HEALTH", "recipient": "ACUTE", "program": "P1", "payment_date": "2026-04-01", "amount_cad": 99000000},
                    {"ministry": "HEALTH", "recipient": "ACUTE", "program": "P1", "payment_date": "2026-04-01", "amount_cad": 99000000},
                ],
            )
            write_ds(
                "ca-hoc-members",
                [
                    {"person_id": "1", "name": "Alice"},
                    {"person_id": "2", "name": "Bob"},
                ],
            )
            update_change_artifacts(out_dir, "2026-12-27T00:00:00Z", allow_remote_seed=False)
            h1 = json.loads((out_dir / "v1" / "catalog" / "change-history.json").read_text(encoding="utf-8"))
            by_id = {m["dataset_id"]: m for m in h1["monitored"]}
            self.assertEqual(by_id["ab-grant-payments"]["rows"], 2)  # zero duplicate collision
            self.assertFalse(by_id["ab-grant-payments"]["deletion_tracking"])
            self.assertTrue(by_id["ca-hoc-members"]["deletion_tracking"])

            # Remove one row from rolling feed & one from full-population roster
            write_ds(
                "ab-grant-payments",
                [{"ministry": "HEALTH", "recipient": "ACUTE", "program": "P1", "payment_date": "2026-04-01", "amount_cad": 99000000}],
            )
            write_ds("ca-hoc-members", [{"person_id": "1", "name": "Alice"}])
            update_change_artifacts(out_dir, "2026-12-28T00:00:00Z", allow_remote_seed=False)
            deleted = json.loads((out_dir / "v1" / "catalog" / "deleted-records.json").read_text(encoding="utf-8"))
            # Only full-population roster (ca-hoc-members) archived a deletion
            self.assertEqual(deleted["summary"]["total_archived"], 1)
            self.assertEqual(deleted["records"][0]["dataset_id"], "ca-hoc-members")

            # Partial-cadence run where ab-grant-payments is NOT on disk retains its baseline & summary
            (out_dir / "v1" / "datasets" / "ab-grant-payments" / "latest.json").unlink()
            update_change_artifacts(out_dir, "2026-12-29T00:00:00Z", allow_remote_seed=False)
            bl = json.loads((out_dir / "v1" / "catalog" / "change-baseline.json").read_text(encoding="utf-8"))
            self.assertIn("ab-grant-payments", bl["datasets"])
            self.assertIn("ca-hoc-members", bl["datasets"])
            h3 = json.loads((out_dir / "v1" / "catalog" / "change-history.json").read_text(encoding="utf-8"))
            self.assertEqual({m["dataset_id"] for m in h3["monitored"]}, {"ab-grant-payments", "ca-hoc-members"})

    def test_change_tracker_key_schema_migration_and_active_dataset_filter(self) -> None:
        self.assertIn("Canadian Trade Company Name", MONITORED_KEYS["ca-osfi-frfi"])
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            cat_dir = out_dir / "v1" / "catalog"
            cat_dir.mkdir(parents=True)
            # Legacy baseline without key_fields (simulating pre-Wave-2 live baseline with old hashes)
            legacy_baseline = {
                "schema_version": 1,
                "generated_at": "2026-12-27T22:00:00Z",
                "datasets": {
                    "ca-osfi-frfi": {
                        "checked_at": "2026-12-27T22:00:00Z",
                        "entries": {
                            "0000000000000001": {"h": "aaaa", "l": "3100-200 BAY ST", "d": ""},
                            "0000000000000002": {"h": "bbbb", "l": "6100 SPRINT PARKWAY", "d": ""},
                        },
                    },
                    "ca-hoc-members": {
                        "checked_at": "2026-12-27T22:00:00Z",
                        "key_fields": ["person_id"],
                        "entries": {
                            "1111111111111111": {"h": "cccc", "l": "Hydrated MP", "d": ""},
                        },
                    },
                },
            }
            (cat_dir / "change-baseline.json").write_text(json.dumps(legacy_baseline), encoding="utf-8")

            # Stage both hydrated ca-hoc-members (NOT active) and harvested ca-osfi-frfi (active, foreign bank)
            d_osfi = out_dir / "v1" / "datasets" / "ca-osfi-frfi"
            d_osfi.mkdir(parents=True)
            (d_osfi / "latest.json").write_text(
                json.dumps(
                    {
                        "dataset_id": "ca-osfi-frfi",
                        "records": [
                            {
                                "Company Name": None,
                                "Canadian Trade Company Name": "E.SUN Commercial Bank, Ltd",
                                "FI Type Name": "Foreign Bank Branch",
                                "FI Group Name": "Banks",
                                "FI Industry Name": "Foreign Bank Branch",
                            }
                        ],
                    }
                ),
                encoding="utf-8",
            )
            d_hoc = out_dir / "v1" / "datasets" / "ca-hoc-members"
            d_hoc.mkdir(parents=True)
            (d_hoc / "latest.json").write_text(
                json.dumps({"dataset_id": "ca-hoc-members", "records": [{"person_id": "999", "name": "Different"}]}),
                encoding="utf-8",
            )

            # Active run ONLY for ca-osfi-frfi:
            # 1) ca-osfi-frfi key schema migrated -> cleanly re-baselines with 0 false deletions!
            # 2) ca-hoc-members is hydrated (not in active_dataset_ids) -> NOT re-diffed, baseline preserved untouched!
            with scoped_active_datasets({"ca-osfi-frfi"}):
                update_change_artifacts(out_dir, "2026-12-29T00:00:00Z", allow_remote_seed=False)

            deleted = json.loads((cat_dir / "deleted-records.json").read_text(encoding="utf-8"))
            self.assertEqual(deleted["summary"]["total_archived"], 0)
            self.assertEqual(deleted["summary"]["removed_this_run"], 0)

            bl = json.loads((cat_dir / "change-baseline.json").read_text(encoding="utf-8"))
            self.assertEqual(bl["datasets"]["ca-osfi-frfi"]["key_fields"], list(MONITORED_KEYS["ca-osfi-frfi"]))
            osfi_entry = next(iter(bl["datasets"]["ca-osfi-frfi"]["entries"].values()))
            self.assertEqual(osfi_entry["l"], "E.SUN Commercial Bank, Ltd")
            # Hydrated ca-hoc-members baseline untouched
            self.assertIn("1111111111111111", bl["datasets"]["ca-hoc-members"]["entries"])

    def test_build_all_shards_active_dataset_ids_skips_hydrated_datasets(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            # Stage a hydrated weekly dataset (NOT in active_dataset_ids for a daily run)
            d_ab = out_dir / "v1" / "datasets" / "ab-grant-payments"
            d_ab.mkdir(parents=True)
            (d_ab / "latest.json").write_text(
                json.dumps(
                    {
                        "dataset_id": "ab-grant-payments",
                        "fields": [{"name": "fiscal_year", "type": "string"}, {"name": "recipient", "type": "string"}],
                        "records": [{"fiscal_year": "2026-2027", "recipient": "Hospital"}],
                    }
                ),
                encoding="utf-8",
            )
            prev_idx = {
                "schema_version": 1,
                "generated_at": "2026-12-27T22:00:00Z",
                "summary": {"sharded_datasets": 1, "total_shards": 2, "immutable_shards": 1},
                "datasets": [
                    {
                        "dataset_id": "ab-grant-payments",
                        "shards": [
                            {"partition": "2026-2027", "immutable": False, "record_count": 250, "json_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2026-2027.json", "csv_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2026-2027.csv", "bytes_json": 500, "sha256_json": "a" * 64},
                            {"partition": "2024-2025", "immutable": True, "record_count": 250, "json_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2024-2025.json", "csv_url": "https://govdata-api.eyeeh.ca/v1/datasets/ab-grant-payments/shards/2024-2025.csv", "bytes_json": 500, "sha256_json": "b" * 64},
                        ],
                    }
                ],
            }
            stats = build_all_shards(
                out_dir,
                "2026-12-29T07:00:00Z",
                prev_shards_index=prev_idx,
                active_dataset_ids={"ca-parl-bills"},
            )
            self.assertEqual(stats["total_shards"], 2)
            # Zero shard files written for hydrated untouched ab-grant-payments
            self.assertFalse((d_ab / "shards").exists())
            # Unchanged shards-index preserves original generated_at (0 R2 PUTs!)
            sh_idx = json.loads((out_dir / "v1" / "catalog" / "shards-index.json").read_text(encoding="utf-8"))
            self.assertEqual(sh_idx["generated_at"], "2026-12-27T22:00:00Z")


class OpenApiAndSyncCatalogTests(unittest.TestCase):
    def test_openapi_31_and_json_schema_validation(self) -> None:
        oa = build_openapi_31(["ca-parl-bills", "ab-grant-payments"])
        self.assertEqual(oa["openapi"], "3.1.0")
        self.assertIn("/v1/datasets/{dataset_id}/latest.sha256", oa["paths"])
        self.assertNotIn('"example":', json.dumps(oa))

        for route, expected_ref in [
            ("/v1/catalog/index.json", "#/components/schemas/CatalogIndex"),
            ("/v1/datasets/{dataset_id}/manifest.json", "#/components/schemas/DatasetManifest"),
            ("/v1/datasets/{dataset_id}/latest.json", "#/components/schemas/DatasetLatest"),
            ("/v1/datasets/{dataset_id}/shards/{partition}.json", "#/components/schemas/DatasetLatest"),
        ]:
            resp = oa["paths"][route]["get"]["responses"]
            self.assertEqual(resp["200"]["content"]["application/json"]["schema"], {"$ref": expected_ref})
            self.assertIn("403", resp)
            self.assertIn("404", resp)

        schemas = build_json_schemas()
        manifest_fixture = {
            "schema_version": 1,
            "dataset_id": "ca-parl-bills",
            "domain": "legislation",
            "tier": "federal",
            "jurisdiction": "CA",
            "title_en": "Bills",
            "title_fr": "Projets de loi",
            "summary_en": "Summary EN",
            "summary_fr": "Résumé FR",
            "publisher_en": "Parliament of Canada",
            "publisher_fr": "Parlement du Canada",
            "upstream_portal_url": "https://www.parl.ca/legisinfo/en/bills",
            "upstream_download_url": "https://www.parl.ca/legisinfo/en/bills/json",
            "upstream_etag": None,
            "upstream_last_modified": None,
            "license_id": "Parl-Canada-Open",
            "license_url": "https://www.parl.ca/legisinfo/en/overview",
            "attribution_en": "Parliament of Canada",
            "attribution_fr": "Parlement du Canada",
            "mirrored_at": "2026-12-29T00:00:00Z",
            "sync_cadence": "daily",
            "note": "ok",
            "record_count": 1,
            "fields": [{"name": "bill_number", "type": "string"}],
            "artifacts": [{"format": "json", "path": "/v1/datasets/ca-parl-bills/latest.json", "bytes": 120, "sha256": "a" * 64}],
        }
        self.assertEqual(_validate_simple_schema(manifest_fixture, schemas["dataset-manifest.schema.json"]), [])

        latest_fixture = {
            "schema_version": 1,
            "dataset_id": "ca-parl-bills",
            "mirrored_at": "2026-12-29T00:00:00Z",
            "record_count": 1,
            "fields": [{"name": "bill_number", "type": "string"}],
            "records": [{"bill_number": "C-1"}],
        }
        self.assertEqual(_validate_simple_schema(latest_fixture, schemas["dataset-latest.schema.json"]), [])

        catalog_fixture = {
            "schema_version": 1,
            "api_origin": "https://govdata-api.eyeeh.ca",
            "site_origin": "https://govdata.eyeeh.ca",
            "generated_at": "2026-12-29T00:00:00Z",
            "counts": {"total": 1, "mirrored_live": 1, "total_records": 1},
            "datasets": [
                {
                    "dataset_id": "ca-parl-bills",
                    "domain": "legislation",
                    "tier": "federal",
                    "jurisdiction": "CA",
                    "cadence": "daily",
                    "data_kind": "row_level",
                    "status": "mirrored_live",
                    "title_en": "Bills",
                    "title_fr": "Projets de loi",
                    "record_count": 1,
                    "mirrored_at": "2026-12-29T00:00:00Z",
                    "license_id": "Parl-Canada-Open",
                    "license_url": "https://www.parl.ca/legisinfo/en/overview",
                    "attribution_en": "Parliament",
                    "attribution_fr": "Parlement",
                    "manifest_url": "https://govdata-api.eyeeh.ca/v1/datasets/ca-parl-bills/manifest.json",
                    "json_url": "https://govdata-api.eyeeh.ca/v1/datasets/ca-parl-bills/latest.json",
                    "csv_url": "https://govdata-api.eyeeh.ca/v1/datasets/ca-parl-bills/latest.csv",
                    "sha256_json": "a" * 64,
                    "sha256_csv": "b" * 64,
                    "bytes_json": 120,
                    "bytes_csv": 40,
                }
            ],
        }
        self.assertEqual(_validate_simple_schema(catalog_fixture, schemas["catalog-index.schema.json"]), [])

    def test_sync_catalog_name_fr_5xx_retry_and_only_keys(self) -> None:
        calls: list[int] = []

        def flaky_harvest(spec: dict[str, object]) -> HarvestResult:
            calls.append(1)
            if len(calls) == 1:
                raise RuntimeError("HTTP 502 fetching https://data.ontario.ca/api/3/action/package_search?rows=15")
            return HarvestResult(records=[{"title": "Budget"}], fields=[{"name": "title", "type": "string"}])

        captured_pub: dict[str, object] = {}

        def fake_pub(*args: object, **kwargs: object) -> PublishSummary:
            captured_pub.update(kwargs)
            return PublishSummary(uploaded=1, skipped_unchanged=0, total_bytes=500, keys_uploaded=("v1/catalog/federated-portals.json",))

        mini_portals = {
            "portals": [
                {
                    "portal_id": "on-data-catalogue",
                    "tier": "provincial",
                    "jurisdiction": "ON",
                    "name_en": "Ontario Data Catalogue",
                    "name_fr": "Catalogue de données de l'Ontario",
                    "protocol": "ckan_v3",
                    "portal_url": "https://data.ontario.ca/",
                    "api_base_url": "https://data.ontario.ca/api/3/action",
                    "allowed_hosts": ["data.ontario.ca"],
                }
            ]
        }

        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp) / "stage"
            orig_read = Path.read_text

            def fake_read_text(self: Path, *a: object, **kw: object) -> str:
                if self.name == "portals.json":
                    return json.dumps(mini_portals)
                return orig_read(self, *a, **kw)

            with (
                mock.patch.object(Path, "read_text", fake_read_text),
                mock.patch.object(sync_catalog, "harvest_dataset", side_effect=flaky_harvest),
                mock.patch.object(sync_catalog.time, "sleep", return_value=None),
                mock.patch.object(sync_catalog, "publish_directory", side_effect=fake_pub),
            ):
                rc = sync_catalog.main(["--out-dir", str(out_dir), "--publish-r2", "--dry-run"])

            self.assertEqual(rc, 0)
            self.assertEqual(len(calls), 2)
            fp = json.loads((out_dir / "v1" / "catalog" / "federated-portals.json").read_text(encoding="utf-8"))
            self.assertEqual(fp["portals"][0]["name_fr"], "Catalogue de données de l'Ontario")
            self.assertEqual(fp["portals"][0]["status"], "ok")
            self.assertEqual(captured_pub["only_keys"], {"v1/catalog/federated-portals.json"})
            self.assertIn("immutable", str(captured_pub.get("immutable_cache_control") or ""))


class VerifyLiveTests(unittest.TestCase):
    def _mock_urlopen(self, overrides: dict[str, tuple[int, bytes, dict[str, str]]] | None = None):
        overrides = overrides or {}
        html_hdrs = {
            "Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'",
            "X-Content-Type-Options": "nosniff",
            "X-Frame-Options": "DENY",
        }
        api_hdrs = {
            "Cache-Control": "public, max-age=300, stale-while-revalidate=3600, stale-if-error=86400",
            "Access-Control-Allow-Origin": "*",
            "Cross-Origin-Resource-Policy": "cross-origin",
        }
        atom_entries = "".join(f"<entry><id>u{i}</id><title>t{i}</title></entry>" for i in range(71))
        payloads: dict[str, tuple[int, bytes, dict[str, str]]] = {
            "/api/openapi.json": (200, json.dumps({"openapi": "3.1.0", "paths": {f"/p{i}": {} for i in range(18)}}).encode(), html_hdrs),
            "/api/schemas/catalog-index.schema.json": (200, json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Catalog", "properties": {}}).encode(), html_hdrs),
            "/api/schemas/dataset-latest.schema.json": (200, json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Latest", "properties": {}}).encode(), html_hdrs),
            "/api/schemas/dataset-manifest.schema.json": (200, json.dumps({"$schema": "https://json-schema.org/draft/2020-12/schema", "title": "Manifest", "properties": {}}).encode(), html_hdrs),
            "/.well-known/security.txt": (200, b"Contact: mailto:security@enhancedheuristics.ca\nExpires: 2027-12-27T00:00:00Z\n", html_hdrs),
            "/v1/catalog/index.json": (200, json.dumps({"counts": {"mirrored_live": 71, "total": 71, "total_records": 10792}}).encode(), api_hdrs),
            "/v1/catalog/federated-portals.json": (200, json.dumps({"counts": {"sampled_ok": 16}, "portals": [{} for _ in range(30)]}).encode(), api_hdrs),
            "/v1/catalog/parliament-dossiers.json": (200, json.dumps({"summary": {"mps_with_expenses": 336}, "members": [{} for _ in range(342)]}).encode(), api_hdrs),
            "/v1/catalog/immigration-summary.json": (200, json.dumps({"annual_series": [{} for _ in range(12)], "latest_year": {"pr_total": 366480}}).encode(), api_hdrs),
            "/v1/catalog/search-index.json": (200, json.dumps({"items": [{} for _ in range(900)]}).encode(), api_hdrs),
            "/v1/catalog/audit-flags.json": (200, json.dumps({"high_gov_charities": [{}], "freshness_flags": []}).encode(), api_hdrs),
            "/v1/catalog/provincial-scorecard.json": (200, json.dumps({"jurisdictions": [{} for _ in range(14)]}).encode(), api_hdrs),
            "/v1/catalog/deleted-records.json": (200, json.dumps({"schema_version": 1, "records": []}).encode(), api_hdrs),
            "/v1/catalog/change-history.json": (200, json.dumps({"monitored": [{} for _ in range(12)]}).encode(), api_hdrs),
            "/v1/catalog/shards-index.json": (200, json.dumps({"summary": {"total_shards": 86}, "datasets": [{} for _ in range(10)]}).encode(), api_hdrs),
            "/v1/catalog/openapi.json": (200, json.dumps({"openapi": "3.1.0", "paths": {f"/p{i}": {} for i in range(18)}}).encode(), api_hdrs),
            "/feeds/updates.xml": (200, f'<feed xmlns="http://www.w3.org/2005/Atom">{atom_entries}</feed>'.encode(), api_hdrs),
            "/unlisted-random-probe.json": (403, b"Forbidden", api_hdrs),
            "/v1/status.json": (200, b"{}", api_hdrs),
        }
        payloads.update(overrides)

        def fake_open(req: object, timeout: float = 12.0, context: object = None) -> _FakeHTTPResponse:
            url = req.full_url  # type: ignore[attr-defined]
            path = url.split("://", 1)[1].split("/", 1)[1]
            key = "/" + path
            status, body, hdrs = payloads.get(key, (200, b"<html><body>ok</body></html>", html_hdrs))
            if status >= 400:
                msg = email.message.Message()
                for k, v in hdrs.items():
                    msg[k] = v
                raise urllib.error.HTTPError(url, status, "err", msg, io.BytesIO(body))
            return _FakeHTTPResponse(status, body, hdrs)

        return fake_open

    def test_verify_live_35_probes_mocked_pass(self) -> None:
        self.assertEqual(len(verify_live.build_probes()), 35)
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen()):
            rc = verify_live.main([])
        self.assertEqual(rc, 0)

    def test_verify_live_fails_on_s_maxage(self) -> None:
        bad_hdrs = {
            "Cache-Control": "public, s-maxage=300, stale-while-revalidate=3600",
            "Access-Control-Allow-Origin": "*",
            "Cross-Origin-Resource-Policy": "cross-origin",
        }
        probe = next(p for p in verify_live.build_probes() if p.name == "api_catalog_index")
        with mock.patch(
            "urllib.request.urlopen",
            side_effect=self._mock_urlopen({"/v1/catalog/index.json": (200, b'{"counts":{"mirrored_live":71,"total":71,"total_records":10000}}', bad_hdrs)}),
        ):
            ok, detail = verify_live._run_probe(probe)
        self.assertFalse(ok)
        self.assertIn("s-maxage", detail)

    def test_verify_live_fails_on_empty_intelligence_and_non_200(self) -> None:
        api_hdrs = {
            "Cache-Control": "public, max-age=300, stale-while-revalidate=3600",
            "Access-Control-Allow-Origin": "*",
            "Cross-Origin-Resource-Policy": "cross-origin",
        }
        p_parl = next(p for p in verify_live.build_probes() if p.name == "api_parliament_dossiers")
        with mock.patch(
            "urllib.request.urlopen",
            side_effect=self._mock_urlopen({"/v1/catalog/parliament-dossiers.json": (200, b'{"summary":{"mps_with_expenses":0},"members":[]}', api_hdrs)}),
        ):
            ok, detail = verify_live._run_probe(p_parl)
        self.assertFalse(ok)
        self.assertIn("underpopulated", detail)

        p_home = next(p for p in verify_live.build_probes() if p.name == "govdata_home")
        with mock.patch(
            "urllib.request.urlopen",
            side_effect=self._mock_urlopen({"/": (503, b"unavailable", {})}),
        ):
            ok2, detail2 = verify_live._run_probe(p_home)
        self.assertFalse(ok2)
        self.assertIn("503", detail2)

    def test_verify_live_handles_malformed_json_xml_and_bad_security_headers(self) -> None:
        api_hdrs = {
            "Cache-Control": "public, max-age=300, stale-while-revalidate=3600",
            "Access-Control-Allow-Origin": "*",
            "Cross-Origin-Resource-Policy": "cross-origin",
        }
        p_idx = next(p for p in verify_live.build_probes() if p.name == "api_catalog_index")
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/v1/catalog/index.json": (200, b"{not-json", api_hdrs)})):
            ok, detail = verify_live._run_probe(p_idx)
        self.assertFalse(ok)
        self.assertIn("invalid JSON", detail)

        p_atom = next(p for p in verify_live.build_probes() if p.name == "api_updates_atom")
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/feeds/updates.xml": (200, b"<feed><broken", api_hdrs)})):
            ok_x, detail_x = verify_live._run_probe(p_atom)
        self.assertFalse(ok_x)
        self.assertIn("invalid XML", detail_x)

        # Missing ACAO / CORP headers on API endpoint
        no_cors = {"Cache-Control": "public, max-age=300", "Cross-Origin-Resource-Policy": "cross-origin"}
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/v1/catalog/index.json": (200, b"{}", no_cors)})):
            ok_c, detail_c = verify_live._run_probe(p_idx)
        self.assertFalse(ok_c)
        self.assertIn("Access-Control-Allow-Origin", detail_c)

        no_corp = {"Cache-Control": "public, max-age=300", "Access-Control-Allow-Origin": "*"}
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/v1/catalog/index.json": (200, b"{}", no_corp)})):
            ok_r, detail_r = verify_live._run_probe(p_idx)
        self.assertFalse(ok_r)
        self.assertIn("Cross-Origin-Resource-Policy", detail_r)

        # Bad CSP / missing XCTO / missing XFO / email obfuscation on HTML page
        p_home = next(p for p in verify_live.build_probes() if p.name == "govdata_home")
        bad_html_cases = [
            ({"Content-Security-Policy": "default-src 'self' 'unsafe-inline'; frame-ancestors 'none'", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}, b"<html></html>", "bad CSP"),
            ({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'", "X-Frame-Options": "DENY"}, b"<html></html>", "nosniff"),
            ({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'", "X-Content-Type-Options": "nosniff"}, b"<html></html>", "X-Frame-Options"),
            ({"Content-Security-Policy": "default-src 'self'; frame-ancestors 'none'", "X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY"}, b'<a href="/cdn-cgi/l/email-protection">x</a>', "email-obfuscation"),
        ]
        for hdrs, body, needle in bad_html_cases:
            with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/": (200, body, hdrs)})):
                ok_h, detail_h = verify_live._run_probe(p_home)
            self.assertFalse(ok_h)
            self.assertIn(needle, detail_h)

        # Malformed JSON Schema / security.txt
        p_sch = next(p for p in verify_live.build_probes() if p.name == "govdata_schema_catalog")
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/api/schemas/catalog-index.schema.json": (200, b"{bad", {})})):
            ok_s, detail_s = verify_live._run_probe(p_sch)
        self.assertFalse(ok_s)
        self.assertIn("invalid JSON", detail_s)

        p_sec = next(p for p in verify_live.build_probes() if p.name == "govdata_security_txt")
        with mock.patch("urllib.request.urlopen", side_effect=self._mock_urlopen({"/.well-known/security.txt": (200, b"empty", {})})):
            ok_t, detail_t = verify_live._run_probe(p_sec)
        self.assertFalse(ok_t)
        self.assertIn("security.txt", detail_t)


if __name__ == "__main__":
    unittest.main()
