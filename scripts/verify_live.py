#!/usr/bin/env python3
"""Zero-dependency live verification probe matrix for EyeEh GovData."""

from __future__ import annotations

import argparse
from dataclasses import dataclass
import json
import sys
from typing import Any
import urllib.error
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
        Probe("govdata_openapi", f"{site}/api/openapi.json", 200, "status_only"),
        Probe("govdata_portals", f"{site}/portals/", 200, "html_csp"),
        Probe("govdata_about", f"{site}/about/", 200, "html_csp"),
        Probe("govdata_domain_spending", f"{site}/domains/spending/", 200, "html_csp"),
        Probe("govdata_jur_ca", f"{site}/jurisdictions/ca/", 200, "html_csp"),
        Probe("govdata_jur_bc", f"{site}/jurisdictions/bc/", 200, "html_csp"),
        Probe("govdata_jur_qc", f"{site}/jurisdictions/qc/", 200, "html_csp"),
        Probe("govdata_jur_nu", f"{site}/jurisdictions/nu/", 200, "html_csp"),
        Probe("api_catalog_index", f"{api}/v1/catalog/index.json", 200, "api_json"),
        Probe("api_federated_portals", f"{api}/v1/catalog/federated-portals.json", 200, "status_only"),
        Probe("api_parliament_dossiers", f"{api}/v1/catalog/parliament-dossiers.json", 200, "status_only"),
        Probe("api_immigration_summary", f"{api}/v1/catalog/immigration-summary.json", 200, "status_only"),
        Probe("api_search_index", f"{api}/v1/catalog/search-index.json", 200, "status_only"),
        Probe("api_audit_flags", f"{api}/v1/catalog/audit-flags.json", 200, "status_only"),
        Probe("api_provincial_scorecard", f"{api}/v1/catalog/provincial-scorecard.json", 200, "status_only"),
        Probe("api_deleted_records", f"{api}/v1/catalog/deleted-records.json", 200, "status_only"),
        Probe("api_change_history", f"{api}/v1/catalog/change-history.json", 200, "status_only"),
        Probe("api_shards_index", f"{api}/v1/catalog/shards-index.json", 200, "status_only"),
        Probe("api_openapi", f"{api}/v1/catalog/openapi.json", 200, "status_only"),
        Probe("api_updates_atom", f"{api}/feeds/updates.xml", 200, "atom_xml"),
        Probe("api_waf_block_unlisted", f"{api}/unlisted-random-probe.json", 403, "status_only"),
        Probe("eyeeh_regression_home", f"{eyeeh}/", 200, "status_only"),
        Probe("eyeeh_regression_data", f"{eyeeh_data}/v1/status.json", 200, "status_only"),
    ]


def _run_probe(probe: Probe, timeout: float = 12.0) -> tuple[bool, str]:
    req = urllib.request.Request(probe.url, headers={"User-Agent": UA}, method="GET")
    status = 0
    headers: dict[str, str] = {}
    body = b""
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            status = int(resp.status)
            headers = {k.lower(): v for k, v in resp.headers.items()}
            body = resp.read(512 * 1024)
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
    elif probe.check == "api_json":
        cc = headers.get("cache-control", "")
        if "s-maxage" in cc.lower():
            return False, f"forbidden s-maxage in Cache-Control: {cc!r}"
        if headers.get("access-control-allow-origin") != "*":
            return False, "missing Access-Control-Allow-Origin: *"
        if headers.get("cross-origin-resource-policy") != "cross-origin":
            return False, "missing Cross-Origin-Resource-Policy: cross-origin"
        data: dict[str, Any] = json.loads(body.decode("utf-8"))
        counts = data.get("counts") or {}
        return True, f"HTTP 200 live={counts.get('mirrored_live')}/{counts.get('total')} records={counts.get('total_records')}"
    elif probe.check == "atom_xml":
        ET.fromstring(body.decode("utf-8"))

    return True, f"HTTP {status}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Verify live EyeEh GovData deployment.")
    parser.add_argument("--dry-run", action="store_true", help="List probes without making network calls.")
    args = parser.parse_args(argv)

    probes = build_probes()
    if args.dry_run:
        for p in probes:
            print(f"DRY  {p.name:<24} {p.expect_status}  {p.url}")
        print(f"verify_live --dry-run OK ({len(probes)} probes)")
        return 0

    failed = 0
    for p in probes:
        ok, detail = _run_probe(p)
        print(f"{'OK  ' if ok else 'FAIL'} {p.name:<24} {detail}  ({p.url})")
        if not ok:
            failed += 1
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
