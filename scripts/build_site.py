#!/usr/bin/env python3
"""Deterministic pure-static site builder for EyeEh GovData (govdata.eyeeh.ca)."""

from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import sys
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
SITE_ORIGIN = "https://govdata.eyeeh.ca"
API_ORIGIN = "https://govdata-api.eyeeh.ca"
SCRIPT_VERSION = "2"
CSS_VERSION = "2"

BRAND_SVG = (
    '<svg class="brand-mark" width="44" height="28" viewBox="0 0 44 28" aria-hidden="true" focusable="false">'
    '<path class="brand-eye-sclera" d="M2 14C8.2 2.6 35.8 2.6 42 14C35.8 25.4 8.2 25.4 2 14Z"/>'
    '<circle class="brand-eye-iris" cx="22" cy="14" r="6.9"/>'
    '<g transform="translate(22 13.9) scale(0.96)">'
    '<path class="brand-eye-leaf" d="M0-5.1L1.1-3.1L2.3-3.6L1.8-1.1L3.4-2.1L3.7-1.1L5.3-0.8L4.7 0.3L5.2 0.9L2.6 2.1L2.9 2.9L0.4 2.5L0.5 5.1H-0.5L-0.4 2.5L-2.9 2.9L-2.6 2.1L-5.2 0.9L-4.7 0.3L-5.3-0.8L-3.7-1.1L-3.4-2.1L-1.8-1.1L-2.3-3.6L-1.1-3.1Z"/>'
    "</g>"
    '<circle class="brand-eye-glint" cx="25.8" cy="10.2" r="1.05"/>'
    "</svg>"
)

TIER_LABELS = {
    "federal": ("Federal", "Fédéral"),
    "provincial": ("Provincial", "Provincial"),
    "territorial": ("Territorial", "Territorial"),
    "regional": ("Regional", "Régional"),
    "municipal": ("Municipal", "Municipal"),
}

PROTOCOL_LABELS = {
    "ckan_v3": "CKAN v3 API",
    "socrata_soda": "Socrata SODA",
    "arcgis_hub": "ArcGIS Hub / DCAT",
    "opendatasoft": "OpenDataSoft v2.1",
    "rest_json": "REST JSON API",
    "xml_git": "XML / Official Index",
    "csv_tables": "Official CSV Tables",
}


def _e(value: object) -> str:
    return escape(str(value), quote=True)


def _bi(en: str, fr: str, *, tag: str = "span", cls: str = "") -> str:
    cls_attr = f' class="{_e(cls)}"' if cls else ""
    return f'<{tag}{cls_attr} data-en="{_e(en)}" data-fr="{_e(fr)}">{_e(en)}</{tag}>'


def _load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical_json(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, indent=2) + "\n"


def _render_header(active_nav: str, *, include_controls: bool = True) -> str:
    nav_items = [
        ("home", "/", "Home", "Accueil"),
        ("explore", "/explore/", "Explore", "Explorer"),
        ("domains", "/#domains-section", "Domains", "Domaines"),
        ("jurisdictions", "/jurisdictions/", "Jurisdictions", "Juridictions"),
        ("portals", "/portals/", "Portals", "Portails"),
        ("about", "/about/", "About", "À propos"),
    ]
    nav_html = []
    for key, href, label_en, label_fr in nav_items:
        current = ' aria-current="page"' if key == active_nav else ""
        nav_html.append(
            f'<li><a href="{href}" class="nav-link"{current} data-en="{_e(label_en)}" data-fr="{_e(label_fr)}">{_e(label_en)}</a></li>'
        )

    controls = ""
    if include_controls:
        controls = (
            '<div class="header-actions">'
            '<div id="lang-switch" class="segmented lang-switch" role="group" aria-label="Language">'
            '<button type="button" class="lang-btn" data-lang-choice="en" aria-pressed="true">EN</button>'
            '<button type="button" class="lang-btn" data-lang-choice="fr" aria-pressed="false">FR</button>'
            "</div>"
            '<div id="theme-switch" class="theme-switch" role="group" aria-label="Color theme">'
            '<button type="button" class="theme-btn" data-theme-choice="system" aria-pressed="true" data-en="System" data-fr="Système">System</button>'
            '<button type="button" class="theme-btn" data-theme-choice="light" aria-pressed="false" data-en="Light" data-fr="Clair">Light</button>'
            '<button type="button" class="theme-btn" data-theme-choice="dark" aria-pressed="false" data-en="Dark" data-fr="Sombre">Dark</button>'
            "</div>"
            "</div>"
        )

    return (
        '<a id="skip-link" href="#main-content" class="skip-link visually-hidden" data-en="Skip to main content" data-fr="Passer au contenu principal">Skip to main content</a>'
        '<header class="site-header">'
        '<div class="container header-inner">'
        '<div class="brand">'
        '<a class="brand-link" href="/">'
        f"{BRAND_SVG}"
        '<span class="brand-wordmark">Eye<span class="brand-wordmark-eh">Eh</span> <span class="brand-sub">GovData</span></span>'
        "</a>"
        f'{_bi("Open Canadian Government Data Explorer", "Explorateur de données ouvertes du Canada", tag="p", cls="tagline")}'
        "</div>"
        '<nav id="primary-nav" class="site-nav" aria-label="Primary">'
        '<button type="button" id="nav-menu-btn" class="nav-menu-btn" popovertarget="nav-menu" aria-controls="nav-menu">'
        f'{_bi("Menu", "Menu")}'
        "</button>"
        f'<ul id="nav-menu" class="nav-list" popover="auto">{"".join(nav_html)}</ul>'
        "</nav>"
        f"{controls}"
        "</div>"
        "</header>"
    )


def _render_footer() -> str:
    return (
        '<footer class="site-footer">'
        '<div class="container footer-inner">'
        '<div class="footer-disclosures">'
        '<p class="footer-note">'
        f'{_bi("Non-Affiliation:", "Non-affiliation :", tag="strong")} '
        f'{_bi("EyeEh GovData is an independent public-interest project and is not affiliated with, endorsed by, or sponsored by the Government of Canada or any provincial, territorial, regional, or municipal government.", "EyeEh GovData est un projet indépendant d\u2019intérêt public et n\u2019est affilié à, approuvé par ni commandité par le gouvernement du Canada ou tout gouvernement provincial, territorial, régional ou municipal.")}'
        "</p>"
        '<p class="footer-note">'
        f'{_bi("Privacy:", "Confidentialité :", tag="strong")} '
        f'{_bi("No user accounts, no tracking cookies, and no personal data collection. Cookieless aggregate analytics only.", "Aucun compte utilisateur, aucun témoin de suivi et aucune collecte de données personnelles. Mesures agrégées sans témoin uniquement.")}'
        "</p>"
        '<p class="footer-links">'
        '<a href="/about/" data-en="Methodology &amp; Licences" data-fr="Méthodologie et licences">Methodology &amp; Licences</a>'
        '<span aria-hidden="true">&middot;</span>'
        f'<a href="{API_ORIGIN}/v1/catalog/index.json" rel="noopener noreferrer">Static API (Wave 1)</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="mailto:security@titanhold.ca">security@titanhold.ca</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<span>+1 (437) 332-1211 (<a href="https://t.me/TitanHoldCA" rel="noopener noreferrer">Telegram TitanHoldCA</a> / Signal)</span>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="https://github.com/TitanHold/EyeEh-GovData" rel="noopener noreferrer">GitHub</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<a href="https://github.com/TitanHold/EyeEh-GovData/blob/main/SECURITY.md" rel="noopener noreferrer">Security Policy</a>'
        '<span aria-hidden="true">&middot;</span>'
        '<span>Apache-2.0 &copy; 2026 Andrew Paolucci</span>'
        "</p>"
        "</div>"
        "</div>"
        "</footer>"
    )


