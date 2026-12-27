from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest

from scripts.lib.change_tracker import update_change_artifacts
from scripts.lib.intelligence import generate_intelligence_artifacts
from scripts.lib.openapi_spec import build_json_schemas, build_openapi_31
from scripts.lib.shards import build_all_shards


class IntelligenceTests(unittest.TestCase):
    def _write_dataset(self, root: Path, dataset_id: str, records: list[dict[str, object]]) -> None:
        d = root / "v1" / "datasets" / dataset_id
        d.mkdir(parents=True, exist_ok=True)
        payload = {"dataset_id": dataset_id, "mirrored_at": "2026-12-27T20:00:00Z", "records": records}
        (d / "latest.json").write_text(json.dumps(payload), encoding="utf-8")

    def test_generate_all_four_artifacts(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-hoc-members",
                [
                    {"person_id": "1", "first_name": "Alex", "last_name": "Martin", "constituency": "Ottawa—Vanier", "province": "Ontario", "party": "Liberal", "start_date": "2025-04-28"},
                    {"person_id": "2", "first_name": "Jamie", "last_name": "Lee", "constituency": "Calgary Centre", "province": "Alberta", "party": "Conservative", "start_date": "2025-04-28"},
                    {"person_id": "3", "first_name": "Sam", "last_name": "Roy", "constituency": "Nunavut", "province": "Nunavut", "party": "NDP", "start_date": "2025-04-28"},
                ],
            )
            self._write_dataset(
                out_dir,
                "ca-hoc-mp-expenses",
                [
                    {"name": "Alex Martin", "constituency": "Ottawa-Vanier", "party": "Liberal", "period": "2026-Q2", "salaries_cad": 90000, "travel_cad": 10000, "hospitality_cad": 500, "contracts_cad": 5000, "total_cad": 105500},
                    {"name": "Jamie Lee", "constituency": "Calgary Centre", "party": "Conservative", "period": "2026-Q2", "salaries_cad": 85000, "travel_cad": 12000, "hospitality_cad": 0, "contracts_cad": 3000, "total_cad": 100000},
                    {"name": "Sam Roy", "constituency": "Nunavut", "party": "NDP", "period": "2026-Q2", "salaries_cad": 140000, "travel_cad": 80000, "hospitality_cad": 1000, "contracts_cad": 20000, "total_cad": 241000},
                ],
            )
            self._write_dataset(
                out_dir,
                "ca-hoc-votes",
                [{"vote_number": 250, "date": "2026-12-08", "bill_number": "C-44", "vote_result": "Agreed To", "yeas": 200, "nays": 120, "subject": "3rd reading"}],
            )
            self._write_dataset(
                out_dir,
                "ca-parl-bills",
                [{"bill_number": "C-44", "title": "Appropriation Act", "status": "Royal Assent", "chamber": "House of Commons", "latest_activity": "2026-12-10"}],
            )
            self._write_dataset(
                out_dir,
                "ca-ircc-pr-province",
                [{"year": 2025, "province": "Ontario", "category": "Economic", "total": 120000}, {"year": 2024, "province": "Ontario", "category": "Economic", "total": 110000}],
            )
            self._write_dataset(
                out_dir,
                "ca-ircc-pr-citizenship",
                [{"year": 2025, "country": "India", "total": 80000}],
            )
            self._write_dataset(
                out_dir,
                "ca-ircc-study-permits",
                [{"year": 2025, "country": "India", "total": 90000}],
            )
            self._write_dataset(
                out_dir,
                "ca-ircc-work-permits",
                [{"year": 2025, "province": "Ontario", "program": "PGWP", "total": 75000}],
            )
            self._write_dataset(
                out_dir,
                "ca-ircc-asylum-claims",
                [{"year": 2025, "province": "Quebec", "office_type": "Airport", "total": 15000}],
            )
            self._write_dataset(
                out_dir,
                "ca-esdc-lmia-positive",
                [{"province": "Ontario", "program_stream": "High Wage", "employer": "North Bakery Ltd.", "occupation": "63202-Bakers", "approved_lmias": 2, "approved_positions": 5}],
            )
            self._write_dataset(
                out_dir,
                "ca-cra-charities-financial",
                [{"bn": "123456789RR0001", "fiscal_period_end": "2025-12-31", "total_gov_cad": 1800000, "total_rev_cad": 2000000}],
            )
            self._write_dataset(
                out_dir,
                "ca-recalls-safety",
                [{"title": "Cheese Recall", "published": "2026-12-20"}],
            )
            self._write_dataset(
                out_dir,
                "ab-grant-payments",
                [{"ministry": "HEALTH", "recipient": "City Hospital", "amount_cad": 500000}],
            )
            self._write_dataset(
                out_dir,
                "ca-proactive-contracts",
                [{"vendor_name": "Acme IT", "owner_org_title": "TBS"}],
            )
            catalog_items = [
                {"dataset_id": "ca-hoc-members", "domain": "legislation", "jurisdiction": "CA", "status": "mirrored_live", "record_count": 3, "license_id": "SI-97-5-Federal-Law", "title_en": "MPs", "sha256_json": "aaa"},
                {"dataset_id": "ca-recalls-safety", "domain": "health-environment", "jurisdiction": "CA", "status": "mirrored_live", "record_count": 1, "license_id": "OGL-Canada-2.0", "title_en": "Recalls", "sha256_json": "bbb"},
            ]
            prev_catalog = {"datasets": [{"dataset_id": "ca-recalls-safety", "record_count": 1, "sha256_json": "old"}]}

            sizes = generate_intelligence_artifacts(out_dir, catalog_items, "2026-12-27T20:05:00Z", prev_catalog=prev_catalog)
            self.assertEqual(
                set(sizes.keys()),
                {
                    "parliament-dossiers.json",
                    "immigration-summary.json",
                    "search-index.json",
                    "audit-flags.json",
                    "provincial-scorecard.json",
                    "change-baseline.json",
                    "deleted-records.json",
                    "change-history.json",
                },
            )

            parl = json.loads((out_dir / "v1" / "catalog" / "parliament-dossiers.json").read_text(encoding="utf-8"))
            self.assertEqual(parl["summary"]["total_mps"], 3)
            self.assertEqual(parl["summary"]["median_mp_spend_cad"], 105500.0)
            self.assertEqual(parl["members"][0]["name"], "Sam Roy")
            self.assertEqual(parl["members"][2]["constituency"], "Calgary Centre")

            imm = json.loads((out_dir / "v1" / "catalog" / "immigration-summary.json").read_text(encoding="utf-8"))
            self.assertEqual(imm["latest_year"]["pr_total"], 120000)
            self.assertEqual(imm["latest_year"]["lmia_approved_positions_sum"], 5)

            sidx = json.loads((out_dir / "v1" / "catalog" / "search-index.json").read_text(encoding="utf-8"))
            kinds = {x["kind"] for x in sidx["items"]}
            self.assertTrue({"dataset", "mp", "bill", "lmia_employer", "recipient", "charity"}.issubset(kinds))

            audit = json.loads((out_dir / "v1" / "catalog" / "audit-flags.json").read_text(encoding="utf-8"))
            self.assertEqual(audit["summary"]["mp_spending_outliers"], 1)
            self.assertEqual(audit["mp_outliers"][0]["name"], "Sam Roy")
            self.assertEqual(audit["high_gov_charities"][0]["gov_share_pct"], 90.0)
            self.assertEqual(audit["summary"]["changes_detected"], 2)

            sc = json.loads((out_dir / "v1" / "catalog" / "provincial-scorecard.json").read_text(encoding="utf-8"))
            self.assertEqual(len(sc["jurisdictions"]), 14)

    def test_change_tracker_archives_deleted_records(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-hoc-members",
                [
                    {"person_id": "1", "name": "Alice A", "constituency": "Riding 1", "province": "ON"},
                    {"person_id": "2", "name": "Bob B", "constituency": "Riding 2", "province": "BC"},
                ],
            )
            update_change_artifacts(out_dir, "2026-12-27T01:00:00Z", allow_remote_seed=False)
            # Second run: Bob removed, Alice modified, Carol added
            self._write_dataset(
                out_dir,
                "ca-hoc-members",
                [
                    {"person_id": "1", "name": "Alice A Updated", "constituency": "Riding 1", "province": "ON"},
                    {"person_id": "3", "name": "Carol C", "constituency": "Riding 3", "province": "AB"},
                ],
            )
            update_change_artifacts(out_dir, "2026-12-28T01:00:00Z", allow_remote_seed=False)
            hist = json.loads((out_dir / "v1" / "catalog" / "change-history.json").read_text(encoding="utf-8"))
            self.assertEqual(hist["summary"]["added_this_run"], 1)
            self.assertEqual(hist["summary"]["modified_this_run"], 1)
            self.assertEqual(hist["summary"]["removed_this_run"], 1)
            self.assertEqual(hist["summary"]["total_archived_deleted"], 1)
            deleted = json.loads((out_dir / "v1" / "catalog" / "deleted-records.json").read_text(encoding="utf-8"))
            self.assertEqual(deleted["records"][0]["label"], "Bob B")

    def test_shards_and_openapi_builders(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-ircc-pr-province",
                [
                    {"year": 2025, "province": "Ontario", "total": 120},
                    {"year": 2026, "province": "Ontario", "total": 130},
                ],
            )
            stats = build_all_shards(out_dir, "2026-12-27T22:00:00Z", dataset_ids=["ca-ircc-pr-province"])
            self.assertEqual(stats["total_shards"], 2)
            idx = json.loads((out_dir / "v1" / "catalog" / "shards-index.json").read_text(encoding="utf-8"))
            self.assertEqual(idx["summary"]["immutable_shards"], 1)
            oa = build_openapi_31(["ca-ircc-pr-province"])
            self.assertEqual(oa["openapi"], "3.1.0")
            self.assertIn("/v1/datasets/{dataset_id}/shards/{partition}.json", oa["paths"])
            schemas = build_json_schemas()
            self.assertEqual(len(schemas), 3)


if __name__ == "__main__":
    unittest.main()
