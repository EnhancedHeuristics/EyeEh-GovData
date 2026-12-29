#!/usr/bin/env python3
"""Generate pre-computed static intelligence indexes for EyeEh GovData."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import re
import statistics
from typing import Any
import unicodedata
import urllib.parse

from scripts.lib.change_tracker import update_change_artifacts
from scripts.lib.normalize import canonical_json_bytes

_JUR_CODE_MAP = {
    "canada": "CA",
    "british columbia": "BC",
    "alberta": "AB",
    "saskatchewan": "SK",
    "manitoba": "MB",
    "ontario": "ON",
    "quebec": "QC",
    "new brunswick": "NB",
    "nova scotia": "NS",
    "prince edward island": "PE",
    "newfoundland and labrador": "NL",
    "yukon": "YT",
    "northwest territories": "NT",
    "nunavut": "NU",
}

_JUR_NAMES = {
    "CA": ("Canada", "Canada"),
    "BC": ("British Columbia", "Colombie-Britannique"),
    "AB": ("Alberta", "Alberta"),
    "SK": ("Saskatchewan", "Saskatchewan"),
    "MB": ("Manitoba", "Manitoba"),
    "ON": ("Ontario", "Ontario"),
    "QC": ("Québec", "Québec"),
    "NB": ("New Brunswick", "Nouveau-Brunswick"),
    "NS": ("Nova Scotia", "Nouvelle-Écosse"),
    "PE": ("Prince Edward Island", "Île-du-Prince-Édouard"),
    "NL": ("Newfoundland and Labrador", "Terre-Neuve-et-Labrador"),
    "YT": ("Yukon", "Yukon"),
    "NT": ("Northwest Territories", "Territoires du Nord-Ouest"),
    "NU": ("Nunavut", "Nunavut"),
}

_JUR_ORDER = ("CA", "BC", "AB", "SK", "MB", "ON", "QC", "NB", "NS", "PE", "NL", "YT", "NT", "NU")

_APOSTROPHE_RE = re.compile(r"[\u2018\u2019\u02bc']")
_HONORIFIC_RE = re.compile(r"^(?:(?:right\s+hon\.?|rt\.?\s*hon\.?|hon\.?|dr\.?)\s+)+", re.IGNORECASE)
_DASH_RE = re.compile(r"[\u2010-\u2015\u2212]+")
_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")

CADENCE_SLA_HOURS: dict[str, int] = {
    "daily": 120,  # 5 days absorbs 3-4 day statutory holiday weekends when content is unchanged
    "weekly": 14 * 24,
    "monthly": 62 * 24,
}


def _norm_key(text: str) -> str:
    """Normalize names and riding titles consistently across ASCII/Unicode punctuation."""
    s = _APOSTROPHE_RE.sub("", str(text or ""))
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode("ascii")
    s = _DASH_RE.sub("-", s).lower()
    return _NON_ALNUM_RE.sub(" ", s).strip()


def _norm_person_name(text: str) -> str:
    """Normalize a person's name after stripping parliamentary honorific prefixes."""
    stripped = _HONORIFIC_RE.sub("", str(text or "").strip())
    return _norm_key(stripped)


def _parse_iso_utc(raw: str | None) -> datetime | None:
    text = str(raw or "").strip()
    if not text:
        return None
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def _load_staged_records(out_dir: Path, dataset_id: str) -> tuple[list[dict[str, Any]], str]:
    path = out_dir / "v1" / "datasets" / dataset_id / "latest.json"
    if not path.is_file():
        return [], ""
    data = json.loads(path.read_text(encoding="utf-8"))
    recs = data.get("records") if isinstance(data, dict) else []
    return (recs if isinstance(recs, list) else []), str(data.get("mirrored_at") or "")


def _load_charity_names_by_bn(out_dir: Path) -> dict[str, str]:
    char_id, _ = _load_staged_records(out_dir, "ca-cra-charities")
    out: dict[str, str] = {}
    for c in char_id:
        bn = str(c.get("BN") or c.get("bn") or "").strip()
        name = str(c.get("Legal Name") or c.get("legal_name") or c.get("Account Name") or "").strip()
        if bn and name:
            out[bn] = name
    return out