def _render_page(
    *,
    title: str,
    description: str,
    canonical_path: str,
    active_nav: str,
    body_html: str,
    include_script: bool = True,
    robots: str | None = None,
    include_controls: bool = True,
    main_class: str = "container main-content",
) -> str:
    robots_tag = f'\n  <meta name="robots" content="{_e(robots)}">' if robots else ""
    canonical_tag = (
        f'\n  <link rel="canonical" href="{_e(SITE_ORIGIN + canonical_path)}">'
        if canonical_path
        else ""
    )
    script_tag = (
        f'\n  <script src="/assets/js/govdata.js?v={SCRIPT_VERSION}" defer></script>'
        if include_script
        else ""
    )
    return (
        "<!DOCTYPE html>\n"
        '<html lang="en">\n'
        "<head>\n"
        '  <meta charset="utf-8">\n'
        '  <meta name="viewport" content="width=device-width, initial-scale=1">\n'
        '  <meta name="color-scheme" content="light dark">\n'
        f"  <title>{_e(title)}</title>\n"
        f'  <meta name="description" content="{_e(description)}">{robots_tag}\n'
        '  <link rel="icon" type="image/svg+xml" href="/favicon.svg">'
        f"{canonical_tag}\n"
        f'  <link rel="stylesheet" href="/assets/css/govdata.css?v={CSS_VERSION}">'
        f"{script_tag}\n"
        "</head>\n"
        "<body>\n"
        f"  {_render_header(active_nav, include_controls=include_controls)}\n"
        f'  <main id="main-content" class="{_e(main_class)}" tabindex="-1">\n'
        f"{body_html}\n"
        "  </main>\n"
        f"  {_render_footer()}\n"
        "</body>\n"
        "</html>\n"
    )


def _render_cartogram(jurisdictions: list[dict[str, Any]], dataset_counts: dict[str, int], portal_counts: dict[str, int]) -> str:
    cells = []
    for jur in jurisdictions:
        code = jur["code"]
        slug = jur["slug"]
        row = int(jur["cartogram_row"])
        col = int(jur["cartogram_col"])
        pos_cls = f"tile-r{row}-c{col}"
        tier_cls = f"tile-tier-{jur['tier']}"
        p_count = portal_counts.get(code, 0)
        d_count = dataset_counts.get(code, 0)
        cells.append(
            f'<a class="carto-tile {pos_cls} {tier_cls}" href="/jurisdictions/{_e(slug)}/" '
            f'data-jur="{_e(code)}" data-en-title="{_e(jur["name_en"])}" data-fr-title="{_e(jur["name_fr"])}">'
            f'<span class="carto-code">{_e(code)}</span>'
            f'<span class="carto-meta">{p_count}P / {d_count}D</span>'
            "</a>"
        )
    return (
        '<div class="cartogram-grid" role="group" aria-label="Canada Federal, Provincial, and Territorial Tile Cartogram">'
        f'{"".join(cells)}'
        "</div>"
        '<p class="cartogram-legend">'
        f'{_bi("P = official portals registered · D = Wave 1 planned mirrored datasets · Click any tile to explore jurisdiction sources.", "P = portails officiels enregistrés · D = jeux de données prévus (Vague 1) · Cliquez sur une tuile pour explorer la juridiction.")}'
        "</p>"
    )


def _render_dataset_card(
    ds: dict[str, Any],
    domains_by_slug: dict[str, dict[str, Any]],
    licenses_by_id: dict[str, dict[str, Any]],
) -> str:
    dom = domains_by_slug[ds["domain"]]
    lic = licenses_by_id[ds["license_id"]]
    tier_en, tier_fr = TIER_LABELS.get(ds["tier"], (ds["tier"], ds["tier"]))
    cadence_map = {"daily": ("Daily", "Quotidien"), "weekly": ("Weekly", "Hebdomadaire"), "monthly": ("Monthly", "Mensuel")}
    cad_en, cad_fr = cadence_map.get(ds["cadence"], (ds["cadence"], ds["cadence"]))
    return (
        f'<article class="card dataset-card" data-dataset-id="{_e(ds["dataset_id"])}" data-domain="{_e(ds["domain"])}" data-tier="{_e(ds["tier"])}" '
        f'data-jur="{_e(ds["jurisdiction"])}" data-cadence="{_e(ds["cadence"])}">'
        '<div class="badge-row">'
        f'<span class="badge badge-tier">{_bi(tier_en, tier_fr)}</span>'
        f'<span class="badge badge-jur">{_e(ds["jurisdiction"])}</span>'
        f'<span class="badge badge-status" data-status-badge="true">{_bi("Wave 1 Spec", "Spéc. Vague 1")}</span>'
        "</div>"
        f'<h3>{_bi(ds["title_en"], ds["title_fr"])}</h3>'
        f'<p class="card-desc">{_bi(ds["summary_en"], ds["summary_fr"])}</p>'
        '<dl class="meta-grid">'
        f'<div><dt>{_bi("Domain", "Domaine")}</dt><dd><a href="/domains/{_e(ds["domain"])}/">{_bi(dom["short_en"], dom["short_fr"])}</a></dd></div>'
        f'<div><dt>{_bi("Cadence", "Cadence")}</dt><dd>{_bi(cad_en, cad_fr)}</dd></div>'
        f'<div><dt>{_bi("Licence", "Licence")}</dt><dd><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_e(ds["license_id"])}</a></dd></div>'
        f'<div><dt>{_bi("Source", "Source")}</dt><dd><a href="{_e(ds["portal_page_url"])}" rel="noopener noreferrer">{_bi("Official portal", "Portail officiel")}</a></dd></div>'
        "</dl>"
        f'<p class="card-link-row"><a class="btn btn-primary btn-small inspect-btn" href="/explore/?dataset={_e(ds["dataset_id"])}" data-inspect-id="{_e(ds["dataset_id"])}" data-en="Inspect Data" data-fr="Inspecter les données">Inspect Data</a></p>'
        "</article>"
    )


