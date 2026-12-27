from __future__ import annotations

from email.message import Message
import io
import json
import unittest
import zipfile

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

    def test_wave5_harvesters(self) -> None:
        # 1. direct_csv with filter_not_equal, rename_fields, numeric_fields, sort
        raw_csv = (
            "Title,Last updated,Archived,Amount,URL\n"
            "Old,2022-01-01,1,10,https://recalls-rappels.canada.ca/old\n"
            "Item A,2026-12-10,0,\"$1,200.50\",https://recalls-rappels.canada.ca/a\n"
            "Item B,2026-12-20,0,500,https://recalls-rappels.canada.ca/b\n"
        ).encode("utf-8")
        r_csv = harvest_dataset(
            _spec(
                "direct_csv",
                "https://recalls-rappels.canada.ca/HCRSAMOpenData.csv",
                "recalls-rappels.canada.ca",
                filter_not_equal={"Archived": "1"},
                rename_fields={"Title": "title", "Last updated": "published", "Amount": "amount", "URL": "url"},
                numeric_fields=["amount"],
                sort_by="published",
                sort_desc=True,
            ),
            opener=_FakeOpener([raw_csv]),  # type: ignore[arg-type]
        )
        self.assertEqual(len(r_csv.records), 2)
        self.assertEqual(r_csv.records[0]["title"], "Item B")
        self.assertEqual(r_csv.records[1]["amount"], 1200.5)

        # 2. hoc_mp_expenses dynamic quarter/CSV link discovery
        idx_html = b'<a href="/ProactiveDisclosure/en/members/2026/1?summaryId=abc-123">Q1</a><a href="/ProactiveDisclosure/en/members/2026/2?summaryId=def-456">Q2</a>'
        q_html = b'<a href="/ProactiveDisclosure/en/members/fed-789/csv">CSV</a>'
        exp_csv = b'Name,Constituency,Caucus,Salaries,Travel,Hospitality,Contracts\n"Doe,  Jane",Test Riding,Liberal,1000,200,50,25\n'
        r_exp = harvest_dataset(
            _spec("hoc_mp_expenses", "https://www.ourcommons.ca/ProactiveDisclosure/en/members", "www.ourcommons.ca"),
            opener=_FakeOpener([idx_html, q_html, exp_csv]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_exp.records[0]["name"], "Jane Doe")
        self.assertEqual(r_exp.records[0]["period"], "FY2026-Q2")
        self.assertEqual(r_exp.records[0]["total_cad"], 1275.0)

        # 3. ircc_tsv_rollup aggregating tab-delimited cube with "--" suppression
        tsv = (
            "EN_YEAR\tEN_PROVINCE_TERRITORY\tTOTAL\n"
            "2025\tOntario\t100\n"
            "2025\tOntario\t50\n"
            "2025\tYukon\t--\n"
            "2024\tQuebec\t80\n"
        ).encode("utf-8")
        r_ircc = harvest_dataset(
            _spec(
                "ircc_tsv_rollup",
                "https://www.ircc.canada.ca/data.csv",
                "www.ircc.canada.ca",
                group_by=[["EN_YEAR", "year"], ["EN_PROVINCE_TERRITORY", "province"]],
                value_col="TOTAL",
                top_n_per_year=10,
            ),
            opener=_FakeOpener([tsv]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_ircc.records[0], {"year": 2025, "province": "Ontario", "total": 150})
        self.assertEqual(r_ircc.records[1], {"year": 2024, "province": "Quebec", "total": 80})

        # 4. ckan_xlsx_latest with sparse columns & sharedStrings
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as zf:
            zf.writestr(
                "xl/sharedStrings.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<sst xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<si><t>Report Title</t></si>'
                '<si><t>Employer</t></si>'
                '<si><t>Occupation</t></si>'
                '<si><t>Approved Positions</t></si>'
                '<si><t>North Bakery</t></si>'
                '<si><t>63202-Bakers</t></si>'
                '</sst>',
            )
            zf.writestr(
                "xl/worksheets/sheet1.xml",
                '<?xml version="1.0" encoding="UTF-8"?>'
                '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                '<sheetData>'
                '<row r="1"><c r="A1" t="s"><v>0</v></c></row>'
                '<row r="2"><c r="A2" t="s"><v>1</v></c><c r="C2" t="s"><v>2</v></c><c r="D2" t="s"><v>3</v></c></row>'
                '<row r="3"><c r="A3" t="s"><v>4</v></c><c r="C3" t="s"><v>5</v></c><c r="D3"><v>7</v></c></row>'
                '</sheetData></worksheet>',
            )
        search = {"result": {"results": [{"resources": [
            {"format": "XLSX", "language": ["en"], "url": "/data/old.xlsx"},
            {"format": "XLSX", "language": ["en"], "url": "/data/new_en.xlsx"},
            {"format": "XLSX", "language": ["fr"], "url": "/data/new_fr.xlsx"},
        ]}]}}
        r_xlsx = harvest_dataset(
            _spec(
                "ckan_xlsx_latest",
                "https://open.canada.ca/data/api/3/action/package_search?q=lmia",
                "open.canada.ca",
                header_contains="Approved Positions",
                rename_fields={"Employer": "employer", "Occupation": "occupation", "Approved Positions": "approved_positions"},
                numeric_fields=["approved_positions"],
            ),
            opener=_FakeOpener([json.dumps(search).encode("utf-8"), buf.getvalue()]),  # type: ignore[arg-type]
        )
        self.assertEqual(r_xlsx.records[0], {"employer": "North Bakery", "occupation": "63202-Bakers", "approved_positions": 7})

        # 5. ckan_datastore pick_resource=last & require_any_numeric
        ds_pkg = {"result": {"resources": [
            {"id": "old", "name": "FY1", "datastore_active": True, "url": "https://open.canada.ca/1"},
            {"id": "new", "name": "FY2", "datastore_active": True, "url": "https://open.canada.ca/2"},
        ]}}
        ds_rows = {"result": {"records": [
            {"BN": "111", "4700": None},
            {"BN": "222", "4700": "50000"},
        ]}}
        r_ds2 = harvest_dataset(
            _spec(
                "ckan_datastore",
                "https://open.canada.ca/data/api/3/action/package_search?q=x",
                pick_resource="last",
                rename_fields={"BN": "bn", "4700": "total_rev_cad"},
                numeric_fields=["total_rev_cad"],
                require_any_numeric=["total_rev_cad"],
            ),
            opener=_FakeOpener([json.dumps(ds_pkg).encode("utf-8"), json.dumps(ds_rows).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(len(r_ds2.records), 1)
        self.assertEqual(r_ds2.records[0]["bn"], "222")

    def test_wave6_harvesters(self) -> None:
        # 1. statcan_csv_zip with filter_in, min_ref_date, strip_geo_code
        zbuf = io.BytesIO()
        with zipfile.ZipFile(zbuf, "w") as zf:
            zf.writestr("35100026_MetaData.csv", "dummy")
            zf.writestr(
                "35100026.csv",
                "REF_DATE,GEO,Statistics,UOM,VALUE\n"
                "2020,Ontario [35],Crime severity index,Index,55.0\n"
                "2025,Ontario [35],Crime severity index,Index,58.2\n"
                "2025,Alberta [48],Other metric,Index,99.9\n"
                "2025,Yukon [60],Crime severity index,Index,..\n",
            )
        r_stc = harvest_dataset(
            _spec(
                "statcan_csv_zip",
                "https://www150.statcan.gc.ca/n1/tbl/csv/35100026-eng.zip",
                "www150.statcan.gc.ca",
                filter_in={"Statistics": ["Crime severity index"]},
                metric_col="Statistics",
                min_ref_date="2021",
                strip_geo_code=True,
                sort_by="ref_date",
                sort_desc=True,
            ),
            opener=_FakeOpener([zbuf.getvalue()]),  # type: ignore[arg-type]
        )
        self.assertEqual(len(r_stc.records), 1)
        self.assertEqual(r_stc.records[0]["geo"], "Ontario")
        self.assertEqual(r_stc.records[0]["value"], 58.2)

        # 2. ckan_ocds_json extracting highest-value award per release
        ocds_pkg = {"result": {"results": [{"resources": [
            {"format": "JSON", "name": "hebdo_2026.json", "url": "https://www.donneesquebec.ca/hebdo_2026.json"}
        ]}]}}
        ocds_data = {"releases": [
            {
                "ocid": "ocds-1",
                "date": "2026-12-16T09:00:00-05:00",
                "tag": ["award"],
                "buyer": {"name": "Ville de Montréal"},
                "tender": {"title": "Snow removal"},
                "awards": [{"value": {"amount": 50000.5}, "suppliers": [{"name": "Entreprise A"}]}],
            },
            {
                "ocid": "ocds-2",
                "date": "2026-12-17T09:00:00-05:00",
                "tag": ["contract"],
                "buyer": {"name": "Ville de Québec"},
                "tender": {"title": "Bridge painting"},
                "awards": [{"value": {"amount": 120000.0}, "suppliers": [{"name": "Entreprise B"}]}],
            },
        ]}
        r_ocds = harvest_dataset(
            _spec(
                "ckan_ocds_json",
                "https://www.donneesquebec.ca/recherche/api/3/action/package_search?q=seao",
                "www.donneesquebec.ca",
                resource_match="hebdo_",
            ),
            opener=_FakeOpener([json.dumps(ocds_pkg).encode("utf-8"), json.dumps(ocds_data).encode("utf-8")]),  # type: ignore[arg-type]
        )
        self.assertEqual(len(r_ocds.records), 2)
        self.assertEqual(r_ocds.records[0]["ocid"], "ocds-2")
        self.assertEqual(r_ocds.records[0]["supplier"], "Entreprise B")
        self.assertEqual(r_ocds.records[0]["amount_cad"], 120000.0)

    def test_wave7_harvesters(self) -> None:
        # 1. on_pssd_aggregate — strictly zero individual names/job titles (G8)
        pssd_pkg = {"result": {"results": [{
            "title": "Public sector salary disclosure 2020",
            "resources": [{"format": "CSV", "url": "https://data.ontario.ca/en-2020-pssd-compendium.csv"}],
        }]}}
        pssd_csv = (
            "Sector,Last name,First name,Salary,Benefits,Employer,Job title,Year\n"
            "Colleges,Smith,Alice,\"$120,000.00\",$100.00,Test College,Professor,2020\n"
            "Colleges,Jones,Bob,\"$140,000.00\",$200.00,Test College,Dean,2020\n"
            "Hospitals,Lee,Sam,\"$110,000.00\",$50.00,City Hospital,Nurse,2020\n"
        ).encode("utf-8")
        r_pssd = harvest_dataset(
            _spec("on_pssd_aggregate", "https://data.ontario.ca/api/3/action/package_search?q=salary", "data.ontario.ca"),
            opener=_FakeOpener([json.dumps(pssd_pkg).encode("utf-8"), pssd_csv]),  # type: ignore[arg-type]
        )
        self.assertEqual(len(r_pssd.records), 2)
        self.assertEqual(r_pssd.records[0]["employer"], "Test College")
        self.assertEqual(r_pssd.records[0]["disclosed_count"], 2)
        self.assertEqual(r_pssd.records[0]["total_salary_cad"], 260000.0)
        self.assertEqual(r_pssd.records[0]["max_salary_cad"], 140000.0)
        self.assertNotIn("Smith", json.dumps(r_pssd.records))
        self.assertNotIn("Professor", json.dumps(r_pssd.records))

        # 2. tc_ncdb_rollup — distinct case IDs & fatal injury counts
        ncdb_pkg = {"result": {"results": [{"resources": [
            {"format": "CSV", "name": "National Collision Database (2021)", "url": "https://open.canada.ca/ncdb_2021.csv"}
        ]}]}}
        ncdb_csv = (
            "C_ANNEE,C_MOIS,C_GRAVITE,C_METEO,P_ISEV,C_CAS\n"
            "2021,01,1,4,3,C001\n"
            "2021,01,1,4,2,C001\n"
            "2021,01,2,1,2,C002\n"
        ).encode("utf-8")
        r_ncdb = harvest_dataset(
            _spec("tc_ncdb_rollup", "https://open.canada.ca/data/api/3/action/package_search?q=ncdb", "open.canada.ca"),
            opener=_FakeOpener([json.dumps(ncdb_pkg).encode("utf-8"), ncdb_csv]),  # type: ignore[arg-type]
        )
        fatal_row = next(x for x in r_ncdb.records if x["severity"] == "Fatal")
        self.assertEqual(fatal_row["weather"], "Snow")
        self.assertEqual(fatal_row["collisions"], 1)
        self.assertEqual(fatal_row["persons_involved"], 2)
        self.assertEqual(fatal_row["fatal_injuries"], 1)


if __name__ == "__main__":
    unittest.main()