def build_parliament_dossiers(out_dir: Path, generated_at: str) -> dict[str, Any]:
    members_rows, members_ts = _load_staged_records(out_dir, "ca-hoc-members")
    exp_rows, exp_ts = _load_staged_records(out_dir, "ca-hoc-mp-expenses")
    bills_rows, _ = _load_staged_records(out_dir, "ca-parl-bills")
    votes_rows, _ = _load_staged_records(out_dir, "ca-hoc-votes")

    exp_by_name_const: dict[tuple[str, str], dict[str, Any]] = {}
    exp_by_name_map: dict[str, dict[str, dict[str, Any]]] = {}
    period = ""
    for e in exp_rows:
        if not period and e.get("period"):
            period = str(e["period"])
        nk = _norm_person_name(str(e.get("name") or ""))
        ck = _norm_key(str(e.get("constituency") or ""))
        if not nk or nk == "vacant":
            continue
        cur_tot = float(e.get("total_cad") or 0.0)
        if ck:
            prev_nc = exp_by_name_const.get((nk, ck))
            if prev_nc is None or cur_tot > float(prev_nc.get("total_cad") or 0.0):
                exp_by_name_const[(nk, ck)] = e
        by_const = exp_by_name_map.setdefault(nk, {})
        prev_c = by_const.get(ck)
        if prev_c is None or cur_tot > float(prev_c.get("total_cad") or 0.0):
            by_const[ck] = e

    members: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    for m in members_rows:
        pid = str(m.get("person_id") or "")
        if pid and pid in seen_ids:
            continue
        if pid:
            seen_ids.add(pid)
        first = str(m.get("first_name") or "").strip()
        last = str(m.get("last_name") or "").strip()
        full_name = f"{first} {last}".strip() or last or first
        const = str(m.get("constituency") or "").strip()
        prov = str(m.get("province") or "").strip()
        party = str(m.get("party") or "").strip() or "Independent"
        nk = _norm_person_name(full_name)
        ck = _norm_key(const)
        # Strict match: (norm_name, norm_const) first, then unique norm_name; NEVER constituency-only fallback
        exp = exp_by_name_const.get((nk, ck))
        if exp is None:
            name_candidates = exp_by_name_map.get(nk) or {}
            if len(name_candidates) == 1:
                exp = next(iter(name_candidates.values()))
        entry: dict[str, Any] = {
            "person_id": pid,
            "name": full_name,
            "constituency": const,
            "province": prov,
            "party": party,
            "start_date": str(m.get("start_date") or "")[:10],
            "salaries_cad": float(exp.get("salaries_cad") or 0.0) if exp else None,
            "travel_cad": float(exp.get("travel_cad") or 0.0) if exp else None,
            "hospitality_cad": float(exp.get("hospitality_cad") or 0.0) if exp else None,
            "contracts_cad": float(exp.get("contracts_cad") or 0.0) if exp else None,
            "total_cad": float(exp.get("total_cad") or 0.0) if exp else None,
            "period": str(exp.get("period") or period) if exp else period,
            "vs_national_median_pct": None,
        }
        members.append(entry)

    spend_vals = [float(x["total_cad"]) for x in members if x["total_cad"] is not None and x["total_cad"] > 0]
    median_spend = round(float(statistics.median(spend_vals)), 2) if spend_vals else 0.0
    mean_spend = round(float(statistics.mean(spend_vals)), 2) if spend_vals else 0.0
    total_spend = round(sum(spend_vals), 2)

    for x in members:
        if x["total_cad"] is not None and median_spend > 0:
            x["vs_national_median_pct"] = round(((float(x["total_cad"]) - median_spend) / median_spend) * 100.0, 1)

    members.sort(key=lambda r: (-(r["total_cad"] if r["total_cad"] is not None else -1.0), r["name"]))

    party_map: dict[str, dict[str, Any]] = {}
    prov_map: dict[str, dict[str, Any]] = {}
    for x in members:
        p = x["party"]
        pb = party_map.setdefault(p, {"party": p, "seats": 0, "total_spend_cad": 0.0, "_spend_n": 0})
        pb["seats"] += 1
        if x["total_cad"] is not None and x["total_cad"] > 0:
            pb["total_spend_cad"] += float(x["total_cad"])
            pb["_spend_n"] += 1

        pr = x["province"] or "Unknown"
        prb = prov_map.setdefault(pr, {"province": pr, "seats": 0, "total_spend_cad": 0.0})
        prb["seats"] += 1
        if x["total_cad"] is not None:
            prb["total_spend_cad"] += float(x["total_cad"])

    party_seats = []
    for pb in party_map.values():
        n = int(pb.pop("_spend_n"))
        tot = round(float(pb["total_spend_cad"]), 2)
        pb["total_spend_cad"] = tot
        pb["avg_spend_cad"] = round(tot / n, 2) if n > 0 else 0.0
        party_seats.append(pb)
    party_seats.sort(key=lambda r: (-r["seats"], r["party"]))

    province_seats = []
    for prb in prov_map.values():
        prb["total_spend_cad"] = round(float(prb["total_spend_cad"]), 2)
        province_seats.append(prb)
    province_seats.sort(key=lambda r: (-r["seats"], r["province"]))

    recent_bills = sorted(
        bills_rows,
        key=lambda b: str(b.get("latest_activity") or ""),
        reverse=True,
    )[:30]

    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "sources_mirrored_at": {"members": members_ts, "expenses": exp_ts},
        "summary": {
            "total_mps": len(members),
            "mps_with_expenses": len(spend_vals),
            "expense_period": period,
            "total_quarterly_spend_cad": total_spend,
            "mean_mp_spend_cad": mean_spend,
            "median_mp_spend_cad": median_spend,
            "active_bills_count": len(bills_rows),
            "recorded_votes_count": len(votes_rows),
        },
        "party_seats": party_seats,
        "province_seats": province_seats,
        "members": members,
        "recent_votes": votes_rows[:40],
        "recent_bills": recent_bills,
    }


