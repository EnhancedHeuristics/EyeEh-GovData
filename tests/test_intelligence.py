from __future__ import annotations

import json
from pathlib import Path
import tempfile
import unittest
import urllib.parse

from scripts.lib.change_tracker import update_change_artifacts
from scripts.lib.intelligence import (
    build_audit_flags,
    build_immigration_summary,
    build_parliament_dossiers,
    build_provincial_scorecard,
    build_search_index,
    generate_intelligence_artifacts,
)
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
                {"dataset_id": "ca-hoc-members", "domain": "legislation", "jurisdiction": "CA", "status": "mirrored_live", "record_count": 3, "license_id": "Parl-Canada-Open", "title_en": "MPs", "sha256_json": "aaa"},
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
            expected_domains = {
                "mp": "legislation",
                "bill": "legislation",
                "lmia_employer": "economy-stats",
                "recipient": "spending",
                "charity": "registries",
            }
            for item in sidx["items"]:
                self.assertTrue(item.get("domain"), f"missing domain on {item}")
                if item["kind"] in expected_domains:
                    self.assertEqual(item["domain"], expected_domains[item["kind"]])

            audit = json.loads((out_dir / "v1" / "catalog" / "audit-flags.json").read_text(encoding="utf-8"))
            self.assertEqual(audit["summary"]["mp_spending_outliers"], 1)
            self.assertEqual(audit["mp_outliers"][0]["name"], "Sam Roy")
            self.assertEqual(audit["high_gov_charities"][0]["gov_share_pct"], 90.0)
            self.assertEqual(audit["summary"]["changes_detected"], 2)

            sc = json.loads((out_dir / "v1" / "catalog" / "provincial-scorecard.json").read_text(encoding="utf-8"))
            self.assertEqual(len(sc["jurisdictions"]), 14)

    def test_mp_expense_join_edge_cases(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-hoc-members",
                [
                    {"person_id": "10", "first_name": "Rebecca", "last_name": "Alty", "constituency": "Northwest Territories", "province": "Northwest Territories", "party": "Liberal", "start_date": "2025-04-28"},
                    {"person_id": "11", "first_name": "Lena Metlege", "last_name": "Diab", "constituency": "Halifax West—Peggy's Cove", "province": "Nova Scotia", "party": "Liberal", "start_date": "2025-04-28"},
                    {"person_id": "12", "first_name": "Mark", "last_name": "Carney", "constituency": "Nepean", "province": "Ontario", "party": "Liberal", "start_date": "2025-04-28"},
                    {"person_id": "13", "first_name": "Nimâ", "last_name": "Machouf", "constituency": "Laurier—Sainte-Marie", "province": "Quebec", "party": "NDP", "start_date": "2026-12-07"},
                ],
            )
            self._write_dataset(
                out_dir,
                "ca-hoc-mp-expenses",
                [
                    # Active Cabinet Minister with "Hon." prefix
                    {"name": "Hon. Rebecca Alty", "constituency": "Northwest Territories", "party": "Liberal", "period": "FY2027-Q2", "salaries_cad": 90000, "travel_cad": 35000, "hospitality_cad": 617.10, "contracts_cad": 14000, "total_cad": 139617.10},
                    # Former MP trailing residual row in same riding (must NOT overwrite Rebecca Alty)
                    {"name": "Michael McLeod", "constituency": "Northwest Territories", "party": "Liberal", "period": "FY2027-Q2", "salaries_cad": 0, "travel_cad": 231.10, "hospitality_cad": 0, "contracts_cad": 0, "total_cad": 231.10},
                    # Curly apostrophe U+2019 in riding + "Hon." prefix
                    {"name": "Hon. Lena Metlege Diab", "constituency": "Halifax West—Peggy\u2019s Cove", "party": "Liberal", "period": "FY2027-Q2", "salaries_cad": 65700.10, "travel_cad": 15101.23, "hospitality_cad": 145.65, "contracts_cad": 23196.26, "total_cad": 104143.24},
                    # "Right Hon." prefix + duplicate smaller row must not overwrite larger total
                    {"name": "Right Hon. Mark Carney", "constituency": "Nepean", "party": "Liberal", "period": "FY2027-Q2", "salaries_cad": 80000, "travel_cad": 10000, "hospitality_cad": 500, "contracts_cad": 9500, "total_cad": 100000.0},
                    {"name": "Rt. Hon. Mark Carney", "constituency": "Nepean", "party": "Liberal", "period": "FY2027-Q2", "salaries_cad": 100, "travel_cad": 0, "hospitality_cad": 0, "contracts_cad": 0, "total_cad": 100.0},
                    # Predecessor & Vacant rows in Laurier—Sainte-Marie (must NOT match Nimâ Machouf)
                    {"name": "Hon. Steven Guilbeault", "constituency": "Laurier—Sainte-Marie", "party": "Liberal", "period": "FY2027-Q2", "salaries_cad": 90000, "travel_cad": 10000, "hospitality_cad": 441.99, "contracts_cad": 20000, "total_cad": 120441.99},
                    {"name": "Vacant", "constituency": "Laurier—Sainte-Marie", "party": "", "period": "FY2027-Q2", "salaries_cad": 7000, "travel_cad": 948.15, "hospitality_cad": 0, "contracts_cad": 0, "total_cad": 7948.15},
                ],
            )
            parl = build_parliament_dossiers(out_dir, "2026-12-29T00:00:00Z")
            by_name = {m["name"]: m for m in parl["members"]}
            self.assertEqual(by_name["Rebecca Alty"]["total_cad"], 139617.10)
            self.assertEqual(by_name["Lena Metlege Diab"]["total_cad"], 104143.24)
            self.assertEqual(by_name["Mark Carney"]["total_cad"], 100000.0)
            self.assertIsNone(by_name["Nimâ Machouf"]["total_cad"])
            self.assertEqual(parl["summary"]["mps_with_expenses"], 3)

    def test_search_index_url_encoding(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-hoc-members",
                [
                    {"person_id": "1", "first_name": "Luc", "last_name": "Berthold", "constituency": "Mégantic—L'Érable #1 & Lotbinière", "province": "Quebec", "party": "Conservative", "start_date": "2025-04-28"},
                ],
            )
            self._write_dataset(
                out_dir,
                "ca-esdc-lmia-positive",
                [
                    {"province": "Quebec", "program_stream": "Primary Agriculture", "employer": "Verger Jodoin & Frères inc.", "occupation": "85101", "approved_positions": 12},
                    {"province": "Ontario", "program_stream": "High Wage", "employer": "T & S #2 Farms Ltd.", "occupation": "85101", "approved_positions": 8},
                ],
            )
            parl = build_parliament_dossiers(out_dir, "2026-12-29T00:00:00Z")
            imm = build_immigration_summary(out_dir, "2026-12-29T00:00:00Z")
            sidx = build_search_index(out_dir, [], parl, imm, "2026-12-29T00:00:00Z")
            by_title = {x["title"]: x["href"] for x in sidx["items"]}

            for title, expected_q in [
                ("Luc Berthold", "Mégantic—L'Érable #1 & Lotbinière"),
                ("Verger Jodoin & Frères inc.", "Verger Jodoin & Frères inc."),
                ("T & S #2 Farms Ltd.", "T & S #2 Farms Ltd."),
            ]:
                href = by_title[title]
                self.assertNotIn("&", href)
                self.assertNotIn("#", href)
                self.assertNotIn(" ", href)
                parsed = urllib.parse.urlparse(href)
                q_vals = urllib.parse.parse_qs(parsed.query).get("q")
                self.assertEqual(q_vals, [expected_q])

    def test_scorecard_housing_starts_idempotency_weighted_rent_and_pr(self) -> None:
        for hs_records in (
            # Pre-reharvest: raw thousands with uom="Units"
            [
                {"geo": "Canada", "ref_date": "2026-11", "uom": "Units", "value": 258.44},
                {"geo": "Prince Edward Island", "ref_date": "2026-11", "uom": "Units", "value": 1.37},
            ],
            # Post-reharvest: already scaled to base units
            [
                {"geo": "Canada", "ref_date": "2026-11", "uom": "Units", "value": 258440.0},
                {"geo": "Prince Edward Island", "ref_date": "2026-11", "uom": "Units", "value": 1370.0},
            ],
            # Explicit uom="Thousands"
            [
                {"geo": "Canada", "ref_date": "2026-11", "uom": "Thousands", "value": 258.44},
                {"geo": "Prince Edward Island", "ref_date": "2026-11", "uom": "Thousands", "value": 1.37},
            ],
        ):
            with tempfile.TemporaryDirectory() as tmp:
                out_dir = Path(tmp)
                self._write_dataset(out_dir, "ca-statcan-housing-starts", hs_records)
                self._write_dataset(
                    out_dir,
                    "ca-statcan-population",
                    [
                        {"geo": "Canada", "ref_date": "2026-07", "value": 16200000},
                        {"geo": "Ontario", "ref_date": "2026-07", "value": 16000000},
                        {"geo": "Prince Edward Island", "ref_date": "2026-07", "value": 200000},
                    ],
                )
                self._write_dataset(
                    out_dir,
                    "ca-statcan-rents",
                    [
                        {"geo": "Toronto, Ontario", "ref_date": "2025", "value": 2000},
                        {"geo": "Charlottetown, Prince Edward Island", "ref_date": "2025", "value": 1000},
                    ],
                )
                self._write_dataset(
                    out_dir,
                    "ca-ircc-pr-province",
                    [
                        {"year": 2026, "province": "Ontario", "category": "Economic", "total": 160000},
                        {"year": 2026, "province": "Prince Edward Island", "category": "Economic", "total": 4000},
                    ],
                )
                sc = build_provincial_scorecard(out_dir, {"members": []}, "2026-12-29T00:00:00Z")
                cards = {j["code"]: j for j in sc["jurisdictions"]}
                self.assertEqual(cards["CA"]["housing_starts"], 258440)
                self.assertEqual(cards["PE"]["housing_starts"], 1370)
                # Population-weighted rent: (2000*16M + 1000*0.2M) / 16.2M = 1987.65 -> 1988
                self.assertEqual(cards["CA"]["avg_rent_2br_cad"], 1988)
                self.assertEqual(cards["ON"]["avg_rent_2br_cad"], 2000)
                self.assertEqual(cards["PE"]["avg_rent_2br_cad"], 1000)
                # PR per 1,000 population
                self.assertEqual(cards["ON"]["pr_per_1k"], 10.0)
                self.assertEqual(cards["PE"]["pr_per_1k"], 20.0)
                self.assertEqual(cards["CA"]["pr_latest"], 164000)

    def test_scorecard_guards_against_canada_row_double_counting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-ircc-pr-province",
                [
                    {"year": 2026, "province": "Canada", "category": "Total", "total": 999999},
                    {"year": 2026, "province": "Ontario", "category": "Economic", "total": 100000},
                ],
            )
            self._write_dataset(
                out_dir,
                "ca-esdc-lmia-positive",
                [
                    {"province": "Canada", "approved_positions": 50000},
                    {"province": "Ontario", "approved_positions": 500},
                ],
            )
            parl = {
                "members": [
                    {"province": "Canada", "total_cad": 500000.0},
                    {"province": "Ontario", "total_cad": 100000.0},
                ]
            }
            sc = build_provincial_scorecard(out_dir, parl, "2026-12-29T00:00:00Z")
            cards = {j["code"]: j for j in sc["jurisdictions"]}
            self.assertEqual(cards["CA"]["pr_latest"], 100000)
            self.assertEqual(cards["CA"]["lmia_positions"], 500)
            self.assertEqual(cards["CA"]["mp_seats"], 1)
            self.assertEqual(cards["CA"]["mp_avg_spend_cad"], 100000.0)

    def test_audit_flags_charity_names_and_cadence_sla(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            out_dir = Path(tmp)
            self._write_dataset(
                out_dir,
                "ca-cra-charities",
                [{"BN": "222222222RR0001", "Legal Name": "IDENT FALLBACK CHARITY"}],
            )
            self._write_dataset(
                out_dir,
                "ca-cra-charities-financial",
                [
                    {"bn": "111111111RR0001", "legal_name": "DIRECT ENRICHED HOSPITAL", "fiscal_period_end": "2025-03-31", "total_gov_cad": 5000000, "total_rev_cad": 6000000},
                    {"bn": "222222222RR0001", "fiscal_period_end": "2025-03-31", "total_gov_cad": 2000000, "total_rev_cad": 2500000},
                ],
            )
            self._write_dataset(
                out_dir,
                "ca-recalls-safety",
                [{"title": "Holiday Recall", "published": "2026-12-24"}],
            )
            catalog_items = [
                # Daily stale (> 120h): 144h old -> flagged stale_or_unchanged
                {"dataset_id": "d-stale", "status": "mirrored_live", "cadence": "daily", "record_count": 20, "mirrored_at": "2026-12-26T00:00:00Z", "sha256_json": "a" * 64},
                # Daily weekend unchanged (72h <= 120h) -> NOT falsely flagged
                {"dataset_id": "d-weekend", "status": "mirrored_live", "cadence": "daily", "record_count": 20, "mirrored_at": "2026-12-29T00:00:00Z", "sha256_json": "f" * 64},
                # Daily fresh: 12h old
                {"dataset_id": "d-fresh", "status": "mirrored_live", "cadence": "daily", "record_count": 20, "mirrored_at": "2026-12-31T12:00:00Z", "sha256_json": "b" * 64},
                # Weekly stale (> 14d): 20d old
                {"dataset_id": "w-stale", "status": "mirrored_live", "cadence": "weekly", "record_count": 20, "mirrored_at": "2026-12-12T00:00:00Z", "sha256_json": "c" * 64},
                # Monthly stale (> 62d): 70d old
                {"dataset_id": "m-stale", "status": "mirrored_live", "cadence": "monthly", "record_count": 20, "mirrored_at": "2026-10-23T00:00:00Z", "sha256_json": "d" * 64},
                # Monthly fresh: 30d old
                {"dataset_id": "m-fresh", "status": "mirrored_live", "cadence": "monthly", "record_count": 20, "mirrored_at": "2026-12-02T00:00:00Z", "sha256_json": "e" * 64},
            ]
            # Evaluate on New Year's Day 2027-01-01 (recall from 2026-12-24 is only 8 days old -> "ok")
            audit = build_audit_flags(out_dir, catalog_items, None, {"summary": {}, "members": []}, "2027-01-01T00:00:00Z")
            by_bn = {c["bn"]: c["legal_name"] for c in audit["high_gov_charities"]}
            self.assertEqual(by_bn["111111111RR0001"], "DIRECT ENRICHED HOSPITAL")
            self.assertEqual(by_bn["222222222RR0001"], "IDENT FALLBACK CHARITY")

            stale_ids = {f["dataset_id"] for f in audit["freshness_flags"] if f["status"] == "stale_or_unchanged"}
            self.assertEqual(stale_ids, {"d-stale", "w-stale", "m-stale"})
            recall_flag = next(f for f in audit["freshness_flags"] if f["dataset_id"] == "ca-recalls-safety")
            self.assertEqual(recall_flag["status"], "ok")

            # Old recall (>45 days) should be flagged stale
            self._write_dataset(out_dir, "ca-recalls-safety", [{"title": "Old Recall", "published": "2026-10-01"}])
            audit2 = build_audit_flags(out_dir, [], None, {"summary": {}, "members": []}, "2027-01-01T00:00:00Z")
            self.assertEqual(audit2["freshness_flags"][0]["status"], "stale")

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