def _render_portal_row(portal: dict[str, Any], licenses_by_id: dict[str, dict[str, Any]]) -> str:
    tier_en, tier_fr = TIER_LABELS.get(portal["tier"], (portal["tier"], portal["tier"]))
    proto_label = PROTOCOL_LABELS.get(portal["protocol"], portal["protocol"])
    lic = licenses_by_id[portal["license_id"]]
    langs = ", ".join(lang.upper() for lang in portal["languages"])
    return (
        f'<tr data-tier="{_e(portal["tier"])}" data-jur="{_e(portal["jurisdiction"])}" data-protocol="{_e(portal["protocol"])}">'
        f'<td><a href="{_e(portal["portal_url"])}" rel="noopener noreferrer">{_bi(portal["name_en"], portal["name_fr"])}</a>'
        f'<div class="cell-sub">{_bi(portal["authority_en"], portal["authority_fr"])}</div></td>'
        f'<td>{_bi(tier_en, tier_fr)}</td>'
        f'<td><a href="/jurisdictions/{_e(portal["jurisdiction"].lower())}/">{_e(portal["jurisdiction"])}</a></td>'
        f'<td><code>{_e(proto_label)}</code></td>'
        f'<td><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_e(portal["license_id"])}</a></td>'
        f'<td>{_e(langs)}</td>'
        "</tr>"
    )