def build_immigration_summary(out_dir: Path, generated_at: str) -> dict[str, Any]:
    pr_prov, _ = _load_staged_records(out_dir, "ca-ircc-pr-province")
    pr_citz, _ = _load_staged_records(out_dir, "ca-ircc-pr-citizenship")
    study_citz, _ = _load_staged_records(out_dir, "ca-ircc-study-permits")
    work_imp, _ = _load_staged_records(out_dir, "ca-ircc-work-permits")
    asylum, _ = _load_staged_records(out_dir, "ca-ircc-asylum-claims")
    lmia_rows, lmia_ts = _load_staged_records(out_dir, "ca-esdc-lmia-positive")

    def _sum_by_year(rows: list[dict[str, Any]]) -> dict[int, int]:
        out: dict[int, int] = {}
        for r in rows:
            yr = r.get("year")
            tot = r.get("total")
            if isinstance(yr, (int, float)) and isinstance(tot, (int, float)):
                yi = int(yr)
                out[yi] = out.get(yi, 0) + int(round(tot))
        return out

    pr_yr = _sum_by_year(pr_prov)
    study_yr = _sum_by_year(study_citz)
    work_yr = _sum_by_year(work_imp)
    asylum_yr = _sum_by_year(asylum)
    all_years = sorted(set(pr_yr) | set(study_yr) | set(work_yr) | set(asylum_yr))
    annual_series = [
        {
            "year": y,
            "pr_total": pr_yr.get(y, 0),
            "study_permits_total": study_yr.get(y, 0),
            "work_permits_total": work_yr.get(y, 0),
            "asylum_claims_total": asylum_yr.get(y, 0),
        }
        for y in all_years
    ]

    latest_yr = max(all_years) if all_years else 0
    pr_latest_yr = max(pr_yr.keys()) if pr_yr else latest_yr
    study_latest_yr = max(study_yr.keys()) if study_yr else latest_yr
    asylum_latest_yr = max(asylum_yr.keys()) if asylum_yr else latest_yr
    work_latest_yr = max(work_yr.keys()) if work_yr else latest_yr

    def _group_latest(rows: list[dict[str, Any]], year: int, key: str, limit: int = 15) -> list[dict[str, Any]]:
        buckets: dict[str, int] = {}
        for r in rows:
            if r.get("year") != year:
                continue
            label = str(r.get(key) or "Unspecified")
            buckets[label] = buckets.get(label, 0) + int(round(float(r.get("total") or 0)))
        pairs = [{"label": k, "total": v} for k, v in buckets.items()]
        pairs.sort(key=lambda x: (-x["total"], x["label"]))
        return pairs[:limit]

    lmia_prov_map: dict[str, int] = {}
    lmia_stream_map: dict[str, int] = {}
    lmia_pos_sum = 0
    for r in lmia_rows:
        pos = int(round(float(r.get("approved_positions") or 0)))
        lmia_pos_sum += pos
        pr = str(r.get("province") or "Unspecified")
        st = str(r.get("program_stream") or "Unspecified")
        lmia_prov_map[pr] = lmia_prov_map.get(pr, 0) + pos
        lmia_stream_map[st] = lmia_stream_map.get(st, 0) + pos

    lmia_by_province = sorted(
        [{"label": k, "total": v} for k, v in lmia_prov_map.items()],
        key=lambda x: -x["total"],
    )
    lmia_by_stream = sorted(
        [{"label": k, "total": v} for k, v in lmia_stream_map.items()],
        key=lambda x: -x["total"],
    )

    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "lmia_mirrored_at": lmia_ts,
        "latest_year": {
            "pr_year": pr_latest_yr,
            "pr_total": pr_yr.get(pr_latest_yr, 0),
            "study_year": study_latest_yr,
            "study_permits_total": study_yr.get(study_latest_yr, 0),
            "work_year": work_latest_yr,
            "work_permits_total": work_yr.get(work_latest_yr, 0),
            "asylum_year": asylum_latest_yr,
            "asylum_claims_total": asylum_yr.get(asylum_latest_yr, 0),
            "lmia_top_employers_count": len(lmia_rows),
            "lmia_approved_positions_sum": lmia_pos_sum,
        },
        "annual_series": annual_series,
        "pr_by_province": _group_latest(pr_prov, pr_latest_yr, "province", 14),
        "pr_by_category": _group_latest(pr_prov, pr_latest_yr, "category", 10),
        "top_pr_countries": _group_latest(pr_citz, pr_latest_yr, "country", 15),
        "top_study_countries": _group_latest(study_citz, study_latest_yr, "country", 15),
        "asylum_by_office": _group_latest(asylum, asylum_latest_yr, "office_type", 10),
        "lmia_by_province": lmia_by_province[:14],
        "lmia_by_stream": lmia_by_stream[:10],
        "top_lmia_employers": lmia_rows[:100],
    }


