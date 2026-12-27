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
    if not chosen_id:
        raise RuntimeError("No datastore_active resource found in CKAN response")

    base = str(dataset["upstream_url"]).split("/api/3/action/", 1)[0]
    limit = int(dataset.get("max_records", 150))
    ds_url = f"{base}/api/3/action/datastore_search?resource_id={urllib.parse.quote(chosen_id)}&limit={limit}"
    validate_public_https_url(ds_url, allowed_hosts=dataset["allowed_hosts"], label="datastore_url")
    ds_payload, etag, last_mod = _fetch_json(
        ds_url,
        dataset["allowed_hosts"],
        int(dataset["max_bytes"]),
        opener=opener,
    )
    raw_rows = ((ds_payload or {}).get("result") or {}).get("records") or []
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


_HARVESTER_MAP: dict[
    str, Callable[[dict[str, Any], urllib.request.OpenerDirector | None], HarvestResult]
] = {
    "ckan_search": _harvest_ckan_search,
    "ckan_csv": _harvest_ckan_csv,
    "ckan_package_show": _harvest_ckan_package_show,
    "ckan_datastore": _harvest_ckan_datastore,
    "ckan_json_resource": _harvest_ckan_json_resource,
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