def build_all_files(repo_root: Path) -> dict[str, str]:
    config_dir = repo_root / "config"
    domains_cfg = _load_json(config_dir / "domains.json")
    jurs_cfg = _load_json(config_dir / "jurisdictions.json")
    portals_cfg = _load_json(config_dir / "portals.json")
    datasets_cfg = _load_json(config_dir / "datasets.json")
    licenses_cfg = _load_json(config_dir / "licenses.json")
    edge_cfg = _load_json(config_dir / "edge-plan.json")

    domains = domains_cfg["domains"]
    jurisdictions = jurs_cfg["jurisdictions"]
    portals = portals_cfg["portals"]
    datasets = datasets_cfg["datasets"]
    licenses = licenses_cfg["licenses"]

    domains_by_slug = {d["slug"]: d for d in domains}
    licenses_by_id = {lic["license_id"]: lic for lic in licenses}

    portal_counts: dict[str, int] = {}
    for p in portals:
        portal_counts[p["jurisdiction"]] = portal_counts.get(p["jurisdiction"], 0) + 1
    dataset_counts: dict[str, int] = {}
    for ds in datasets:
        dataset_counts[ds["jurisdiction"]] = dataset_counts.get(ds["jurisdiction"], 0) + 1

    out: dict[str, str] = {}

    # Public JSON data bundles
    public_portals = [
        {
            "portal_id": p["portal_id"],
            "tier": p["tier"],
            "jurisdiction": p["jurisdiction"],
            "name_en": p["name_en"],
            "name_fr": p["name_fr"],
            "authority_en": p["authority_en"],
            "authority_fr": p["authority_fr"],
            "protocol": p["protocol"],
            "portal_url": p["portal_url"],
            "license_id": p["license_id"],
            "languages": p["languages"],
        }
        for p in portals
    ]
    public_datasets = [
        {
            "dataset_id": ds["dataset_id"],
            "domain": ds["domain"],
            "tier": ds["tier"],
            "jurisdiction": ds["jurisdiction"],
            "portal_id": ds["portal_id"],
            "license_id": ds["license_id"],
            "cadence": ds["cadence"],
            "portal_page_url": ds["portal_page_url"],
            "title_en": ds["title_en"],
            "title_fr": ds["title_fr"],
            "summary_en": ds["summary_en"],
            "summary_fr": ds["summary_fr"],
            "status": ds["status"],
        }
        for ds in datasets
    ]
    catalog_seed = {
        "schema_version": 1,
        "api_origin": API_ORIGIN,
        "site_origin": SITE_ORIGIN,
        "counts": {
            "domains": len(domains),
            "jurisdictions": len(jurisdictions),
            "portals": len(portals),
            "datasets": len(datasets),
            "licenses": len(licenses),
        },
        "domains": domains,
        "jurisdictions": jurisdictions,
        "portals": public_portals,
        "datasets": public_datasets,
    }
    out["assets/data/domains.json"] = _canonical_json(domains_cfg)
    out["assets/data/jurisdictions.json"] = _canonical_json(jurs_cfg)
    out["assets/data/portals.json"] = _canonical_json({"schema_version": 1, "portals": public_portals})
    out["assets/data/licenses.json"] = _canonical_json(licenses_cfg)
    out["assets/data/catalog-seed.json"] = _canonical_json(catalog_seed)

    # Home page (/)
    domain_cards = []
    for d in domains:
        d_count = sum(1 for ds in datasets if ds["domain"] == d["slug"])
        domain_cards.append(
            f'<article class="card domain-card">'
            f'<div class="badge-row"><span class="badge badge-tier">{d_count} {_bi("Wave 1 specs", "jeux Vague 1")}</span></div>'
            f'<h3><a href="/domains/{_e(d["slug"])}/">{_bi(d["name_en"], d["name_fr"])}</a></h3>'
            f'<p class="card-desc">{_bi(d["summary_en"], d["summary_fr"])}</p>'
            f'<p class="card-link-row"><a class="btn btn-secondary btn-small" href="/domains/{_e(d["slug"])}/" data-en="Open domain" data-fr="Ouvrir le domaine">Open domain</a></p>'
            "</article>"
        )

    jur_options = ['<option value="" data-en="All jurisdictions" data-fr="Toutes les juridictions">All jurisdictions</option>']
    for j in jurisdictions:
        jur_options.append(f'<option value="{_e(j["code"])}">{_e(j["code"])} — {_e(j["name_en"])}</option>')
    dom_options = ['<option value="" data-en="All domains" data-fr="Tous les domaines">All domains</option>']
    for d in domains:
        dom_options.append(f'<option value="{_e(d["slug"])}">{_e(d["short_en"])}</option>')

    featured_cards = "".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in datasets[:6])

    home_body = (
        '<section class="banner banner-advisory" role="status">'
        '<div class="banner-body">'
        '<span class="status-glyph" aria-hidden="true">&#9670;</span>'
        "<div>"
        f'{_bi("Wave 1 Alpha — Live Open-Data Mirror &amp; Portal Explorer", "Alpha Vague 1 — Miroir de données ouvertes et explorateur", tag="p", cls="banner-title")}'
        f'{_bi("Mirrored JSON/CSV datasets and SHA-256 provenance manifests are served from govdata-api.eyeeh.ca with zero Cloudflare Workers and zero tracking cookies.", "Les jeux JSON/CSV et manifestes SHA-256 sont servis depuis govdata-api.eyeeh.ca sans Worker Cloudflare ni témoin de suivi.", tag="p", cls="banner-detail")}'
        "</div></div></section>"
        '<section class="hero">'
        f'{_bi("Open Canadian Government Data", "Données ouvertes des gouvernements canadiens", tag="h1", cls="page-heading")}'
        f'{_bi("A free, open, Canada-only explorer aggregating official federal, provincial, territorial, and municipal datasets with SHA-256 provenance and explicit open licences.", "Un explorateur gratuit, ouvert et réservé au Canada regroupant des données officielles fédérales, provinciales, territoriales et municipales avec provenance SHA-256 et licences ouvertes explicites.", tag="p", cls="hero-lead")}'
        '<div class="kpi-strip">'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Domains", "Domaines")}</span><span class="kpi-value">{len(domains)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Jurisdictions", "Juridictions")}</span><span class="kpi-value">{len(jurisdictions)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Official Portals", "Portails officiels")}</span><span class="kpi-value">{len(portals)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Wave 1 Mirrors", "Miroirs Vague 1")}</span><span class="kpi-value">{len(datasets)}</span></div>'
        f'<div class="kpi-card"><span class="kpi-label">{_bi("Open Licences", "Licences ouvertes")}</span><span class="kpi-value">{len(licenses)}</span></div>'
        "</div>"
        "</section>"
        '<section id="search-section" class="card search-panel" aria-labelledby="search-heading">'
        f'<h2 id="search-heading">{_bi("Quick Search Across Planned Mirrors &amp; Official Portals", "Recherche rapide parmi les miroirs prévus et portails officiels")}</h2>'
        '<form id="home-search-form" class="filter-bar" action="/explore/" method="get">'
        '<div class="field-group">'
        f'<label for="home-q">{_bi("Keyword", "Mot-clé")}</label>'
        '<input id="home-q" name="q" type="search" placeholder="contracts, OSFI, LEGISinfo, recalls, CPI, Toronto...">'
        "</div>"
        '<div class="field-group">'
        f'<label for="home-domain">{_bi("Domain", "Domaine")}</label>'
        f'<select id="home-domain" name="domain">{"".join(dom_options)}</select>'
        "</div>"
        '<div class="field-group">'
        f'<label for="home-jur">{_bi("Jurisdiction", "Juridiction")}</label>'
        f'<select id="home-jur" name="jur">{"".join(jur_options)}</select>'
        "</div>"
        f'<button type="submit" class="btn btn-primary">{_bi("Explore", "Explorer")}</button>'
        "</form>"
        '<div id="home-live-count" class="hint-line" aria-live="polite"></div>'
        "</section>"
        '<section id="cartogram-section" class="section-block" aria-labelledby="cartogram-heading">'
        f'<h2 id="cartogram-heading">{_bi("Explore by Canadian Jurisdiction (CA + 13 P/Ts)", "Explorer par juridiction canadienne (CA + 13 P/T)")}</h2>'
        f'{_render_cartogram(jurisdictions, dataset_counts, portal_counts)}'
        "</section>"
        '<section id="domains-section" class="section-block" aria-labelledby="domains-heading">'
        f'<h2 id="domains-heading">{_bi("Six Canonical Data Domains", "Six domaines canoniques de données")}</h2>'
        f'<div class="card-grid">{"".join(domain_cards)}</div>'
        "</section>"
        '<section id="featured-section" class="section-block" aria-labelledby="featured-heading">'
        '<div class="section-header-row">'
        f'<h2 id="featured-heading">{_bi("Wave 1 Planned Mirror Highlights", "Aperçu des miroirs prévus (Vague 1)")}</h2>'
        f'<a class="btn btn-secondary btn-small" href="/explore/">{_bi("View all 18 specs", "Voir les 18 spécifications")}</a>'
        "</div>"
        f'<div class="card-grid">{featured_cards}</div>'
        "</section>"
    )
    out["index.html"] = _render_page(
        title="EyeEh GovData — Open Canadian Government Data Explorer",
        description="Free, open, Canada-only explorer for Canadian federal, provincial, territorial, and municipal open government data with SHA-256 provenance.",
        canonical_path="/",
        active_nav="home",
        body_html=home_body,
    )

    # 6 Domain pages (/domains/<slug>/)
    for d in domains:
        d_datasets = [ds for ds in datasets if ds["domain"] == d["slug"]]
        d_cards = "".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in d_datasets)
        tier_pills = "".join(
            f'<span class="badge badge-tier">{_bi(*TIER_LABELS.get(t, (t, t)))}</span>'
            for t in d["tiers"]
        )
        d_body = (
            f'<nav class="breadcrumb" aria-label="Breadcrumb"><a href="/">{_bi("Home", "Accueil")}</a> <span aria-hidden="true">/</span> <span>{_bi(d["short_en"], d["short_fr"])}</span></nav>'
            f'<h1>{_bi(d["name_en"], d["name_fr"])}</h1>'
            f'<p class="hero-lead">{_bi(d["summary_en"], d["summary_fr"])}</p>'
            f'<div class="badge-row">{tier_pills}</div>'
            '<section class="section-block">'
            f'<h2>{_bi("Wave 1 Planned Mirrored Datasets", "Jeux de données miroirs prévus (Vague 1)")} ({len(d_datasets)})</h2>'
            f'<div class="card-grid">{d_cards}</div>'
            "</section>"
            '<section class="card section-block">'
            f'<h2>{_bi("Need a different jurisdiction?", "Besoin d\u2019une autre juridiction ?")}</h2>'
            f'<p>{_bi("Browse all 27 registered federal, provincial, territorial, and municipal portals or filter every Wave 1 dataset in the interactive explorer.", "Parcourez les 27 portails officiels fédéraux, provinciaux, territoriaux et municipaux ou filtrez tous les jeux de données dans l\u2019explorateur interactif.")}</p>'
            '<div class="banner-actions">'
            f'<a class="btn btn-primary" href="/explore/?domain={_e(d["slug"])}">{_bi("Filter in Explorer", "Filtrer dans l\u2019explorateur")}</a>'
            f'<a class="btn btn-secondary" href="/portals/">{_bi("Official Portals Directory", "Répertoire des portails")}</a>'
            "</div></section>"
        )
        out[f"domains/{d['slug']}/index.html"] = _render_page(
            title=f"{d['name_en']} | EyeEh GovData",
            description=d["summary_en"],
            canonical_path=f"/domains/{d['slug']}/",
            active_nav="domains",
            body_html=d_body,
        )

    # Jurisdictions index (/jurisdictions/)
    jur_cards = []
    for j in jurisdictions:
        tier_en, tier_fr = TIER_LABELS.get(j["tier"], (j["tier"], j["tier"]))
        p_count = portal_counts.get(j["code"], 0)
        d_count = dataset_counts.get(j["code"], 0)
        jur_cards.append(
            '<article class="card jur-card">'
            f'<div class="badge-row"><span class="badge badge-jur">{_e(j["code"])}</span><span class="badge badge-tier">{_bi(tier_en, tier_fr)}</span></div>'
            f'<h3><a href="/jurisdictions/{_e(j["slug"])}/">{_bi(j["name_en"], j["name_fr"])}</a></h3>'
            f'<p class="card-desc">{p_count} {_bi("official portal(s)", "portail(s) officiel(s)")} &middot; {d_count} {_bi("Wave 1 mirror spec(s)", "jeu(x) Vague 1")}</p>'
            "</article>"
        )
    jurs_index_body = (
        f'<h1>{_bi("Canadian Jurisdictions", "Juridictions canadiennes")}</h1>'
        f'<p class="hero-lead">{_bi("Federal government plus all 13 provinces and territories, linked directly to their primary open-data portals and municipal catalogs.", "Gouvernement fédéral et les 13 provinces et territoires, liés directement à leurs portails officiels de données ouvertes et catalogues municipaux.")}</p>'
        f'<section class="section-block">{_render_cartogram(jurisdictions, dataset_counts, portal_counts)}</section>'
        f'<section class="section-block"><div class="card-grid">{"".join(jur_cards)}</div></section>'
    )
    out["jurisdictions/index.html"] = _render_page(
        title="Jurisdictions | EyeEh GovData",
        description="Federal Canada plus all 13 provinces and territories with official open-data portal directories.",
        canonical_path="/jurisdictions/",
        active_nav="jurisdictions",
        body_html=jurs_index_body,
    )

    # Individual jurisdiction pages (/jurisdictions/<slug>/)
    for j in jurisdictions:
        j_portals = [p for p in portals if p["jurisdiction"] == j["code"]]
        j_datasets = [ds for ds in datasets if ds["jurisdiction"] == j["code"]]
        tier_en, tier_fr = TIER_LABELS.get(j["tier"], (j["tier"], j["tier"]))
        p_rows = "".join(_render_portal_row(p, licenses_by_id) for p in j_portals)
        ds_section = (
            f'<div class="card-grid">{"".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in j_datasets)}</div>'
            if j_datasets
            else f'<div class="card"><p>{_bi("Wave 1 prioritizes federal and flagship provincial/municipal mirrors. Additional datasets for this jurisdiction are scheduled for Wave 2.", "La Vague 1 priorise les miroirs fédéraux et les premiers portails provinciaux/municipaux. Des jeux supplémentaires pour cette juridiction sont prévus à la Vague 2.")}</p></div>'
        )
        j_body = (
            f'<nav class="breadcrumb" aria-label="Breadcrumb"><a href="/">{_bi("Home", "Accueil")}</a> <span aria-hidden="true">/</span> <a href="/jurisdictions/">{_bi("Jurisdictions", "Juridictions")}</a> <span aria-hidden="true">/</span> <span>{_e(j["code"])}</span></nav>'
            f'<div class="badge-row"><span class="badge badge-jur">{_e(j["code"])}</span><span class="badge badge-tier">{_bi(tier_en, tier_fr)}</span></div>'
            f'<h1>{_bi(j["name_en"], j["name_fr"])}</h1>'
            '<section class="section-block">'
            f'<h2>{_bi("Registered Official Portals", "Portails officiels enregistrés")} ({len(j_portals)})</h2>'
            '<div class="table-wrap"><table class="data-table"><thead><tr>'
            f'<th scope="col">{_bi("Portal", "Portail")}</th>'
            f'<th scope="col">{_bi("Tier", "Palier")}</th>'
            f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
            f'<th scope="col">{_bi("Protocol", "Protocole")}</th>'
            f'<th scope="col">{_bi("Licence", "Licence")}</th>'
            f'<th scope="col">{_bi("Lang.", "Lang.")}</th>'
            f'</tr></thead><tbody>{p_rows}</tbody></table></div>'
            "</section>"
            '<section class="section-block">'
            f'<h2>{_bi("Wave 1 Planned Mirrored Datasets", "Jeux de données miroirs prévus (Vague 1)")} ({len(j_datasets)})</h2>'
            f"{ds_section}"
            "</section>"
        )
        out[f"jurisdictions/{j['slug']}/index.html"] = _render_page(
            title=f"{j['name_en']} ({j['code']}) | EyeEh GovData",
            description=f"Official open-data portals and planned mirrored datasets for {j['name_en']}.",
            canonical_path=f"/jurisdictions/{j['slug']}/",
            active_nav="jurisdictions",
            body_html=j_body,
        )

    # Explore page (/explore/)
    all_ds_cards = "".join(_render_dataset_card(ds, domains_by_slug, licenses_by_id) for ds in datasets)
    explore_body = (
        f'<h1>{_bi("Dataset Explorer", "Explorateur de jeux de données")}</h1>'
        f'<p class="hero-lead">{_bi("Filter Wave 1 planned Tier-1 mirrored datasets across domains, tiers, jurisdictions, and sync cadences. Live mirrored JSON/CSV shards from govdata-api.eyeeh.ca will hydrate directly in this view.", "Filtrez les jeux de données de niveau 1 prévus pour la Vague 1 par domaine, palier, juridiction et cadence. Les fragments JSON/CSV publiés sur govdata-api.eyeeh.ca seront chargés directement ici.")}</p>'
        '<section class="card search-panel" aria-label="Dataset filters">'
        '<form id="explore-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="explore-q">{_bi("Search", "Rechercher")}</label>'
        '<input id="explore-q" type="search" placeholder="Search titles, summaries, licences...">'
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-domain">{_bi("Domain", "Domaine")}</label>'
        f'<select id="explore-domain">{"".join(dom_options)}</select>'
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-tier">{_bi("Tier", "Palier")}</label>'
        '<select id="explore-tier">'
        '<option value="" data-en="All tiers" data-fr="Tous les paliers">All tiers</option>'
        '<option value="federal">Federal</option>'
        '<option value="provincial">Provincial</option>'
        '<option value="territorial">Territorial</option>'
        '<option value="municipal">Municipal</option>'
        "</select>"
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-jur">{_bi("Jurisdiction", "Juridiction")}</label>'
        f'<select id="explore-jur">{"".join(jur_options)}</select>'
        "</div>"
        '<div class="field-group">'
        f'<label for="explore-cadence">{_bi("Cadence", "Cadence")}</label>'
        '<select id="explore-cadence">'
        '<option value="" data-en="Any cadence" data-fr="Toute cadence">Any cadence</option>'
        '<option value="daily">Daily</option>'
        '<option value="weekly">Weekly</option>'
        '<option value="monthly">Monthly</option>'
        "</select>"
        "</div>"
        f'<button type="button" id="explore-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        "</form>"
        '<p id="explore-status" class="hint-line" aria-live="polite"></p>'
        "</section>"
        '<section class="section-block">'
        f'<div id="explore-grid" class="card-grid">{all_ds_cards}</div>'
        "</section>"
        '<section id="dataset-viewer" class="card section-block" hidden aria-labelledby="viewer-title">'
        '<div class="viewer-header">'
        '<div>'
        '<div id="viewer-badges" class="badge-row"></div>'
        '<h2 id="viewer-title">Dataset Viewer</h2>'
        '<p id="viewer-summary" class="card-desc"></p>'
        '</div>'
        '<button type="button" id="viewer-close" class="btn btn-secondary btn-small" data-en="Close viewer" data-fr="Fermer">Close viewer</button>'
        '</div>'
        '<div id="viewer-provenance" class="provenance-box">'
        '<dl class="meta-grid">'
        '<div><dt data-en="Publisher" data-fr="Éditeur">Publisher</dt><dd id="viewer-publisher">—</dd></div>'
        '<div><dt data-en="Mirrored (UTC)" data-fr="Copié (UTC)">Mirrored (UTC)</dt><dd id="viewer-mirrored">—</dd></div>'
        '<div><dt data-en="Licence" data-fr="Licence">Licence</dt><dd><a id="viewer-license-link" href="https://open.canada.ca/" rel="noopener noreferrer">—</a></dd></div>'
        '<div><dt data-en="Official Source" data-fr="Source officielle">Official Source</dt><dd><a id="viewer-upstream-link" href="https://open.canada.ca/" rel="noopener noreferrer" data-en="Open official portal" data-fr="Ouvrir le portail officiel">Open official portal</a></dd></div>'
        '</dl>'
        '<p id="viewer-attribution" class="hint-line"></p>'
        '<div class="sha-row">'
        '<span class="sha-label">SHA-256 (JSON):</span> '
        '<code id="viewer-sha256">—</code> '
        '<button type="button" id="viewer-copy-sha" class="btn btn-secondary btn-small" data-en="Copy SHA-256" data-fr="Copier SHA-256">Copy SHA-256</button> '
        '<span id="viewer-copy-status" class="hint-line" aria-live="polite"></span>'
        '</div>'
        '<div class="banner-actions">'
        '<a id="viewer-dl-json" class="btn btn-secondary btn-small" href="https://govdata-api.eyeeh.ca/v1/catalog/index.json" rel="noopener noreferrer">latest.json</a>'
        '<a id="viewer-dl-csv" class="btn btn-secondary btn-small" href="https://govdata-api.eyeeh.ca/v1/catalog/index.json" rel="noopener noreferrer">latest.csv</a>'
        '<a id="viewer-dl-manifest" class="btn btn-secondary btn-small" href="https://govdata-api.eyeeh.ca/v1/catalog/index.json" rel="noopener noreferrer">manifest.json</a>'
        '<button type="button" id="viewer-export-csv" class="btn btn-primary btn-small" data-en="Export Filtered CSV" data-fr="Exporter CSV filtré">Export Filtered CSV</button>'
        '</div>'
        '</div>'
        '<div id="viewer-chart-wrap" class="chart-wrap" hidden>'
        '<h3 id="viewer-chart-title" class="chart-title">Distribution</h3>'
        '<div id="viewer-chart"></div>'
        '</div>'
        '<div class="viewer-toolbar">'
        '<div class="field-group">'
        '<label for="viewer-search" data-en="Filter rows" data-fr="Filtrer les lignes">Filter rows</label>'
        '<input id="viewer-search" type="search" placeholder="Search within dataset rows...">'
        '</div>'
        '<div class="field-group viewer-size-group">'
        '<label for="viewer-page-size" data-en="Rows / page" data-fr="Lignes / page">Rows / page</label>'
        '<select id="viewer-page-size">'
        '<option value="25" selected>25</option>'
        '<option value="50">50</option>'
        '<option value="100">100</option>'
        '</select>'
        '</div>'
        '</div>'
        '<p id="viewer-status" class="hint-line" aria-live="polite"></p>'
        '<div class="table-wrap"><table id="viewer-table" class="data-table"><thead><tr id="viewer-thead-row"></tr></thead><tbody id="viewer-tbody"></tbody></table></div>'
        '<div class="pagination-row">'
        '<button type="button" id="viewer-prev" class="btn btn-secondary btn-small" data-en="Previous" data-fr="Précédent">Previous</button>'
        '<span id="viewer-page-label" class="hint-line"></span>'
        '<button type="button" id="viewer-next" class="btn btn-secondary btn-small" data-en="Next" data-fr="Suivant">Next</button>'
        '</div>'
        '</section>'
        '<section class="card section-block" aria-labelledby="provenance-heading">'
        f'<h2 id="provenance-heading">{_bi("API Endpoint &amp; SHA-256 Provenance Contract", "Point d\u2019accès API et provenance SHA-256")}</h2>'
        f'<p>{_bi("Every mirrored dataset publishes normalized JSON, CSV, and a machine-readable SHA-256 provenance manifest at", "Chaque jeu de données copié publie des fichiers JSON, CSV et un manifeste SHA-256 lisible par machine à")} <code>{API_ORIGIN}/v1/datasets/&lt;dataset_id&gt;/manifest.json</code>. '
        f'<a href="{API_ORIGIN}/feeds/updates.xml" rel="noopener noreferrer">{_bi("Atom updates feed", "Flux Atom des mises à jour")}</a>.</p>'
        '<p id="api-probe-status" class="hint-line"></p>'
        "</section>"
    )
    out["explore/index.html"] = _render_page(
        title="Dataset Explorer | EyeEh GovData",
        description="Search and filter Canadian government open datasets across federal, provincial, territorial, and municipal tiers.",
        canonical_path="/explore/",
        active_nav="explore",
        body_html=explore_body,
    )

    # Portals directory (/portals/)
    all_p_rows = "".join(_render_portal_row(p, licenses_by_id) for p in portals)
    portals_body = (
        f'<h1>{_bi("Official Canadian Open-Data Portals", "Portails officiels de données ouvertes du Canada")}</h1>'
        f'<p class="hero-lead">{_bi("Directory of 27 official federal, provincial, territorial, and major municipal portals with API protocol and open-licence metadata.", "Répertoire de 27 portails officiels fédéraux, provinciaux, territoriaux et municipaux avec protocoles d\u2019API et licences ouvertes.")}</p>'
        '<section class="card search-panel" aria-label="Portal filters">'
        '<form id="portal-filter-form" class="filter-bar">'
        '<div class="field-group">'
        f'<label for="portal-q">{_bi("Search portals", "Rechercher un portail")}</label>'
        '<input id="portal-q" type="search" placeholder="CKAN, Socrata, Québec, Toronto...">'
        "</div>"
        '<div class="field-group">'
        f'<label for="portal-tier">{_bi("Tier", "Palier")}</label>'
        '<select id="portal-tier">'
        '<option value="" data-en="All tiers" data-fr="Tous les paliers">All tiers</option>'
        '<option value="federal">Federal</option>'
        '<option value="provincial">Provincial</option>'
        '<option value="territorial">Territorial</option>'
        '<option value="municipal">Municipal</option>'
        "</select>"
        "</div>"
        '<div class="field-group">'
        f'<label for="portal-jur">{_bi("Jurisdiction", "Juridiction")}</label>'
        f'<select id="portal-jur">{"".join(jur_options)}</select>'
        "</div>"
        f'<button type="button" id="portal-reset" class="btn btn-secondary">{_bi("Reset", "Réinitialiser")}</button>'
        "</form>"
        '<p id="portal-status" class="hint-line" aria-live="polite"></p>'
        "</section>"
        '<section class="section-block">'
        '<div class="table-wrap"><table id="portals-table" class="data-table"><thead><tr>'
        f'<th scope="col">{_bi("Portal", "Portail")}</th>'
        f'<th scope="col">{_bi("Tier", "Palier")}</th>'
        f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
        f'<th scope="col">{_bi("Protocol", "Protocole")}</th>'
        f'<th scope="col">{_bi("Licence", "Licence")}</th>'
        f'<th scope="col">{_bi("Lang.", "Lang.")}</th>'
        f'</tr></thead><tbody>{all_p_rows}</tbody></table></div>'
        "</section>"
    )
    out["portals/index.html"] = _render_page(
        title="Official Portals Directory | EyeEh GovData",
        description="Directory of official Canadian federal, provincial, territorial, and municipal open-data portals.",
        canonical_path="/portals/",
        active_nav="portals",
        body_html=portals_body,
    )

    # About / Methodology / Licences (/about/)
    lic_rows = []
    for lic in licenses:
        lic_rows.append(
            "<tr>"
            f'<td><code>{_e(lic["license_id"])}</code></td>'
            f'<td><a href="{_e(lic["url"])}" rel="noopener noreferrer">{_bi(lic["name_en"], lic["name_fr"])}</a></td>'
            f'<td>{_e(lic["jurisdiction"])}</td>'
            f'<td>{_bi(lic["attribution_en"], lic["attribution_fr"])}</td>'
            "</tr>"
        )
    about_body = (
        f'<h1>{_bi("About, Methodology &amp; Open Licences", "À propos, méthodologie et licences ouvertes")}</h1>'
        f'<p class="hero-lead">{_bi("EyeEh GovData operates as a zero-Worker, zero-cost static explorer and SHA-256-verified mirror of official Canadian public datasets.", "EyeEh GovData fonctionne comme un explorateur statique sans Worker ni coût mensuel et un miroir vérifié par SHA-256 de jeux de données publiques canadiens officiels.")}</p>'
        '<section class="card section-block">'
        f'<h2>{_bi("Architecture &amp; Free-Tier Guardrails", "Architecture et garde-fous gratuits")}</h2>'
        '<ul class="clean-list">'
        f'<li>{_bi("Pure-static Cloudflare Pages frontend at govdata.eyeeh.ca (zero Workers, zero tracking cookies).", "Interface Cloudflare Pages purement statique sur govdata.eyeeh.ca (aucun Worker, aucun témoin de suivi).")}</li>'
        f'<li>{_bi("R2 Custom Domain static data plane at govdata-api.eyeeh.ca capped at 8.0 GB soft / 8.5 GB hard inside the 10 GB Free tier.", "Plan de données R2 statique sur govdata-api.eyeeh.ca plafonné à 8,0 Go (alerte) / 8,5 Go (arrêt) sous la limite gratuite de 10 Go.")}</li>'
        f'<li>{_bi("Quarantined HTTPS/443 fetching via GitHub Actions with strict host allowlists, streaming byte caps, HTML stripping, and SHA-256 delta gating.", "Récupération HTTPS/443 en quarantaine via GitHub Actions avec listes blanches strictes, limites de taille en continu, suppression HTML et détection de delta SHA-256.")}</li>'
        f'<li>{_bi("Link-only policy for paywalled registries, CanLII full-text decisions, non-commercial feeds, and personal/sensitive records.", "Politique de liens uniquement pour les registres payants, les décisions intégrales de CanLII, les flux non commerciaux et les renseignements personnels.")}</li>'
        "</ul>"
        "</section>"
        '<section class="section-block">'
        f'<h2>{_bi("Approved Open-Licence Allowlist", "Liste des licences ouvertes approuvées")} ({len(licenses)})</h2>'
        '<div class="table-wrap"><table class="data-table"><thead><tr>'
        f'<th scope="col">{_bi("ID", "ID")}</th>'
        f'<th scope="col">{_bi("Licence", "Licence")}</th>'
        f'<th scope="col">{_bi("Jur.", "Jur.")}</th>'
        f'<th scope="col">{_bi("Required Attribution", "Attribution requise")}</th>'
        f'</tr></thead><tbody>{"".join(lic_rows)}</tbody></table></div>'
        "</section>"
        '<section class="card section-block">'
        f'<h2>{_bi("Non-Affiliation &amp; Contact", "Non-affiliation et contact")}</h2>'
        f'<p>{_bi("EyeEh GovData is an independent public-interest initiative operated by TitanHold (Andrew Paolucci, Canada). It is not affiliated with, endorsed by, or sponsored by any Canadian government body.", "EyeEh GovData est une initiative indépendante d\u2019intérêt public exploitée par TitanHold (Andrew Paolucci, Canada). Elle n\u2019est affiliée à, approuvée par ni commanditée par aucun organisme gouvernemental canadien.")}</p>'
        '<p><a href="mailto:security@titanhold.ca">security@titanhold.ca</a> &middot; +1 (437) 332-1211 (<a href="https://t.me/TitanHoldCA" rel="noopener noreferrer">Telegram TitanHoldCA</a> / Signal)</p>'
        "</section>"
    )
    out["about/index.html"] = _render_page(
        title="About & Licences | EyeEh GovData",
        description="Methodology, architecture, open-licence allowlist, non-affiliation statement, and security contact for EyeEh GovData.",
        canonical_path="/about/",
        active_nav="about",
        body_html=about_body,
    )

    # Region unavailable (zero <script>, noindex, nofollow)
    region_body = (
        '<section class="card error-card" aria-labelledby="region-heading">'
        '<div class="banner banner-advisory">'
        '<p class="banner-title">Canadian Access Only / Accès réservé au Canada</p>'
        '<p class="banner-detail">Availability is restricted by geographic region (CA).</p>'
        "</div>"
        '<h1 id="region-heading">This website isn\'t meant for your region</h1>'
        "<p>EyeEh GovData serves official Canadian government open-data mirrors and metadata catalogs exclusively to visitors connecting from Canada.</p>"
        "<p>If you are physically in Canada and see this notice, please disconnect from any non-Canadian VPN, corporate tunnel, or proxy and reload this page.</p>"
        "<hr>"
        '<h2 lang="fr">Ce site Web n\'est pas destiné à votre région</h2>'
        '<p lang="fr">EyeEh GovData diffuse des miroirs et catalogues de données ouvertes gouvernementales canadiennes exclusivement aux visiteurs situés au Canada. Si vous êtes au Canada, désactivez tout VPN ou mandataire hors Canada et rechargez la page.</p>'
        '<div class="banner-actions">'
        '<a class="btn btn-primary" href="/">Retry Connection</a>'
        '<a class="btn btn-secondary" href="https://github.com/TitanHold/EyeEh-GovData" rel="noopener noreferrer">GitHub Repository</a>'
        "</div>"
        "</section>"
    )
    out["region-unavailable/index.html"] = _render_page(
        title="EyeEh GovData — Not Available in Your Region",
        description="EyeEh GovData is intended for Canadian users and organizations.",
        canonical_path="",
        active_nav="",
        body_html=region_body,
        include_script=False,
        robots="noindex, nofollow",
        include_controls=False,
    )

    # 404 page (zero <script>)
    not_found_body = (
        '<section class="card error-card" aria-labelledby="error-title">'
        '<p class="error-code">404</p>'
        '<h1 id="error-title">Page Not Found</h1>'
        "<p>The requested page does not exist on EyeEh GovData.</p>"
        f"<p>Mirrored datasets and manifests will publish under <code>{API_ORIGIN}/v1/</code>.</p>"
        '<div class="banner-actions">'
        '<a class="btn btn-primary" href="/">Return Home</a>'
        '<a class="btn btn-secondary" href="/explore/">Dataset Explorer</a>'
        '<a class="btn btn-secondary" href="/portals/">Official Portals</a>'
        "</div>"
        "</section>"
    )
    out["404.html"] = _render_page(
        title="404 — Page Not Found | EyeEh GovData",
        description="The requested page could not be found on EyeEh GovData.",
        canonical_path="",
        active_nav="",
        body_html=not_found_body,
        include_script=False,
        robots="noindex",
        include_controls=False,
    )

    # sitemap.xml (excludes 404.html and region-unavailable/index.html)
    public_routes = sorted(
        path
        for path in out
        if path.endswith(".html") and path not in ("404.html", "region-unavailable/index.html")
    )
    sitemap_urls = []
    for rel in public_routes:
        if rel == "index.html":
            loc = f"{SITE_ORIGIN}/"
        else:
            loc = f"{SITE_ORIGIN}/{rel.removesuffix('index.html')}"
        sitemap_urls.append(f"  <url><loc>{_e(loc)}</loc></url>")
    out["sitemap.xml"] = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(sitemap_urls)
        + "\n</urlset>\n"
    )

    # robots.txt, llms.txt, security.txt, _headers
    out["robots.txt"] = (
        "User-agent: *\n"
        "Allow: /\n"
        f"Sitemap: {SITE_ORIGIN}/sitemap.xml\n"
    )
    out["llms.txt"] = (
        "# EyeEh GovData\n\n"
        "> Open, free, Canada-only explorer for official Canadian federal, provincial, territorial, and municipal government open data.\n\n"
        f"- Site: {SITE_ORIGIN}/\n"
        f"- Static API (Wave 1): {API_ORIGIN}/v1/\n"
        f"- Dataset Explorer: {SITE_ORIGIN}/explore/\n"
        f"- Official Portals Directory: {SITE_ORIGIN}/portals/\n"
        f"- Methodology & Open Licences: {SITE_ORIGIN}/about/\n"
        "- Repository: https://github.com/TitanHold/EyeEh-GovData\n"
    )
    out[".well-known/security.txt"] = (
        "Contact: mailto:security@titanhold.ca\n"
        "Contact: https://github.com/TitanHold/EyeEh-GovData/security/advisories/new\n"
        "Expires: 2027-12-27T00:00:00.000Z\n"
        "Preferred-Languages: en, fr\n"
        "Policy: https://github.com/TitanHold/EyeEh-GovData/blob/main/SECURITY.md\n"
        f"Canonical: {SITE_ORIGIN}/.well-known/security.txt\n"
    )
    cache_mut = edge_cfg["cache_control_mutable"]
    out["_headers"] = (
        "# EyeEh GovData Pure-Static Pages Security & RFC 9111 Caching Headers\n"
        "/*\n"
        f"  Content-Security-Policy: default-src 'self'; script-src 'self' https://static.cloudflareinsights.com; script-src-attr 'none'; style-src 'self'; img-src 'self'; connect-src 'self' {API_ORIGIN} https://cloudflareinsights.com; object-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'\n"
        "  Content-Security-Policy-Report-Only: require-trusted-types-for 'script'; trusted-types 'none'\n"
        "  X-Content-Type-Options: nosniff\n"
        "  Referrer-Policy: no-referrer\n"
        "  Permissions-Policy: camera=(), microphone=(), geolocation=()\n"
        "  X-Frame-Options: DENY\n"
        "  Strict-Transport-Security: max-age=63072000; includeSubDomains; preload\n"
        "  Cross-Origin-Opener-Policy: same-origin\n"
        "  Cross-Origin-Resource-Policy: same-site\n\n"
        "/\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/index.html\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/domains/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/jurisdictions/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/explore/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/portals/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/about/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/region-unavailable/\n  ! Cache-Control\n"
        "  Cache-Control: private, no-store\n\n"
        "/region-unavailable/index.html\n  ! Cache-Control\n"
        "  Cache-Control: private, no-store\n\n"
        "/404.html\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/assets/css/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/assets/js/*\n  ! Cache-Control\n"
        f"  Cache-Control: {cache_mut}\n\n"
        "/assets/data/*\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/favicon.svg\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=86400, stale-while-revalidate=604800, stale-if-error=86400\n\n"
        "/robots.txt\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/sitemap.xml\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/llms.txt\n  Content-Type: text/plain; charset=utf-8\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n\n"
        "/.well-known/security.txt\n  Content-Type: text/plain; charset=utf-8\n  ! Cache-Control\n"
        "  Cache-Control: public, max-age=3600, stale-while-revalidate=86400, stale-if-error=86400\n"
    )

    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build EyeEh GovData static site.")
    parser.add_argument("--check", action="store_true", help="Verify generated files match disk without writing.")
    args = parser.parse_args(argv)

    site_dir = REPO_ROOT / "site"
    expected = build_all_files(REPO_ROOT)

    if args.check:
        mismatches: list[str] = []
        for rel, content in sorted(expected.items()):
            target = site_dir / rel
            if not target.is_file():
                mismatches.append(f"MISSING: site/{rel}")
                continue
            current = target.read_bytes().decode("utf-8")
            if current != content:
                mismatches.append(f"DRIFT: site/{rel}")
        if mismatches:
            for line in mismatches:
                print(line, file=sys.stderr)
            return 1
        print(f"build_site --check OK ({len(expected)} generated files verified)")
        return 0

    for rel, content in sorted(expected.items()):
        target = site_dir / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content.encode("utf-8"))
    print(f"build_site OK ({len(expected)} files written to site/)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
