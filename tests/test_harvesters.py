from __future__ import annotations

from email.message import Message
import io
import json
import unittest

from scripts.lib.harvesters import harvest_dataset, records_to_csv_bytes


class _FakeResponse:
    def __init__(self, body: bytes, status: int = 200, headers: dict[str, str] | None = None) -> None:
        self._buf = io.BytesIO(body)
        self.status = status
        msg = Message()
        for k, v in (headers or {}).items():
            msg[k] = v
        self.headers = msg

    def read(self, n: int = -1) -> bytes:
        return self._buf.read(n)

    def __enter__(self) -> _FakeResponse:
        return self

    def __exit__(self, *args: object) -> None:
        return None


class _FakeOpener:
    def __init__(self, payloads: list[bytes]) -> None:
        self._payloads = list(payloads)

    def open(self, req: object, timeout: float = 15.0) -> _FakeResponse:
        return _FakeResponse(self._payloads.pop(0))


def _spec(harvester: str, url: str = "https://open.canada.ca/data/api", host: str = "open.canada.ca", **extra: object) -> dict[str, object]:
    base: dict[str, object] = {
        "dataset_id": f"test-{harvester}",
        "harvester": harvester,
        "upstream_url": url,
        "allowed_hosts": [host],
        "max_bytes": 1024 * 1024,
        "max_records": 50,
    }
    base.update(extra)
    return base


