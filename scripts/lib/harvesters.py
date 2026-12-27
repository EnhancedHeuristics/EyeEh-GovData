#!/usr/bin/env python3
"""Reusable stdlib-only harvesters for official Canadian open-data APIs."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
import io
import json
import re
from typing import Any, Callable
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
import zipfile

from scripts.lib.fetch_quarantine import (
    QuarantineError,
    fetch_bytes_quarantined,
    validate_public_https_url,
)
from scripts.lib.normalize import strip_html

ALLOWED_HARVESTERS = frozenset(
    {
        "ckan_search",
        "ckan_csv",
        "ckan_package_show",
        "ckan_datastore",
        "ckan_json_resource",
        "ckan_xlsx_latest",
        "ckan_ocds_json",
        "statcan_csv_zip",
        "on_pssd_aggregate",
        "tc_ncdb_rollup",
        "direct_csv",
        "hoc_mp_expenses",
        "ircc_tsv_rollup",
        "boc_rpaa",
        "boc_valet",
        "bc_orgbook",
        "parl_legisinfo",
        "justice_xml",
        "recalls_feed",
        "statcan_wds",
        "ogc_features",
        "socrata_catalog",
        "socrata_rows",
        "opendatasoft_catalog",
        "opendatasoft_records",
        "dcat_catalog",
    }
)

_DTD_ENTITY_RE = re.compile(r"<!\s*(?:DOCTYPE|ENTITY)\b", re.IGNORECASE)
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class HarvestResult:
    records: list[dict[str, Any]]
    fields: list[dict[str, str]]
    upstream_etag: str | None = None
    upstream_last_modified: str | None = None
    note: str = ""


def _parse_xml_safe(data: bytes) -> ET.Element:
    """Parse XML strictly rejecting DTD/ENTITY declarations."""
    text = data.decode("utf-8", errors="replace")
    if _DTD_ENTITY_RE.search(text):
        raise ValueError("XML payload rejected: DTD/ENTITY declarations are forbidden")
    return ET.fromstring(text)


def _localized(val: Any, fallback: str = "") -> str:
    if isinstance(val, dict):
        return strip_html(str(val.get("en") or val.get("fr") or fallback), max_len=240)
    if val is None:
        return fallback
    return strip_html(str(val), max_len=240)


def _safe_url_str(url: Any) -> str:
    if not isinstance(url, str):
        return ""
    text = url.strip()
    if text.startswith("https://"):
        return text[:400]
    return ""


def _local_tag(tag: str) -> str:
    if "}" in tag:
        return tag.split("}", 1)[1].lower()
    return tag.lower()


def _child_text(elem: ET.Element, names: tuple[str, ...]) -> str:
    wanted = set(names)
    for child in elem:
        if _local_tag(child.tag) in wanted:
            if child.text and child.text.strip():
                return strip_html(child.text, max_len=300)
            href = child.attrib.get("href")
            if href:
                return _safe_url_str(href)
    return ""


def _fetch_json(
    url: str,
    allowed_hosts: list[str],
    max_bytes: int,
    opener: urllib.request.OpenerDirector | None = None,
) -> tuple[Any, str | None, str | None]:
    res = fetch_bytes_quarantined(url, allowed_hosts, max_bytes=max_bytes, opener=opener)
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching {url}")
    return json.loads(res.body.decode("utf-8")), res.etag, res.last_modified


def _harvest_ckan_search(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    results = ((payload or {}).get("result") or {}).get("results") or []
    limit = int(dataset.get("max_records", 100))
    records: list[dict[str, Any]] = []
    for pkg in results[:limit]:
        if not isinstance(pkg, dict):
            continue
        org = pkg.get("organization") or {}
        resources = pkg.get("resources") or []
        primary_url = ""
        for r in resources:
            if isinstance(r, dict) and _safe_url_str(r.get("url")):
                primary_url = _safe_url_str(r.get("url"))
                break
        records.append(
            {
                "name": _localized(pkg.get("name")),
                "title": _localized(pkg.get("title_translated") or pkg.get("title")),
                "organization": _localized(org.get("title") or org.get("name")),
                "modified": str(pkg.get("metadata_modified") or "")[:32],
                "license": strip_html(str(pkg.get("license_title") or pkg.get("license_id") or ""), max_len=80),
                "resources": len(resources),
                "notes": _localized(pkg.get("notes_translated") or pkg.get("notes")),
                "url": primary_url,
            }
        )
    fields = [
        {"name": "title", "type": "string"},
        {"name": "organization", "type": "string"},
        {"name": "modified", "type": "string"},
        {"name": "license", "type": "string"},
        {"name": "resources", "type": "number"},
        {"name": "notes", "type": "string"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_ckan_package_show(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    pkg = (payload or {}).get("result") or {}
    resources = pkg.get("resources") or []
    limit = int(dataset.get("max_records", 100))
    records: list[dict[str, Any]] = []
    for r in resources[:limit]:
        if not isinstance(r, dict):
            continue
        records.append(
            {
                "name": _localized(r.get("name") or r.get("description")),
                "format": strip_html(str(r.get("format") or ""), max_len=24),
                "last_modified": str(r.get("last_modified") or r.get("created") or "")[:32],
                "datastore_active": "yes" if r.get("datastore_active") else "no",
                "url": _safe_url_str(r.get("url")),
            }
        )
    fields = [
        {"name": "name", "type": "string"},
        {"name": "format", "type": "string"},
        {"name": "last_modified", "type": "string"},
        {"name": "datastore_active", "type": "string"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_ckan_csv(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    results = ((payload or {}).get("result") or {}).get("results") or []
    needle = str(dataset.get("resource_match") or "").lower()
    csv_url = ""
    for pkg in results:
        if not isinstance(pkg, dict):
            continue
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            cand = str(r.get("url") or "")
            if not cand:
                continue
            if needle and needle in cand.lower():
                csv_url = cand
                break
            if not needle and str(r.get("format") or "").upper() == "CSV":
                csv_url = cand
                break
        if csv_url:
            break
    if not csv_url:
        raise RuntimeError(f"No matching CSV resource ({needle or 'CSV'}) found in CKAN search")
    if csv_url.startswith("/"):
        csv_url = urllib.parse.urljoin(dataset["upstream_url"], csv_url)

    validate_public_https_url(csv_url, allowed_hosts=dataset["allowed_hosts"], label="csv_resource_url")
    res = fetch_bytes_quarantined(
        csv_url,
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching CSV {csv_url}")

    text = res.body.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    limit = int(dataset.get("max_records", 250))
    raw_headers = [strip_html(h, max_len=64) for h in (reader.fieldnames or []) if h][:8]
    records: list[dict[str, Any]] = []
    for row in reader:
        if len(records) >= limit:
            break
        clean_row: dict[str, Any] = {}
        for h_raw, h_clean in zip((reader.fieldnames or [])[:8], raw_headers):
            clean_row[h_clean] = strip_html(str(row.get(h_raw) or ""), max_len=160)
        if any(clean_row.values()):
            records.append(clean_row)
    fields = [{"name": h, "type": "string"} for h in raw_headers]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=res.etag,
        upstream_last_modified=res.last_modified,
        note=f"CSV resource: {csv_url}",
    )


def _harvest_boc_rpaa(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    items: list[Any] = []
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict):
        accounts = payload.get("accounts")
        if isinstance(accounts, dict):
            for bucket in accounts.values():
                if isinstance(bucket, list):
                    items.extend(bucket)
        else:
            for key in ("accounts", "data", "results", "items"):
                val = payload.get(key)
                if isinstance(val, list):
                    items = val
                    break
    limit = int(dataset.get("max_records", 250))
    records: list[dict[str, Any]] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        legal_name = (
            item.get("en_legal_name")
            or item.get("fr_legal_name")
            or item.get("legalName")
            or item.get("legal_name")
            or item.get("accountName")
            or item.get("name")
            or ""
        )
        operating = (
            item.get("main_trade_name")
            or item.get("operatingName")
            or item.get("operating_name")
            or item.get("tradeName")
            or ""
        )
        status = item.get("status") or item.get("registrationStatus") or ""
        province = item.get("province") or item.get("provinceOrState") or item.get("jurisdiction") or ""
        country = item.get("head_office_country") or item.get("country") or ""
        reg_date = (
            item.get("created_on")
            or item.get("registrationDate")
            or item.get("effectiveDate")
            or item.get("createdDate")
            or ""
        )
        records.append(
            {
                "legal_name": strip_html(str(legal_name), max_len=160),
                "operating_name": strip_html(str(operating), max_len=160),
                "status": strip_html(str(status), max_len=64),
                "province": strip_html(str(province), max_len=64),
                "country": strip_html(str(country), max_len=64),
                "registered": strip_html(str(reg_date), max_len=32),
            }
        )
    fields = [
        {"name": "legal_name", "type": "string"},
        {"name": "operating_name", "type": "string"},
        {"name": "status", "type": "string"},
        {"name": "province", "type": "string"},
        {"name": "country", "type": "string"},
        {"name": "registered", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


_BOC_SERIES_LABELS = {
    "FXUSDCAD": "usd_cad_fx",
    "FXEURCAD": "eur_cad_fx",
    "FXGBPCAD": "gbp_cad_fx",
    "FXJPYCAD": "jpy_cad_fx",
    "V39079": "policy_rate_pct",
    "BD.CDN.2YR.DQ.YLD": "yield_2y_pct",
    "BD.CDN.5YR.DQ.YLD": "yield_5y_pct",
    "BD.CDN.10YR.DQ.YLD": "yield_10y_pct",
    "BD.CDN.LONG.DQ.YLD": "yield_30y_pct",
    "CPI_TRIM": "cpi_trim_pct",
    "CPI_MEDIAN": "cpi_median_pct",
    "CPI_COMMON": "cpi_common_pct",
    "STATIC_TOTALCPICHANGE": "cpi_total_pct",
}


def _boc_col_name(series_key: str) -> str:
    if series_key in _BOC_SERIES_LABELS:
        return _BOC_SERIES_LABELS[series_key]
    return re.sub(r"[^a-z0-9]+", "_", series_key.lower()).strip("_") or "value"


def _harvest_boc_valet(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    observations = (payload or {}).get("observations") or []
    limit = int(dataset.get("max_records", 250))

    series_keys: list[str] = []
    seen_keys: set[str] = set()
    for obs in observations[:limit]:
        if not isinstance(obs, dict):
            continue
        for k, v in obs.items():
            if k != "d" and isinstance(v, dict) and k not in seen_keys:
                seen_keys.add(k)
                series_keys.append(k)

    col_map = [(k, _boc_col_name(k)) for k in series_keys]
    records: list[dict[str, Any]] = []
    for obs in observations[:limit]:
        if not isinstance(obs, dict):
            continue
        row: dict[str, Any] = {"date": str(obs.get("d") or "")}
        for raw_key, col_name in col_map:
            cell = obs.get(raw_key)
            val = cell.get("v") if isinstance(cell, dict) else None
            if val in ("", None):
                row[col_name] = None
            else:
                try:
                    row[col_name] = float(val)
                except (TypeError, ValueError):
                    row[col_name] = None
        records.append(row)
    records.sort(key=lambda r: str(r.get("date") or ""))
    fields = [{"name": "date", "type": "string"}] + [
        {"name": col_name, "type": "number"} for _, col_name in col_map
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_bc_orgbook(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    items = (payload or {}).get("results") or [] if isinstance(payload, dict) else []
    limit = int(dataset.get("max_records", 100))
    records: list[dict[str, Any]] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        names = item.get("names") or []
        name_text = ""
        if isinstance(names, list) and names and isinstance(names[0], dict):
            name_text = str(names[0].get("text") or "")
        if not name_text:
            name_text = str(item.get("name") or item.get("source_id") or "")
        attrs = item.get("attributes") or []
        entity_type = ""
        status = ""
        if isinstance(attrs, list):
            for attr in attrs:
                if not isinstance(attr, dict):
                    continue
                atype = str(attr.get("type") or "").lower()
                if atype == "entity_type" and not entity_type:
                    entity_type = str(attr.get("value") or "")
                elif atype == "entity_status" and not status:
                    status = str(attr.get("value") or "")
        records.append(
            {
                "name": strip_html(name_text, max_len=160),
                "source_id": strip_html(str(item.get("source_id") or ""), max_len=48),
                "entity_type": strip_html(entity_type, max_len=64),
                "status": strip_html(status or ("inactive" if item.get("inactive") else "active"), max_len=32),
                "jurisdiction": "BC",
                "effective_date": str(item.get("effective_date") or "")[:10],
            }
        )
    fields = [
        {"name": "name", "type": "string"},
        {"name": "source_id", "type": "string"},
        {"name": "entity_type", "type": "string"},
        {"name": "status", "type": "string"},
        {"name": "jurisdiction", "type": "string"},
        {"name": "effective_date", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_parl_legisinfo(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    items = payload if isinstance(payload, list) else (payload or {}).get("Bills") or []
    limit = int(dataset.get("max_records", 250))
    records: list[dict[str, Any]] = []
    for bill in items[:limit]:
        if not isinstance(bill, dict):
            continue
        sponsor = bill.get("SponsorPersonName") or bill.get("SponsorName") or ""
        status = (
            bill.get("StatusNameEn")
            or bill.get("LatestCompletedMajorStageNameEn")
            or bill.get("CurrentStatusEn")
            or ""
        )
        stage = (
            bill.get("LatestCompletedMajorStageNameEn")
            or bill.get("LatestCompletedBillStageNameEn")
            or ""
        )
        chamber = (
            bill.get("OriginatingChamberNameEn")
            or bill.get("OriginatingChamberName")
            or bill.get("OriginatingChamberEn")
            or ""
        )
        activity = ""
        for cand in (
            bill.get("LatestCompletedBillStageDateTime"),
            bill.get("LatestBillEventDateTime"),
            bill.get("LatestActivityDateTime"),
            bill.get("PassedHouseFirstReadingDateTime"),
            bill.get("PassedSenateFirstReadingDateTime"),
        ):
            s = str(cand or "")[:10]
            if s and not s.startswith("0001-"):
                activity = s
                break
        session = bill.get("ParlSessionCode") or ""
        if not session and bill.get("ParliamentNumber") and bill.get("SessionNumber"):
            session = f"{bill.get('ParliamentNumber')}-{bill.get('SessionNumber')}"
        records.append(
            {
                "bill_number": strip_html(str(bill.get("BillNumberFormatted") or bill.get("NumberCode") or ""), max_len=24),
                "title": strip_html(str(bill.get("ShortTitleEn") or bill.get("LongTitleEn") or ""), max_len=200),
                "status": strip_html(str(status), max_len=100),
                "stage": strip_html(str(stage), max_len=80),
                "chamber": strip_html(str(chamber), max_len=48),
                "sponsor": strip_html(str(sponsor), max_len=100),
                "latest_activity": str(activity)[:10],
                "session": strip_html(str(session), max_len=24),
            }
        )
    fields = [
        {"name": "bill_number", "type": "string"},
        {"name": "title", "type": "string"},
        {"name": "status", "type": "string"},
        {"name": "stage", "type": "string"},
        {"name": "chamber", "type": "string"},
        {"name": "sponsor", "type": "string"},
        {"name": "latest_activity", "type": "string"},
        {"name": "session", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_justice_xml(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    res = fetch_bytes_quarantined(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching {dataset['upstream_url']}")
    root = _parse_xml_safe(res.body)
    limit = int(dataset.get("max_records", 250))
    records: list[dict[str, Any]] = []
    for elem in root.iter():
        tag = _local_tag(elem.tag)
        if tag not in ("act", "regulation"):
            continue
        title = _child_text(elem, ("title", "shorttitle"))
        if not title:
            continue
        records.append(
            {
                "kind": "Act" if tag == "act" else "Regulation",
                "title": title,
                "chapter": _child_text(elem, ("uniqueid", "chapternumber", "registrationnumber")),
                "current_to": _child_text(elem, ("currenttodate", "inforcedate"))[:16],
                "url": _safe_url_str(_child_text(elem, ("linktohtmltoc", "linktoxml"))),
            }
        )
        if len(records) >= limit:
            break
    fields = [
        {"name": "kind", "type": "string"},
        {"name": "title", "type": "string"},
        {"name": "chapter", "type": "string"},
        {"name": "current_to", "type": "string"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=res.etag, upstream_last_modified=res.last_modified)


def _harvest_recalls_feed(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    res = fetch_bytes_quarantined(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching {dataset['upstream_url']}")
    limit = int(dataset.get("max_records", 200))
    body_stripped = res.body.lstrip()
    records: list[dict[str, Any]] = []
    if body_stripped.startswith((b"{", b"[")):
        payload = json.loads(res.body.decode("utf-8"))
        if isinstance(payload, list):
            items = payload
        elif isinstance(payload, dict) and isinstance(payload.get("results"), dict):
            items = payload["results"].get("ALL") or []
        elif isinstance(payload, dict):
            items = payload.get("results") or payload.get("data") or []
        else:
            items = []
        for item in items[:limit]:
            if not isinstance(item, dict):
                continue
            pub_val = item.get("date_published") or item.get("published") or ""
            if isinstance(pub_val, (int, float)) and pub_val > 0:
                pub_str = datetime.fromtimestamp(pub_val, tz=timezone.utc).strftime("%Y-%m-%d")
            else:
                pub_str = str(pub_val)[:16]
            cat = item.get("category") or item.get("department") or ""
            if isinstance(cat, list):
                cat = ", ".join(str(x) for x in cat[:3])
            rel_url = str(item.get("url") or item.get("link") or "")
            if rel_url.startswith("/"):
                rel_url = f"https://recalls-rappels.canada.ca{rel_url}"
            records.append(
                {
                    "title": strip_html(str(item.get("title") or item.get("Title") or ""), max_len=180),
                    "published": pub_str,
                    "category": strip_html(str(cat), max_len=80),
                    "summary": strip_html(str(item.get("summary") or item.get("description") or ""), max_len=240),
                    "url": _safe_url_str(rel_url),
                }
            )
    else:
        root = _parse_xml_safe(res.body)
        for elem in root.iter():
            if _local_tag(elem.tag) not in ("item", "entry"):
                continue
            title = _child_text(elem, ("title",))
            if not title:
                continue
            records.append(
                {
                    "title": title,
                    "published": _child_text(elem, ("pubdate", "updated", "published"))[:25],
                    "category": _child_text(elem, ("category", "author"))[:80],
                    "summary": _child_text(elem, ("description", "summary")),
                    "url": _safe_url_str(_child_text(elem, ("link",))),
                }
            )
            if len(records) >= limit:
                break
    fields = [
        {"name": "title", "type": "string"},
        {"name": "published", "type": "string"},
        {"name": "category", "type": "string"},
        {"name": "summary", "type": "string"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=res.etag, upstream_last_modified=res.last_modified)


def _harvest_statcan_wds(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    items: list[Any] = []
    etag: str | None = None
    last_mod: str | None = None
    chosen_date = ""
    if opener is not None:
        offsets = (1,)
    else:
        offsets = (1, 2, 3, 5, 10, 18, 26)
    for days_ago in offsets:
        cand_date = (datetime.now(timezone.utc) - timedelta(days=days_ago)).strftime("%Y-%m-%d")
        url = f"https://www150.statcan.gc.ca/t1/wds/rest/getChangedCubeList/{cand_date}"
        res = fetch_bytes_quarantined(
            url,
            dataset["allowed_hosts"],
            max_bytes=int(dataset["max_bytes"]),
            opener=opener,
        )
        if res.status in (404, 409):
            continue
        if res.status != 200:
            raise RuntimeError(f"HTTP {res.status} fetching {url}")
        payload = json.loads(res.body.decode("utf-8"))
        cand_items = (payload or {}).get("object") or [] if isinstance(payload, dict) else []
        if cand_items:
            items = cand_items
            etag = res.etag
            last_mod = res.last_modified
            chosen_date = cand_date
            break
    limit = int(dataset.get("max_records", 200))
    records: list[dict[str, Any]] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        pid = str(item.get("productId") or "")
        records.append(
            {
                "product_id": pid,
                "release_time": str(item.get("releaseTime") or "")[:20],
                "url": f"https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid={pid}01" if pid.isdigit() else "",
            }
        )
    fields = [
        {"name": "product_id", "type": "string"},
        {"name": "release_time", "type": "string"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=etag,
        upstream_last_modified=last_mod,
        note=f"Release date {chosen_date}",
    )


def _harvest_socrata_catalog(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    results = (payload or {}).get("results") or []
    limit = int(dataset.get("max_records", 100))
    records: list[dict[str, Any]] = []
    for entry in results[:limit]:
        if not isinstance(entry, dict):
            continue
        res_obj = entry.get("resource") or {}
        cls_obj = entry.get("classification") or {}
        meta_obj = entry.get("metadata") or {}
        records.append(
            {
                "name": strip_html(str(res_obj.get("name") or ""), max_len=160),
                "category": strip_html(str(cls_obj.get("domain_category") or ""), max_len=80),
                "updated_at": str(res_obj.get("updatedAt") or "")[:20],
                "attribution": strip_html(str(res_obj.get("attribution") or ""), max_len=100),
                "license": strip_html(str(meta_obj.get("license") or ""), max_len=80),
                "url": _safe_url_str(entry.get("permalink") or entry.get("link") or ""),
            }
        )
    fields = [
        {"name": "name", "type": "string"},
        {"name": "category", "type": "string"},
        {"name": "updated_at", "type": "string"},
        {"name": "attribution", "type": "string"},
        {"name": "license", "type": "string"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_opendatasoft_catalog(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    results = (payload or {}).get("results") or []
    limit = int(dataset.get("max_records", 100))
    records: list[dict[str, Any]] = []
    for item in results[:limit]:
        if not isinstance(item, dict):
            continue
        metas = (item.get("metas") or {}).get("default") or {}
        themes = metas.get("theme") or []
        records.append(
            {
                "dataset_id": strip_html(str(item.get("dataset_id") or ""), max_len=100),
                "title": strip_html(str(metas.get("title") or item.get("dataset_id") or ""), max_len=160),
                "publisher": strip_html(str(metas.get("publisher") or ""), max_len=100),
                "modified": str(metas.get("modified") or "")[:20],
                "records_count": metas.get("records_count"),
                "themes": ", ".join(strip_html(str(t), max_len=40) for t in themes[:3]) if isinstance(themes, list) else "",
            }
        )
    fields = [
        {"name": "title", "type": "string"},
        {"name": "publisher", "type": "string"},
        {"name": "modified", "type": "string"},
        {"name": "records_count", "type": "number"},
        {"name": "themes", "type": "string"},
        {"name": "dataset_id", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_dcat_catalog(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    items = (payload or {}).get("dataset") or []
    limit = int(dataset.get("max_records", 100))
    records: list[dict[str, Any]] = []
    for item in items[:limit]:
        if not isinstance(item, dict):
            continue
        pub = item.get("publisher") or {}
        pub_name = pub.get("name") if isinstance(pub, dict) else pub
        records.append(
            {
                "title": strip_html(str(item.get("title") or ""), max_len=160),
                "publisher": strip_html(str(pub_name or ""), max_len=100),
                "modified": str(item.get("modified") or "")[:20],
                "license": strip_html(str(item.get("license") or ""), max_len=80),
                "distributions": len(item.get("distribution") or []),
                "url": _safe_url_str(item.get("landingPage") or ""),
            }
        )
    fields = [
        {"name": "title", "type": "string"},
        {"name": "publisher", "type": "string"},
        {"name": "modified", "type": "string"},
        {"name": "distributions", "type": "number"},
        {"name": "url", "type": "string"},
    ]
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _infer_and_normalize_rows(
    raw_rows: list[dict[str, Any]],
    keep_fields: list[str] | None = None,
    max_cols: int = 8,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Normalize arbitrary row dicts into clean scalar rows + inferred field schemas."""
    if not raw_rows:
        return [], []
    if keep_fields:
        col_names = [str(k) for k in keep_fields[:max_cols]]
    else:
        skip = {"_id", "rank", "geom", "geometry", "location", "the_geom", "applicant", "applicantaddress", "address"}
        candidates: list[str] = []
        for k, v in raw_rows[0].items():
            if str(k).lower() in skip or isinstance(v, (dict, list)):
                continue
            candidates.append(str(k))
            if len(candidates) >= max_cols:
                break
        col_names = candidates

    records: list[dict[str, Any]] = []
    numeric_hits: dict[str, int] = {c: 0 for c in col_names}
    non_empty_hits: dict[str, int] = {c: 0 for c in col_names}
    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        clean: dict[str, Any] = {}
        for col in col_names:
            val = row.get(col)
            if isinstance(val, bool):
                clean[col] = "yes" if val else "no"
                non_empty_hits[col] += 1
            elif isinstance(val, (int, float)):
                clean[col] = val
                numeric_hits[col] += 1
                non_empty_hits[col] += 1
            elif val is None or val == "":
                clean[col] = None
            elif isinstance(val, (dict, list)):
                clean[col] = strip_html(json.dumps(val, ensure_ascii=False), max_len=120)
                non_empty_hits[col] += 1
            else:
                text = strip_html(str(val), max_len=200)
                clean[col] = text
                non_empty_hits[col] += 1
        if any(v not in (None, "") for v in clean.values()):
            records.append(clean)

    fields = [
        {
            "name": col,
            "type": "number" if (non_empty_hits[col] > 0 and numeric_hits[col] == non_empty_hits[col]) else "string",
        }
        for col in col_names
    ]
    return records, fields