def build_search_index(
    out_dir: Path,
    catalog_items: list[dict[str, Any]],
    parl: dict[str, Any],
    imm: dict[str, Any],
    generated_at: str,
) -> dict[str, Any]:
    items: list[dict[str, str]] = []

    for ds in catalog_items:
        did = str(ds.get("dataset_id") or "")
        items.append(
            {
                "kind": "dataset",
                "domain": str(ds.get("domain") or ""),
                "title": str(ds.get("title_en") or did),
                "subtitle": f"{ds.get('domain', '')} · {ds.get('record_count', 0)} rows · {ds.get('license_id', '')}",
                "jur": str(ds.get("jurisdiction") or "CA"),
                "href": f"/explore/?dataset={urllib.parse.quote(did, safe='')}",
            }
        )

    for m in parl.get("members") or []:
        const = str(m.get("constituency") or "")
        q = urllib.parse.quote(const, safe="")
        items.append(
            {
                "kind": "mp",
                "domain": "legislation",
                "title": str(m.get("name") or ""),
                "subtitle": f"{const} ({m.get('province', '')}) · {m.get('party', '')}",
                "jur": "CA",
                "href": f"/parliament/?q={q}",
            }
        )

    bills_rows, _ = _load_staged_records(out_dir, "ca-parl-bills")
    for b in bills_rows[:150]:
        num = str(b.get("bill_number") or "")
        title = str(b.get("title") or "")
        if num or title:
            items.append(
                {
                    "kind": "bill",
                    "domain": "legislation",
                    "title": f"{num} — {title}" if num else title,
                    "subtitle": f"{b.get('status', '')} · {b.get('chamber', '')}".strip(" ·"),
                    "jur": "CA",
                    "href": "/explore/?dataset=ca-parl-bills",
                }
            )

    lmia_rows, _ = _load_staged_records(out_dir, "ca-esdc-lmia-positive")
    seen_lmia: set[str] = set()
    for r in lmia_rows[:150]:
        emp = str(r.get("employer") or "").strip()
        if not emp or emp.lower() in seen_lmia:
            continue
        seen_lmia.add(emp.lower())
        q = urllib.parse.quote(emp, safe="")
        items.append(
            {
                "kind": "lmia_employer",
                "domain": "economy-stats",
                "title": emp,
                "subtitle": f"{r.get('province', '')} · {r.get('program_stream', '')} · {r.get('approved_positions', '')} pos.",
                "jur": "CA",
                "href": f"/immigration/?q={q}",
            }
        )

    seen_rec: set[str] = set()
    ab_grants, _ = _load_staged_records(out_dir, "ab-grant-payments")
    for r in ab_grants[:80]:
        rec = str(r.get("recipient") or "").strip()
        if not rec or rec.lower() in seen_rec:
            continue
        seen_rec.add(rec.lower())
        items.append(
            {
                "kind": "recipient",
                "domain": "spending",
                "title": rec,
                "subtitle": f"AB Grant · {r.get('ministry', '')}",
                "jur": "AB",
                "href": "/explore/?dataset=ab-grant-payments",
            }
        )

    fed_contracts, _ = _load_staged_records(out_dir, "ca-proactive-contracts")
    for r in fed_contracts[:70]:
        ven = str(r.get("vendor_name") or "").strip()
        if not ven or ven.lower() in seen_rec:
            continue
        seen_rec.add(ven.lower())
        items.append(
            {
                "kind": "recipient",
                "domain": "spending",
                "title": ven,
                "subtitle": f"Federal Contract · {r.get('owner_org_title', '')}",
                "jur": "CA",
                "href": "/explore/?dataset=ca-proactive-contracts",
            }
        )

    char_fin, _ = _load_staged_records(out_dir, "ca-cra-charities-financial")
    name_by_bn = _load_charity_names_by_bn(out_dir)
    for r in char_fin[:100]:
        bn = str(r.get("bn") or "").strip()
        if not bn:
            continue
        label = str(r.get("legal_name") or "").strip() or name_by_bn.get(bn) or f"CRA Charity {bn}"
        items.append(
            {
                "kind": "charity",
                "domain": "registries",
                "title": label,
                "subtitle": f"BN {bn} · Rev {r.get('total_rev_cad') or '—'} CAD",
                "jur": "CA",
                "href": "/explore/?dataset=ca-cra-charities-financial",
            }
        )

    seao_rows, _ = _load_staged_records(out_dir, "qc-seao-contracts")
    for r in seao_rows[:60]:
        sup = str(r.get("supplier") or "").strip()
        if not sup or sup.lower() in seen_rec:
            continue
        seen_rec.add(sup.lower())
        items.append(
            {
                "kind": "recipient",
                "domain": "spending",
                "title": sup,
                "subtitle": f"QC SEAO · {r.get('buyer', '')}",
                "jur": "QC",
                "href": "/explore/?dataset=qc-seao-contracts",
            }
        )

    dept_rows, _ = _load_staged_records(out_dir, "ca-contracts-department-agg")
    seen_dept: set[str] = set()
    for r in dept_rows[:60]:
        dept = str(r.get("department") or "").strip()
        if not dept or dept.lower() in seen_dept:
            continue
        seen_dept.add(dept.lower())
        items.append(
            {
                "kind": "recipient",
                "domain": "spending",
                "title": dept,
                "subtitle": f"Federal Dept Rollup · {r.get('year', '')}",
                "jur": "CA",
                "href": "/explore/?dataset=ca-contracts-department-agg",
            }
        )

    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "count": len(items),
        "items": items,
    }