class HarvestersTests(unittest.TestCase):
    def test_ckan_search(self) -> None:
        data = {"result": {"results": [{"name": "pkg-1", "title_translated": {"en": "<b>Contracts</b>"}, "organization": {"title": "TBS"}, "metadata_modified": "2026-12-01T00:00:00", "license_title": "OGL", "resources": [{"url": "https://open.canada.ca/a.csv"}], "notes_translated": {"en": "<p>Notes</p>"}}]}}
        res = harvest_dataset(_spec("ckan_search"), opener=_FakeOpener([json.dumps(data).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(len(res.records), 1)
        self.assertEqual(res.records[0]["title"], "Contracts")
        csv_bytes = records_to_csv_bytes(res.records, res.fields)
        self.assertIn(b"Contracts", csv_bytes)
        self.assertNotIn(b"\r", csv_bytes)

    def test_ckan_csv(self) -> None:
        search = {"result": {"results": [{"resources": [{"url": "https://open.canada.ca/who_we_regulate_fi_eng.csv", "format": "CSV"}]}]}}
        csv_data = b"Name,Type\nRoyal Bank,Bank\n"
        res = harvest_dataset(
            _spec("ckan_csv", resource_match="who_we_regulate_fi_eng.csv"),
            opener=_FakeOpener([json.dumps(search).encode("utf-8"), csv_data]),  # type: ignore[arg-type]
        )
        self.assertEqual(len(res.records), 1)
        self.assertEqual(res.records[0]["Name"], "Royal Bank")

    def test_ckan_package_show(self) -> None:
        data = {"result": {"resources": [{"name": "Main CSV", "format": "CSV", "last_modified": "2026-12-10", "datastore_active": True, "url": "https://open.canada.ca/ds.csv"}]}}
        res = harvest_dataset(_spec("ckan_package_show"), opener=_FakeOpener([json.dumps(data).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(res.records[0]["datastore_active"], "yes")

    def test_boc_rpaa_and_valet(self) -> None:
        rpaa = [{"legalName": "Acme Pay Inc.", "operatingName": "AcmePay", "status": "Registered", "province": "ON", "country": "CA", "registrationDate": "2025-11-01"}]
        r1 = harvest_dataset(_spec("boc_rpaa", "https://www.bankofcanada.ca/rps", "www.bankofcanada.ca"), opener=_FakeOpener([json.dumps(rpaa).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r1.records[0]["legal_name"], "Acme Pay Inc.")

        valet = {"observations": [{"d": "2026-12-20", "FXUSDCAD": {"v": "1.3910"}, "V39079": {"v": "3.25"}}]}
        r2 = harvest_dataset(_spec("boc_valet", "https://www.bankofcanada.ca/valet", "www.bankofcanada.ca"), opener=_FakeOpener([json.dumps(valet).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r2.records[0]["usd_cad_fx"], 1.391)
        self.assertEqual(r2.records[0]["policy_rate_pct"], 3.25)

        yields = {"observations": [{"d": "2026-12-20", "BD.CDN.2YR.DQ.YLD": {"v": "2.95"}, "BD.CDN.5YR.DQ.YLD": {"v": "3.05"}, "BD.CDN.10YR.DQ.YLD": {"v": "3.35"}}]}
        r3 = harvest_dataset(_spec("boc_valet", "https://www.bankofcanada.ca/valet", "www.bankofcanada.ca"), opener=_FakeOpener([json.dumps(yields).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r3.records[0]["yield_2y_pct"], 2.95)
        self.assertEqual(r3.records[0]["yield_5y_pct"], 3.05)
        self.assertEqual(r3.records[0]["yield_10y_pct"], 3.35)

    def test_bc_orgbook(self) -> None:
        payload = {
            "results": [
                {
                    "source_id": "BC1234567",
                    "inactive": False,
                    "effective_date": "2025-04-01T00:00:00Z",
                    "names": [{"text": "Pacific Credit Union"}],
                    "attributes": [
                        {"type": "entity_type", "value": "BC"},
                        {"type": "entity_status", "value": "ACT"},
                    ],
                }
            ]
        }
        res = harvest_dataset(
            _spec("bc_orgbook", "https://orgbook.gov.bc.ca/api/v4/search/topic?q=credit", "orgbook.gov.bc.ca"),
            opener=_FakeOpener([json.dumps(payload).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(res.records[0]["name"], "Pacific Credit Union")
        self.assertEqual(res.records[0]["status"], "ACT")

    def test_row_level_harvesters(self) -> None:
        pkg = {"result": {"resources": [{"id": "res1", "name": "Contracts over 10k", "datastore_active": True, "url": "https://open.canada.ca/c"}]}}
        ds = {"result": {"records": [{"_id": 1, "vendor_name": "Acme Corp", "contract_value": 12500.5}]}}
        r_ds = harvest_dataset(
            _spec("ckan_datastore", "https://open.canada.ca/data/api/3/action/package_search?q=x", resource_match="Contracts over", keep_fields=["vendor_name", "contract_value"]),
            opener=_FakeOpener([json.dumps(pkg).encode("utf-8"), json.dumps(ds).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_ds.records[0]["vendor_name"], "Acme Corp")
        self.assertEqual(r_ds.fields[1]["type"], "number")

        pkg_j = {"result": {"results": [{"resources": [{"format": "JSON", "url": "https://www.donneesquebec.ca/rena.json"}]}]}}
        rena = {"entreprises": [{"nom": "Test Inc.", "statut": "Ineligible"}]}
        r_j = harvest_dataset(
            _spec("ckan_json_resource", "https://www.donneesquebec.ca/recherche/api/3/action/package_search", "www.donneesquebec.ca", resource_match="rena.json"),
            opener=_FakeOpener([json.dumps(pkg_j).encode("utf-8"), json.dumps(rena).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_j.records[0]["nom"], "Test Inc.")

        ogc = {"features": [{"properties": {"location_name_en": "Toronto", "aqhi": 2.4}}]}
        r_ogc = harvest_dataset(
            _spec("ogc_features", "https://api.weather.gc.ca/collections/aqhi/items?f=json", "api.weather.gc.ca", keep_fields=["location_name_en", "aqhi"]),
            opener=_FakeOpener([json.dumps(ogc).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_ogc.records[0]["aqhi"], 2.4)

        ods_r = {"results": [{"permitnumber": "DB-1", "projectvalue": 50000, "applicant": "PRIVATE"}]}
        r_odsr = harvest_dataset(
            _spec("opendatasoft_records", "https://opendata.vancouver.ca/api/records", "opendata.vancouver.ca", keep_fields=["permitnumber", "projectvalue"]),
            opener=_FakeOpener([json.dumps(ods_r).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertNotIn("applicant", r_odsr.records[0])

        soc_r = [{"permitnum": "BP-1", "estprojectcost": "10000"}]
        r_socr = harvest_dataset(
            _spec("socrata_rows", "https://data.calgary.ca/resource/c2es-76ed.json", "data.calgary.ca"),
            opener=_FakeOpener([json.dumps(soc_r).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_socr.records[0]["permitnum"], "BP-1")

    def test_parl_legisinfo(self) -> None:
        bills = [{
            "NumberCode": "C-1",
            "LongTitleEn": "Sample Act",
            "StatusNameEn": "First reading",
            "LatestCompletedMajorStageNameEn": "First reading",
            "OriginatingChamberNameEn": "House of Commons",
            "SponsorPersonName": "Minister",
            "LatestBillEventDateTime": "2026-12-15T12:00:00",
            "ParliamentNumber": 45,
            "SessionNumber": 1,
        }]
        res = harvest_dataset(_spec("parl_legisinfo", "https://www.parl.ca/legisinfo/en/bills/json", "www.parl.ca"), opener=_FakeOpener([json.dumps(bills).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(res.records[0]["bill_number"], "C-1")
        self.assertEqual(res.records[0]["status"], "First reading")
        self.assertEqual(res.records[0]["chamber"], "House of Commons")
        self.assertEqual(res.records[0]["latest_activity"], "2026-12-15")
        self.assertEqual(res.records[0]["session"], "45-1")

    def test_justice_xml_and_dtd_rejection(self) -> None:
        xml_ok = b'<ActsRegsList><Acts><Act><Title>Privacy Act</Title><UniqueId>P-21</UniqueId><CurrentToDate>2026-12-01</CurrentToDate><LinkToHTMLToC>https://laws-lois.justice.gc.ca/eng/acts/P-21/</LinkToHTMLToC></Act></Acts></ActsRegsList>'
        res = harvest_dataset(_spec("justice_xml", "https://laws-lois.justice.gc.ca/eng/XML/Legis.xml", "laws-lois.justice.gc.ca"), opener=_FakeOpener([xml_ok]))  # type: ignore[arg-type]
        self.assertEqual(res.records[0]["title"], "Privacy Act")

        xml_bad = b'<!DOCTYPE foo [<!ENTITY x "y">]><root/>'
        with self.assertRaises(ValueError):
            harvest_dataset(_spec("justice_xml", "https://laws-lois.justice.gc.ca/eng/XML/Legis.xml", "laws-lois.justice.gc.ca"), opener=_FakeOpener([xml_bad]))  # type: ignore[arg-type]

    def test_recalls_statcan_socrata_ods_dcat(self) -> None:
        rss = b'<rss><channel><item><title>Recall Item</title><pubDate>2026-12-20</pubDate><category>Food</category><description>&lt;p&gt;Check lot&lt;/p&gt;</description><link>https://recalls-rappels.canada.ca/en/alert/1</link></item></channel></rss>'
        r_rec = harvest_dataset(_spec("recalls_feed", "https://recalls-rappels.canada.ca/en/feed/all", "recalls-rappels.canada.ca"), opener=_FakeOpener([rss]))  # type: ignore[arg-type]
        self.assertEqual(r_rec.records[0]["summary"], "Check lot")

        wds = {"object": [{"productId": "18100004", "releaseTime": "2026-12-18T08:30"}]}
        r_wds = harvest_dataset(_spec("statcan_wds", "https://www150.statcan.gc.ca/t1/wds", "www150.statcan.gc.ca"), opener=_FakeOpener([json.dumps(wds).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r_wds.records[0]["product_id"], "18100004")

        soc = {"results": [{"resource": {"name": "NS Budget", "updatedAt": "2026-12-01", "attribution": "NS"}, "classification": {"domain_category": "Finance"}, "metadata": {"license": "OGL"}, "permalink": "https://data.novascotia.ca/d/1"}]}
        r_soc = harvest_dataset(_spec("socrata_catalog", "https://data.novascotia.ca/api/catalog/v1", "data.novascotia.ca"), opener=_FakeOpener([json.dumps(soc).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r_soc.records[0]["name"], "NS Budget")

        ods = {"results": [{"dataset_id": "parks", "metas": {"default": {"title": "Parks", "publisher": "Van", "modified": "2026-12-01", "records_count": 200, "theme": ["Parks"]}}}]}
        r_ods = harvest_dataset(_spec("opendatasoft_catalog", "https://opendata.vancouver.ca/api", "opendata.vancouver.ca"), opener=_FakeOpener([json.dumps(ods).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r_ods.records[0]["title"], "Parks")

        dcat = {"dataset": [{"title": "Ottawa Roads", "publisher": {"name": "City of Ottawa"}, "modified": "2026-12-05", "license": "OGL", "landingPage": "https://open.ottawa.ca/roads", "distribution": [{}]}]}
        r_dcat = harvest_dataset(_spec("dcat_catalog", "https://open.ottawa.ca/dcat.json", "open.ottawa.ca"), opener=_FakeOpener([json.dumps(dcat).encode("utf-8")]))  # type: ignore[arg-type]
        self.assertEqual(r_dcat.records[0]["distributions"], 1)


if __name__ == "__main__":
    unittest.main()
