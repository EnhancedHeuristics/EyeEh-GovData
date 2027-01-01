#!/usr/bin/env python3
"""Zero-dependency live verification probe matrix for EyeEh GovData."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
from typing import Any
import urllib.error
import ssl
import urllib.request
import xml.etree.ElementTree as ET

DEFAULT_SITE = "https://govdata.eyeeh.ca"
DEFAULT_API = "https://govdata-api.eyeeh.ca"
DEFAULT_EYEEH = "https://eyeeh.ca"
DEFAULT_EYEEH_DATA = "https://data.eyeeh.ca"
UA = "EyeEh-GovDataVerify/1.0 (+https://govdata.eyeeh.ca)"


@dataclass(frozen=True)
class Probe:
    name: str
    url: str
    expect_status: int
    check: str


def build_probes(
    site: str = DEFAULT_SITE,
    api: str = DEFAULT_API,
    eyeeh: str = DEFAULT_EYEEH,
    eyeeh_data: str = DEFAULT_EYEEH_DATA,
) -> list[Probe]:
    return [
        Probe("govdata_home", f"{site}/", 200, "html_csp"),
        Probe("govdata_parliament", f"{site}/parliament/", 200, "html_csp"),
        Probe("govdata_immigration", f"{site}/immigration/", 200, "html_csp"),
        Probe("govdata_insights", f"{site}/insights/", 200, "html_csp"),
        Probe("govdata_changes", f"{site}/changes/", 200, "html_csp"),
        Probe("govdata_explore", f"{site}/explore/", 200, "html_csp"),
        Probe("govdata_compare", f"{site}/compare/", 200, "html_csp"),
        Probe("govdata_api_docs", f"{site}/api/", 200, "html_csp"),
        Probe("govdata_openapi", f"{site}/api/openapi.json", 200, "openapi_json"),
        Probe("govdata_schema_catalog", f"{site}/api/schemas/catalog-index.schema.json", 200, "json_schema"),
        Probe("govdata_schema_latest", f"{site}/api/schemas/dataset-latest.schema.json", 200, "json_schema"),
        Probe("govdata_schema_manifest", f"{site}/api/schemas/dataset-manifest.schema.json", 200, "json_schema"),
        Probe("govdata_security_txt", f"{site}/.well-known/security.txt", 200, "security_txt"),
        Probe("govdata_portals", f"{site}/portals/", 200, "html_csp"),
        Probe("govdata_about", f"{site}/about/", 200, "html_csp"),
        Probe("govdata_domain_spending", f"{site}/domains/spending/", 200, "html_csp"),
        Probe("govdata_jur_ca", f"{site}/jurisdictions/ca/", 200, "html_csp"),
        Probe("govdata_jur_bc", f"{site}/jurisdictions/bc/", 200, "html_csp"),
        Probe("govdata_jur_qc", f"{site}/jurisdictions/qc/", 200, "html_csp"),
        Probe("govdata_jur_nu", f"{site}/jurisdictions/nu/", 200, "html_csp"),
        Probe("api_catalog_index", f"{api}/v1/catalog/index.json", 200, "api_catalog_index"),
        Probe("api_federated_portals", f"{api}/v1/catalog/federated-portals.json", 200, "api_federated_portals"),
        Probe("api_parliament_dossiers", f"{api}/v1/catalog/parliament-dossiers.json", 200, "api_parliament_dossiers"),
        Probe("api_immigration_summary", f"{api}/v1/catalog/immigration-summary.json", 200, "api_immigration_summary"),
        Probe("api_search_index", f"{api}/v1/catalog/search-index.json", 200, "api_search_index"),
        Probe("api_audit_flags", f"{api}/v1/catalog/audit-flags.json", 200, "api_audit_flags"),
        Probe("api_provincial_scorecard", f"{api}/v1/catalog/provincial-scorecard.json", 200, "api_provincial_scorecard"),
        Probe("api_deleted_records", f"{api}/v1/catalog/deleted-records.json", 200, "api_deleted_records"),
        Probe("api_change_history", f"{api}/v1/catalog/change-history.json", 200, "api_change_history"),
        Probe("api_shards_index", f"{api}/v1/catalog/shards-index.json", 200, "api_shards_index"),
        Probe("api_openapi", f"{api}/v1/catalog/openapi.json", 200, "api_openapi"),
        Probe("api_updates_atom", f"{api}/feeds/updates.xml", 200, "atom_xml"),
        Probe("api_waf_block_unlisted", f"{api}/unlisted-random-probe.json", 403, "status_only"),
        Probe("eyeeh_regression_home", f"{eyeeh}/", 200, "status_only"),
        Probe("eyeeh_regression_data", f"{eyeeh_data}/v1/status.json", 200, "status_only"),
    ]


def _check_api_headers(headers: dict[str, str]) -> str | None:
    cc = headers.get("cache-control", "")
    if "s-maxage" in cc.lower():
        return f"forbidden s-maxage in Cache-Control: {cc!r}"
    if headers.get("access-control-allow-origin") != "*":
        return "missing Access-Control-Allow-Origin: *"
    if headers.get("cross-origin-resource-policy") != "cross-origin":
        return "missing Cross-Origin-Resource-Policy: cross-origin"
    return None


def _run_probe(probe: Probe, timeout: float = 12.0) -> tuple[bool, str]:
    req = urllib.request.Request(probe.url, headers={"User-Agent": UA}, method="GET")
    status = 0
    headers: dict[str, str] = {}
    body = b""
    try:
        ctx = ssl.create_default_context()
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
            status = int(resp.status)
            headers = {k.lower(): v for k, v in resp.headers.items()}
            body = resp.read(2 * 1024 * 1024)
    except urllib.error.HTTPError as err:
        status = int(err.code)
        headers = {k.lower(): v for k, v in (err.headers or {}).items()}
        body = err.read(65536) if err.fp else b""
        err.close()
    except Exception as exc:  # noqa: BLE001
        return False, f"error={exc}"

    if status != probe.expect_status:
        return False, f"expected HTTP {probe.expect_status}, got {status}"

    if probe.check == "html_csp":
        csp = headers.get("content-security-policy", "")
        if "frame-ancestors 'none'" not in csp or "unsafe-inline" in csp:
            return False, f"bad CSP: {csp!r}"
        if headers.get("x-content-type-options", "").lower() != "nosniff":
            return False, "missing X-Content-Type-Options: nosniff"
        if headers.get("x-frame-options", "").upper() != "DENY":
            return False, "missing X-Frame-Options: DENY"
        text = body.decode("utf-8", errors="replace")
        if "/cdn-cgi/l/email-protection" in text:
            return False, "Cloudflare email-obfuscation injected"
    elif probe.check == "security_txt":
        text = body.decode("utf-8", errors="replace")
        if "Contact:" not in text or "Expires:" not in text:
            return False, "security.txt missing required Contact:/Expires: directives"
        return True, "HTTP 200 security.txt valid"
    elif probe.check == "json_schema":
        try:
            data = json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return False, f"invalid JSON: {exc}"
        if not isinstance(data, dict) or "$schema" not in data or "properties" not in data:
            return False, "invalid JSON Schema payload"
        return True, f"HTTP 200 schema={data.get('title', 'ok')}"
    elif probe.check == "openapi_json":
        try:
            data = json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return False, f"invalid JSON: {exc}"
        if not isinstance(data, dict):
            return False, "OpenAPI payload is not a JSON object"
        paths = data.get("paths") or {}
        if data.get("openapi") != "3.1.0" or len(paths) < 15:
            return False, f"bad OpenAPI spec: version={data.get('openapi')!r} paths={len(paths)}"
        return True, f"HTTP 200 openapi=3.1.0 paths={len(paths)}"
    elif probe.check.startswith("api_"):
        hdr_err = _check_api_headers(headers)
        if hdr_err:
            return False, hdr_err
        try:
            data: dict[str, Any] = json.loads(body.decode("utf-8"))
        except (json.JSONDecodeError, UnicodeDecodeError) as exc:
            return False, f"invalid JSON: {exc}"
        if not isinstance(data, dict):
            return False, "API payload is not a JSON object"
        if probe.check == "api_catalog_index":
            counts = data.get("counts") or {}
            live = int(counts.get("mirrored_live") or 0)
            total = int(counts.get("total") or 0)
            recs = int(counts.get("total_records") or 0)
            if live < 65 or recs < 5000:
                return False, f"underpopulated catalog: live={live}/{total} records={recs}"
            return True, f"HTTP 200 live={live}/{total} records={recs}"
        if probe.check == "api_federated_portals":
            portals = data.get("portals") or []
            sampled_ok = int((data.get("counts") or {}).get("sampled_ok") or 0)
            if len(portals) < 25 or sampled_ok < 10:
                return False, f"underpopulated federated-portals: portals={len(portals)} sampled_ok={sampled_ok}"
            return True, f"HTTP 200 portals={len(portals)} sampled_ok={sampled_ok}"
        if probe.check == "api_parliament_dossiers":
            members = data.get("members") or []
            with_exp = int((data.get("summary") or {}).get("mps_with_expenses") or 0)
            if len(members) < 300 or with_exp < 300:
                return False, f"underpopulated parliament-dossiers: members={len(members)} with_exp={with_exp}"
            return True, f"HTTP 200 members={len(members)} with_exp={with_exp}"
        if probe.check == "api_immigration_summary":
            series = data.get("annual_series") or []
            pr_total = int((data.get("latest_year") or {}).get("pr_total") or 0)
            if len(series) < 5 or pr_total <= 0:
                return False, f"underpopulated immigration-summary: years={len(series)} pr_total={pr_total}"
            return True, f"HTTP 200 years={len(series)} pr_total={pr_total}"
        if probe.check == "api_search_index":
            items = data.get("items") or []
            if len(items) < 500:
                return False, f"underpopulated search-index: items={len(items)}"
            return True, f"HTTP 200 items={len(items)}"
        if probe.check == "api_audit_flags":
            charities = data.get("high_gov_charities")
            if not isinstance(charities, list) or len(charities) < 1:
                return False, "audit-flags missing high_gov_charities"
            return True, f"HTTP 200 charities={len(charities)} flags={len(data.get('freshness_flags') or [])}"
        if probe.check == "api_provincial_scorecard":
            jurs = data.get("jurisdictions") or []
            if len(jurs) != 14:
                return False, f"expected 14 scorecard jurisdictions, got {len(jurs)}"
            return True, f"HTTP 200 jurisdictions={len(jurs)}"
        if probe.check == "api_deleted_records":
            if data.get("schema_version") != 1 or not isinstance(data.get("records"), list):
                return False, "invalid deleted-records payload"
            return True, f"HTTP 200 archived={len(data['records'])}"
        if probe.check == "api_change_history":
            mon = data.get("monitored") or []
            if len(mon) < 10:
                return False, f"underpopulated change-history: monitored={len(mon)}"
            return True, f"HTTP 200 monitored={len(mon)}"
        if probe.check == "api_shards_index":
            ds = data.get("datasets") or []
            total_sh = int((data.get("summary") or {}).get("total_shards") or 0)
            if len(ds) < 5 or total_sh < 20:
                return False, f"underpopulated shards-index: datasets={len(ds)} total_shards={total_sh}"
            return True, f"HTTP 200 sharded_datasets={len(ds)} total_shards={total_sh}"
        if probe.check == "api_openapi":
            paths = data.get("paths") or {}
            if data.get("openapi") != "3.1.0" or len(paths) < 15:
                return False, f"bad API OpenAPI spec: version={data.get('openapi')!r} paths={len(paths)}"
            return True, f"HTTP 200 openapi=3.1.0 paths={len(paths)}"
    elif probe.check == "atom_xml":
        hdr_err = _check_api_headers(headers)
        if hdr_err:
            return False, hdr_err
        try:
            root = ET.fromstring(body.decode("utf-8"))
        except (ET.ParseError, UnicodeDecodeError) as exc:
            return False, f"invalid XML: {exc}"
        entries = root.findall("{http://www.w3.org/2005/Atom}entry")
        if len(entries) < 65:
            return False, f"underpopulated Atom feed: entries={len(entries)}"
        return True, f"HTTP 200 entries={len(entries)}"

    return True, f"HTTP {status}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify live EyeEh GovData deployment.")
    parser.add_argument("--dry-run", action="store_true", help="List probes without making network calls.")
    args = parser.parse_args(argv)

    probes = build_probes()
    if args.dry_run:
        for p in probes:
            print(f"DRY  {p.name:<26} {p.expect_status}  {p.url}")
        print(f"verify_live --dry-run OK ({len(probes)} probes)")
        return 0

    failed = 0
    for p in probes:
        ok, detail = _run_probe(p)
        print(f"{'OK  ' if ok else 'FAIL'} {p.name:<26} {detail}  ({p.url})")
        if not ok:
            failed += 1
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