def build_audit_flags(
    out_dir: Path,
    catalog_items: list[dict[str, Any]],
    prev_catalog: dict[str, Any] | None,
    parl: dict[str, Any],
    generated_at: str,
) -> dict[str, Any]:
    changes: list[dict[str, Any]] = []
    prev_by_id = {
        str(d.get("dataset_id") or ""): d for d in ((prev_catalog or {}).get("datasets") or [])
    }
    for cur in catalog_items:
        did = str(cur.get("dataset_id") or "")
        if not did or cur.get("status") != "mirrored_live":
            continue
        prev = prev_by_id.get(did)
        prev_cnt = int(prev.get("record_count") or 0) if prev else 0
        new_cnt = int(cur.get("record_count") or 0)
        sha_changed = bool(prev) and str(prev.get("sha256_json") or "") != str(cur.get("sha256_json") or "")
        if (not prev) or sha_changed or prev_cnt != new_cnt:
            changes.append(
                {
                    "dataset_id": did,
                    "title_en": cur.get("title_en", did),
                    "prev_count": prev_cnt,
                    "new_count": new_cnt,
                    "delta": new_cnt - prev_cnt,
                    "change_type": "new" if not prev else ("row_count" if prev_cnt != new_cnt else "content_updated"),
                }
            )

    median_spend = float((parl.get("summary") or {}).get("median_mp_spend_cad") or 0.0)
    mp_outliers: list[dict[str, Any]] = []
    if median_spend > 0:
        for m in parl.get("members") or []:
            tot = m.get("total_cad")
            if tot is not None and float(tot) > 2.0 * median_spend:
                mp_outliers.append(
                    {
                        "name": m["name"],
                        "constituency": m["constituency"],
                        "province": m["province"],
                        "party": m["party"],
                        "total_cad": m["total_cad"],
                        "national_median_cad": median_spend,
                        "vs_median_pct": m["vs_national_median_pct"],
                        "period": m["period"],
                    }
                )

    char_fin, _ = _load_staged_records(out_dir, "ca-cra-charities-financial")
    name_by_bn = _load_charity_names_by_bn(out_dir)
    high_gov_charities: list[dict[str, Any]] = []
    for r in char_fin:
        gov_raw = r.get("total_gov_cad")
        if isinstance(gov_raw, (int, float)):
            gov = float(gov_raw)
        else:
            gov = sum(
                float(r.get(k))
                for k in ("fed_gov_cad", "prov_gov_cad", "muni_gov_cad")
                if isinstance(r.get(k), (int, float))
            )
        rev = r.get("total_rev_cad")
        if gov > 0 and isinstance(rev, (int, float)) and rev >= 1_000_000:
            bn = str(r.get("bn") or "").strip()
            legal_name = str(r.get("legal_name") or "").strip() or name_by_bn.get(bn) or ""
            ratio = round((gov / float(rev)) * 100.0, 1)
            high_gov_charities.append(
                {
                    "bn": bn,
                    "legal_name": legal_name,
                    "total_gov_cad": round(gov, 2),
                    "total_rev_cad": float(rev),
                    "gov_share_pct": ratio,
                    "fiscal_period_end": str(r.get("fiscal_period_end") or ""),
                }
            )
    high_gov_charities.sort(key=lambda x: (-x["total_gov_cad"], -x["gov_share_pct"]))

    freshness_flags: list[dict[str, str]] = []
    ref_dt = _parse_iso_utc(generated_at) or datetime.now(timezone.utc)
    recalls_rows, _ = _load_staged_records(out_dir, "ca-recalls-safety")
    if recalls_rows:
        latest_pub = max(str(r.get("published") or "") for r in recalls_rows)
        pub_dt = _parse_iso_utc(latest_pub[:10] + "T00:00:00Z") if len(latest_pub) >= 10 else None
        if pub_dt is not None:
            age_days = (ref_dt - pub_dt).total_seconds() / 86400.0
            status = "ok" if age_days <= 45 else "stale"
        else:
            status = "stale"
        freshness_flags.append(
            {
                "dataset_id": "ca-recalls-safety",
                "status": status,
                "detail": f"Latest recall date: {latest_pub or 'unknown'}",
            }
        )

    for cur in catalog_items:
        if cur.get("status") != "mirrored_live":
            continue
        did = str(cur.get("dataset_id") or "")
        if int(cur.get("record_count") or 0) < 10:
            freshness_flags.append(
                {
                    "dataset_id": did,
                    "status": "low_rows",
                    "detail": f"Only {cur.get('record_count', 0)} records mirrored.",
                }
            )
        cadence = str(cur.get("cadence") or "").lower()
        sla_hours = CADENCE_SLA_HOURS.get(cadence)
        mirrored_dt = _parse_iso_utc(cur.get("mirrored_at"))
        if sla_hours and mirrored_dt is not None:
            age_hours = (ref_dt - mirrored_dt).total_seconds() / 3600.0
            if age_hours > sla_hours:
                freshness_flags.append(
                    {
                        "dataset_id": did,
                        "status": "stale_or_unchanged",
                        "detail": f"Last content update {age_hours:.0f}h ago (exceeds {sla_hours}h {cadence} SLA; upstream may be unchanged or sync delayed).",
                    }
                )

    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "summary": {
            "changes_detected": len(changes),
            "mp_spending_outliers": len(mp_outliers),
            "high_gov_charities": len(high_gov_charities[:20]),
            "freshness_flags": len(freshness_flags),
        },
        "changes": changes[:60],
        "mp_outliers": mp_outliers[:30],
        "high_gov_charities": high_gov_charities[:20],
        "freshness_flags": freshness_flags[:80],
    }