def _harvest_ckan_datastore(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    res_obj = (payload or {}).get("result") or {}
    pkgs = res_obj.get("results") if isinstance(res_obj.get("results"), list) else [res_obj]
    needle = str(dataset.get("resource_match") or "").lower()
    exclude = str(dataset.get("exclude_match") or "").lower()
    rid = ""
    fallback_rid = ""
    for pkg in pkgs:
        if not isinstance(pkg, dict):
            continue
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict) or not r.get("datastore_active"):
                continue
            cand_id = str(r.get("id") or "").strip()
            if not cand_id:
                continue
            hay = f"{r.get('name') or ''} {r.get('url') or ''}".lower()
            if exclude and exclude in hay:
                continue
            if not fallback_rid:
                fallback_rid = cand_id
            if not needle or needle in hay:
                rid = cand_id
                break
        if rid:
            break
    chosen_id = rid or fallback_rid
    if dataset.get("pick_resource") == "last":
        last_id = ""
        for pkg in pkgs:
            if not isinstance(pkg, dict):
                continue
            for r in pkg.get("resources") or []:
                if not isinstance(r, dict) or not r.get("datastore_active"):
                    continue
                cand_id = str(r.get("id") or "").strip()
                if not cand_id:
                    continue
                hay = f"{r.get('name') or ''} {r.get('url') or ''}".lower()
                if exclude and exclude in hay:
                    continue
                if not needle or needle in hay:
                    last_id = cand_id
        if last_id:
            chosen_id = last_id
    if not chosen_id:
        raise RuntimeError("No datastore_active resource found in CKAN response")

    base = str(dataset["upstream_url"]).split("/api/3/action/", 1)[0]
    limit = int(dataset.get("max_records", 150))
    fetch_limit = int(dataset.get("fetch_limit", limit))
    ds_url = f"{base}/api/3/action/datastore_search?resource_id={urllib.parse.quote(chosen_id)}&limit={fetch_limit}"
    validate_public_https_url(ds_url, allowed_hosts=dataset["allowed_hosts"], label="datastore_url")
    ds_payload, etag, last_mod = _fetch_json(
        ds_url,
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    raw_rows = ((ds_payload or {}).get("result") or {}).get("records") or []
    if any(
        dataset.get(k)
        for k in ("rename_fields", "numeric_fields", "filter_not_equal", "require_any_numeric", "sort_by")
    ):
        records, fields = _apply_row_transforms(raw_rows[:fetch_limit], dataset)
    else:
        records, fields = _infer_and_normalize_rows(
            raw_rows[:limit],
            keep_fields=dataset.get("keep_fields"),
        )
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_ckan_json_resource(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    res_obj = (payload or {}).get("result") or {}
    pkgs = res_obj.get("results") if isinstance(res_obj.get("results"), list) else [res_obj]
    needle = str(dataset.get("resource_match") or "").lower()
    json_url = ""
    for pkg in pkgs:
        if not isinstance(pkg, dict):
            continue
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            cand = str(r.get("url") or "")
            if not cand:
                continue
            if needle and needle in cand.lower():
                json_url = cand
                break
            if not needle and str(r.get("format") or "").upper() == "JSON":
                json_url = cand
                break
        if json_url:
            break
    if not json_url:
        raise RuntimeError(f"No matching JSON resource ({needle or 'JSON'}) found in CKAN response")
    if json_url.startswith("/"):
        json_url = urllib.parse.urljoin(dataset["upstream_url"], json_url)
    validate_public_https_url(json_url, allowed_hosts=dataset["allowed_hosts"], label="json_resource_url")
    data, etag, last_mod = _fetch_json(
        json_url,
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    rows: list[Any] = []
    if isinstance(data, list):
        rows = data
    elif isinstance(data, dict):
        for val in data.values():
            if isinstance(val, list):
                rows = val
                break
            if isinstance(val, dict):
                for inner in val.values():
                    if isinstance(inner, list):
                        rows = inner
                        break
                if rows:
                    break
    limit = int(dataset.get("max_records", 150))
    dict_rows = [r for r in rows[:limit] if isinstance(r, dict)]
    records, fields = _infer_and_normalize_rows(dict_rows, keep_fields=dataset.get("keep_fields"))
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_ogc_features(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    features = (payload or {}).get("features") or [] if isinstance(payload, dict) else []
    limit = int(dataset.get("max_records", 120))
    raw_rows = [f.get("properties") for f in features[:limit] if isinstance(f, dict) and isinstance(f.get("properties"), dict)]
    records, fields = _infer_and_normalize_rows(raw_rows, keep_fields=dataset.get("keep_fields"))
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_opendatasoft_records(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    results = (payload or {}).get("results") or [] if isinstance(payload, dict) else []
    limit = int(dataset.get("max_records", 100))
    dict_rows = [r for r in results[:limit] if isinstance(r, dict)]
    records, fields = _infer_and_normalize_rows(dict_rows, keep_fields=dataset.get("keep_fields"))
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _harvest_socrata_rows(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, etag, last_mod = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    rows = payload if isinstance(payload, list) else []
    limit = int(dataset.get("max_records", 100))
    dict_rows = [r for r in rows[:limit] if isinstance(r, dict)]
    records, fields = _infer_and_normalize_rows(dict_rows, keep_fields=dataset.get("keep_fields"))
    return HarvestResult(records=records, fields=fields, upstream_etag=etag, upstream_last_modified=last_mod)


def _parse_number(raw: Any) -> int | float | None:
    """Parse CAD/numeric strings cleanly; return None for blank/suppressed tokens."""
    if raw is None or isinstance(raw, bool):
        return None
    if isinstance(raw, (int, float)):
        val = float(raw)
        return int(val) if val.is_integer() else round(val, 2)
    text = str(raw).strip().replace("$", "").replace(",", "").replace(" ", "")
    if not text or text in ("--", "-", "N/A", "n/a", "null", "None", "."):
        return None
    try:
        val = float(text)
    except ValueError:
        return None
    return int(val) if val.is_integer() else round(val, 2)


def _normalize_cell_text(val: Any, col_name: str) -> str:
    text = strip_html(str(val).strip(), max_len=200)
    if col_name == "url":
        return _safe_url_str(text)
    # Trim verbose timestamps from House of Commons CSV date fields while preserving YYYY-MM-DD
    if col_name in ("start_date", "date", "published", "payment_date", "fiscal_period_end"):
        m_iso = re.match(r"^(\d{4}-\d{2}-\d{2})", text)
        if m_iso:
            return m_iso.group(1)
        m_mdy = re.match(r"^(\d{1,2})/(\d{1,2})/(\d{4})", text)
        if m_mdy:
            return f"{int(m_mdy.group(3)):04d}-{int(m_mdy.group(1)):02d}-{int(m_mdy.group(2)):02d}"
    return text


def _apply_row_transforms(
    raw_rows: list[dict[str, Any]],
    dataset: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Apply filter_not_equal, rename_fields, numeric_fields, require_any_numeric, sort, and cap."""
    filter_ne: dict[str, str] = {
        str(k): str(v).strip() for k, v in (dataset.get("filter_not_equal") or {}).items()
    }
    rename_map: dict[str, str] = {
        str(k): str(v) for k, v in (dataset.get("rename_fields") or {}).items()
    }
    numeric_set = {str(x) for x in (dataset.get("numeric_fields") or [])}
    req_any_num = [str(x) for x in (dataset.get("require_any_numeric") or [])]
    keep_fields = [str(x) for x in (dataset.get("keep_fields") or [])]

    # Build source->target ordered columns
    if rename_map:
        col_pairs = list(rename_map.items())
    elif keep_fields:
        col_pairs = [(k, k) for k in keep_fields]
    elif raw_rows:
        col_pairs = []
        skip = {"_id", "rank", "geom", "geometry", "location", "the_geom", "applicant", "applicantaddress", "address"}
        for k, v in raw_rows[0].items():
            if str(k).strip().lower() in skip or isinstance(v, (dict, list)):
                continue
            col_pairs.append((str(k), str(k)))
            if len(col_pairs) >= 10:
                break
    else:
        return [], []

    out_cols = [dst for _, dst in col_pairs]
    records: list[dict[str, Any]] = []
    numeric_hits: dict[str, int] = {c: 0 for c in out_cols}
    non_empty_hits: dict[str, int] = {c: 0 for c in out_cols}

    for row in raw_rows:
        if not isinstance(row, dict):
            continue
        row_lookup = {str(k).strip(): v for k, v in row.items() if k is not None}
        if filter_ne:
            skip_row = False
            for fk, forbidden_val in filter_ne.items():
                if str(row_lookup.get(fk, "") or "").strip() == forbidden_val:
                    skip_row = True
                    break
            if skip_row:
                continue

        clean: dict[str, Any] = {}
        for src, dst in col_pairs:
            raw_val = row_lookup.get(src.strip())
            if dst in numeric_set:
                parsed = _parse_number(raw_val)
                clean[dst] = parsed
                if parsed is not None:
                    numeric_hits[dst] += 1
                    non_empty_hits[dst] += 1
            elif raw_val is None or str(raw_val).strip() == "":
                clean[dst] = None
            elif isinstance(raw_val, bool):
                clean[dst] = "yes" if raw_val else "no"
                non_empty_hits[dst] += 1
            elif isinstance(raw_val, (int, float)):
                clean[dst] = int(raw_val) if float(raw_val).is_integer() else round(float(raw_val), 2)
                numeric_hits[dst] += 1
                non_empty_hits[dst] += 1
            else:
                text = _normalize_cell_text(raw_val, dst)
                clean[dst] = text if text != "" else None
                if clean[dst] is not None:
                    non_empty_hits[dst] += 1

        if req_any_num and not any(clean.get(k) is not None for k in req_any_num):
            continue
        if any(v not in (None, "") for v in clean.values()):
            records.append(clean)

    sort_by = str(dataset.get("sort_by") or "")
    if sort_by and sort_by in out_cols:
        desc = bool(dataset.get("sort_desc", False))

        def _sort_key(r: dict[str, Any]) -> tuple[int, Any]:
            val = r.get(sort_by)
            if val is None or val == "":
                return (1, "")
            if isinstance(val, (int, float)):
                return (0, -val if desc else val)
            return (0, str(val).lower())

        if sort_by in numeric_set or (non_empty_hits[sort_by] > 0 and numeric_hits[sort_by] == non_empty_hits[sort_by]):
            records.sort(key=_sort_key)
        else:
            present = [r for r in records if r.get(sort_by) not in (None, "")]
            missing = [r for r in records if r.get(sort_by) in (None, "")]
            present.sort(key=lambda r: str(r.get(sort_by) or "").lower(), reverse=desc)
            records = present + missing

    limit = int(dataset.get("max_records", 250))
    records = records[:limit]

    fields = [
        {
            "name": col,
            "type": (
                "number"
                if col in numeric_set or (non_empty_hits[col] > 0 and numeric_hits[col] == non_empty_hits[col])
                else "string"
            ),
        }
        for col in out_cols
    ]
    return records, fields


def _harvest_direct_csv(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    res = fetch_bytes_quarantined(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching CSV {dataset['upstream_url']}")
    text = res.body.decode("utf-8-sig", errors="replace")
    delim = str(dataset.get("delimiter") or ",")
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    raw_rows = [row for row in reader if isinstance(row, dict)]
    records, fields = _apply_row_transforms(raw_rows, dataset)
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=res.etag,
        upstream_last_modified=res.last_modified,
    )


def _harvest_hoc_mp_expenses(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    index_url = str(dataset["upstream_url"])
    idx_res = fetch_bytes_quarantined(
        index_url,
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if idx_res.status != 200:
        raise RuntimeError(f"HTTP {idx_res.status} fetching HoC expenses index")
    idx_html = idx_res.body.decode("utf-8", errors="replace")
    period_matches = re.findall(
        r"/ProactiveDisclosure/en/members/(\d{4})/(\d)\?summaryId=[0-9a-fA-F-]+",
        idx_html,
        re.IGNORECASE,
    )
    if not period_matches:
        raise RuntimeError("No quarterly disclosure links found on HoC members page")
    uniq_periods = sorted(
        {(int(y), int(q)) for y, q in period_matches},
        reverse=True,
    )
    # Match full href per period
    href_by_period: dict[tuple[int, int], str] = {}
    for m in re.finditer(
        r'(/ProactiveDisclosure/en/members/(\d{4})/(\d)\?summaryId=[0-9a-fA-F-]+)',
        idx_html,
        re.IGNORECASE,
    ):
        key = (int(m.group(2)), int(m.group(3)))
        if key not in href_by_period:
            href_by_period[key] = m.group(1)

    chosen_csv_url = ""
    chosen_period = ""
    for year, quarter in uniq_periods[:3]:
        q_url = urllib.parse.urljoin(index_url, href_by_period[(year, quarter)])
        validate_public_https_url(q_url, allowed_hosts=dataset["allowed_hosts"], label="hoc_quarter_url")
        q_res = fetch_bytes_quarantined(
            q_url,
            dataset["allowed_hosts"],
            max_bytes=int(dataset["max_bytes"]),
            opener=opener,
        )
        if q_res.status != 200:
            continue
        q_html = q_res.body.decode("utf-8", errors="replace")
        m_csv = re.search(
            r"/ProactiveDisclosure/en/members/[0-9a-fA-F-]+/csv",
            q_html,
            re.IGNORECASE,
        )
        if m_csv:
            chosen_csv_url = urllib.parse.urljoin(index_url, m_csv.group(0))
            chosen_period = f"FY{year}-Q{quarter}"
            break
    if not chosen_csv_url:
        raise RuntimeError("No CSV download link found in latest HoC expense quarters")

    validate_public_https_url(chosen_csv_url, allowed_hosts=dataset["allowed_hosts"], label="hoc_csv_url")
    csv_res = fetch_bytes_quarantined(
        chosen_csv_url,
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if csv_res.status != 200:
        raise RuntimeError(f"HTTP {csv_res.status} fetching HoC CSV {chosen_csv_url}")
    text = csv_res.body.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    records: list[dict[str, Any]] = []
    for row in reader:
        if not isinstance(row, dict):
            continue
        row_lk = {str(k).strip(): v for k, v in row.items() if k is not None}
        raw_name = strip_html(str(row_lk.get("Name") or "").strip(), max_len=120)
        if not raw_name:
            continue
        if "," in raw_name:
            last_p, first_p = raw_name.split(",", 1)
            norm_name = f"{' '.join(first_p.split())} {' '.join(last_p.split())}".strip()
        else:
            norm_name = " ".join(raw_name.split())
        sal = float(_parse_number(row_lk.get("Salaries")) or 0.0)
        trv = float(_parse_number(row_lk.get("Travel")) or 0.0)
        hos = float(_parse_number(row_lk.get("Hospitality")) or 0.0)
        con = float(_parse_number(row_lk.get("Contracts")) or 0.0)
        tot = round(sal + trv + hos + con, 2)
        records.append(
            {
                "name": norm_name,
                "constituency": strip_html(str(row_lk.get("Constituency") or "").strip(), max_len=120),
                "party": strip_html(str(row_lk.get("Caucus") or "").strip(), max_len=64),
                "period": chosen_period,
                "salaries_cad": round(sal, 2),
                "travel_cad": round(trv, 2),
                "hospitality_cad": round(hos, 2),
                "contracts_cad": round(con, 2),
                "total_cad": tot,
            }
        )
    records.sort(key=lambda r: float(r.get("total_cad") or 0.0), reverse=True)
    limit = int(dataset.get("max_records", 400))
    records = records[:limit]
    fields = [
        {"name": "name", "type": "string"},
        {"name": "constituency", "type": "string"},
        {"name": "party", "type": "string"},
        {"name": "period", "type": "string"},
        {"name": "salaries_cad", "type": "number"},
        {"name": "travel_cad", "type": "number"},
        {"name": "hospitality_cad", "type": "number"},
        {"name": "contracts_cad", "type": "number"},
        {"name": "total_cad", "type": "number"},
    ]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=csv_res.etag,
        upstream_last_modified=csv_res.last_modified,
        note=f"Period {chosen_period}",
    )


def _harvest_ircc_tsv_rollup(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    res = fetch_bytes_quarantined(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching IRCC TSV {dataset['upstream_url']}")
    text = res.body.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text), delimiter="\t")
    raw_headers = [h for h in (reader.fieldnames or []) if h is not None]
    header_lc = {h.strip().lower(): h for h in raw_headers}

    group_spec: list[list[str]] = dataset.get("group_by") or [["EN_YEAR", "year"]]
    resolved_groups: list[tuple[str, str]] = []
    for src, dst in group_spec:
        matched = header_lc.get(src.strip().lower())
        if matched is None:
            for h_low, h_orig in header_lc.items():
                if src.strip().lower() in h_low:
                    matched = h_orig
                    break
        if matched is None:
            raise RuntimeError(f"IRCC TSV missing expected column {src!r} (found {raw_headers[:6]})")
        resolved_groups.append((matched, dst))

    val_col_want = str(dataset.get("value_col") or "TOTAL").strip().lower()
    val_col = header_lc.get(val_col_want) or (raw_headers[-1] if raw_headers else "")
    if not val_col:
        raise RuntimeError("IRCC TSV missing value column")

    totals: dict[tuple[str, ...], int] = {}
    for row in reader:
        if not isinstance(row, dict):
            continue
        num = _parse_number(row.get(val_col))
        if num is None:
            continue
        key = tuple(strip_html(str(row.get(src) or "").strip(), max_len=120) or "Unspecified" for src, _ in resolved_groups)
        totals[key] = totals.get(key, 0) + int(round(float(num)))

    dst_names = [dst for _, dst in resolved_groups]
    has_year = "year" in dst_names
    year_idx = dst_names.index("year") if has_year else -1

    grouped_by_year: dict[str, list[dict[str, Any]]] = {}
    for key_tuple, total_val in totals.items():
        rec: dict[str, Any] = {}
        for (_, dst), kval in zip(resolved_groups, key_tuple):
            if dst == "year" and kval.isdigit():
                rec[dst] = int(kval)
            else:
                rec[dst] = kval
        rec["total"] = total_val
        yr_key = str(key_tuple[year_idx]) if has_year else "all"
        grouped_by_year.setdefault(yr_key, []).append(rec)

    top_n = int(dataset.get("top_n_per_year", 35))
    records: list[dict[str, Any]] = []
    for yr_key in sorted(grouped_by_year.keys(), reverse=True):
        bucket = grouped_by_year[yr_key]
        bucket.sort(key=lambda r: int(r["total"]), reverse=True)
        records.extend(bucket[:top_n])

    limit = int(dataset.get("max_records", 350))
    records = records[:limit]
    fields = [
        {"name": dst, "type": "number" if dst == "year" else "string"} for dst in dst_names
    ] + [{"name": "total", "type": "number"}]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=res.etag,
        upstream_last_modified=res.last_modified,
    )


def _xlsx_col_index(cell_ref: str) -> int:
    letters = "".join(ch for ch in cell_ref if ch.isalpha()).upper()
    if not letters:
        return 0
    idx = 0
    for ch in letters:
        idx = idx * 26 + (ord(ch) - ord("A") + 1)
    return idx - 1


def _harvest_ckan_xlsx_latest(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    results = ((payload or {}).get("result") or {}).get("results") or []
    candidates: list[str] = []
    for pkg in results:
        if not isinstance(pkg, dict):
            continue
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            if str(r.get("format") or "").strip().upper() != "XLSX":
                continue
            langs = [str(x).lower() for x in (r.get("language") or [])]
            cand_url = str(r.get("url") or "").strip()
            name_low = str(r.get("name") or "").lower()
            if not cand_url:
                continue
            is_en = ("en" in langs) if langs else (("_fr" not in cand_url.lower()) and ("francais" not in name_low))
            if is_en:
                candidates.append(cand_url)
    if not candidates:
        raise RuntimeError("No matching English XLSX resource found in CKAN response")

    xlsx_url = urllib.parse.urljoin("https://open.canada.ca", candidates[-1])
    validate_public_https_url(xlsx_url, allowed_hosts=dataset["allowed_hosts"], label="xlsx_resource_url")
    res = fetch_bytes_quarantined(
        xlsx_url,
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching XLSX {xlsx_url}")

    with zipfile.ZipFile(io.BytesIO(res.body)) as zf:
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in zf.namelist():
            ss_root = _parse_xml_safe(zf.read("xl/sharedStrings.xml"))
            for si in ss_root:
                shared_strings.append("".join(si.itertext()))
        sheet_names = sorted(n for n in zf.namelist() if n.startswith("xl/worksheets/sheet") and n.endswith(".xml"))
        if not sheet_names:
            raise RuntimeError("XLSX workbook contains no worksheets")
        sheet_root = _parse_xml_safe(zf.read(sheet_names[0]))

    ns = {"s": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    matrix: list[list[str]] = []
    for row_el in sheet_root.findall(".//s:sheetData/s:row", ns):
        row_map: dict[int, str] = {}
        max_col = -1
        for c_el in row_el.findall("s:c", ns):
            ref = c_el.attrib.get("r") or ""
            c_idx = _xlsx_col_index(ref) if ref else (max_col + 1)
            ctype = c_el.attrib.get("t") or ""
            val_text = ""
            if ctype == "inlineStr":
                is_el = c_el.find("s:is", ns)
                if is_el is not None:
                    val_text = "".join(is_el.itertext())
            else:
                v_el = c_el.find("s:v", ns)
                if v_el is not None and v_el.text is not None:
                    if ctype == "s":
                        try:
                            val_text = shared_strings[int(v_el.text)]
                        except (ValueError, IndexError):
                            val_text = ""
                    else:
                        val_text = v_el.text
            row_map[c_idx] = val_text
            if c_idx > max_col:
                max_col = c_idx
        if max_col >= 0:
            matrix.append([row_map.get(i, "") for i in range(max_col + 1)])

    needle = str(dataset.get("header_contains") or "").strip().lower()
    header_idx = 0
    if needle:
        found = -1
        for i, r in enumerate(matrix[:25]):
            if any(needle in cell.strip().lower() for cell in r):
                found = i
                break
        if found < 0:
            raise RuntimeError(f"XLSX header row containing {needle!r} not found")
        header_idx = found

    headers = [h.strip() for h in matrix[header_idx]]
    raw_rows: list[dict[str, Any]] = []
    for r in matrix[header_idx + 1 :]:
        if not any(cell.strip() for cell in r):
            continue
        row_dict: dict[str, Any] = {}
        for i, h in enumerate(headers):
            if h:
                row_dict[h] = r[i] if i < len(r) else ""
        raw_rows.append(row_dict)

    records, fields = _apply_row_transforms(raw_rows, dataset)
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=res.etag,
        upstream_last_modified=res.last_modified,
        note=f"XLSX resource: {xlsx_url}",
    )


def _harvest_statcan_csv_zip(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    res = fetch_bytes_quarantined(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching StatCan ZIP {dataset['upstream_url']}")
    min_ref = str(dataset.get("min_ref_date") or "").strip()
    filter_eq: dict[str, str] = {
        str(k).strip(): str(v).strip() for k, v in (dataset.get("filter_equals") or {}).items()
    }
    filter_in: dict[str, set[str]] = {
        str(k).strip(): {str(x).strip() for x in vals}
        for k, vals in (dataset.get("filter_in") or {}).items()
    }
    metric_col = str(dataset.get("metric_col") or "").strip()
    strip_geo = bool(dataset.get("strip_geo_code", False))

    records: list[dict[str, Any]] = []
    with zipfile.ZipFile(io.BytesIO(res.body)) as zf:
        csv_names = [
            n for n in zf.namelist()
            if n.lower().endswith(".csv") and "metadata" not in n.lower()
        ]
        if not csv_names:
            raise RuntimeError("StatCan ZIP contains no data CSV member")
        with zf.open(csv_names[0]) as stream:
            reader = csv.DictReader(io.TextIOWrapper(stream, encoding="utf-8-sig", errors="replace"))
            for row in reader:
                if not isinstance(row, dict):
                    continue
                ref = str(row.get("REF_DATE") or "").strip()
                if min_ref and ref < min_ref:
                    continue
                skip = False
                for fk, fval in filter_eq.items():
                    if str(row.get(fk) or "").strip() != fval:
                        skip = True
                        break
                if skip:
                    continue
                for fk, allowed in filter_in.items():
                    if str(row.get(fk) or "").strip() not in allowed:
                        skip = True
                        break
                if skip:
                    continue
                val = _parse_number(row.get("VALUE"))
                if val is None:
                    continue
                geo = strip_html(str(row.get("GEO") or "").strip(), max_len=120)
                if strip_geo:
                    geo = re.sub(r"\s*\[\d+\]\s*$", "", geo)
                rec: dict[str, Any] = {"ref_date": ref, "geo": geo}
                if metric_col:
                    rec["metric"] = strip_html(str(row.get(metric_col) or "").strip(), max_len=80)
                rec["uom"] = strip_html(str(row.get("UOM") or "").strip(), max_len=48)
                rec["value"] = val
                records.append(rec)

    sort_by = str(dataset.get("sort_by") or "ref_date")
    sort_desc = bool(dataset.get("sort_desc", True))
    if sort_by == "ref_date" and sort_desc:
        records.sort(key=lambda r: (str(r.get("geo") or ""), str(r.get("metric") or "")))
        records.sort(key=lambda r: str(r.get("ref_date") or ""), reverse=True)
    elif sort_by == "value":
        records.sort(key=lambda r: float(r.get("value") or 0.0), reverse=sort_desc)
    else:
        records.sort(key=lambda r: str(r.get(sort_by) or ""), reverse=sort_desc)

    limit = int(dataset.get("max_records", 450))
    records = records[:limit]
    fields = [{"name": "ref_date", "type": "string"}, {"name": "geo", "type": "string"}]
    if metric_col:
        fields.append({"name": "metric", "type": "string"})
    fields.extend([{"name": "uom", "type": "string"}, {"name": "value", "type": "number"}])
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=res.etag,
        upstream_last_modified=res.last_modified,
    )


def _harvest_ckan_ocds_json(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    res_obj = (payload or {}).get("result") or {}
    pkgs = res_obj.get("results") if isinstance(res_obj.get("results"), list) else [res_obj]
    needle = str(dataset.get("resource_match") or "").lower()
    json_url = ""
    for pkg in pkgs:
        if not isinstance(pkg, dict):
            continue
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            if str(r.get("format") or "").strip().upper() != "JSON":
                continue
            cand = str(r.get("url") or "").strip()
            name_low = str(r.get("name") or "").lower()
            if cand and (not needle or needle in name_low or needle in cand.lower()):
                json_url = cand
                break
        if json_url:
            break
    if not json_url:
        raise RuntimeError(f"No matching OCDS JSON resource ({needle or 'JSON'}) found in CKAN response")
    if json_url.startswith("/"):
        json_url = urllib.parse.urljoin(dataset["upstream_url"], json_url)
    validate_public_https_url(json_url, allowed_hosts=dataset["allowed_hosts"], label="ocds_json_url")
    data, etag, last_mod = _fetch_json(
        json_url,
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    releases = (data or {}).get("releases") or [] if isinstance(data, dict) else []
    records: list[dict[str, Any]] = []
    for rel in releases:
        if not isinstance(rel, dict):
            continue
        awards = [a for a in (rel.get("awards") or []) if isinstance(a, dict)]
        best_amt: float | None = None
        best_supplier = ""
        for aw in awards:
            amt = _parse_number((aw.get("value") or {}).get("amount"))
            if amt is not None and (best_amt is None or float(amt) > best_amt):
                best_amt = float(amt)
                sup_list = aw.get("suppliers") or []
                if sup_list and isinstance(sup_list[0], dict):
                    best_supplier = strip_html(str(sup_list[0].get("name") or "").strip(), max_len=140)
        if best_amt is None or best_amt <= 0:
            continue
        buyer_name = strip_html(str((rel.get("buyer") or {}).get("name") or "").strip(), max_len=140)
        title = strip_html(str((rel.get("tender") or {}).get("title") or "").strip(), max_len=180)
        tags = rel.get("tag") or []
        tag_str = ", ".join(strip_html(str(t), max_len=40) for t in tags[:3]) if isinstance(tags, list) else ""
        records.append(
            {
                "ocid": strip_html(str(rel.get("ocid") or "").strip(), max_len=48),
                "date": str(rel.get("date") or "")[:10],
                "buyer": buyer_name,
                "supplier": best_supplier or "Unspecified",
                "title": title,
                "tag": tag_str,
                "amount_cad": round(best_amt, 2),
            }
        )
    records.sort(key=lambda r: float(r.get("amount_cad") or 0.0), reverse=True)
    limit = int(dataset.get("max_records", 250))
    records = records[:limit]
    fields = [
        {"name": "ocid", "type": "string"},
        {"name": "date", "type": "string"},
        {"name": "buyer", "type": "string"},
        {"name": "supplier", "type": "string"},
        {"name": "title", "type": "string"},
        {"name": "tag", "type": "string"},
        {"name": "amount_cad", "type": "number"},
    ]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=etag,
        upstream_last_modified=last_mod,
        note=f"OCDS resource: {json_url}",
    )


_NCDB_SEVERITY = {
    "1": "Fatal",
    "2": "Injury",
}

_NCDB_WEATHER = {
    "1": "Clear",
    "2": "Cloudy",
    "3": "Rain",
    "4": "Snow",
    "5": "Freezing Rain / Hail",
    "6": "Fog / Low Visibility",
    "7": "Strong Wind",
}


def _harvest_on_pssd_aggregate(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    pkgs = ((payload or {}).get("result") or {}).get("results") or []
    candidates: list[tuple[int, str]] = []
    for pkg in pkgs:
        if not isinstance(pkg, dict):
            continue
        title = str(pkg.get("title") or "")
        if "salary disclosure" not in title.lower():
            continue
        m_yr = re.search(r"\b(20\d{2})\b", title)
        if not m_yr:
            continue
        yr = int(m_yr.group(1))
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            if str(r.get("format") or "").strip().upper() != "CSV":
                continue
            u = str(r.get("url") or "").strip()
            ulow = u.lower()
            if not u or "addendum" in ulow or "no-sal" in ulow:
                continue
            if "en-" in ulow or "en_" in ulow or "/en" in ulow:
                candidates.append((yr, u))
                break
    if not candidates:
        raise RuntimeError("No Ontario Public Sector Salary Disclosure CSV resources found")
    candidates.sort(key=lambda x: x[0], reverse=True)

    chosen_res = None
    chosen_url = ""
    chosen_yr = 0
    last_err: Exception | None = None
    for yr, raw_url in candidates[:4]:
        cand_url = urllib.parse.urljoin(dataset["upstream_url"], raw_url)
        try:
            validate_public_https_url(cand_url, allowed_hosts=dataset["allowed_hosts"], label="on_pssd_csv_url")
            res = fetch_bytes_quarantined(
                cand_url,
                dataset["allowed_hosts"],
                max_bytes=int(dataset["max_bytes"]),
                opener=opener,
            )
            if res.status == 200 and res.body:
                chosen_res = res
                chosen_url = cand_url
                chosen_yr = yr
                break
            last_err = RuntimeError(f"HTTP {res.status} fetching {cand_url}")
        except Exception as exc:  # noqa: BLE001
            last_err = exc
    if chosen_res is None:
        raise RuntimeError(f"All Ontario PSSD CSV candidates failed: {last_err}")

    # Strictly aggregate by (year, sector, employer) — drop individual names & job titles (G8)
    buckets: dict[tuple[int, str, str], dict[str, Any]] = {}
    text = chosen_res.body.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        if not isinstance(row, dict):
            continue
        lk = {str(k).strip().lower(): v for k, v in row.items() if k is not None}
        sector = strip_html(str(lk.get("sector") or "Unspecified").strip(), max_len=80)
        employer = strip_html(str(lk.get("employer") or "Unspecified").strip(), max_len=140)
        yr_num = _parse_number(lk.get("year"))
        yr_val = int(yr_num) if yr_num is not None else chosen_yr
        sal = float(_parse_number(lk.get("salary") or lk.get("salary paid")) or 0.0)
        ben = float(_parse_number(lk.get("benefits") or lk.get("taxable benefits")) or 0.0)
        if sal <= 0:
            continue
        key = (yr_val, sector, employer)
        b = buckets.get(key)
        if b is None:
            buckets[key] = {
                "count": 1,
                "total_sal": sal,
                "max_sal": sal,
                "total_ben": ben,
            }
        else:
            b["count"] += 1
            b["total_sal"] += sal
            b["total_ben"] += ben
            if sal > b["max_sal"]:
                b["max_sal"] = sal

    records: list[dict[str, Any]] = []
    for (yr_val, sector, employer), b in buckets.items():
        cnt = int(b["count"])
        tot_s = round(float(b["total_sal"]), 2)
        records.append(
            {
                "year": yr_val,
                "sector": sector,
                "employer": employer,
                "disclosed_count": cnt,
                "total_salary_cad": tot_s,
                "avg_salary_cad": round(tot_s / cnt, 2) if cnt else 0.0,
                "max_salary_cad": round(float(b["max_sal"]), 2),
                "total_benefits_cad": round(float(b["total_ben"]), 2),
            }
        )
    records.sort(key=lambda r: float(r["total_salary_cad"]), reverse=True)
    limit = int(dataset.get("max_records", 250))
    records = records[:limit]
    fields = [
        {"name": "year", "type": "number"},
        {"name": "sector", "type": "string"},
        {"name": "employer", "type": "string"},
        {"name": "disclosed_count", "type": "number"},
        {"name": "total_salary_cad", "type": "number"},
        {"name": "avg_salary_cad", "type": "number"},
        {"name": "max_salary_cad", "type": "number"},
        {"name": "total_benefits_cad", "type": "number"},
    ]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=chosen_res.etag,
        upstream_last_modified=chosen_res.last_modified,
        note=f"Aggregated year {chosen_yr} from {chosen_url}",
    )


def _harvest_tc_ncdb_rollup(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    payload, _, _ = _fetch_json(
        dataset["upstream_url"],
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    pkgs = ((payload or {}).get("result") or {}).get("results") or []
    candidates: list[tuple[int, str]] = []
    for pkg in pkgs:
        if not isinstance(pkg, dict):
            continue
        for r in pkg.get("resources") or []:
            if not isinstance(r, dict):
                continue
            if str(r.get("format") or "").strip().upper() != "CSV":
                continue
            u = str(r.get("url") or "").strip()
            name = str(r.get("name") or "")
            m_yr = re.search(r"\((20\d{2})\)", name)
            if u and m_yr:
                candidates.append((int(m_yr.group(1)), u))
    if not candidates:
        raise RuntimeError("No annual Transport Canada NCDB CSV resources found")
    candidates.sort(key=lambda x: x[0], reverse=True)
    chosen_yr, raw_url = candidates[0]
    csv_url = urllib.parse.urljoin("https://open.canada.ca", raw_url)
    validate_public_https_url(csv_url, allowed_hosts=dataset["allowed_hosts"], label="ncdb_csv_url")
    res = fetch_bytes_quarantined(
        csv_url,
        dataset["allowed_hosts"],
        max_bytes=int(dataset["max_bytes"]),
        opener=opener,
    )
    if res.status != 200:
        raise RuntimeError(f"HTTP {res.status} fetching NCDB CSV {csv_url}")

    # Support both EN (C_YEAR/C_MNTH/C_SEV/C_WTHR/C_CASE) and FR (C_ANNÉE/C_MOIS/C_GRAVITÉ/C_MÉTÉO/C_CAS), including CP1252/Latin-1 bytes
    try:
        text = res.body.decode("utf-8-sig")
    except UnicodeDecodeError:
        text = res.body.decode("cp1252", errors="replace")

    def _ascii_upper(s: str) -> str:
        import unicodedata
        return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii").strip().upper()

    buckets: dict[tuple[int, str, str, str], dict[str, Any]] = {}
    reader = csv.DictReader(io.StringIO(text))
    for row in reader:
        if not isinstance(row, dict):
            continue
        lk = {_ascii_upper(str(k)): str(v or "").strip() for k, v in row.items() if k is not None}
        yr_raw = lk.get("C_YEAR") or lk.get("C_ANNEE") or str(chosen_yr)
        yr_val = int(yr_raw) if yr_raw.isdigit() else chosen_yr
        mnth_raw = lk.get("C_MNTH") or lk.get("C_MOIS") or "UU"
        mnth = mnth_raw.zfill(2) if mnth_raw.isdigit() else "Unknown"
        sev_raw = lk.get("C_SEV") or lk.get("C_GRAVITE") or ""
        sev = _NCDB_SEVERITY.get(sev_raw, "Other")
        wthr_raw = lk.get("C_WTHR") or lk.get("C_METEO") or ""
        wthr = _NCDB_WEATHER.get(wthr_raw, "Other / Unspecified")
        case_id = lk.get("C_CASE") or lk.get("C_CAS") or ""
        p_isev = lk.get("P_ISEV") or ""

        key = (yr_val, mnth, sev, wthr)
        b = buckets.get(key)
        if b is None:
            b = {"cases": set(), "persons": 0, "fatal_inj": 0}
            buckets[key] = b
        if case_id:
            b["cases"].add(case_id)
        b["persons"] += 1
        if p_isev == "3":
            b["fatal_inj"] += 1

    records: list[dict[str, Any]] = []
    for (yr_val, mnth, sev, wthr), b in buckets.items():
        records.append(
            {
                "year": yr_val,
                "month": mnth,
                "severity": sev,
                "weather": wthr,
                "collisions": len(b["cases"]) if b["cases"] else int(b["persons"]),
                "persons_involved": int(b["persons"]),
                "fatal_injuries": int(b["fatal_inj"]),
            }
        )
    records.sort(key=lambda r: (-int(r["year"]), str(r["month"]), -int(r["collisions"])))
    limit = int(dataset.get("max_records", 400))
    records = records[:limit]
    fields = [
        {"name": "year", "type": "number"},
        {"name": "month", "type": "string"},
        {"name": "severity", "type": "string"},
        {"name": "weather", "type": "string"},
        {"name": "collisions", "type": "number"},
        {"name": "persons_involved", "type": "number"},
        {"name": "fatal_injuries", "type": "number"},
    ]
    return HarvestResult(
        records=records,
        fields=fields,
        upstream_etag=res.etag,
        upstream_last_modified=res.last_modified,
        note=f"NCDB {chosen_yr} rollup from {csv_url}",
    )


_HARVESTER_MAP: dict[
    str, Callable[[dict[str, Any], urllib.request.OpenerDirector | None], HarvestResult]
] = {
    "ckan_search": _harvest_ckan_search,
    "ckan_csv": _harvest_ckan_csv,
    "ckan_package_show": _harvest_ckan_package_show,
    "ckan_datastore": _harvest_ckan_datastore,
    "ckan_json_resource": _harvest_ckan_json_resource,
    "ckan_xlsx_latest": _harvest_ckan_xlsx_latest,
    "ckan_ocds_json": _harvest_ckan_ocds_json,
    "statcan_csv_zip": _harvest_statcan_csv_zip,
    "on_pssd_aggregate": _harvest_on_pssd_aggregate,
    "tc_ncdb_rollup": _harvest_tc_ncdb_rollup,
    "direct_csv": _harvest_direct_csv,
    "hoc_mp_expenses": _harvest_hoc_mp_expenses,
    "ircc_tsv_rollup": _harvest_ircc_tsv_rollup,
    "boc_rpaa": _harvest_boc_rpaa,
    "boc_valet": _harvest_boc_valet,
    "bc_orgbook": _harvest_bc_orgbook,
    "parl_legisinfo": _harvest_parl_legisinfo,
    "justice_xml": _harvest_justice_xml,
    "recalls_feed": _harvest_recalls_feed,
    "statcan_wds": _harvest_statcan_wds,
    "ogc_features": _harvest_ogc_features,
    "socrata_catalog": _harvest_socrata_catalog,
    "socrata_rows": _harvest_socrata_rows,
    "opendatasoft_catalog": _harvest_opendatasoft_catalog,
    "opendatasoft_records": _harvest_opendatasoft_records,
    "dcat_catalog": _harvest_dcat_catalog,
}


def harvest_dataset(
    dataset: dict[str, Any],
    opener: urllib.request.OpenerDirector | None = None,
) -> HarvestResult:
    """Dispatch to the configured harvester and ensure clean plain-text outputs."""
    kind = str(dataset.get("harvester") or "")
    fn = _HARVESTER_MAP.get(kind)
    if fn is None:
        raise QuarantineError(f"Unsupported harvester {kind!r} for {dataset.get('dataset_id')}")
    return fn(dataset, opener)


def records_to_csv_bytes(records: list[dict[str, Any]], fields: list[dict[str, str]]) -> bytes:
    """Serialize normalized records into BOM-free UTF-8 LF CSV bytes."""
    names = [f["name"] for f in fields]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=names, extrasaction="ignore", lineterminator="\n")
    writer.writeheader()
    for row in records:
        writer.writerow({k: "" if row.get(k) is None else row.get(k) for k in names})
    return buf.getvalue().encode("utf-8")


def redact_uuids(text: str) -> str:
    """Helper for catalog notes so committed summaries never leak raw UUIDs."""
    return _UUID_RE.sub("[id]", text)