def _map_jur_code(geo: str) -> str | None:
    nk = _norm_key(geo)
    if nk in _JUR_CODE_MAP:
        return _JUR_CODE_MAP[nk]
    return None


def _map_rent_prov(geo: str) -> str | None:
    low = geo.lower()
    if "ottawa-gatineau" in low:
        return "QC" if "quebec part" in low else "ON"
    if "," in geo:
        suffix = _norm_key(geo.rsplit(",", 1)[1])
        if suffix in _JUR_CODE_MAP and _JUR_CODE_MAP[suffix] != "CA":
            return _JUR_CODE_MAP[suffix]
    return _map_jur_code(geo)


def build_provincial_scorecard(
    out_dir: Path,
    parl: dict[str, Any],
    generated_at: str,
) -> dict[str, Any]:
    pop_rows, _ = _load_staged_records(out_dir, "ca-statcan-population")
    csi_rows, _ = _load_staged_records(out_dir, "ca-statcan-csi")
    hs_rows, _ = _load_staged_records(out_dir, "ca-statcan-housing-starts")
    nhpi_rows, _ = _load_staged_records(out_dir, "ca-statcan-nhpi")
    rent_rows, _ = _load_staged_records(out_dir, "ca-statcan-rents")
    pr_rows, _ = _load_staged_records(out_dir, "ca-ircc-pr-province")
    lmia_rows, _ = _load_staged_records(out_dir, "ca-esdc-lmia-positive")

    cards: dict[str, dict[str, Any]] = {
        code: {
            "code": code,
            "name_en": _JUR_NAMES[code][0],
            "name_fr": _JUR_NAMES[code][1],
            "population": None,
            "pop_date": None,
            "pop_yoy_pct": None,
            "csi_overall": None,
            "csi_violent": None,
            "csi_non_violent": None,
            "csi_year": None,
            "housing_starts": None,
            "housing_starts_date": None,
            "nhpi_index": None,
            "nhpi_date": None,
            "avg_rent_2br_cad": None,
            "rent_year": None,
            "pr_latest": None,
            "pr_per_1k": None,
            "lmia_positions": 0,
            "mp_seats": 0,
            "mp_avg_spend_cad": None,
        }
        for code in _JUR_ORDER
    }

    # Population + YoY%
    pop_series: dict[str, list[tuple[str, float]]] = {}
    for r in pop_rows:
        code = _map_jur_code(str(r.get("geo") or ""))
        if not code or not isinstance(r.get("value"), (int, float)):
            continue
        pop_series.setdefault(code, []).append((str(r.get("ref_date") or ""), float(r["value"])))
    for code, pts in pop_series.items():
        pts.sort(key=lambda x: x[0])
        cur_d, cur_v = pts[-1]
        cards[code]["population"] = int(round(cur_v))
        cards[code]["pop_date"] = cur_d
        prev_yr = str(int(cur_d[:4]) - 1) + cur_d[4:] if len(cur_d) >= 4 and cur_d[:4].isdigit() else ""
        prev_match = next((v for d, v in pts if d == prev_yr), None)
        if prev_match and prev_match > 0:
            cards[code]["pop_yoy_pct"] = round(((cur_v - prev_match) / prev_match) * 100.0, 2)

    # CSI (latest year per jurisdiction)
    csi_latest: dict[tuple[str, str], tuple[str, float]] = {}
    for r in csi_rows:
        code = _map_jur_code(str(r.get("geo") or ""))
        metric = str(r.get("metric") or "").lower()
        val = r.get("value")
        ref = str(r.get("ref_date") or "")
        if not code or not isinstance(val, (int, float)) or not ref:
            continue
        key = (code, metric)
        if key not in csi_latest or ref > csi_latest[key][0]:
            csi_latest[key] = (ref, float(val))
    for (code, metric), (ref, val) in csi_latest.items():
        cards[code]["csi_year"] = ref
        if metric == "crime severity index":
            cards[code]["csi_overall"] = round(val, 1)
        elif metric == "violent crime severity index":
            cards[code]["csi_violent"] = round(val, 1)
        elif metric == "non-violent crime severity index":
            cards[code]["csi_non_violent"] = round(val, 1)

    # Housing starts (latest month; idempotent whether harvester already applied SCALAR_FACTOR="thousands" or not)
    hs_latest: dict[str, tuple[str, float, str, str]] = {}
    for r in hs_rows:
        code = _map_jur_code(str(r.get("geo") or ""))
        if not code or not isinstance(r.get("value"), (int, float)):
            continue
        ref = str(r.get("ref_date") or "")
        uom = str(r.get("uom") or "").lower()
        sf = str(r.get("scalar_factor") or "").lower()
        if code not in hs_latest or ref > hs_latest[code][0]:
            hs_latest[code] = (ref, float(r["value"]), uom, sf)
    if hs_latest:
        max_hs = max(v for _, v, _, _ in hs_latest.values())
        for code, (ref, val, uom, sf) in hs_latest.items():
            if "thousand" in uom or sf == "thousands" or max_hs < 1000.0:
                scaled_val = val * 1000.0
            else:
                scaled_val = val
            cards[code]["housing_starts"] = int(round(scaled_val))
            cards[code]["housing_starts_date"] = ref

    # NHPI (latest month)
    nhpi_latest: dict[str, tuple[str, float]] = {}
    for r in nhpi_rows:
        code = _map_jur_code(str(r.get("geo") or ""))
        if not code or not isinstance(r.get("value"), (int, float)):
            continue
        ref = str(r.get("ref_date") or "")
        if code not in nhpi_latest or ref > nhpi_latest[code][0]:
            nhpi_latest[code] = (ref, float(r["value"]))
    for code, (ref, val) in nhpi_latest.items():
        cards[code]["nhpi_index"] = round(val, 1)
        cards[code]["nhpi_date"] = ref

    # Rents (2BR latest year average per province + population-weighted Canada average + top cities)
    latest_rent_yr = max((str(r.get("ref_date") or "") for r in rent_rows), default="")
    rent_by_prov: dict[str, list[float]] = {}
    all_city_rents: list[float] = []
    city_rents: list[dict[str, Any]] = []
    seen_city: set[str] = set()
    for r in rent_rows:
        ref = str(r.get("ref_date") or "")
        if latest_rent_yr and ref != latest_rent_yr:
            continue
        val = r.get("value")
        geo = str(r.get("geo") or "").strip()
        if not isinstance(val, (int, float)) or not geo or geo in seen_city:
            continue
        seen_city.add(geo)
        city_rents.append({"city": geo, "rent_cad": int(round(float(val))), "year": ref})
        all_city_rents.append(float(val))
        pcode = _map_rent_prov(geo)
        if pcode and pcode != "CA":
            rent_by_prov.setdefault(pcode, []).append(float(val))
    for code, vals in rent_by_prov.items():
        if vals:
            cards[code]["avg_rent_2br_cad"] = int(round(sum(vals) / len(vals)))
            cards[code]["rent_year"] = latest_rent_yr

    # Population-weighted national average across provinces/territories with both rent and population
    weighted_num = 0.0
    weighted_den = 0.0
    for code, vals in rent_by_prov.items():
        pop = cards[code]["population"]
        if vals and isinstance(pop, int) and pop > 0:
            prov_avg = sum(vals) / len(vals)
            weighted_num += prov_avg * pop
            weighted_den += pop
    if weighted_den > 0:
        cards["CA"]["avg_rent_2br_cad"] = int(round(weighted_num / weighted_den))
        cards["CA"]["rent_year"] = latest_rent_yr
    elif all_city_rents:
        cards["CA"]["avg_rent_2br_cad"] = int(round(sum(all_city_rents) / len(all_city_rents)))
        cards["CA"]["rent_year"] = latest_rent_yr
    city_rents.sort(key=lambda x: -x["rent_cad"])

    # PR admissions latest year & per 1,000
    pr_yr = max((int(r["year"]) for r in pr_rows if isinstance(r.get("year"), (int, float))), default=0)
    pr_totals: dict[str, int] = {}
    for r in pr_rows:
        if r.get("year") != pr_yr:
            continue
        code = _map_jur_code(str(r.get("province") or ""))
        if not code or code == "CA":
            continue
        tot = int(round(float(r.get("total") or 0)))
        pr_totals[code] = pr_totals.get(code, 0) + tot
        pr_totals["CA"] = pr_totals.get("CA", 0) + tot
    for code, tot in pr_totals.items():
        cards[code]["pr_latest"] = tot
        pop = cards[code]["population"]
        if isinstance(pop, int) and pop > 0:
            cards[code]["pr_per_1k"] = round((tot / pop) * 1000.0, 2)

    # LMIA positions from latest extract
    for r in lmia_rows:
        code = _map_jur_code(str(r.get("province") or ""))
        if not code or code == "CA":
            continue
        pos = int(round(float(r.get("approved_positions") or 0)))
        cards[code]["lmia_positions"] += pos
        cards["CA"]["lmia_positions"] += pos

    # MP seats & average spend from parliament dossiers
    prov_spend: dict[str, list[float]] = {}
    for m in parl.get("members") or []:
        code = _map_jur_code(str(m.get("province") or ""))
        if not code or code == "CA":
            continue
        cards[code]["mp_seats"] += 1
        cards["CA"]["mp_seats"] += 1
        if isinstance(m.get("total_cad"), (int, float)) and m["total_cad"] > 0:
            prov_spend.setdefault(code, []).append(float(m["total_cad"]))
            prov_spend.setdefault("CA", []).append(float(m["total_cad"]))
    for code, svals in prov_spend.items():
        if svals:
            cards[code]["mp_avg_spend_cad"] = round(sum(svals) / len(svals), 2)

    return {
        "schema_version": 1,
        "generated_at": generated_at,
        "jurisdictions": [cards[c] for c in _JUR_ORDER],
        "top_rent_cities": city_rents[:15],
    }


def generate_intelligence_artifacts(
    out_dir: Path,
    catalog_items: list[dict[str, Any]],
    generated_at: str,
    prev_catalog: dict[str, Any] | None = None,
    *,
    allow_remote_seed: bool = False,
) -> dict[str, int]:
    """Write all Wave 5/6 static intelligence and change-tracking JSONs under v1/catalog/."""
    cat_dir = out_dir / "v1" / "catalog"
    cat_dir.mkdir(parents=True, exist_ok=True)

    parl = build_parliament_dossiers(out_dir, generated_at)
    imm = build_immigration_summary(out_dir, generated_at)
    sidx = build_search_index(out_dir, catalog_items, parl, imm, generated_at)
    audit = build_audit_flags(out_dir, catalog_items, prev_catalog, parl, generated_at)
    scorecard = build_provincial_scorecard(out_dir, parl, generated_at)

    sizes: dict[str, int] = {}
    for name, obj in (
        ("parliament-dossiers.json", parl),
        ("immigration-summary.json", imm),
        ("search-index.json", sidx),
        ("audit-flags.json", audit),
        ("provincial-scorecard.json", scorecard),
    ):
        raw = canonical_json_bytes(obj)
        (cat_dir / name).write_bytes(raw)
        sizes[name] = len(raw)

    chg_sizes = update_change_artifacts(out_dir, generated_at, allow_remote_seed=allow_remote_seed)
    sizes.update(chg_sizes)
    return sizes
